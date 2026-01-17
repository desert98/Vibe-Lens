"""
Vibe-Lens 视觉感知层模块 (The Observer)
========================================
捕获社交对象（他人）的面部情绪状态，为自闭症用户提供社交辅助。

核心功能：
- 实时摄像头视频流捕获
- 基于 DeepFace 的面部情绪分析
- 最近中心点优先锁定算法（多人脸场景）
- 情绪平滑算法（降噪处理）
- 线程安全的状态管理

重要说明：
- 摄像头捕获的是「社交对象（他人）」的情绪，而非用户自身
- 当画面中出现多个人脸时，锁定距离画面中心最近的人脸

作者: Vibe-Lens Team
版本: 2.0.0
"""

import cv2
import threading
import time
import logging
import math
from dataclasses import dataclass
from collections import deque
from typing import Optional, Dict, Any, Tuple


@dataclass
class SocialTargetState:
    """
    社交对象状态数据类
    
    包含被锁定社交对象的完整情绪信息。
    
    Attributes:
        emotion: 情绪状态 ('angry', 'disgust', 'fear', 'happy', 'sad', 'surprise', 'neutral')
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


# 配置日志格式
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger("EmotionObserver")


# 全局摄像头锁 - 防止多个实例同时打开摄像头
import threading
_camera_lock = threading.Lock()
_camera_in_use = False


class EmotionObserver:
    """
    社交对象情绪观察器类 - 实时面部情绪检测与分析
    
    该类用于捕获社交对象（他人）的情绪状态，为自闭症用户提供社交辅助。
    采用异步架构确保主线程不被阻塞，使用人脸锁定算法和情绪平滑算法确保输出稳定。
    
    核心特性：
        - 最近中心点优先锁定：多人脸场景下锁定距离画面中心最近的人脸
        - 平滑切换：目标人脸离开时自动切换到下一个最近中心的人脸
        - 情绪平滑：连续3次相同结果才更新状态，过滤噪声
    
    支持的情绪类别：
        - angry (愤怒)
        - disgust (厌恶)
        - fear (恐惧)
        - happy (开心)
        - sad (悲伤)
        - surprise (惊讶)
        - neutral (中性)
    
    使用示例：
        >>> observer = EmotionObserver()
        >>> observer.start()
        >>> state = observer.get_social_target_state()  # 获取社交对象状态
        >>> emotion = observer.get_current_state()      # 兼容接口
        >>> observer.stop()
    """
    
    # 支持的情绪类别集合
    SUPPORTED_EMOTIONS = {'angry', 'disgust', 'fear', 'happy', 'sad', 'surprise', 'neutral'}
    
    def __init__(
        self,
        camera_id: int = 0,
        analysis_interval_ms: int = 500,
        confidence_threshold: float = 0.6,
        buffer_size: int = 3,
        target_fps: int = 30
    ):
        """
        初始化情绪观察器
        
        Args:
            camera_id: 摄像头设备ID，默认为0（系统默认摄像头）
            analysis_interval_ms: 情绪分析间隔时间（毫秒），默认500ms
            confidence_threshold: 情绪置信度阈值，范围0-1，默认0.6（60%）
            buffer_size: 情绪历史缓冲区大小，默认3
            target_fps: 目标视频帧率，默认30FPS
        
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
        if target_fps <= 0:
            raise ValueError("target_fps 必须大于 0")
        
        # 配置参数
        self._camera_id = camera_id
        self._analysis_interval_ms = analysis_interval_ms
        self._confidence_threshold = confidence_threshold
        self._buffer_size = buffer_size
        self._target_fps = target_fps
        
        # 状态变量
        self._current_state: str = "neutral"  # 当前情绪状态
        self._state_lock = threading.Lock()   # 状态访问锁
        
        # 情绪平滑缓冲区 - 存储 (emotion, confidence) 元组
        self._emotion_buffer: deque = deque(maxlen=buffer_size)
        self._buffer_lock = threading.Lock()  # 缓冲区访问锁
        
        # 视频捕获相关
        self._capture: Optional[cv2.VideoCapture] = None
        
        # 线程控制
        self._running = False
        self._capture_thread: Optional[threading.Thread] = None
        self._analysis_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        # 帧缓存（用于异步分析）
        self._current_frame = None
        self._frame_lock = threading.Lock()
        
        # DeepFace 模块延迟加载标记
        self._deepface_loaded = False
        self._deepface = None
        
        # 社交对象状态（人脸锁定算法相关）
        self._social_target_state: SocialTargetState = SocialTargetState()
        self._social_target_lock = threading.Lock()
        self._frame_center: Tuple[int, int] = (320, 240)  # 默认画面中心
        self._current_confidence: float = 0.0  # 当前情绪置信度
        
        # 原始情绪分数存储（用于基准线校准器）
        self._raw_emotion_scores: Optional[Dict[str, float]] = None
        self._raw_emotion_lock = threading.Lock()
        
        logger.info(f"EmotionObserver 初始化完成 - 摄像头ID: {camera_id}, 分析间隔: {analysis_interval_ms}ms")
    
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
            logger.info("DeepFace 模块加载成功")
            return True
        except ImportError as e:
            logger.error(f"DeepFace 模块导入失败: {e}")
            logger.error("请确保已安装 deepface: pip install deepface")
            return False
        except Exception as e:
            logger.error(f"DeepFace 模块加载异常: {e}")
            return False
    
    def _init_camera(self) -> bool:
        """
        初始化摄像头
        
        Returns:
            bool: 初始化成功返回 True，失败返回 False
        """
        global _camera_in_use
        
        # 检查摄像头是否已被其他实例占用
        with _camera_lock:
            if _camera_in_use:
                logger.error("摄像头已被其他实例占用，请勿打开多个标签页")
                return False
            _camera_in_use = True
        
        try:
            logger.info(f"正在初始化摄像头 (ID: {self._camera_id})...")
            # 使用 DirectShow 后端 (Windows)，比默认的 MSMF 更稳定
            # 解决 CvCapture_MSMF::grabFrame 错误
            self._capture = cv2.VideoCapture(self._camera_id, cv2.CAP_DSHOW)
            
            if not self._capture.isOpened():
                logger.warning(f"DirectShow 后端失败，尝试默认后端...")
                self._capture = cv2.VideoCapture(self._camera_id)
            
            if not self._capture.isOpened():
                logger.error(f"无法打开摄像头 (ID: {self._camera_id})")
                with _camera_lock:
                    _camera_in_use = False
                return False
            
            # 设置摄像头参数
            self._capture.set(cv2.CAP_PROP_FPS, self._target_fps)
            self._capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)  # 减少缓冲延迟
            
            # 获取实际参数
            actual_fps = self._capture.get(cv2.CAP_PROP_FPS)
            width = int(self._capture.get(cv2.CAP_PROP_FRAME_WIDTH))
            height = int(self._capture.get(cv2.CAP_PROP_FRAME_HEIGHT))
            
            # 更新画面中心点（用于人脸锁定算法）
            self._frame_center = (width // 2, height // 2)
            
            logger.info(f"摄像头初始化成功 - 分辨率: {width}x{height}, FPS: {actual_fps}")
            return True
            
        except Exception as e:
            logger.error(f"摄像头初始化异常: {e}")
            with _camera_lock:
                _camera_in_use = False
            return False
    
    def _release_camera(self) -> None:
        """释放摄像头资源"""
        global _camera_in_use
        
        if self._capture is not None:
            try:
                self._capture.release()
                logger.info("摄像头资源已释放")
            except Exception as e:
                logger.warning(f"摄像头释放时发生异常: {e}")
            finally:
                self._capture = None
                # 释放全局摄像头锁
                with _camera_lock:
                    _camera_in_use = False
    
    def _capture_loop(self) -> None:
        """
        视频捕获主循环（运行在独立线程）
        
        持续从摄像头读取帧，并更新当前帧缓存供分析线程使用。
        """
        logger.info("视频捕获线程已启动")
        frame_interval = 1.0 / self._target_fps
        
        while not self._stop_event.is_set():
            loop_start = time.time()
            
            if self._capture is None or not self._capture.isOpened():
                logger.warning("摄像头连接丢失，尝试重新连接...")
                if not self._init_camera():
                    time.sleep(1)  # 等待后重试
                    continue
            
            try:
                ret, frame = self._capture.read()
                
                if ret and frame is not None:
                    # 更新当前帧（线程安全）
                    with self._frame_lock:
                        self._current_frame = frame.copy()
                else:
                    logger.warning("读取帧失败")
                    
            except Exception as e:
                logger.error(f"帧捕获异常: {e}")
            
            # 控制帧率
            elapsed = time.time() - loop_start
            sleep_time = frame_interval - elapsed
            if sleep_time > 0:
                time.sleep(sleep_time)
        
        logger.info("视频捕获线程已停止")
    
    def _analysis_loop(self) -> None:
        """
        情绪分析主循环（运行在独立线程）
        
        按照设定的时间间隔执行情绪分析，并更新平滑缓冲区。
        """
        logger.info("情绪分析线程已启动")
        analysis_interval = self._analysis_interval_ms / 1000.0
        
        while not self._stop_event.is_set():
            loop_start = time.time()
            
            # 获取当前帧进行分析
            frame_to_analyze = None
            with self._frame_lock:
                if self._current_frame is not None:
                    frame_to_analyze = self._current_frame.copy()
            
            if frame_to_analyze is not None:
                self._analyze_frame(frame_to_analyze)
            
            # 控制分析频率
            elapsed = time.time() - loop_start
            sleep_time = analysis_interval - elapsed
            if sleep_time > 0:
                self._stop_event.wait(sleep_time)  # 可中断的等待
        
        logger.info("情绪分析线程已停止")
    
    def _analyze_frame(self, frame) -> None:
        """
        对单帧图像进行情绪分析（包含人脸锁定算法）
        
        实现“最近中心点优先锁定”算法：
        1. 检测画面中所有人脸
        2. 计算每个人脸中心到画面中心的距离
        3. 选择距离最近的人脸作为社交对象
        4. 分析该人脸的情绪状态
        
        Args:
            frame: OpenCV 格式的图像帧 (BGR)
        """
        if not self._deepface_loaded:
            return
        
        try:
            # 使用 DeepFace 进行情绪分析
            # enforce_detection=False 避免未检测到人脸时抛出异常
            results = self._deepface.analyze(
                img_path=frame,
                actions=['emotion'],
                enforce_detection=False,
                silent=True
            )
            
            # 确保结果是列表格式
            if not isinstance(results, list):
                results = [results]
            
            faces_count = len(results)
            
            # 无人脸检测到
            if faces_count == 0:
                self._update_social_target_state(
                    emotion="neutral",
                    confidence=0.0,
                    face_position=(0, 0),
                    is_locked=False,
                    faces_count=0
                )
                return
            
            # 实现最近中心点优先锁定算法
            best_result = None
            min_distance = float('inf')
            best_face_center = (0, 0)
            
            for result in results:
                # 获取人脸区域
                region = result.get('region', {})
                if not region:
                    continue
                
                # 计算人脸中心点
                face_x = region.get('x', 0) + region.get('w', 0) // 2
                face_y = region.get('y', 0) + region.get('h', 0) // 2
                face_center = (face_x, face_y)
                
                # 计算到画面中心的距离
                distance = math.sqrt(
                    (face_x - self._frame_center[0]) ** 2 +
                    (face_y - self._frame_center[1]) ** 2
                )
                
                # 选择距离最近的人脸
                if distance < min_distance:
                    min_distance = distance
                    best_result = result
                    best_face_center = face_center
            
            # 处理最佳人脸的情绪
            if best_result is None:
                return
            
            # 提取情绪信息
            emotion_scores: Dict[str, float] = best_result.get('emotion', {})
            if not emotion_scores:
                return
            
            # 存储原始情绪分数（用于基准线校准器）
            with self._raw_emotion_lock:
                self._raw_emotion_scores = dict(emotion_scores)
            
            # 找出置信度最高的情绪
            dominant_emotion = best_result.get('dominant_emotion', '')
            confidence = emotion_scores.get(dominant_emotion, 0) / 100.0  # 转换为 0-1 范围
            
            # 验证情绪类别有效性
            if dominant_emotion not in self.SUPPORTED_EMOTIONS:
                logger.warning(f"检测到未知情绪类别: {dominant_emotion}")
                return
            
            logger.debug(f"社交对象情绪: {dominant_emotion} (置信度: {confidence:.2%}, 人脸数: {faces_count})")
            
            # 更新社交对象状态
            self._update_social_target_state(
                emotion=dominant_emotion,
                confidence=confidence,
                face_position=best_face_center,
                is_locked=True,
                faces_count=faces_count
            )
            
            # 置信度阈值过滤后更新情绪缓冲区
            if confidence >= self._confidence_threshold:
                self._current_confidence = confidence
                self._update_buffer(dominant_emotion, confidence)
            else:
                logger.debug(f"置信度 {confidence:.2%} 低于阈值 {self._confidence_threshold:.2%}，忽略此结果")
                
        except Exception as e:
            logger.debug(f"情绪分析过程中发生异常: {e}")
    
    def _update_social_target_state(
        self,
        emotion: str,
        confidence: float,
        face_position: Tuple[int, int],
        is_locked: bool,
        faces_count: int
    ) -> None:
        """
        更新社交对象状态（线程安全）
        
        Args:
            emotion: 情绪状态
            confidence: 置信度
            face_position: 人脸中心位置
            is_locked: 是否锁定目标
            faces_count: 人脸数量
        """
        with self._social_target_lock:
            self._social_target_state = SocialTargetState(
                emotion=emotion,
                confidence=confidence,
                face_position=face_position,
                is_locked=is_locked,
                faces_count=faces_count
            )
    
    def _update_buffer(self, emotion: str, confidence: float) -> None:
        """
        更新情绪平滑缓冲区并检查是否需要更新状态
        
        Args:
            emotion: 检测到的情绪类别
            confidence: 情绪置信度 (0-1)
        """
        with self._buffer_lock:
            # 将新结果加入缓冲区
            self._emotion_buffer.append((emotion, confidence))
            
            # 检查是否满足状态更新条件
            # 条件：缓冲区已满 且 所有记录都是同一种情绪
            if len(self._emotion_buffer) == self._buffer_size:
                emotions = [item[0] for item in self._emotion_buffer]
                
                # 检查是否所有情绪都相同
                if len(set(emotions)) == 1:
                    new_state = emotions[0]
                    self._update_state(new_state)
    
    def _update_state(self, new_state: str) -> None:
        """
        更新当前情绪状态（线程安全）
        
        Args:
            new_state: 新的情绪状态
        """
        with self._state_lock:
            if self._current_state != new_state:
                logger.info(f"情绪状态更新: {self._current_state} -> {new_state}")
                self._current_state = new_state
    
    def start(self) -> bool:
        """
        启动情绪观察器
        
        初始化摄像头并启动视频捕获和情绪分析线程。
        
        Returns:
            bool: 启动成功返回 True，失败返回 False
        
        Raises:
            RuntimeError: 如果观察器已在运行中
        
        Note:
            - 首次启动时会加载 DeepFace 模型，可能需要几秒钟
            - 如果摄像头初始化失败，方法会返回 False 但不会抛出异常
        """
        if self._running:
            logger.warning("EmotionObserver 已在运行中")
            raise RuntimeError("EmotionObserver 已在运行中，请先调用 stop()")
        
        logger.info("正在启动 EmotionObserver...")
        
        # 加载 DeepFace 模块
        if not self._load_deepface():
            logger.error("无法加载 DeepFace 模块，启动失败")
            return False
        
        # 初始化摄像头
        if not self._init_camera():
            logger.error("无法初始化摄像头，启动失败")
            return False
        
        # 重置状态
        self._stop_event.clear()
        with self._state_lock:
            self._current_state = "neutral"
        with self._buffer_lock:
            self._emotion_buffer.clear()
        with self._social_target_lock:
            self._social_target_state = SocialTargetState()
        self._current_confidence = 0.0
        
        # 启动线程
        self._capture_thread = threading.Thread(
            target=self._capture_loop,
            name="CaptureThread",
            daemon=True
        )
        self._analysis_thread = threading.Thread(
            target=self._analysis_loop,
            name="AnalysisThread",
            daemon=True
        )
        
        self._capture_thread.start()
        self._analysis_thread.start()
        
        self._running = True
        logger.info("EmotionObserver 启动成功")
        return True
    
    def stop(self) -> None:
        """
        停止情绪观察器并释放所有资源
        
        安全地停止所有线程并释放摄像头资源。
        此方法是幂等的，可以多次调用而不会产生错误。
        
        Note:
            - 方法会等待所有线程安全退出（最多等待2秒）
            - 停止后可以通过再次调用 start() 重新启动
        """
        if not self._running:
            logger.debug("EmotionObserver 未在运行，无需停止")
            return
        
        logger.info("正在停止 EmotionObserver...")
        
        # 发送停止信号
        self._stop_event.set()
        
        # 等待线程结束
        if self._capture_thread is not None and self._capture_thread.is_alive():
            self._capture_thread.join(timeout=2.0)
            if self._capture_thread.is_alive():
                logger.warning("视频捕获线程未能在超时时间内停止")
        
        if self._analysis_thread is not None and self._analysis_thread.is_alive():
            self._analysis_thread.join(timeout=2.0)
            if self._analysis_thread.is_alive():
                logger.warning("情绪分析线程未能在超时时间内停止")
        
        # 释放资源
        self._release_camera()
        
        # 清理状态
        self._capture_thread = None
        self._analysis_thread = None
        self._current_frame = None
        self._running = False
        
        logger.info("EmotionObserver 已停止")
    
    def get_current_state(self) -> str:
        """
        获取当前经过平滑处理的情绪状态（兼容接口）
        
        此方法是线程安全的，可以从任何线程调用。
        推荐使用 get_social_target_state() 获取更完整的社交对象信息。
        
        Returns:
            str: 社交对象的当前情绪状态，可能的值包括：
                - "angry" (愤怒)
                - "disgust" (厌恶)
                - "fear" (恐惧)
                - "happy" (开心)
                - "sad" (悲伤)
                - "surprise" (惊讶)
                - "neutral" (中性) - 默认/初始状态
        
        Example:
            >>> observer = EmotionObserver()
            >>> observer.start()
            >>> state = observer.get_current_state()
            >>> print(f"社交对象情绪: {state}")
            社交对象情绪: neutral
        """
        with self._state_lock:
            return self._current_state
    
    def get_social_target_state(self) -> SocialTargetState:
        """
        获取社交对象的完整状态信息
        
        返回包含情绪、置信度、人脸位置、锁定状态等完整信息。
        此方法是线程安全的。
        
        Returns:
            SocialTargetState: 社交对象状态数据类，包含：
                - emotion: 情绪状态
                - confidence: 置信度 (0.0-1.0)
                - face_position: 人脸中心位置 (x, y)
                - is_locked: 是否已锁定目标人脸
                - faces_count: 画面中人脸数量
        
        Example:
            >>> observer = EmotionObserver()
            >>> observer.start()
            >>> state = observer.get_social_target_state()
            >>> print(f"对方情绪: {state.emotion}, 锁定: {state.is_locked}")
            对方情绪: happy, 锁定: True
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
        
        返回包含各情绪类别百分比的原始数据，用于基准线校准器。
        此方法是线程安全的。
        
        Returns:
            Optional[Dict[str, float]]: 原始情绪分数字典，格式如：
                {
                    'angry': 5.2,
                    'disgust': 0.1,
                    'fear': 2.3,
                    'happy': 80.5,
                    'sad': 1.2,
                    'surprise': 3.1,
                    'neutral': 7.6
                }
                如果尚未检测到人脸或数据无效，返回 None。
        
        Example:
            >>> observer = EmotionObserver()
            >>> observer.start()
            >>> scores = observer.get_raw_emotion_scores()
            >>> if scores:
            ...     print(f"开心程度: {scores.get('happy', 0):.1f}%")
        """
        with self._raw_emotion_lock:
            return dict(self._raw_emotion_scores) if self._raw_emotion_scores else None
    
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
    运行此脚本可以直接测试 EmotionObserver 的功能
    
    功能说明：
    - 捕获社交对象（他人）的情绪状态
    - 实现最近中心点优先锁定算法
    """
    import sys
    
    print("=" * 60)
    print("Vibe-Lens 社交对象情绪观察器 测试程序")
    print("=" * 60)
    print("注意: 摄像头捕获的是「社交对象（他人）」的情绪")
    print("按 Ctrl+C 退出测试\n")
    
    # 创建观察器实例
    observer = EmotionObserver(
        camera_id=0,
        analysis_interval_ms=500,
        confidence_threshold=0.6,
        buffer_size=3
    )
    
    try:
        # 启动观察器
        if not observer.start():
            print("启动失败，请检查摄像头连接和依赖安装")
            sys.exit(1)
        
        print("观察器已启动，开始监测社交对象情绪...")
        print("-" * 40)
        
        last_state = None
        while True:
            # 获取社交对象完整状态
            target_state = observer.get_social_target_state()
            current = observer.get_current_state()
            
            if current != last_state:
                lock_status = "✅ 已锁定" if target_state.is_locked else "❌ 未锁定"
                print(f"[状态变化] 对方情绪: {current} | {lock_status} | 人脸数: {target_state.faces_count}")
                last_state = current
            time.sleep(0.1)
            
    except KeyboardInterrupt:
        print("\n\n收到中断信号，正在停止...")
    finally:
        observer.stop()
        print("测试结束")
