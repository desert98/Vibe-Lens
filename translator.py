"""
Vibe-Lens 语义翻译层模块 (The Translator)
==========================================
将社交对象的情绪状态流转化为结构化的语义简报。

核心功能：
- 状态压缩：去重采样，仅记录状态变化
- 历史追踪：维护最近 10 条状态变化记录
- 语义简报：生成"对方情绪轨迹"格式的摘要
- 信号分类：识别危险/警示/积极/中性社交信号
- 预警触发：根据信号类型触发不同级别的预警
- 基准线校准：建立个体化情绪基准线，输出差分向量

重要说明：
- 所有简报都以"对方"视角描述，用于辅助用户理解社交对象的情绪

作者: Vibe-Lens Team
版本: 2.1.0
"""

import threading
import time
import logging
from collections import deque
from datetime import datetime
from typing import Optional, List, Dict

from observer import EmotionObserver

# 配置日志格式
logger = logging.getLogger("VibeTranslator")


class VibeTranslator:
    """
    社交信号翻译器类 - 状态压缩与语义简报生成
    
    该类负责将 EmotionObserver 输出的社交对象情绪流进行压缩处理，
    生成结构化的情绪变化历史和语义简报，帮助用户理解对方的情绪状态。
    
    核心特性：
        - 每秒采样一次社交对象情绪状态
        - 仅在状态变化时记录新条目
        - 根据情绪类型分类社交信号（危险/警示/积极/中性）
        - 自动检测社交危险信号并触发预警
    
    使用示例：
        >>> translator = VibeTranslator()
        >>> translator.start()
        >>> print(translator.get_vibe_summary())  # 对方情绪轨迹
        >>> print(translator.get_social_signal())  # 社交信号类型
        >>> print(translator.is_alert_active)      # 预警状态
        >>> translator.stop()
    """
    
    # 社交危险信号 - 需要立即关注（对方可能愤怒/恐惧/厌恶）
    DANGER_SIGNALS = {'angry', 'fear', 'disgust'}
    
    # 社交警示信号 - 需要注意（对方可能悲伤）
    WARNING_SIGNALS = {'sad'}
    
    # 社交积极信号 - 可以继续交流（对方开心/惊喜）
    POSITIVE_SIGNALS = {'happy', 'surprise'}
    
    # 社交中性信号
    NEUTRAL_SIGNALS = {'neutral'}
    
    # 兼容旧版: 负面情绪集合
    NEGATIVE_EMOTIONS = {'angry', 'fear', 'sad', 'disgust'}
    
    # 预警触发阈值（秒）
    ALERT_THRESHOLD_SECONDS = 5
    
    # 采样间隔（秒）
    SAMPLING_INTERVAL = 1.0
    
    # 历史队列最大长度
    HISTORY_MAX_LENGTH = 10
    
    # ========== 情绪权重与唤醒阈值配置 (高延迟环境优化) ==========
    # 情绪权重：用于放大非中性情绪的信号强度
    # 权重越高，该情绪越容易被识别和触发状态切换
    EMOTION_WEIGHTS = {
        'angry': 1.5,      # 愤怒：高权重，快速响应
        'fear': 1.4,       # 恐惧：较高权重
        'disgust': 1.3,    # 厌恶：较高权重
        'sad': 1.2,        # 悲伤：中等权重
        'happy': 1.2,      # 开心：中等权重
        'surprise': 1.3,   # 惊讶：较高权重（短暂情绪需快速捕捉）
        'neutral': 1.0     # 中性：基准权重
    }
    
    # 非中性情绪唤醒阈值（秒）：低于此值不触发状态切换
    # 设置较低值以提高响应灵敏度
    NON_NEUTRAL_AROUSAL_THRESHOLD = 0.3  # 300ms 即可唤醒非中性情绪
    
    # 情绪切换冷却时间（秒）：防止高延迟环境下的抖动切换
    EMOTION_SWITCH_COOLDOWN = 0.5  # 500ms 冷却时间
    
    # ========== Advisor 触发机制配置 ==========
    # 基于持续时间的触发时间点（秒）
    # 当情绪稳定持续达到这些时间点时，触发 Advisor 生成新建议
    ADVISOR_TRIGGER_POINTS = [5, 15, 30]  # 5秒、15秒、30秒
    
    def __init__(
        self,
        observer: Optional[EmotionObserver] = None,
        auto_start_observer: bool = True
    ):
        """
        初始化情绪翻译器
        
        Args:
            observer: EmotionObserver 实例，若为 None 则自动创建
            auto_start_observer: 是否在 start() 时自动启动 Observer
        """
        # 外部或内部创建的 Observer
        if observer is not None:
            self._observer = observer
            self._owns_observer = False
        else:
            self._observer = EmotionObserver()
            self._owns_observer = True
        
        self._auto_start_observer = auto_start_observer
        
        # 历史队列：存储状态变化记录
        # 格式: {"timestamp": "HH:MM:SS", "emotion": "sad", "duration": 0}
        self._history_queue: deque = deque(maxlen=self.HISTORY_MAX_LENGTH)
        self._history_lock = threading.Lock()
        
        # 当前状态跟踪
        self._last_emotion: Optional[str] = None
        self._last_change_time: Optional[float] = None
        
        # 预警状态
        self._alert_active = False
        self._alert_lock = threading.Lock()
        
        # 社交信号状态
        self._current_signal: str = "neutral"  # 'danger', 'warning', 'positive', 'neutral'
        self._signal_lock = threading.Lock()
        
        # 线程控制
        self._running = False
        self._polling_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        # 情绪切换冷却控制 (Cooldown)
        self._last_emotion_switch_time: Optional[float] = None  # 上次情绪切换时间
        self._pending_emotion: Optional[str] = None  # 待切换的情绪（冷却期间缓存）
        self._cooldown_lock = threading.Lock()
        
        # ========== Advisor 触发机制 ==========
        # 回调函数列表：签名为 callback(emotion: str, duration: int, scenario: str)
        self._advisor_callbacks: List[callable] = []
        self._callback_lock = threading.Lock()
        
        # 已触发的时间点记录（防止重复触发）
        self._triggered_time_points: set = set()
        
        # 场景上下文缓存
        self._current_scenario: str = "General"
        self._scenario_lock = threading.Lock()
        
        logger.info("VibeTranslator 初始化完成")
    
    def start(self) -> bool:
        """
        启动翻译器
        
        如果配置了 auto_start_observer 且 Observer 由本类创建，
        则会自动启动 Observer。
        
        Returns:
            bool: 启动成功返回 True，失败返回 False
        
        Raises:
            RuntimeError: 如果翻译器已在运行中
        """
        if self._running:
            logger.warning("VibeTranslator 已在运行中")
            raise RuntimeError("VibeTranslator 已在运行中，请先调用 stop()")
        
        logger.info("正在启动 VibeTranslator...")
        
        # 自动启动 Observer（如果需要）
        if self._auto_start_observer and self._owns_observer:
            if not self._observer.start():
                logger.error("无法启动 EmotionObserver，翻译器启动失败")
                return False
        
        # 重置状态
        self._stop_event.clear()
        self._last_emotion = None
        self._last_change_time = None
        with self._history_lock:
            self._history_queue.clear()
        with self._alert_lock:
            self._alert_active = False
        with self._signal_lock:
            self._current_signal = "neutral"
        with self._cooldown_lock:
            self._last_emotion_switch_time = None
            self._pending_emotion = None
        
        # 重置 Advisor 触发状态
        self._triggered_time_points.clear()
        
        # 启动轮询线程
        self._polling_thread = threading.Thread(
            target=self._polling_loop,
            name="TranslatorPollingThread",
            daemon=True
        )
        self._polling_thread.start()
        
        self._running = True
        logger.info("VibeTranslator 启动成功")
        return True
    
    def stop(self) -> None:
        """
        停止翻译器并释放资源
        
        如果 Observer 由本类创建，也会一并停止。
        此方法是幂等的，可以多次调用。
        """
        if not self._running:
            logger.debug("VibeTranslator 未在运行，无需停止")
            return
        
        logger.info("正在停止 VibeTranslator...")
        
        # 发送停止信号
        self._stop_event.set()
        
        # 等待轮询线程结束
        if self._polling_thread is not None and self._polling_thread.is_alive():
            self._polling_thread.join(timeout=2.0)
            if self._polling_thread.is_alive():
                logger.warning("轮询线程未能在超时时间内停止")
        
        # 停止 Observer（如果由本类创建）
        if self._owns_observer:
            self._observer.stop()
        
        # 清理状态
        self._polling_thread = None
        self._running = False
        
        logger.info("VibeTranslator 已停止")
    
    def _polling_loop(self) -> None:
        """
        状态轮询主循环（运行在独立线程）
        
        每秒检查一次 Observer 的状态，实现去重逻辑和持续时间累加。
        """
        logger.info("状态轮询线程已启动")
        
        while not self._stop_event.is_set():
            loop_start = time.time()
            
            try:
                self._sample_and_process()
            except Exception as e:
                logger.error(f"状态处理异常: {e}")
            
            # 控制采样频率
            elapsed = time.time() - loop_start
            sleep_time = self.SAMPLING_INTERVAL - elapsed
            if sleep_time > 0:
                self._stop_event.wait(sleep_time)
        
        logger.info("状态轮询线程已停止")
    
    def _sample_and_process(self) -> None:
        """
        采样并处理当前情绪状态
        
        核心去重逻辑（含冷却时间机制）：
        - 首次采样：创建新记录
        - 状态未变化：累加当前记录的 duration
        - 状态变化：检查冷却时间，通过后切换情绪
        - 情绪权重：非中性情绪享有更高响应优先级
        """
        current_emotion = self._observer.get_current_state()
        current_time = time.time()
        current_timestamp = datetime.now().strftime("%H:%M:%S")
        
        # 应用情绪权重：非中性情绪有更高优先级
        emotion_weight = self.EMOTION_WEIGHTS.get(current_emotion, 1.0)
        is_non_neutral = current_emotion != 'neutral'
        
        with self._history_lock:
            if self._last_emotion is None:
                # 首次采样
                self._create_new_record(current_timestamp, current_emotion)
                self._last_emotion = current_emotion
                self._last_change_time = current_time
                with self._cooldown_lock:
                    self._last_emotion_switch_time = current_time
                
            elif current_emotion != self._last_emotion:
                # 状态发生变化 - 检查冷却时间
                should_switch = False
                
                with self._cooldown_lock:
                    time_since_last_switch = current_time - (self._last_emotion_switch_time or 0)
                    
                    # 非中性情绪享有更低的唤醒阈值
                    if is_non_neutral:
                        # 非中性情绪：只需达到唤醒阈值即可切换
                        if time_since_last_switch >= self.NON_NEUTRAL_AROUSAL_THRESHOLD * emotion_weight:
                            should_switch = True
                    else:
                        # 中性情绪：需要完整冷却时间
                        if time_since_last_switch >= self.EMOTION_SWITCH_COOLDOWN:
                            should_switch = True
                    
                    # 缓存待切换情绪
                    self._pending_emotion = current_emotion
                
                if should_switch:
                    # 1. 更新上一条记录的最终持续时间
                    if len(self._history_queue) > 0:
                        duration = int(current_time - self._last_change_time)
                        self._history_queue[-1]["duration"] = duration
                    
                    # 2. 创建新记录
                    self._create_new_record(current_timestamp, current_emotion)
                    old_emotion = self._last_emotion
                    self._last_emotion = current_emotion
                    self._last_change_time = current_time
                    
                    with self._cooldown_lock:
                        self._last_emotion_switch_time = current_time
                        self._pending_emotion = None
                    
                    # 重置已触发时间点（情绪切换后重新计时）
                    self._triggered_time_points.clear()
                    
                    logger.info(f"情绪状态变化: {old_emotion} -> {current_emotion} (权重: {emotion_weight:.1f})")
                    
                    # 触发 Advisor 回调：情绪切换事件
                    self._fire_advisor_callback(current_emotion, 0, "emotion_changed")
                else:
                    # 冷却期内，继续累加当前情绪的持续时间
                    if len(self._history_queue) > 0:
                        duration = int(current_time - self._last_change_time)
                        self._history_queue[-1]["duration"] = duration
                    logger.debug(f"情绪切换冷却中: {self._last_emotion} -> {current_emotion} (剩余 {self.EMOTION_SWITCH_COOLDOWN - time_since_last_switch:.2f}s)")
                
            else:
                # 状态未变化，累加持续时间
                if len(self._history_queue) > 0:
                    duration = int(current_time - self._last_change_time)
                    self._history_queue[-1]["duration"] = duration
                    
                    # 检查是否达到触发时间点
                    self._check_duration_triggers(current_emotion, duration)
        
        # 更新预警状态
        self._update_alert_status()
    
    def _create_new_record(self, timestamp: str, emotion: str) -> None:
        """
        创建新的状态记录
        
        Args:
            timestamp: 时间戳字符串 (HH:MM:SS)
            emotion: 情绪状态
        """
        record = {
            "timestamp": timestamp,
            "emotion": emotion,
            "duration": 0
        }
        self._history_queue.append(record)
        logger.debug(f"新增记录: {record}")
    
    def _check_duration_triggers(self, emotion: str, duration: int) -> None:
        """
        检查是否达到触发时间点
        
        当情绪稳定持续达到预设时间点（5s/15s/30s）时，触发 Advisor 回调。
        
        Args:
            emotion: 当前情绪
            duration: 持续时间（秒）
        """
        for trigger_point in self.ADVISOR_TRIGGER_POINTS:
            if duration >= trigger_point and trigger_point not in self._triggered_time_points:
                # 标记该时间点已触发
                self._triggered_time_points.add(trigger_point)
                logger.info(f"情绪持续时间触发: {emotion} 已持续 {trigger_point} 秒")
                
                # 触发 Advisor 回调
                self._fire_advisor_callback(emotion, trigger_point, "duration_threshold")
    
    def _fire_advisor_callback(self, emotion: str, duration: int, trigger_type: str) -> None:
        """
        触发所有已注册的 Advisor 回调
        
        Args:
            emotion: 当前情绪类型
            duration: 持续时间（秒）
            trigger_type: 触发类型 ('emotion_changed' 或 'duration_threshold')
        """
        with self._scenario_lock:
            scenario = self._current_scenario
        
        with self._callback_lock:
            for callback in self._advisor_callbacks:
                try:
                    # 异步调用回调，避免阻塞主循环
                    threading.Thread(
                        target=callback,
                        args=(emotion, duration, scenario),
                        daemon=True
                    ).start()
                    logger.debug(f"Advisor 回调已触发: {trigger_type} - {emotion}/{duration}s/{scenario}")
                except Exception as e:
                    logger.error(f"Advisor 回调执行失败: {e}")
    
    def register_advisor_callback(self, callback: callable) -> None:
        """
        注册 Advisor 触发回调函数
        
        回调函数将在以下情况被调用：
        1. 情绪发生切换时（从 A 情绪变为 B 情绪）
        2. 同一情绪稳定持续达到时间点时（5秒、15秒、30秒）
        
        Args:
            callback: 回调函数，签名为 (emotion: str, duration: int, scenario: str) -> None
        
        Example:
            >>> def my_advisor_handler(emotion, duration, scenario):
            ...     print(f"情绪: {emotion}, 持续: {duration}秒, 场景: {scenario}")
            >>> translator.register_advisor_callback(my_advisor_handler)
        """
        with self._callback_lock:
            self._advisor_callbacks.append(callback)
            logger.info(f"Advisor 回调已注册: {callback.__name__ if hasattr(callback, '__name__') else 'anonymous'}")
    
    def unregister_advisor_callback(self, callback: callable) -> bool:
        """
        取消注册 Advisor 触发回调函数
        
        Args:
            callback: 要取消的回调函数
        
        Returns:
            bool: 取消成功返回 True，未找到返回 False
        """
        with self._callback_lock:
            if callback in self._advisor_callbacks:
                self._advisor_callbacks.remove(callback)
                logger.info("Advisor 回调已取消注册")
                return True
            return False
    
    def set_scenario(self, scenario: str) -> None:
        """
        设置当前场景上下文
        
        场景信息将被传递给 Advisor 回调，用于生成场景相关的建议。
        
        Args:
            scenario: 场景标识符（如 'Classroom', 'Hospital', 'General' 等）
        """
        with self._scenario_lock:
            if self._current_scenario != scenario:
                logger.info(f"场景上下文更新: {self._current_scenario} -> {scenario}")
                self._current_scenario = scenario
    
    def get_current_emotion_info(self) -> dict:
        """
        获取当前情绪的详细信息
        
        Returns:
            dict: 包含当前情绪、持续时间、场景上下文的字典
        """
        with self._history_lock:
            if len(self._history_queue) > 0:
                latest = self._history_queue[-1]
                emotion = latest.get("emotion", "neutral")
                duration = latest.get("duration", 0)
            else:
                emotion = "neutral"
                duration = 0
        
        with self._scenario_lock:
            scenario = self._current_scenario
        
        return {
            "emotion": emotion,
            "duration": duration,
            "scenario": scenario,
            "signal": self.get_social_signal()
        }
    
    def _update_alert_status(self) -> None:
        """
        更新社交信号和预警状态
        
        根据社交对象的情绪类型分类信号，并在危险信号持续超过阈值时触发预警。
        
        信号分类：
        - danger: 对方显示愤怒/恐惧/厌恶
        - warning: 对方显示悲伤
        - positive: 对方显示开心/惊喜
        - neutral: 对方表情平静
        """
        with self._history_lock:
            if len(self._history_queue) == 0:
                new_signal = "neutral"
                new_alert = False
            else:
                latest = self._history_queue[-1]
                current_emotion = latest["emotion"]
                duration = latest["duration"]
                
                # 分类社交信号
                if current_emotion in self.DANGER_SIGNALS:
                    new_signal = "danger"
                elif current_emotion in self.WARNING_SIGNALS:
                    new_signal = "warning"
                elif current_emotion in self.POSITIVE_SIGNALS:
                    new_signal = "positive"
                else:
                    new_signal = "neutral"
                
                # 危险信号持续超过阈值时触发预警
                is_danger = current_emotion in self.DANGER_SIGNALS
                exceeds_threshold = duration >= self.ALERT_THRESHOLD_SECONDS
                new_alert = is_danger and exceeds_threshold
        
        # 更新信号状态
        with self._signal_lock:
            if self._current_signal != new_signal:
                logger.info(f"社交信号变化: {self._current_signal} -> {new_signal}")
                self._current_signal = new_signal
        
        # 更新预警状态
        with self._alert_lock:
            if new_alert != self._alert_active:
                self._alert_active = new_alert
                if new_alert:
                    logger.warning(f"⚠️ 社交危险预警：对方负面情绪持续超过 {self.ALERT_THRESHOLD_SECONDS} 秒")
                else:
                    logger.info("预警解除：对方情绪已缓和")
    
    @property
    def is_alert_active(self) -> bool:
        """
        检查社交危险预警是否激活
        
        当对方显示危险信号（愤怒/恐惧/厌恶）持续超过 5 秒时返回 True。
        
        Returns:
            bool: 预警激活返回 True，否则返回 False
        """
        with self._alert_lock:
            return self._alert_active
    
    def get_social_signal(self) -> str:
        """
        获取当前社交信号类型
        
        根据对方的情绪状态返回社交信号分类。
        
        Returns:
            str: 社交信号类型
                - 'danger': 社交危险区（对方愤怒/恐惧/厌恶）
                - 'warning': 社交警示区（对方悲伤）
                - 'positive': 社交安全区（对方开心/惊喜）
                - 'neutral': 社交中性区（对方表情平静）
        
        Example:
            >>> translator.get_social_signal()
            'positive'
        """
        with self._signal_lock:
            return self._current_signal
    
    def get_vibe_summary(self) -> str:
        """
        获取社交对象情绪变化语义简报
        
        将历史队列转化为人类可读的纯文本摘要，
        以“对方”视角描述，帮助用户理解社交对象的情绪变化。
        
        Returns:
            str: 情绪变化简报，格式如：
                "对方情绪轨迹(30s): Neutral(20s) -> Surprise(2s) -> Happy(8s) [积极信号]"
        
        Example:
            >>> translator.get_vibe_summary()
            '对方情绪轨迹(15s): Neutral(10s) -> Happy(5s) [积极信号]'
        """
        with self._history_lock:
            if len(self._history_queue) == 0:
                return "暂无对方情绪数据"
            
            # 计算总持续时间
            total_duration = sum(record["duration"] for record in self._history_queue)
            
            # 构建情绪变化序列
            emotion_sequence = []
            for record in self._history_queue:
                emotion = record["emotion"].capitalize()
                duration = record["duration"]
                emotion_sequence.append(f"{emotion}({duration}s)")
            
            # 获取当前信号类型标签
            signal = self._current_signal
            signal_labels = {
                "danger": "危险信号",
                "warning": "警示信号",
                "positive": "积极信号",
                "neutral": "中性信号"
            }
            signal_label = signal_labels.get(signal, "中性信号")
            
            # 拼接结果
            sequence_str = " -> ".join(emotion_sequence)
            return f"对方情绪轨迹({total_duration}s): {sequence_str} [{signal_label}]"
    
    def get_history(self) -> List[Dict]:
        """
        获取历史队列的副本
        
        Returns:
            List[Dict]: 历史记录列表，每条记录包含：
                - timestamp: 时间戳 (HH:MM:SS)
                - emotion: 情绪状态
                - duration: 持续时间（秒）
        """
        with self._history_lock:
            return list(self._history_queue)
    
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
# 基准线校准器 (Baseline Calibrator)
# ============================================================================
class BaselineCalibrator:
    """
    情绪基准线校准器 - 个体化情绪基准线建立与差分输出
    
    该类用于消除不同社交对象的个体化脸部特征对情绪识别准确性的影响，
    通过建立个体化的基线来提高情绪识别的相对变化检测能力。
    
    设计特点：
        - 高内聚：独立于 UI 层，作为 VibeTranslator 的可选插件
        - 低耦合：不直接调用任何 Streamlit UI 函数
        - 容错设计：未校准时直接返回原始数据，确保系统鲁棒性
    
    数据流：
        DeepFace 原始数据 -> 校准器 -> 差分向量 -> Advisor
    
    使用示例：
        >>> calibrator = BaselineCalibrator(calibration_frames=30)
        >>> calibrator.start_calibration()  # 开始校准
        >>> # 持续调用 feed_emotion_data() 输入每一帧数据
        >>> while not calibrator.is_calibrated():
        ...     calibrator.feed_emotion_data(emotion_dict)
        >>> # 校准完成后，获取差分数据
        >>> normalized = calibrator.get_normalized_data(new_emotion_dict)
    """
    
    # 支持的情绪类别
    SUPPORTED_EMOTIONS = ['angry', 'disgust', 'fear', 'happy', 'sad', 'surprise', 'neutral']
    
    # 默认校准帧数
    DEFAULT_CALIBRATION_FRAMES = 30
    
    # 最小校准帧数（容错）
    MIN_CALIBRATION_FRAMES = 10
    
    def __init__(
        self,
        calibration_frames: int = DEFAULT_CALIBRATION_FRAMES,
        auto_recalibrate: bool = False,
        recalibrate_interval: int = 300
    ):
        """
        初始化基准线校准器
        
        Args:
            calibration_frames: 校准所需的帧数，默认30帧。
                               建议范围: 20-60 帧，帧数越多基准线越稳定但校准时间越长。
            auto_recalibrate: 是否开启自动重新校准，默认关闭
            recalibrate_interval: 自动重新校准的间隔时间（秒），默认300秒
        
        Raises:
            ValueError: 当 calibration_frames < MIN_CALIBRATION_FRAMES 时抛出
        """
        if calibration_frames < self.MIN_CALIBRATION_FRAMES:
            raise ValueError(
                f"calibration_frames 必须大于等于 {self.MIN_CALIBRATION_FRAMES}，"
                f"当前值: {calibration_frames}"
            )
        
        self._calibration_frames = calibration_frames
        self._auto_recalibrate = auto_recalibrate
        self._recalibrate_interval = recalibrate_interval
        
        # 校准数据存储 - 使用 deque 存储采样数据
        self._calibration_buffer: deque = deque(maxlen=calibration_frames)
        self._buffer_lock = threading.Lock()
        
        # 基准线数据：各情绪的平均值
        self._baseline: Optional[Dict[str, float]] = None
        self._baseline_lock = threading.Lock()
        
        # 校准状态
        self._is_calibrating = False
        self._is_calibrated = False
        self._calibration_start_time: Optional[float] = None
        self._last_calibration_time: Optional[float] = None
        
        # 统计信息
        self._total_frames_fed = 0
        self._calibration_duration: Optional[float] = None
        
        logger.info(
            f"BaselineCalibrator 初始化完成 - "
            f"校准帧数: {calibration_frames}, "
            f"自动重新校准: {auto_recalibrate}"
        )
    
    def start_calibration(self) -> bool:
        """
        开始校准过程
        
        调用此方法后，校准器开始收集基准线数据。
        需要持续调用 feed_emotion_data() 输入情绪数据，
        直到 is_calibrated() 返回 True。
        
        Returns:
            bool: 开始成功返回 True，如果已在校准中返回 False
        
        Example:
            >>> calibrator.start_calibration()
            True
            >>> calibrator.get_calibration_progress()
            {'current': 0, 'total': 30, 'percent': 0.0}
        """
        if self._is_calibrating:
            logger.warning("校准已在进行中，请勿重复开始")
            return False
        
        logger.info("开始基准线校准过程...")
        
        # 重置状态
        with self._buffer_lock:
            self._calibration_buffer.clear()
        
        with self._baseline_lock:
            self._baseline = None
        
        self._is_calibrating = True
        self._is_calibrated = False
        self._calibration_start_time = time.time()
        self._total_frames_fed = 0
        self._calibration_duration = None
        
        return True
    
    def feed_emotion_data(self, emotion_data: Dict[str, float]) -> bool:
        """
        输入一帧情绪数据
        
        在校准过程中，每收到一帧 DeepFace 的情绪分析结果，
        都应调用此方法将数据输入校准器。
        
        Args:
            emotion_data: DeepFace 返回的情绪字典，格式如：
                {
                    'angry': 5.2,
                    'disgust': 0.1,
                    'fear': 2.3,
                    'happy': 80.5,
                    'sad': 1.2,
                    'surprise': 3.1,
                    'neutral': 7.6
                }
                注意：值为百分比 (0-100)
        
        Returns:
            bool: 数据输入成功返回 True，数据无效或不在校准状态返回 False
        
        Example:
            >>> calibrator.feed_emotion_data({'happy': 80, 'neutral': 20, ...})
            True
        """
        # 数据验证
        if not self._validate_emotion_data(emotion_data):
            logger.warning(f"情绪数据格式无效: {emotion_data}")
            return False
        
        # 非校准状态下也可以输入数据（用于后续标准化处理）
        if not self._is_calibrating:
            return True
        
        # 将数据加入校准缓冲区
        with self._buffer_lock:
            # 标准化输入格式，确保所有情绪字段都存在
            normalized_data = self._normalize_input(emotion_data)
            self._calibration_buffer.append(normalized_data)
            self._total_frames_fed += 1
            
            current_count = len(self._calibration_buffer)
            logger.debug(
                f"校准进度: {current_count}/{self._calibration_frames} "
                f"({100 * current_count / self._calibration_frames:.1f}%)"
            )
            
            # 检查是否达到校准帧数
            if current_count >= self._calibration_frames:
                self._complete_calibration()
        
        return True
    
    def get_normalized_data(self, emotion_data: Dict[str, float]) -> Dict[str, float]:
        """
        获取相对于基准线标准化后的情绪数据（差分向量）
        
        当系统处于未校准状态时，直接返回原始输入数据，
        确保系统基本功能的鲁棒性。
        
        Args:
            emotion_data: DeepFace 返回的原始情绪字典
        
        Returns:
            Dict[str, float]: 标准化后的情绪数据（差分向量），格式：
                {
                    'angry': -2.1,     # 相对基准线降低了2.1%
                    'happy': +15.3,    # 相对基准线增加了15.3%
                    ...
                }
                正值表示该情绪相对基准线增强，负值表示减弱。
        
        Example:
            >>> raw = {'happy': 85, 'neutral': 10, ...}
            >>> diff = calibrator.get_normalized_data(raw)
            >>> print(diff['happy'])  # 输出: +15.3 (假设基准线 happy 为 69.7)
        """
        # 数据验证
        if not self._validate_emotion_data(emotion_data):
            logger.warning("无效的情绪数据，返回原始数据")
            return self._normalize_input(emotion_data) if emotion_data else self._get_default_emotion_dict()
        
        # 未校准时直接返回原始数据（容错设计）
        with self._baseline_lock:
            if not self._is_calibrated or self._baseline is None:
                logger.debug("系统未校准，返回原始情绪数据")
                return self._normalize_input(emotion_data)
            
            # 计算差分向量
            normalized_input = self._normalize_input(emotion_data)
            diff_vector = {}
            
            for emotion in self.SUPPORTED_EMOTIONS:
                current_value = normalized_input.get(emotion, 0.0)
                baseline_value = self._baseline.get(emotion, 0.0)
                diff_vector[emotion] = round(current_value - baseline_value, 2)
            
            return diff_vector
    
    def get_raw_with_diff(self, emotion_data: Dict[str, float]) -> Dict[str, any]:
        """
        获取包含原始数据和差分数据的完整输出
        
        返回一个包含原始数据、基准线和差分的完整结构，
        便于 Advisor 模块同时获取多种信息。
        
        Args:
            emotion_data: DeepFace 返回的原始情绪字典
        
        Returns:
            Dict: 完整数据结构：
                {
                    'raw': {...},          # 原始情绪数据
                    'baseline': {...},     # 基准线数据（未校准时为 None）
                    'diff': {...},         # 差分向量（未校准时等于 raw）
                    'is_calibrated': bool, # 是否已校准
                    'dominant_change': str # 变化最大的情绪
                }
        """
        normalized_input = self._normalize_input(emotion_data) if emotion_data else self._get_default_emotion_dict()
        diff_vector = self.get_normalized_data(emotion_data)
        
        # 找出变化最大的情绪
        dominant_change = max(diff_vector.keys(), key=lambda k: abs(diff_vector[k]))
        
        with self._baseline_lock:
            return {
                'raw': normalized_input,
                'baseline': dict(self._baseline) if self._baseline else None,
                'diff': diff_vector,
                'is_calibrated': self._is_calibrated,
                'dominant_change': dominant_change
            }
    
    def is_calibrated(self) -> bool:
        """
        检查是否已完成基准线建立
        
        Returns:
            bool: 已完成校准返回 True，否则返回 False
        """
        return self._is_calibrated
    
    def is_calibrating(self) -> bool:
        """
        检查是否正在校准过程中
        
        Returns:
            bool: 正在校准返回 True，否则返回 False
        """
        return self._is_calibrating
    
    def get_calibration_progress(self) -> Dict[str, any]:
        """
        获取校准进度信息
        
        用于 UI 层显示校准进度条。
        
        Returns:
            Dict: 校准进度信息：
                {
                    'current': 15,      # 当前已采集帧数
                    'total': 30,        # 总需采集帧数
                    'percent': 50.0,    # 进度百分比
                    'is_calibrating': True,
                    'is_calibrated': False,
                    'elapsed_seconds': 7.5  # 已用时间（秒）
                }
        """
        with self._buffer_lock:
            current = len(self._calibration_buffer)
        
        elapsed = 0.0
        if self._calibration_start_time:
            if self._is_calibrating:
                elapsed = time.time() - self._calibration_start_time
            elif self._calibration_duration:
                elapsed = self._calibration_duration
        
        return {
            'current': current,
            'total': self._calibration_frames,
            'percent': round(100 * current / self._calibration_frames, 1),
            'is_calibrating': self._is_calibrating,
            'is_calibrated': self._is_calibrated,
            'elapsed_seconds': round(elapsed, 1)
        }
    
    def get_baseline(self) -> Optional[Dict[str, float]]:
        """
        获取当前基准线数据
        
        Returns:
            Optional[Dict[str, float]]: 基准线情绪字典，未校准时返回 None
        """
        with self._baseline_lock:
            return dict(self._baseline) if self._baseline else None
    
    def reset(self) -> None:
        """
        重置校准状态
        
        清除已建立的基准线和所有校准数据，
        恢复到初始未校准状态。
        """
        logger.info("重置基准线校准器")
        
        with self._buffer_lock:
            self._calibration_buffer.clear()
        
        with self._baseline_lock:
            self._baseline = None
        
        self._is_calibrating = False
        self._is_calibrated = False
        self._calibration_start_time = None
        self._last_calibration_time = None
        self._total_frames_fed = 0
        self._calibration_duration = None
    
    def cancel_calibration(self) -> bool:
        """
        取消当前校准过程
        
        如果之前已有完成的校准，则保留旧的基准线；
        否则回到未校准状态。
        
        Returns:
            bool: 取消成功返回 True
        """
        if not self._is_calibrating:
            logger.debug("当前未在校准中，无需取消")
            return False
        
        logger.info("取消校准过程")
        
        with self._buffer_lock:
            self._calibration_buffer.clear()
        
        self._is_calibrating = False
        # 保留之前的校准状态（如果有）
        return True
    
    def get_stats(self) -> Dict[str, any]:
        """
        获取校准器统计信息
        
        Returns:
            Dict: 统计信息：
                {
                    'total_frames_fed': 150,
                    'calibration_frames': 30,
                    'calibration_duration': 15.2,
                    'last_calibration_time': '14:30:25',
                    'is_calibrated': True,
                    'baseline': {...}
                }
        """
        last_cal_str = None
        if self._last_calibration_time:
            last_cal_str = datetime.fromtimestamp(
                self._last_calibration_time
            ).strftime("%H:%M:%S")
        
        return {
            'total_frames_fed': self._total_frames_fed,
            'calibration_frames': self._calibration_frames,
            'calibration_duration': self._calibration_duration,
            'last_calibration_time': last_cal_str,
            'is_calibrated': self._is_calibrated,
            'baseline': self.get_baseline()
        }
    
    def _complete_calibration(self) -> None:
        """
        完成校准过程，计算基准线
        
        使用收集到的样本计算各情绪的平均值作为基准线。
        """
        try:
            with self._baseline_lock:
                # 计算各情绪的平均值
                baseline = {emotion: 0.0 for emotion in self.SUPPORTED_EMOTIONS}
                
                for sample in self._calibration_buffer:
                    for emotion in self.SUPPORTED_EMOTIONS:
                        baseline[emotion] += sample.get(emotion, 0.0)
                
                sample_count = len(self._calibration_buffer)
                for emotion in self.SUPPORTED_EMOTIONS:
                    baseline[emotion] = round(baseline[emotion] / sample_count, 2)
                
                self._baseline = baseline
            
            # 更新状态
            self._is_calibrating = False
            self._is_calibrated = True
            self._last_calibration_time = time.time()
            self._calibration_duration = time.time() - self._calibration_start_time
            
            logger.info(
                f"基准线校准完成！耗时: {self._calibration_duration:.1f}s, "
                f"采样数: {sample_count}"
            )
            logger.info(f"基准线数据: {self._baseline}")
            
        except Exception as e:
            logger.error(f"校准完成时发生异常: {e}")
            self._is_calibrating = False
            # 校准失败时保持未校准状态，系统将使用原始数据
    
    def _validate_emotion_data(self, emotion_data: Optional[Dict[str, float]]) -> bool:
        """
        验证情绪数据格式
        
        Args:
            emotion_data: 待验证的情绪数据
        
        Returns:
            bool: 数据有效返回 True
        """
        if emotion_data is None:
            return False
        
        if not isinstance(emotion_data, dict):
            return False
        
        # 至少包含一个有效情绪字段
        has_valid_emotion = any(
            emotion in emotion_data
            for emotion in self.SUPPORTED_EMOTIONS
        )
        
        return has_valid_emotion
    
    def _normalize_input(self, emotion_data: Dict[str, float]) -> Dict[str, float]:
        """
        标准化输入数据，确保所有情绪字段都存在
        
        Args:
            emotion_data: 原始情绪数据
        
        Returns:
            Dict[str, float]: 标准化后的情绪数据
        """
        normalized = {}
        for emotion in self.SUPPORTED_EMOTIONS:
            value = emotion_data.get(emotion, 0.0)
            # 确保值为数字类型
            try:
                normalized[emotion] = float(value)
            except (TypeError, ValueError):
                normalized[emotion] = 0.0
        return normalized
    
    def _get_default_emotion_dict(self) -> Dict[str, float]:
        """
        获取默认情绪字典（全零）
        
        Returns:
            Dict[str, float]: 默认情绪字典
        """
        return {emotion: 0.0 for emotion in self.SUPPORTED_EMOTIONS}


