"""
Vibe-Lens 视频网关模块 (The Video Gateway)
============================================
支持视频文件上传分析，为云端部署环境提供离线视频情绪分析能力。

核心功能：
- 接收 Streamlit 文件上传组件的文件流
- 实时解码视频帧，输出与 EmotionObserver 兼容的 RGB 图像格式
- FPS 同步机制，确保视频播放与情绪分析速度匹配
- 提供统一接口，下游模块无需感知数据来源差异

设计原则：
- 高内聚低耦合：VideoProcessor 实现与 EmotionObserver 相同的接口
- 透明替换：VibeTranslator 可无缝切换数据源
- 线程安全：所有状态访问都通过锁保护

作者: Vibe-Lens Team
版本: 1.0.0
"""

import cv2
import threading
import time
import logging
import tempfile
import os
import numpy as np
from dataclasses import dataclass
from collections import deque
from typing import Optional, Dict, Any, Tuple, BinaryIO, List


# 配置日志格式
logger = logging.getLogger("VideoProcessor")


@dataclass
class SocialTargetState:
    """
    社交对象状态数据类（与 observer.py 保持一致）
    
    Attributes:
        emotion: 情绪状态
        confidence: 情绪置信度 (0.0-1.0)
        face_position: 人脸中心位置 (x, y)
        is_locked: 是否已锁定目标人脸
        faces_count: 画面中检测到的人脸数量
    """
    emotion: str = "neutral"
    confidence: float = 0.0
    face_position: Tuple[int, int] = (0, 0)
    is_locked: bool = False
    faces_count: int = 0


@dataclass
class EmotionTimePoint:
    """
    情绪时间点数据类（用于情绪轨迹记录）
    
    Attributes:
        timestamp_ms: 视频时间戳（毫秒）
        emotion: 主要情绪类别
        confidence: 置信度
        scores: 完整的 7 种情绪分数字典
        frame_index: 帧索引
    """
    timestamp_ms: float = 0.0
    emotion: str = "neutral"
    confidence: float = 0.0
    scores: Dict[str, float] = None
    frame_index: int = 0