# ============================================================================
# 坐标平滑追踪器 (Smooth Tracker)
# ============================================================================
class SmoothTracker:
    """
    人脸坐标平滑追踪器 - 基于指数加权移动平均(EMA)的坐标稳定器
    
    该类用于解决人脸检测坐标抖动导致的UI元素跳动问题，
    通过EMA算法对检测到的人脸边界框坐标进行平滑处理。
    
    核心特性：
        - EMA平滑：对x、y、w、h四个维度独立平滑
        - 位置预测：检测丢失时保持轨迹连续性（优雅衰减）
        - 插值恢复：检测恢复时平滑过渡回实际位置
        - 线程安全：支持多线程环境下的安全调用
    
    设计特点：
        - 高内聚：独立处理坐标平滑，不依赖UI层
        - 低耦合：通过标准API供外部模块调用
        - 容错设计：异常数据不会导致系统崩溃
    
    EMA算法说明：
        smoothed = alpha * current + (1 - alpha) * previous
        - alpha ∈ (0, 1]，较小值=更强平滑但响应慢，较大值=更快响应但平滑弱
        - 推荐值：实时摄像头 0.3-0.5，视频分析 0.2-0.4
    
    使用示例：
        >>> tracker = SmoothTracker(alpha=0.4)
        >>> # 每帧更新检测结果
        >>> tracker.update(x=100, y=150, w=200, h=250)
        >>> # 获取平滑后的坐标
        >>> rect = tracker.get_smoothed_rect()
        >>> print(rect)  # {'x': 100, 'y': 150, 'w': 200, 'h': 250, 'valid': True}
    """
    
    # 默认平滑系数
    DEFAULT_ALPHA = 0.4
    
    # 检测丢失后的最大保持帧数（优雅衰减阈值）
    MAX_MISSING_FRAMES = 15
    
    # 衰减开始的帧数
    DECAY_START_FRAME = 5
    
    # 恢复插值的帧数
    RECOVERY_FRAMES = 5
    
    def __init__(
        self,
        alpha: float = DEFAULT_ALPHA,
        max_missing_frames: int = MAX_MISSING_FRAMES,
        enable_prediction: bool = True
    ):
        """
        初始化坐标平滑追踪器
        
        Args:
            alpha: EMA平滑系数，范围 (0, 1]。
                   - 0.2-0.3: 强平滑，适合抖动严重场景
                   - 0.4-0.5: 平衡模式，推荐用于实时摄像头
                   - 0.6-0.8: 弱平滑，适合需要快速跟随的场景
            max_missing_frames: 检测丢失后保持平滑位置的最大帧数
            enable_prediction: 是否启用位置预测（速度外推）
        
        Raises:
            ValueError: 当 alpha 不在有效范围内时抛出
        """
        if not (0 < alpha <= 1):
            raise ValueError(f"alpha 必须在 (0, 1] 范围内，当前值: {alpha}")
        
        self._alpha = alpha
        self._max_missing_frames = max_missing_frames
        self._enable_prediction = enable_prediction
        
        # 平滑后的坐标状态
        self._smoothed_x: Optional[float] = None
        self._smoothed_y: Optional[float] = None
        self._smoothed_w: Optional[float] = None
        self._smoothed_h: Optional[float] = None
        
        # 速度估计（用于位置预测）
        self._velocity_x: float = 0.0
        self._velocity_y: float = 0.0
        
        # 上一帧的原始坐标（用于速度计算）
        self._last_raw_x: Optional[float] = None
        self._last_raw_y: Optional[float] = None
        
        # 丢失检测计数器
        self._missing_count: int = 0
        
        # 恢复插值状态
        self._recovery_count: int = 0
        self._recovery_target_x: Optional[float] = None
        self._recovery_target_y: Optional[float] = None
        self._recovery_target_w: Optional[float] = None
        self._recovery_target_h: Optional[float] = None
        
        # 线程锁
        self._lock = threading.Lock()
        
        # 状态标记
        self._is_tracking = False
        self._is_valid = False
        
        # 统计信息
        self._total_frames = 0
        self._missing_frames = 0
        
        logger.info(
            f"SmoothTracker 初始化完成 - "
            f"alpha: {alpha}, max_missing: {max_missing_frames}, "
            f"prediction: {enable_prediction}"
        )
    
    def update(
        self,
        x: Optional[float] = None,
        y: Optional[float] = None,
        w: Optional[float] = None,
        h: Optional[float] = None,
        detected: bool = True
    ) -> None:
        """
        更新检测坐标（每帧调用）
        
        根据输入的检测结果更新平滑状态。支持三种情况：
        1. 正常检测：使用EMA平滑坐标
        2. 检测丢失：使用位置预测/优雅衰减保持轨迹
        3. 检测恢复：使用插值平滑过渡到新位置
        
        Args:
            x: 边界框左上角x坐标，检测丢失时传None
            y: 边界框左上角y坐标，检测丢失时传None
            w: 边界框宽度，检测丢失时传None
            h: 边界框高度，检测丢失时传None
            detected: 是否成功检测到人脸，False表示检测丢失
        
        Example:
            >>> # 正常检测
            >>> tracker.update(x=100, y=150, w=200, h=250)
            >>> # 检测丢失
            >>> tracker.update(detected=False)
        """
        with self._lock:
            self._total_frames += 1
            
            # 判断是否有有效输入
            has_valid_input = (
                detected and 
                x is not None and 
                y is not None and 
                w is not None and 
                h is not None
            )
            
            if has_valid_input:
                self._handle_detection(x, y, w, h)
            else:
                self._handle_missing()
    
    def _handle_detection(self, x: float, y: float, w: float, h: float) -> None:
        """
        处理正常检测情况
        
        Args:
            x, y, w, h: 检测到的边界框坐标
        """
        # 检查是否从丢失状态恢复
        if self._missing_count > 0 and self._smoothed_x is not None:
            # 启动恢复插值
            self._start_recovery(x, y, w, h)
            self._missing_count = 0
            return
        
        self._missing_count = 0
        
        # 首次检测 - 直接使用当前坐标
        if not self._is_tracking:
            self._smoothed_x = float(x)
            self._smoothed_y = float(y)
            self._smoothed_w = float(w)
            self._smoothed_h = float(h)
            self._is_tracking = True
            self._is_valid = True
            logger.debug(f"开始追踪: ({x:.1f}, {y:.1f}, {w:.1f}, {h:.1f})")
        else:
            # EMA平滑更新
            self._smoothed_x = self._ema(x, self._smoothed_x)
            self._smoothed_y = self._ema(y, self._smoothed_y)
            self._smoothed_w = self._ema(w, self._smoothed_w)
            self._smoothed_h = self._ema(h, self._smoothed_h)
        
        # 更新速度估计
        if self._last_raw_x is not None and self._enable_prediction:
            self._velocity_x = self._ema(
                x - self._last_raw_x, 
                self._velocity_x, 
                alpha=0.3  # 速度使用较小的平滑系数
            )
            self._velocity_y = self._ema(
                y - self._last_raw_y, 
                self._velocity_y, 
                alpha=0.3
            )
        
        self._last_raw_x = x
        self._last_raw_y = y
        self._is_valid = True
        
        # 处理恢复插值
        if self._recovery_count > 0:
            self._process_recovery()
    
    def _handle_missing(self) -> None:
        """
        处理检测丢失情况
        
        使用位置预测和优雅衰减机制保持轨迹连续性。
        """
        self._missing_frames += 1
        
        if not self._is_tracking:
            # 从未追踪过，无法预测
            self._is_valid = False
            return
        
        self._missing_count += 1
        
        if self._missing_count > self._max_missing_frames:
            # 超过最大丢失帧数，停止追踪
            self._is_valid = False
            logger.debug(f"检测丢失超过 {self._max_missing_frames} 帧，停止追踪")
            return
        
        # 位置预测（基于速度外推）
        if self._enable_prediction and self._missing_count <= self.DECAY_START_FRAME:
            # 早期丢失：使用速度预测
            decay_factor = 0.8 ** self._missing_count  # 速度衰减
            self._smoothed_x += self._velocity_x * decay_factor
            self._smoothed_y += self._velocity_y * decay_factor
            logger.debug(
                f"位置预测 [帧{self._missing_count}]: "
                f"({self._smoothed_x:.1f}, {self._smoothed_y:.1f})"
            )
        else:
            # 后期丢失：位置保持（优雅衰减阶段）
            # 坐标保持不变，但逐渐降低有效性
            pass
        
        self._is_valid = True  # 在最大丢失帧数内仍视为有效
    
    def _start_recovery(self, x: float, y: float, w: float, h: float) -> None:
        """
        启动恢复插值
        
        当检测从丢失状态恢复时，不立即跳转到新位置，
        而是通过插值平滑过渡。
        
        Args:
            x, y, w, h: 恢复检测到的新坐标
        """
        self._recovery_count = self.RECOVERY_FRAMES
        self._recovery_target_x = float(x)
        self._recovery_target_y = float(y)
        self._recovery_target_w = float(w)
        self._recovery_target_h = float(h)
        
        logger.debug(
            f"启动恢复插值: 当前({self._smoothed_x:.1f}, {self._smoothed_y:.1f}) "
            f"-> 目标({x:.1f}, {y:.1f})"
        )
    
    def _process_recovery(self) -> None:
        """
        处理恢复插值
        
        使用线性插值逐步过渡到目标位置。
        """
        if self._recovery_count <= 0:
            return
        
        # 计算插值因子（从0到1逐渐增加）
        t = 1.0 - (self._recovery_count - 1) / self.RECOVERY_FRAMES
        
        # 使用缓动函数使过渡更自然（ease-out）
        t = 1.0 - (1.0 - t) ** 2
        
        # 线性插值
        if self._recovery_target_x is not None:
            self._smoothed_x = self._lerp(self._smoothed_x, self._recovery_target_x, t)
            self._smoothed_y = self._lerp(self._smoothed_y, self._recovery_target_y, t)
            self._smoothed_w = self._lerp(self._smoothed_w, self._recovery_target_w, t)
            self._smoothed_h = self._lerp(self._smoothed_h, self._recovery_target_h, t)
        
        self._recovery_count -= 1
        
        if self._recovery_count == 0:
            # 恢复完成，清理状态
            self._recovery_target_x = None
            self._recovery_target_y = None
            self._recovery_target_w = None
            self._recovery_target_h = None
            logger.debug("恢复插值完成")
    
    def _ema(self, current: float, previous: float, alpha: Optional[float] = None) -> float:
        """
        指数加权移动平均计算
        
        公式: smoothed = alpha * current + (1 - alpha) * previous
        
        Args:
            current: 当前值
            previous: 上一次平滑值
            alpha: 平滑系数，None则使用默认值
        
        Returns:
            float: 平滑后的值
        """
        if alpha is None:
            alpha = self._alpha
        return alpha * current + (1 - alpha) * previous
    
    def _lerp(self, a: float, b: float, t: float) -> float:
        """
        线性插值
        
        Args:
            a: 起始值
            b: 目标值
            t: 插值因子 [0, 1]
        
        Returns:
            float: 插值结果
        """
        return a + (b - a) * t
    
    def get_smoothed_rect(self) -> Dict[str, any]:
        """
        获取平滑后的边界框坐标
        
        这是供UI模块调用的主要API接口，返回经过平滑处理的坐标。
        
        Returns:
            Dict: 平滑后的坐标信息：
                {
                    'x': float,      # 左上角x坐标
                    'y': float,      # 左上角y坐标
                    'w': float,      # 宽度
                    'h': float,      # 高度
                    'cx': float,     # 中心点x坐标
                    'cy': float,     # 中心点y坐标
                    'valid': bool,   # 坐标是否有效
                    'confidence': float  # 置信度 (0-1)，基于丢失帧数计算
                }
        
        Example:
            >>> rect = tracker.get_smoothed_rect()
            >>> if rect['valid']:
            ...     draw_anchor(rect['cx'], rect['cy'])
        """
        with self._lock:
            if not self._is_valid or self._smoothed_x is None:
                return {
                    'x': 0, 'y': 0, 'w': 0, 'h': 0,
                    'cx': 0, 'cy': 0,
                    'valid': False,
                    'confidence': 0.0
                }
            
            # 计算置信度（基于丢失帧数衰减）
            if self._missing_count == 0:
                confidence = 1.0
            else:
                # 线性衰减
                confidence = max(0.0, 1.0 - self._missing_count / self._max_missing_frames)
            
            # 计算中心点
            cx = self._smoothed_x + self._smoothed_w / 2
            cy = self._smoothed_y + self._smoothed_h / 2
            
            return {
                'x': round(self._smoothed_x, 1),
                'y': round(self._smoothed_y, 1),
                'w': round(self._smoothed_w, 1),
                'h': round(self._smoothed_h, 1),
                'cx': round(cx, 1),
                'cy': round(cy, 1),
                'valid': True,
                'confidence': round(confidence, 2)
            }
    
    def get_center(self) -> tuple:
        """
        获取平滑后的边界框中心点
        
        便捷方法，用于获取注意力锚点位置。
        
        Returns:
            tuple: (cx, cy, valid) 中心点坐标和有效性标记
        
        Example:
            >>> cx, cy, valid = tracker.get_center()
            >>> if valid:
            ...     place_anchor(cx, cy)
        """
        rect = self.get_smoothed_rect()
        return (rect['cx'], rect['cy'], rect['valid'])
    
    def set_alpha(self, alpha: float) -> None:
        """
        动态调整平滑系数
        
        允许在运行时调整平滑强度，无需重新创建追踪器。
        
        Args:
            alpha: 新的平滑系数，范围 (0, 1]
        
        Raises:
            ValueError: 当 alpha 不在有效范围内时抛出
        """
        if not (0 < alpha <= 1):
            raise ValueError(f"alpha 必须在 (0, 1] 范围内，当前值: {alpha}")
        
        with self._lock:
            old_alpha = self._alpha
            self._alpha = alpha
            logger.info(f"平滑系数调整: {old_alpha} -> {alpha}")
    
    def reset(self) -> None:
        """
        重置追踪状态
        
        清除所有追踪数据，恢复到初始状态。
        适用于场景切换或目标丢失后重新开始追踪。
        """
        with self._lock:
            self._smoothed_x = None
            self._smoothed_y = None
            self._smoothed_w = None
            self._smoothed_h = None
            self._velocity_x = 0.0
            self._velocity_y = 0.0
            self._last_raw_x = None
            self._last_raw_y = None
            self._missing_count = 0
            self._recovery_count = 0
            self._recovery_target_x = None
            self._recovery_target_y = None
            self._recovery_target_w = None
            self._recovery_target_h = None
            self._is_tracking = False
            self._is_valid = False
            
            logger.info("SmoothTracker 已重置")
    
    def get_stats(self) -> Dict[str, any]:
        """
        获取追踪器统计信息
        
        用于调试和性能分析。
        
        Returns:
            Dict: 统计信息：
                {
                    'alpha': float,          # 当前平滑系数
                    'total_frames': int,     # 总处理帧数
                    'missing_frames': int,   # 丢失帧数
                    'missing_rate': float,   # 丢失率
                    'is_tracking': bool,     # 是否在追踪中
                    'is_valid': bool,        # 当前坐标是否有效
                    'current_missing': int,  # 当前连续丢失帧数
                    'velocity': tuple        # 当前速度估计 (vx, vy)
                }
        """
        with self._lock:
            missing_rate = (
                self._missing_frames / self._total_frames
                if self._total_frames > 0 else 0.0
            )
            
            return {
                'alpha': self._alpha,
                'total_frames': self._total_frames,
                'missing_frames': self._missing_frames,
                'missing_rate': round(missing_rate, 3),
                'is_tracking': self._is_tracking,
                'is_valid': self._is_valid,
                'current_missing': self._missing_count,
                'velocity': (round(self._velocity_x, 2), round(self._velocity_y, 2))
            }
    
    @property
    def is_tracking(self) -> bool:
        """是否正在追踪目标"""
        with self._lock:
            return self._is_tracking
    
    @property
    def is_valid(self) -> bool:
        """当前坐标是否有效"""
        with self._lock:
            return self._is_valid
    
    @property
    def alpha(self) -> float:
        """当前平滑系数"""
        with self._lock:
            return self._alpha


# ============================================================================
# 模拟 Observer（用于无摄像头环境测试）
# ============================================================================
class MockEmotionObserver:
    """
    模拟社交对象情绪观察器，用于测试 Translator 逻辑
    按顺序循环输出预设的情绪序列，模拟对方的情绪变化
    """
    
    def __init__(self):
        # 模拟对方情绪变化序列
        self._emotions = [
            "neutral", "neutral", "neutral",  # 对方平静
            "happy", "happy", "happy",         # 对方开心
            "angry", "angry", "angry", "angry", "angry", "angry", "angry",  # 对方愤怒（持续7秒触发危险预警）
            "surprise", "sad", "sad", "neutral"  # 对方情绪缓和
        ]
        self._index = 0
        self._running = False
    
    def start(self) -> bool:
        self._running = True
        print("[Mock] 模拟社交对象 Observer 已启动")
        return True
    
    def stop(self) -> None:
        self._running = False
        print("[Mock] 模拟社交对象 Observer 已停止")
    
    def get_current_state(self) -> str:
        emotion = self._emotions[self._index % len(self._emotions)]
        self._index += 1
        return emotion


# ============================================================================
# 模块测试入口
# ============================================================================
if __name__ == "__main__":
    """
    模块测试代码
    运行此脚本可以直接测试 VibeTranslator 的功能
    
    用法:
        python translator.py          # 使用真实摄像头
        python translator.py --mock   # 使用模拟模式（无需摄像头）
    
    功能说明:
        - 分析社交对象（对方）的情绪变化
        - 分类社交信号（危险/警示/积极/中性）
    """
    import sys
    
    print("=" * 60)
    print("Vibe-Lens 社交信号翻译器 测试程序")
    print("=" * 60)
    print("注意: 分析的是「社交对象（对方）」的情绪")
    
    # 检查是否使用模拟模式
    use_mock = "--mock" in sys.argv or "-m" in sys.argv
    
    if use_mock:
        print("模式: 模拟测试（无需摄像头）")
        mock_observer = MockEmotionObserver()
        translator = VibeTranslator(observer=mock_observer, auto_start_observer=False)
    else:
        print("模式: 真实摄像头")
        translator = VibeTranslator()
    
    print("按 Ctrl+C 退出测试\n")
    
    # 社交信号显示映射
    signal_display = {
        "danger": "🔴 危险区",
        "warning": "🟡 警示区",
        "positive": "🟢 安全区",
        "neutral": "⚪ 中性区"
    }
    
    try:
        # 启动翻译器
        if use_mock:
            mock_observer.start()
        
        if not translator.start():
            print("启动失败，请检查摄像头连接和依赖安装")
            print("提示: 使用 --mock 参数可在无摄像头环境下测试")
            sys.exit(1)
        
        print("翻译器已启动，开始分析对方情绪...")
        print("-" * 40)
        
        while True:
            # 每 2 秒输出一次简报
            summary = translator.get_vibe_summary()
            signal = translator.get_social_signal()
            alert_status = "⚠️ 危险预警" if translator.is_alert_active else "✓ 正常"
            
            print(f"\n[{datetime.now().strftime('%H:%M:%S')}]")
            print(f"  简报: {summary}")
            print(f"  信号: {signal_display.get(signal, signal)}")
            print(f"  状态: {alert_status}")
            
            time.sleep(2)
            
    except KeyboardInterrupt:
        print("\n\n收到中断信号，正在停止...")
    finally:
        translator.stop()
        if use_mock:
            mock_observer.stop()
        print("测试结束")