class VideoProcessor:
    """
    视频处理器类 - 提供与 EmotionObserver 完全兼容的接口
    
    该类封装视频文件的读取和处理逻辑，输出格式与 EmotionObserver 
    的 _current_frame 保持一致（BGR 图像数组格式），使得下游模块
    （VibeTranslator, PhysicalAnchor, BaselineCalibrator 等）
    无需修改即可处理视频数据。
    
    核心特性：
        - 接口兼容：实现与 EmotionObserver 相同的公开 API
        - FPS 同步：按视频原始帧率播放，支持 1x/2x/0.5x 速度调节
        - 情绪轨迹：记录每帧情绪分析结果，支持时间轴可视化
        - 异常处理：自动处理无效视频格式和损坏文件
    
    支持的情绪类别（与 DeepFace 一致）：
        - angry, disgust, fear, happy, sad, surprise, neutral
    
    使用示例：
        >>> processor = VideoProcessor()
        >>> processor.load_video(uploaded_file)  # 加载 Streamlit 上传的文件
        >>> processor.start()
        >>> state = processor.get_social_target_state()
        >>> scores = processor.get_raw_emotion_scores()
        >>> processor.stop()
    """
    
    # 支持的情绪类别
    SUPPORTED_EMOTIONS = {'angry', 'disgust', 'fear', 'happy', 'sad', 'surprise', 'neutral'}
    
    # 支持的视频格式
    SUPPORTED_FORMATS = {'.mp4', '.mov', '.avi', '.mkv', '.webm'}
    
    def __init__(
        self,
        analysis_interval_ms: int = 500,
        confidence_threshold: float = 0.6,
        buffer_size: int = 3,
        playback_speed: float = 1.0
    ):
        """
        初始化视频处理器
        
        Args:
            analysis_interval_ms: 情绪分析间隔时间（毫秒），默认500ms
            confidence_threshold: 情绪置信度阈值，范围0-1，默认0.6
            buffer_size: 情绪历史缓冲区大小，默认3
            playback_speed: 播放速度倍率，1.0为正常速度
        
        Raises:
            ValueError: 当参数值不在有效范围内时抛出
        """
        # 参数验证
        if analysis_interval_ms <= 0:
            raise ValueError("analysis_interval_ms 必须大于 0")
        if not 0 < confidence_threshold <= 1:
            raise ValueError("confidence_threshold 必须在 (0, 1] 范围内")
        if buffer_size <= 0:
            raise ValueError("buffer_size 必须大于 0")
        if playback_speed <= 0:
            raise ValueError("playback_speed 必须大于 0")
        
        # 配置参数
        self._analysis_interval_ms = analysis_interval_ms
        self._confidence_threshold = confidence_threshold
        self._buffer_size = buffer_size
        self._playback_speed = playback_speed
        
        # 视频相关
        self._video_path: Optional[str] = None
        self._capture: Optional[cv2.VideoCapture] = None
        self._video_fps: float = 30.0
        self._total_frames: int = 0
        self._current_frame_index: int = 0
        self._video_duration_ms: float = 0.0
        
        # 临时文件管理
        self._temp_file_path: Optional[str] = None
        
        # 状态变量（与 EmotionObserver 兼容）
        self._current_state: str = "neutral"
        self._state_lock = threading.Lock()
        
        # 情绪平滑缓冲区
        self._emotion_buffer: deque = deque(maxlen=buffer_size)
        self._buffer_lock = threading.Lock()
        
        # 帧缓存（与 EmotionObserver 兼容 - BGR 格式）
        self._current_frame = None
        self._frame_lock = threading.Lock()
        
        # 社交对象状态
        self._social_target_state: SocialTargetState = SocialTargetState()
        self._social_target_lock = threading.Lock()
        self._frame_center: Tuple[int, int] = (320, 240)
        self._current_confidence: float = 0.0
        
        # 原始情绪分数
        self._raw_emotion_scores: Optional[Dict[str, float]] = None
        self._raw_emotion_lock = threading.Lock()
        
        # 情绪轨迹记录（用于可视化）
        self._emotion_trajectory: List[EmotionTimePoint] = []
        self._trajectory_lock = threading.Lock()
        
        # DeepFace 延迟加载
        self._deepface_loaded = False
        self._deepface = None
        
        # 线程控制
        self._running = False
        self._paused = False
        self._playback_thread: Optional[threading.Thread] = None
        self._analysis_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        
        # 播放进度回调
        self._progress_callback: Optional[callable] = None
        
        # 视频完成标志
        self._video_finished = False
        self._finished_lock = threading.Lock()
        
        logger.info(f"VideoProcessor 初始化完成 - 分析间隔: {analysis_interval_ms}ms, 播放速度: {playback_speed}x")
    
    def _load_deepface(self) -> bool:
        """
        延迟加载 DeepFace 模块
        
        Returns:
            bool: 加载成功返回 True，失败返回 False
        """
        if self._deepface_loaded:
            return True
        
        try:
            logger.info("正在加载 DeepFace 模块...")
            from deepface import DeepFace
            self._deepface = DeepFace
            self._deepface_loaded = True
            logger.info("✅ DeepFace 模块加载成功")
            
            # 测试一下是否能正常运行
            import numpy as np
            test_img = np.zeros((100, 100, 3), dtype=np.uint8)
            try:
                DeepFace.analyze(test_img, actions=['emotion'], enforce_detection=False, silent=True)
                logger.info("✅ DeepFace 功能测试通过")
            except Exception as test_e:
                logger.warning(f"⚠️ DeepFace 功能测试异常 (可能正常): {test_e}")
            
            return True
        except ImportError as e:
            logger.error(f"❌ DeepFace 模块导入失败: {e}")
            logger.error("请确保已安装: pip install deepface tf-keras")
            return False
        except Exception as e:
            logger.error(f"❌ DeepFace 模块加载异常: {e}")
            import traceback
            logger.error(traceback.format_exc())
            return False
    
    def load_video(self, file_input: Any) -> bool:
        """
        加载视频文件
        
        支持多种输入格式：
        - Streamlit UploadedFile 对象
        - 文件路径字符串
        - 二进制文件流
        
        Args:
            file_input: 视频文件输入，支持 UploadedFile、路径或文件流
        
        Returns:
            bool: 加载成功返回 True，失败返回 False
        
        Example:
            >>> uploaded_file = st.file_uploader("上传视频", type=['mp4', 'mov'])
            >>> if uploaded_file:
            ...     processor.load_video(uploaded_file)
        """
        try:
            # 清理之前的临时文件
            self._cleanup_temp_file()
            
            # 处理不同输入类型
            if isinstance(file_input, str):
                # 直接文件路径
                self._video_path = file_input
            elif hasattr(file_input, 'read'):
                # Streamlit UploadedFile 或文件流对象
                # 写入临时文件（OpenCV 需要文件路径）
                suffix = '.mp4'
                if hasattr(file_input, 'name'):
                    name = file_input.name
                    ext = os.path.splitext(name)[1].lower()
                    if ext in self.SUPPORTED_FORMATS:
                        suffix = ext
                
                with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
                    tmp.write(file_input.read())
                    self._temp_file_path = tmp.name
                    self._video_path = tmp.name
                
                # 重置文件指针（如果需要再次读取）
                if hasattr(file_input, 'seek'):
                    file_input.seek(0)
            else:
                logger.error(f"不支持的文件输入类型: {type(file_input)}")
                return False
            
            # 验证视频文件
            return self._validate_and_open_video()
            
        except Exception as e:
            logger.error(f"加载视频文件失败: {e}")
            return False
    
    def _validate_and_open_video(self) -> bool:
        """
        验证并打开视频文件
        
        尝试多种后端打开视频，适配不同环境。
        
        Returns:
            bool: 成功返回 True
        """
        if not self._video_path:
            logger.error("视频路径为空")
            return False
        
        if not os.path.exists(self._video_path):
            logger.error(f"视频文件不存在: {self._video_path}")
            return False
        
        # 检查文件大小
        file_size = os.path.getsize(self._video_path)
        logger.info(f"视频文件大小: {file_size / 1024 / 1024:.2f} MB")
        
        if file_size == 0:
            logger.error("视频文件为空")
            return False
        
        try:
            # 尝试多种后端打开视频（适配不同环境）
            backends = [
                (cv2.CAP_FFMPEG, "FFMPEG"),
                (cv2.CAP_ANY, "AUTO"),
            ]
            
            for backend, backend_name in backends:
                logger.info(f"尝试使用 {backend_name} 后端打开视频...")
                self._capture = cv2.VideoCapture(self._video_path, backend)
                
                if self._capture.isOpened():
                    logger.info(f"使用 {backend_name} 后端成功打开视频")
                    break
                else:
                    logger.warning(f"{backend_name} 后端打开失败")
                    if self._capture:
                        self._capture.release()
                        self._capture = None
            
            if self._capture is None or not self._capture.isOpened():
                logger.error("所有后端均无法打开视频文件，可能格式不支持或缺少编解码器")
                return False
            
            # 获取视频属性
            self._video_fps = self._capture.get(cv2.CAP_PROP_FPS)
            if self._video_fps <= 0 or self._video_fps > 120:
                logger.warning(f"FPS 异常 ({self._video_fps})，使用默认值 30")
                self._video_fps = 30.0
            
            self._total_frames = int(self._capture.get(cv2.CAP_PROP_FRAME_COUNT))
            width = int(self._capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(self._capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            
            logger.info(f"视频属性 - 分辨率: {width}x{height}, FPS: {self._video_fps}, 总帧数: {self._total_frames}")
            
            if self._total_frames <= 0:
                logger.warning("无法获取总帧数，尝试通过读取计算...")
                # 尝试通过读取帧来估算总帧数
                count = 0
                while True:
                    ret, _ = self._capture.read()
                    if not ret:
                        break
                    count += 1
                    if count > 10000:  # 防止无限循环
                        break
                self._total_frames = count
                self._capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
                logger.info(f"通过读取计算得到总帧数: {self._total_frames}")
            
            if self._total_frames <= 0:
                logger.error("视频帧数为 0，文件可能已损坏")
                self._capture.release()
                self._capture = None
                return False
            
            self._video_duration_ms = (self._total_frames / self._video_fps) * 1000
            self._frame_center = (width // 2, height // 2)
            
            # 读取第一帧验证
            self._capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
            ret, frame = self._capture.read()
            if not ret or frame is None:
                logger.error("无法读取视频帧，文件可能已损坏")
                self._capture.release()
                self._capture = None
                return False
            
            # 重置到开头
            self._capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
            self._current_frame_index = 0
            
            logger.info(f"视频加载成功 - 分辨率: {width}x{height}, FPS: {self._video_fps:.1f}, "
                       f"总帧数: {self._total_frames}, 时长: {self._video_duration_ms/1000:.1f}s")
            
            return True
            
        except Exception as e:
            logger.error(f"视频验证失败: {e}")
            import traceback
            logger.error(traceback.format_exc())
            if self._capture:
                self._capture.release()
                self._capture = None
            return False
    
    def _cleanup_temp_file(self) -> None:
        """清理临时文件"""
        if self._temp_file_path and os.path.exists(self._temp_file_path):
            try:
                os.remove(self._temp_file_path)
                logger.debug(f"已清理临时文件: {self._temp_file_path}")
            except Exception as e:
                logger.warning(f"清理临时文件失败: {e}")
            finally:
                self._temp_file_path = None
    
    def start(self) -> bool:
        """
        启动视频处理器
        
        开始视频播放和情绪分析线程。
        视频播放不依赖 DeepFace，即使分析模块加载失败也能正常播放。
        
        Returns:
            bool: 启动成功返回 True，失败返回 False
        
        Raises:
            RuntimeError: 如果处理器已在运行中
        """
        if self._running:
            logger.warning("VideoProcessor 已在运行中")
            raise RuntimeError("VideoProcessor 已在运行中，请先调用 stop()")
        
        if self._capture is None or not self._capture.isOpened():
            logger.error("未加载视频文件，无法启动")
            return False
        
        logger.info("正在启动 VideoProcessor...")
        
        # 尝试加载 DeepFace（失败不影响播放）
        deepface_ok = self._load_deepface()
        if not deepface_ok:
            logger.warning("⚠️ DeepFace 加载失败，情绪分析功能不可用，但视频播放正常")
        
        # 重置状态
        self._stop_event.clear()
        self._pause_event.set()  # 默认非暂停状态
        self._paused = False
        
        with self._state_lock:
            self._current_state = "neutral"
        with self._buffer_lock:
            self._emotion_buffer.clear()
        with self._social_target_lock:
            self._social_target_state = SocialTargetState()
        with self._trajectory_lock:
            self._emotion_trajectory.clear()
        with self._finished_lock:
            self._video_finished = False
        
        self._current_confidence = 0.0
        self._current_frame_index = 0
        self._capture.set(cv2.CAP_PROP_POS_FRAMES, 0)
        
        # 启动播放线程（始终启动）
        self._playback_thread = threading.Thread(
            target=self._playback_loop,
            name="VideoPlaybackThread",
            daemon=True
        )
        self._playback_thread.start()
        
        # 启动分析线程（仅当 DeepFace 可用时）
        if deepface_ok:
            self._analysis_thread = threading.Thread(
                target=self._analysis_loop,
                name="VideoAnalysisThread",
                daemon=True
            )
            self._analysis_thread.start()
            logger.info("情绪分析线程已启动")
        else:
            self._analysis_thread = None
            logger.warning("情绪分析线程未启动（DeepFace 不可用）")
        
        self._running = True
        analysis_status = "✅ 已启用" if deepface_ok else "❌ 未启用"
        logger.info(f"VideoProcessor 启动成功 - 分析功能: {analysis_status}")
        return True
    
    def stop(self) -> None:
        """
        停止视频处理器并释放资源
        
        安全地停止所有线程，释放视频资源，但保留视频路径以便重播。
        此方法是幂等的，可以多次调用。
        """
        logger.info("正在停止 VideoProcessor...")
        
        # 发送停止信号
        self._stop_event.set()
        self._pause_event.set()  # 确保暂停状态下也能退出
        
        # 等待线程结束
        if self._playback_thread and self._playback_thread.is_alive():
            self._playback_thread.join(timeout=2.0)
        
        if self._analysis_thread and self._analysis_thread.is_alive():
            self._analysis_thread.join(timeout=2.0)
        
        # 释放视频资源（保留路径以便重播）
        if self._capture:
            self._capture.release()
            self._capture = None
        
        # 清理状态
        self._playback_thread = None
        self._analysis_thread = None
        self._current_frame = None
        self._running = False
        
        logger.info("VideoProcessor 已停止")
    
    def replay(self) -> bool:
        """
        重播视频
        
        从头开始播放视频，重置所有状态。
        
        Returns:
            bool: 成功返回 True
        """
        # 先停止当前播放
        if self._running:
            self._stop_event.set()
            self._pause_event.set()
            if self._playback_thread and self._playback_thread.is_alive():
                self._playback_thread.join(timeout=2.0)
            if self._analysis_thread and self._analysis_thread.is_alive():
                self._analysis_thread.join(timeout=2.0)
            self._running = False
        
        # 释放旧的 capture
        if self._capture:
            self._capture.release()
            self._capture = None
        
        # 重新打开视频文件
        if not self._video_path:
            logger.error("没有视频文件路径，无法重播")
            return False
        
        if not self._validate_and_open_video():
            logger.error("重新打开视频失败")
            return False
        
        # 启动播放
        return self.start()
    
    def pause(self) -> None:
        """暂停视频播放"""
        self._pause_event.clear()
        self._paused = True
        logger.info("视频已暂停")
    
    def resume(self) -> None:
        """恢复视频播放"""
        self._pause_event.set()
        self._paused = False
        logger.info("视频已恢复")
    
    def seek(self, position_ms: float) -> bool:
        """
        跳转到指定时间位置
        
        Args:
            position_ms: 目标时间位置（毫秒）
        
        Returns:
            bool: 跳转成功返回 True
        """
        if not self._capture:
            return False
        
        try:
            frame_index = int((position_ms / 1000.0) * self._video_fps)
            frame_index = max(0, min(frame_index, self._total_frames - 1))
            
            self._capture.set(cv2.CAP_PROP_POS_FRAMES, frame_index)
            self._current_frame_index = frame_index
            
            logger.debug(f"跳转到帧 {frame_index} (时间: {position_ms:.0f}ms)")
            return True
        except Exception as e:
            logger.error(f"跳转失败: {e}")
            return False
    
    def set_playback_speed(self, speed: float) -> None:
        """
        设置播放速度
        
        Args:
            speed: 速度倍率 (0.5=半速, 1.0=正常, 2.0=两倍速)
        """
        if speed > 0:
            self._playback_speed = speed
            logger.info(f"播放速度设置为: {speed}x")
    
    def set_progress_callback(self, callback: callable) -> None:
        """
        设置播放进度回调函数
        
        Args:
            callback: 回调函数，签名为 callback(current_ms, total_ms, frame_index)
        """
        self._progress_callback = callback
    
    def _playback_loop(self) -> None:
        """
        视频播放主循环（运行在独立线程）
        
        按照视频原始帧率读取帧，支持暂停和速度调节。
        """
        logger.info("视频播放线程已启动")
        consecutive_failures = 0  # 连续读取失败计数器
        max_consecutive_failures = 5  # 最大连续失败次数
        
        while not self._stop_event.is_set():
            # 等待暂停解除
            self._pause_event.wait()
            
            if self._stop_event.is_set():
                break
            
            loop_start = time.time()
            
            # 检查 capture 是否有效
            if self._capture is None or not self._capture.isOpened():
                logger.warning("视频 capture 已关闭，停止播放")
                break
            
            # 读取下一帧
            ret, frame = self._capture.read()
            
            if not ret or frame is None:
                consecutive_failures += 1
                
                # 检查是否已到达视频末尾
                current_pos = self._capture.get(cv2.CAP_PROP_POS_FRAMES)
                if current_pos >= self._total_frames - 1 or consecutive_failures >= max_consecutive_failures:
                    # 视频播放完毕 - 立即停止所有线程
                    logger.info(f"视频播放完毕 (帧位置: {current_pos}/{self._total_frames})")
                    with self._finished_lock:
                        self._video_finished = True
                    self._stop_event.set()  # 通知分析线程停止
                    self._running = False
                    break
                else:
                    # 临时读取失败，等待重试
                    logger.warning(f"读取帧失败 ({consecutive_failures}/{max_consecutive_failures})")
                    time.sleep(0.03)  # 等待 30ms 后重试
                    continue
            
            # 读取成功，重置失败计数器
            consecutive_failures = 0
            
            # 更新当前帧（线程安全）- 保持 BGR 格式以兼容 Observer
            with self._frame_lock:
                self._current_frame = frame.copy()
            
            self._current_frame_index += 1
            
            # 计算当前时间位置
            current_ms = (self._current_frame_index / self._video_fps) * 1000
            
            # 触发进度回调
            if self._progress_callback:
                try:
                    self._progress_callback(current_ms, self._video_duration_ms, self._current_frame_index)
                except Exception:
                    pass
            
            # 根据帧率和播放速度控制播放
            frame_interval = (1.0 / self._video_fps) / self._playback_speed
            elapsed = time.time() - loop_start
            sleep_time = frame_interval - elapsed
            
            if sleep_time > 0:
                time.sleep(sleep_time)
        
        logger.info("视频播放线程已停止")
    
    def _analysis_loop(self) -> None:
        """
        情绪分析主循环（运行在独立线程）
        
        按照设定的时间间隔执行情绪分析。
        """
        logger.info("情绪分析线程已启动")
        analysis_interval = self._analysis_interval_ms / 1000.0
        analysis_count = 0
        
        while not self._stop_event.is_set():
            # 检查视频是否已完成（优先检查）
            with self._finished_lock:
                if self._video_finished:
                    logger.info("视频已完成，分析线程退出")
                    break
            
            loop_start = time.time()
            
            # 获取当前帧进行分析
            frame_to_analyze = None
            current_index = 0
            with self._frame_lock:
                if self._current_frame is not None:
                    frame_to_analyze = self._current_frame.copy()
                    current_index = self._current_frame_index
            
            if frame_to_analyze is not None:
                self._analyze_frame(frame_to_analyze, current_index)
                analysis_count += 1
                # 每 10 次分析记录一次状态
                if analysis_count % 10 == 0:
                    logger.info(f"已分析 {analysis_count} 帧，当前情绪: {self.get_current_state()}")
            
            # 控制分析频率（使用可中断的等待）
            elapsed = time.time() - loop_start
            sleep_time = analysis_interval - elapsed
            if sleep_time > 0:
                # 使用 stop_event.wait 以便能快速响应停止信号
                self._stop_event.wait(sleep_time)
        
        logger.info(f"情绪分析线程已停止，共分析 {analysis_count} 帧")
    
    def _analyze_frame(self, frame, frame_index: int) -> None:
        """
        对单帧图像进行情绪分析
        
        实现与 EmotionObserver 相同的人脸锁定算法和情绪平滑处理。
        
        Args:
            frame: OpenCV 格式的图像帧 (BGR)
            frame_index: 当前帧索引
        """
        if not self._deepface_loaded:
            return
        
        try:
            # 使用 DeepFace 进行情绪分析
            results = self._deepface.analyze(
                img_path=frame,
                actions=['emotion'],
                enforce_detection=False,
                silent=True
            )
            
            if not isinstance(results, list):
                results = [results]
            
            faces_count = len(results)
            
            if faces_count == 0:
                self._update_social_target_state(
                    emotion="neutral",
                    confidence=0.0,
                    face_position=(0, 0),
                    is_locked=False,
                    faces_count=0
                )
                return
            
            # 最近中心点优先锁定算法
            best_result = None
            min_distance = float('inf')
            best_face_center = (0, 0)
            
            for result in results:
                region = result.get('region', {})
                if not region:
                    continue
                
                face_x = region.get('x', 0) + region.get('w', 0) // 2
                face_y = region.get('y', 0) + region.get('h', 0) // 2
                face_center = (face_x, face_y)
                
                distance = ((face_x - self._frame_center[0]) ** 2 +
                           (face_y - self._frame_center[1]) ** 2) ** 0.5
                
                if distance < min_distance:
                    min_distance = distance
                    best_result = result
                    best_face_center = face_center
            
            if best_result is None:
                return
            
            emotion_scores: Dict[str, float] = best_result.get('emotion', {})
            if not emotion_scores:
                return
            
            # 存储原始情绪分数
            with self._raw_emotion_lock:
                self._raw_emotion_scores = dict(emotion_scores)
            
            dominant_emotion = best_result.get('dominant_emotion', '')
            confidence = emotion_scores.get(dominant_emotion, 0) / 100.0
            
            if dominant_emotion not in self.SUPPORTED_EMOTIONS:
                return
            
            # 更新社交对象状态
            self._update_social_target_state(
                emotion=dominant_emotion,
                confidence=confidence,
                face_position=best_face_center,
                is_locked=True,
                faces_count=faces_count
            )
            
            # 记录情绪轨迹
            timestamp_ms = (frame_index / self._video_fps) * 1000
            self._record_emotion_trajectory(
                timestamp_ms=timestamp_ms,
                emotion=dominant_emotion,
                confidence=confidence,
                scores=emotion_scores,
                frame_index=frame_index
            )
            
            # 置信度阈值过滤后更新缓冲区
            if confidence >= self._confidence_threshold:
                self._current_confidence = confidence
                self._update_buffer(dominant_emotion, confidence)
                
        except Exception as e:
            logger.warning(f"情绪分析过程中发生异常: {e}")
            import traceback
            logger.debug(traceback.format_exc())
    
    def _update_social_target_state(
        self,
        emotion: str,
        confidence: float,
        face_position: Tuple[int, int],
        is_locked: bool,
        faces_count: int
    ) -> None:
        """更新社交对象状态（线程安全）"""
        with self._social_target_lock:
            self._social_target_state = SocialTargetState(
                emotion=emotion,
                confidence=confidence,
                face_position=face_position,
                is_locked=is_locked,
                faces_count=faces_count
            )
    
    def _update_buffer(self, emotion: str, confidence: float) -> None:
        """更新情绪平滑缓冲区，视频模式直接更新状态"""
        with self._buffer_lock:
            self._emotion_buffer.append((emotion, confidence))
            
            # 视频模式：直接更新状态（快速响应）
            # 而不是等待连续 N 次相同情绪
            self._update_state(emotion)
    
    def _update_state(self, new_state: str) -> None:
        """更新当前情绪状态"""
        with self._state_lock:
            if self._current_state != new_state:
                logger.info(f"情绪状态更新: {self._current_state} -> {new_state}")
                self._current_state = new_state
    
    def _record_emotion_trajectory(
        self,
        timestamp_ms: float,
        emotion: str,
        confidence: float,
        scores: Dict[str, float],
        frame_index: int
    ) -> None:
        """记录情绪轨迹数据点"""
        with self._trajectory_lock:
            point = EmotionTimePoint(
                timestamp_ms=timestamp_ms,
                emotion=emotion,
                confidence=confidence,
                scores=dict(scores) if scores else {},
                frame_index=frame_index
            )
            self._emotion_trajectory.append(point)
    
    # ========================================================================
    # 公共 API（与 EmotionObserver 兼容）
    # ========================================================================
    
    def get_current_state(self) -> str:
        """
        获取当前经过平滑处理的情绪状态
        
        Returns:
            str: 当前情绪状态
        """
        with self._state_lock:
            return self._current_state
    
    def get_social_target_state(self) -> SocialTargetState:
        """
        获取社交对象的完整状态信息
        
        Returns:
            SocialTargetState: 社交对象状态数据
        """
        with self._social_target_lock:
            return SocialTargetState(
                emotion=self._social_target_state.emotion,
                confidence=self._social_target_state.confidence,
                face_position=self._social_target_state.face_position,
                is_locked=self._social_target_state.is_locked,
                faces_count=self._social_target_state.faces_count
            )
    
    def get_raw_emotion_scores(self) -> Optional[Dict[str, float]]:
        """
        获取 DeepFace 返回的原始情绪分数字典
        
        Returns:
            Optional[Dict[str, float]]: 原始情绪分数字典
        """
        with self._raw_emotion_lock:
            return dict(self._raw_emotion_scores) if self._raw_emotion_scores else None
    
    # ========================================================================
    # 视频特有 API
    # ========================================================================
    
    def get_emotion_trajectory(self) -> List[Dict[str, Any]]:
        """
        获取完整的情绪轨迹数据
        
        用于绘制情绪变化曲线图。
        
        Returns:
            List[Dict]: 情绪轨迹数据列表，每个元素包含：
                - timestamp_ms: 时间戳（毫秒）
                - emotion: 主要情绪
                - confidence: 置信度
                - scores: 7 种情绪完整分数
                - frame_index: 帧索引
        """
        with self._trajectory_lock:
            return [
                {
                    'timestamp_ms': p.timestamp_ms,
                    'emotion': p.emotion,
                    'confidence': p.confidence,
                    'scores': p.scores,
                    'frame_index': p.frame_index
                }
                for p in self._emotion_trajectory
            ]
    
    def get_video_info(self) -> Dict[str, Any]:
        """
        获取视频信息
        
        Returns:
            Dict: 视频元数据
        """
        # 从 frame_center 计算宽高
        width = self._frame_center[0] * 2 if self._frame_center else 0
        height = self._frame_center[1] * 2 if self._frame_center else 0
        
        return {
            'fps': self._video_fps,
            'total_frames': self._total_frames,
            'duration_ms': self._video_duration_ms,
            'duration_seconds': self._video_duration_ms / 1000,
            'width': width,
            'height': height,
            'frame_center': self._frame_center,
            'current_frame_index': self._current_frame_index,
            'playback_speed': self._playback_speed
        }
    
    def get_progress(self) -> Dict[str, float]:
        """
        获取播放进度
        
        Returns:
            Dict: 进度信息
                - current_ms: 当前时间位置（毫秒）
                - total_ms: 总时长（毫秒）
                - percent: 进度百分比
                - current_frame: 当前帧索引
                - total_frames: 总帧数
        """
        current_ms = (self._current_frame_index / self._video_fps) * 1000
        percent = (self._current_frame_index / self._total_frames * 100) if self._total_frames > 0 else 0
        
        return {
            'current_ms': current_ms,
            'total_ms': self._video_duration_ms,
            'percent': percent,
            'current_frame': self._current_frame_index,
            'total_frames': self._total_frames
        }
    
    def is_finished(self) -> bool:
        """
        检查视频是否播放完毕
        
        Returns:
            bool: 播放完毕返回 True
        """
        with self._finished_lock:
            return self._video_finished
    
    def is_paused(self) -> bool:
        """检查是否处于暂停状态"""
        return self._paused
    
    @property
    def is_running(self) -> bool:
        """检查处理器是否正在运行"""
        return self._running
    
    @property
    def is_analysis_enabled(self) -> bool:
        """检查情绪分析功能是否可用"""
        return self._deepface_loaded and self._analysis_thread is not None
    
    # ========================================================================
    # 上下文管理器
    # ========================================================================
    
    def __enter__(self):
        """支持上下文管理器协议"""
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """支持上下文管理器协议"""
        self.stop()
        return False
    
    def __del__(self):
        """析构函数，确保资源被释放"""
        try:
            self.stop()
        except Exception:
            pass


# ============================================================================
# 模块测试入口
# ============================================================================
if __name__ == "__main__":
    """
    模块测试代码
    
    用法:
        python video_gateway.py <video_path>
    """
    import sys
    
    print("=" * 60)
    print("Vibe-Lens 视频网关模块 测试程序")
    print("=" * 60)
    
    if len(sys.argv) < 2:
        print("用法: python video_gateway.py <video_path>")
        print("示例: python video_gateway.py test_video.mp4")
        sys.exit(1)
    
    video_path = sys.argv[1]
    
    if not os.path.exists(video_path):
        print(f"错误: 视频文件不存在: {video_path}")
        sys.exit(1)
    
    print(f"测试视频: {video_path}")
    print("按 Ctrl+C 退出测试\n")
    
    processor = VideoProcessor(
        analysis_interval_ms=500,
        playback_speed=1.0
    )
    
    try:
        # 加载视频
        if not processor.load_video(video_path):
            print("视频加载失败！")
            sys.exit(1)
        
        print(f"视频信息: {processor.get_video_info()}")
        
        # 启动处理
        if not processor.start():
            print("处理器启动失败！")
            sys.exit(1)
        
        print("\n处理器已启动，开始分析视频...")
        print("-" * 40)
        
        last_state = None
        while not processor.is_finished():
            state = processor.get_social_target_state()
            current = processor.get_current_state()
            progress = processor.get_progress()
            
            if current != last_state:
                print(f"[{progress['percent']:.1f}%] 情绪: {current} | "
                      f"锁定: {'✅' if state.is_locked else '❌'} | "
                      f"人脸数: {state.faces_count}")
                last_state = current
            
            time.sleep(0.1)
        
        print("\n视频分析完成！")
        
        # 输出情绪轨迹摘要
        trajectory = processor.get_emotion_trajectory()
        print(f"\n情绪轨迹记录数: {len(trajectory)}")
        
        if trajectory:
            emotions_count = {}
            for point in trajectory:
                e = point['emotion']
                emotions_count[e] = emotions_count.get(e, 0) + 1
            
            print("情绪分布统计:")
            for e, count in sorted(emotions_count.items(), key=lambda x: -x[1]):
                pct = count / len(trajectory) * 100
                print(f"  {e}: {count} 次 ({pct:.1f}%)")
                
    except KeyboardInterrupt:
        print("\n\n收到中断信号，正在停止...")
    finally:
        processor.stop()
        print("测试结束")
