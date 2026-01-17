"""
Vibe-Lens 注意力锚定引擎 (Physical Anchor Engine)
====================================================
基于计算神经科学原理，利用低阶物理显著性信号强制捕获自闭症儿童的共同注意。

核心原理：
- 显著性地图 (Saliency Map)：基于 Itti & Koch (1998) 视觉注意力模型
- 物理信号优先级：高对比度、高饱和度、突然运动的刺激优先捕获注意力
- 自闭症知觉偏好：几何图案、规律闪烁、清晰边界的刺激更易被接受

关键职责：
1. 社交事件「前置守门人」：在社交翻译之前强制捕获用户注意力
2. 感知层检测：订阅 Observer，检测社交对象进入视野
3. 物理信号触发：生成视觉/听觉锚点参数，发送 trigger 信号给 UI
4. 时间线对齐：hold_attention() 阻塞 Advisor，确保视线已转移

作者: Vibe-Lens Team
版本: 1.0.0
"""

import threading
import time
import logging
import math
from enum import Enum, auto
from dataclasses import dataclass, field
from typing import Optional, Callable, Dict, Any, List, Tuple, TYPE_CHECKING

if TYPE_CHECKING:
    from observer import EmotionObserver

# 配置日志
logger = logging.getLogger("PhysicalAnchor")


# ============================================================================
# 状态枚举与数据类
# ============================================================================

class AnchorState(Enum):
    """注意力锚定状态机"""
    IDLE = auto()           # 空闲：等待社交对象进入视野
    AROUSAL = auto()        # 唤醒：检测到人脸，发出物理信号
    HOLDING = auto()        # 保持：hold_attention 计时中，阻塞 Advisor
    COOLDOWN = auto()       # 冷却：防止连续触发


@dataclass
class VisualAnchorParams:
    """
    视觉锚点参数 - 符合自闭症知觉偏好
    
    基于显著性地图研究 (Itti & Koch, 1998)：
    - 高对比度边界能够在早期视觉皮层 (V1) 产生强烈的边缘检测响应
    - 高饱和度色块激活颜色对立通道 (红-绿, 蓝-黄)
    - 4-7Hz 闪烁频率位于 α 波段，能有效引发视觉皮层同步
    
    Attributes:
        geometry_type: 几何图案类型 ('circle', 'square', 'triangle', 'star')
        center_position: 锚点中心位置 (x, y)，相对于屏幕中心的偏移
        size: 锚点大小（像素）
        color_primary: 主色 (R, G, B)，高饱和度
        color_secondary: 辅色 (R, G, B)，用于边界对比
        flash_frequency_hz: 闪烁频率（Hz），建议 4-7Hz
        contrast_ratio: 对比度比值（建议 > 4.5:1）
        animation_duration_ms: 动画持续时间（毫秒）
    """
    geometry_type: str = "circle"
    center_position: Tuple[int, int] = (0, 0)  # 屏幕中心
    size: int = 150
    color_primary: Tuple[int, int, int] = (255, 200, 0)     # 高饱和度黄色
    color_secondary: Tuple[int, int, int] = (0, 50, 150)    # 深蓝色背景
    flash_frequency_hz: float = 5.0   # 5Hz 位于最佳 α 波段
    contrast_ratio: float = 7.0
    animation_duration_ms: int = 800
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式供 UI 使用"""
        return {
            "type": "visual_anchor",
            "geometry": self.geometry_type,
            "center": self.center_position,
            "size": self.size,
            "colors": {
                "primary": self.color_primary,
                "secondary": self.color_secondary
            },
            "flash_hz": self.flash_frequency_hz,
            "contrast": self.contrast_ratio,
            "duration_ms": self.animation_duration_ms
        }


@dataclass
class AuditoryAnchorParams:
    """
    听觉锚点参数 - 清脆、频率恒定、无社交含义
    
    设计原则：
    - 避免使用人声或具有社交含义的声音（如语言、笑声）
    - 使用纯音或简单合成音，频率恒定，易于预测
    - 短促清脆，不引发焦虑
    
    Attributes:
        tone_type: 音调类型 ('sine', 'square', 'bell', 'chime')
        frequency_hz: 基础频率（Hz），建议 800-1200Hz
        duration_ms: 持续时间（毫秒），建议 150-300ms
        volume: 音量 (0.0-1.0)
        attack_ms: 起音时间（毫秒）
        decay_ms: 衰减时间（毫秒）
        repeat_count: 重复次数
        repeat_interval_ms: 重复间隔（毫秒）
    """
    tone_type: str = "chime"
    frequency_hz: int = 1000
    duration_ms: int = 200
    volume: float = 0.7
    attack_ms: int = 10
    decay_ms: int = 100
    repeat_count: int = 2
    repeat_interval_ms: int = 150
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式供 UI/Audio 引擎使用"""
        return {
            "type": "auditory_anchor",
            "tone": self.tone_type,
            "frequency_hz": self.frequency_hz,
            "duration_ms": self.duration_ms,
            "volume": self.volume,
            "envelope": {
                "attack_ms": self.attack_ms,
                "decay_ms": self.decay_ms
            },
            "repeat": {
                "count": self.repeat_count,
                "interval_ms": self.repeat_interval_ms
            }
        }


@dataclass
class AnchorEvent:
    """
    锚定事件 - 发送给 UI 的触发信号
    
    Attributes:
        event_type: 事件类型 ('trigger_flash', 'hold_start', 'hold_end', 'cooldown')
        visual_params: 视觉锚点参数
        auditory_params: 听觉锚点参数
        hold_duration_ms: 注意力保持时间（毫秒）
        timestamp: 事件时间戳
    """
    event_type: str
    visual_params: Optional[VisualAnchorParams] = None
    auditory_params: Optional[AuditoryAnchorParams] = None
    hold_duration_ms: int = 0
    timestamp: float = field(default_factory=time.time)
    
    def to_dict(self) -> Dict[str, Any]:
        """转换为字典格式"""
        result = {
            "event": self.event_type,
            "timestamp": self.timestamp,
            "hold_ms": self.hold_duration_ms
        }
        if self.visual_params:
            result["visual"] = self.visual_params.to_dict()
        if self.auditory_params:
            result["auditory"] = self.auditory_params.to_dict()
        return result


# ============================================================================
# 物理锚点预设配置
# ============================================================================

# 视觉锚点预设（针对不同感官敏感度）
VISUAL_PRESETS: Dict[str, VisualAnchorParams] = {
    # 标准配置：适用于大多数儿童
    "standard": VisualAnchorParams(
        geometry_type="circle",
        size=150,
        color_primary=(255, 200, 0),      # 明亮黄色
        color_secondary=(0, 50, 150),      # 深蓝背景
        flash_frequency_hz=5.0,
        contrast_ratio=7.0,
        animation_duration_ms=800
    ),
    
    # 低敏感度配置：适用于视觉寻求型儿童
    "high_intensity": VisualAnchorParams(
        geometry_type="star",
        size=200,
        color_primary=(255, 50, 50),       # 鲜红色
        color_secondary=(255, 255, 255),   # 白色背景
        flash_frequency_hz=7.0,            # 更快闪烁
        contrast_ratio=10.0,
        animation_duration_ms=1000
    ),
    
    # 高敏感度配置：适用于视觉回避型儿童
    "low_intensity": VisualAnchorParams(
        geometry_type="circle",
        size=100,
        color_primary=(100, 180, 255),     # 柔和蓝色
        color_secondary=(240, 240, 240),   # 浅灰背景
        flash_frequency_hz=4.0,            # 更慢闪烁
        contrast_ratio=4.5,
        animation_duration_ms=600
    ),
    
    # 几何偏好配置：强调清晰边界
    "geometric": VisualAnchorParams(
        geometry_type="square",
        size=130,
        color_primary=(0, 255, 100),       # 绿色
        color_secondary=(50, 50, 50),      # 深灰背景
        flash_frequency_hz=5.5,
        contrast_ratio=8.0,
        animation_duration_ms=750
    )
}

# 听觉锚点预设
AUDITORY_PRESETS: Dict[str, AuditoryAnchorParams] = {
    # 标准配置：清脆的提示音
    "standard": AuditoryAnchorParams(
        tone_type="chime",
        frequency_hz=1000,
        duration_ms=200,
        volume=0.7,
        repeat_count=2,
        repeat_interval_ms=150
    ),
    
    # 柔和配置：适用于听觉敏感型儿童
    "gentle": AuditoryAnchorParams(
        tone_type="sine",
        frequency_hz=800,
        duration_ms=300,
        volume=0.4,
        attack_ms=30,
        decay_ms=200,
        repeat_count=1,
        repeat_interval_ms=0
    ),
    
    # 清晰配置：适用于需要更强提示的儿童
    "clear": AuditoryAnchorParams(
        tone_type="bell",
        frequency_hz=1200,
        duration_ms=150,
        volume=0.8,
        repeat_count=3,
        repeat_interval_ms=100
    ),
    
    # 静音配置：仅使用视觉锚点
    "muted": AuditoryAnchorParams(
        tone_type="none",
        frequency_hz=0,
        duration_ms=0,
        volume=0.0,
        repeat_count=0,
        repeat_interval_ms=0
    )
}


# ============================================================================
# PhysicalAnchor 核心类
# ============================================================================

class PhysicalAnchor:
    """
    物理注意力锚定引擎
    
    基于计算神经科学原理，在社交事件发生【前】利用低阶物理显著性信号
    强制捕获自闭症儿童的共同注意，作为所有社交翻译的「前置守门人」。
    
    工作原理：
    1. 订阅 Observer 的人脸检测信号
    2. 检测 is_face_detected 从 False → True（社交对象进入视野）
    3. 立即进入 Arousal 状态，发送 trigger_visual_flash() 信号给 UI
    4. 启动 hold_attention() 计时器 (500-800ms)，阻塞 Advisor 输出
    5. 计时结束后解除阻塞，允许社交翻译流程继续
    
    解耦设计：
    - 本模块仅负责"吸引注意力"，不关心对方身份
    - 通过标准 API 与 UI 通信，不直接操作界面元素
    - Advisor 通过 is_holding_attention 检查是否应暂停输出
    
    使用示例：
        >>> from observer import EmotionObserver
        >>> observer = EmotionObserver()
        >>> anchor = PhysicalAnchor(observer)
        >>> anchor.set_ui_callback(my_ui_trigger_function)
        >>> anchor.start()
        >>> # ... 运行期间自动检测人脸并触发锚定
        >>> anchor.stop()
    
    Attributes:
        HOLD_DURATION_MS: 注意力保持时间（毫秒），默认 650ms
        COOLDOWN_DURATION_MS: 冷却时间（毫秒），防止连续触发
        POLLING_INTERVAL_MS: 状态轮询间隔（毫秒）
    """
    
    # 注意力保持时间（500-800ms 区间，取中值）
    HOLD_DURATION_MS: int = 650
    
    # 冷却时间（防止连续触发）
    COOLDOWN_DURATION_MS: int = 2000
    
    # 轮询间隔
    POLLING_INTERVAL_MS: int = 50
    
    def __init__(
        self,
        observer: "EmotionObserver" = None,
        visual_preset: str = "standard",
        auditory_preset: str = "standard",
        hold_duration_ms: int = None
    ):
        """
        初始化物理锚定引擎
        
        Args:
            observer: EmotionObserver 实例，用于订阅人脸检测信号
            visual_preset: 视觉锚点预设名称 ('standard', 'high_intensity', 'low_intensity', 'geometric')
            auditory_preset: 听觉锚点预设名称 ('standard', 'gentle', 'clear', 'muted')
            hold_duration_ms: 自定义注意力保持时间（毫秒），若为 None 则使用默认值
        """
        self._observer = observer
        
        # 预设配置
        self._visual_params = VISUAL_PRESETS.get(visual_preset, VISUAL_PRESETS["standard"])
        self._auditory_params = AUDITORY_PRESETS.get(auditory_preset, AUDITORY_PRESETS["standard"])
        
        # 时间参数
        self._hold_duration_ms = hold_duration_ms or self.HOLD_DURATION_MS
        
        # 状态管理
        self._state: AnchorState = AnchorState.IDLE
        self._state_lock = threading.Lock()
        
        # 上一次检测到的人脸状态（用于边缘检测）
        self._last_face_detected: bool = False
        
        # hold_attention 计时
        self._hold_start_time: Optional[float] = None
        self._cooldown_start_time: Optional[float] = None
        
        # UI 回调函数
        self._ui_callback: Optional[Callable[[AnchorEvent], None]] = None
        
        # Advisor 阻塞标志
        self._is_holding: bool = False
        self._holding_lock = threading.Lock()
        
        # 线程控制
        self._running = False
        self._polling_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        # 事件历史（用于调试）
        self._event_history: List[AnchorEvent] = []
        self._history_lock = threading.Lock()
        self._max_history_size = 50
        
        logger.info(f"PhysicalAnchor 初始化完成 - 视觉预设: {visual_preset}, 听觉预设: {auditory_preset}")
    
    # ========================================================================
    # 公共 API
    # ========================================================================
    
    def set_observer(self, observer: "EmotionObserver") -> None:
        """
        设置或更新 Observer 实例
        
        允许在运行时动态关联 Observer。
        
        Args:
            observer: EmotionObserver 实例
        """
        self._observer = observer
        logger.info("已关联 EmotionObserver")
    
    def set_ui_callback(self, callback: Callable[[AnchorEvent], None]) -> None:
        """
        设置 UI 触发回调函数
        
        当需要触发视觉/听觉锚点时，将调用此回调。
        UI 层应实现此接口以响应 trigger_visual_flash 等事件。
        
        Args:
            callback: 回调函数，接收 AnchorEvent 参数
        
        Example:
            >>> def on_anchor_trigger(event: AnchorEvent):
            ...     if event.event_type == 'trigger_flash':
            ...         show_visual_overlay(event.visual_params)
            >>> anchor.set_ui_callback(on_anchor_trigger)
        """
        self._ui_callback = callback
        logger.info("已设置 UI 回调函数")
    
    def set_visual_preset(self, preset_name: str) -> bool:
        """
        切换视觉锚点预设
        
        Args:
            preset_name: 预设名称 ('standard', 'high_intensity', 'low_intensity', 'geometric')
        
        Returns:
            bool: 切换成功返回 True
        """
        if preset_name in VISUAL_PRESETS:
            self._visual_params = VISUAL_PRESETS[preset_name]
            logger.info(f"视觉预设已切换至: {preset_name}")
            return True
        logger.warning(f"未知的视觉预设: {preset_name}")
        return False
    
    def set_auditory_preset(self, preset_name: str) -> bool:
        """
        切换听觉锚点预设
        
        Args:
            preset_name: 预设名称 ('standard', 'gentle', 'clear', 'muted')
        
        Returns:
            bool: 切换成功返回 True
        """
        if preset_name in AUDITORY_PRESETS:
            self._auditory_params = AUDITORY_PRESETS[preset_name]
            logger.info(f"听觉预设已切换至: {preset_name}")
            return True
        logger.warning(f"未知的听觉预设: {preset_name}")
        return False
    
    def set_flash_frequency(self, frequency_hz: float) -> None:
        """
        调整闪烁频率
        
        用于适配不同感官敏感度的儿童。建议范围 4-7Hz。
        
        Args:
            frequency_hz: 闪烁频率（Hz）
        
        Warning:
            - 频率过高 (>10Hz) 可能引发光敏性癫痫风险
            - 频率过低 (<3Hz) 可能无法有效捕获注意力
        """
        if 3.0 <= frequency_hz <= 10.0:
            self._visual_params.flash_frequency_hz = frequency_hz
            logger.info(f"闪烁频率已调整至: {frequency_hz}Hz")
        else:
            logger.warning(f"闪烁频率 {frequency_hz}Hz 超出安全范围 (3-10Hz)")
    
    def set_hold_duration(self, duration_ms: int) -> None:
        """
        调整注意力保持时间
        
        Args:
            duration_ms: 持续时间（毫秒），建议 500-800ms
        """
        if 300 <= duration_ms <= 1500:
            self._hold_duration_ms = duration_ms
            logger.info(f"注意力保持时间已调整至: {duration_ms}ms")
        else:
            logger.warning(f"保持时间 {duration_ms}ms 超出建议范围 (300-1500ms)")
    
    @property
    def is_holding_attention(self) -> bool:
        """
        检查是否正在保持注意力（Advisor 应检查此属性）
        
        当此属性为 True 时，Advisor 应暂停输出文字建议，
        确保用户视线已成功转移至设备。
        
        Returns:
            bool: 正在保持注意力返回 True
        """
        with self._holding_lock:
            return self._is_holding
    
    @property
    def current_state(self) -> AnchorState:
        """获取当前状态"""
        with self._state_lock:
            return self._state
    
    def get_event_history(self) -> List[Dict]:
        """
        获取事件历史（用于调试）
        
        Returns:
            List[Dict]: 最近的锚定事件列表
        """
        with self._history_lock:
            return [e.to_dict() for e in self._event_history]
    
    # ========================================================================
    # 生命周期管理
    # ========================================================================
    
    def start(self) -> bool:
        """
        启动锚定引擎
        
        开始轮询 Observer 状态，检测社交对象进入视野。
        
        Returns:
            bool: 启动成功返回 True
        
        Raises:
            RuntimeError: 如果已在运行中
        """
        if self._running:
            logger.warning("PhysicalAnchor 已在运行中")
            raise RuntimeError("PhysicalAnchor 已在运行中，请先调用 stop()")
        
        if self._observer is None:
            logger.error("未设置 Observer，无法启动")
            return False
        
        logger.info("正在启动 PhysicalAnchor...")
        
        # 重置状态
        self._stop_event.clear()
        with self._state_lock:
            self._state = AnchorState.IDLE
        self._last_face_detected = False
        self._hold_start_time = None
        self._cooldown_start_time = None
        with self._holding_lock:
            self._is_holding = False
        
        # 启动轮询线程
        self._polling_thread = threading.Thread(
            target=self._polling_loop,
            name="AnchorPollingThread",
            daemon=True
        )
        self._polling_thread.start()
        
        self._running = True
        logger.info("PhysicalAnchor 启动成功")
        return True
    
    def stop(self) -> None:
        """
        停止锚定引擎并释放资源
        
        此方法是幂等的，可以多次调用。
        """
        if not self._running:
            logger.debug("PhysicalAnchor 未在运行，无需停止")
            return
        
        logger.info("正在停止 PhysicalAnchor...")
        
        # 发送停止信号
        self._stop_event.set()
        
        # 等待线程结束
        if self._polling_thread is not None and self._polling_thread.is_alive():
            self._polling_thread.join(timeout=2.0)
        
        # 清理状态
        self._polling_thread = None
        self._running = False
        with self._holding_lock:
            self._is_holding = False
        
        logger.info("PhysicalAnchor 已停止")
    
    # ========================================================================
    # 核心逻辑
    # ========================================================================
    
    def _polling_loop(self) -> None:
        """状态轮询主循环"""
        logger.info("锚定引擎轮询线程已启动")
        polling_interval = self.POLLING_INTERVAL_MS / 1000.0
        
        while not self._stop_event.is_set():
            try:
                self._process_state_machine()
            except Exception as e:
                logger.error(f"状态机处理异常: {e}")
            
            self._stop_event.wait(polling_interval)
        
        logger.info("锚定引擎轮询线程已停止")
    
    def _process_state_machine(self) -> None:
        """处理状态机转换"""
        current_time = time.time()
        
        with self._state_lock:
            state = self._state
        
        if state == AnchorState.IDLE:
            self._handle_idle_state()
        
        elif state == AnchorState.AROUSAL:
            self._handle_arousal_state()
        
        elif state == AnchorState.HOLDING:
            self._handle_holding_state(current_time)
        
        elif state == AnchorState.COOLDOWN:
            self._handle_cooldown_state(current_time)
    
    def _handle_idle_state(self) -> None:
        """
        处理 IDLE 状态
        
        检测社交对象进入视野（is_face_detected: False → True）
        """
        # 获取当前人脸检测状态
        face_detected = self._check_face_detected()
        
        # 边缘检测：从无人脸变为有人脸
        if face_detected and not self._last_face_detected:
            logger.info("🎯 检测到社交对象进入视野，触发注意力锚定")
            self._transition_to_arousal()
        
        # 更新上一次状态
        self._last_face_detected = face_detected
    
    def _handle_arousal_state(self) -> None:
        """
        处理 AROUSAL 状态
        
        发送 trigger_visual_flash 信号，然后进入 HOLDING 状态
        """
        # 生成并发送视觉/听觉锚点事件
        event = AnchorEvent(
            event_type="trigger_flash",
            visual_params=self._visual_params,
            auditory_params=self._auditory_params,
            hold_duration_ms=self._hold_duration_ms
        )
        
        self._emit_event(event)
        
        # 进入 HOLDING 状态
        self._transition_to_holding()
    
    def _handle_holding_state(self, current_time: float) -> None:
        """
        处理 HOLDING 状态
        
        在 hold_duration_ms 期间阻塞 Advisor 输出
        """
        if self._hold_start_time is None:
            return
        
        elapsed_ms = (current_time - self._hold_start_time) * 1000
        
        if elapsed_ms >= self._hold_duration_ms:
            logger.info(f"✅ 注意力保持完成 ({self._hold_duration_ms}ms)")
            
            # 发送 hold_end 事件
            event = AnchorEvent(
                event_type="hold_end",
                hold_duration_ms=int(elapsed_ms)
            )
            self._emit_event(event)
            
            # 进入 COOLDOWN 状态
            self._transition_to_cooldown()
    
    def _handle_cooldown_state(self, current_time: float) -> None:
        """
        处理 COOLDOWN 状态
        
        防止连续触发，冷却期间忽略新的人脸检测
        """
        if self._cooldown_start_time is None:
            return
        
        elapsed_ms = (current_time - self._cooldown_start_time) * 1000
        
        if elapsed_ms >= self.COOLDOWN_DURATION_MS:
            logger.debug("冷却期结束，恢复监听")
            self._transition_to_idle()
    
    # ========================================================================
    # 状态转换
    # ========================================================================
    
    def _transition_to_arousal(self) -> None:
        """转换到 AROUSAL 状态"""
        with self._state_lock:
            self._state = AnchorState.AROUSAL
        logger.debug("状态转换: IDLE → AROUSAL")
    
    def _transition_to_holding(self) -> None:
        """转换到 HOLDING 状态"""
        with self._state_lock:
            self._state = AnchorState.HOLDING
        
        # 设置阻塞标志
        with self._holding_lock:
            self._is_holding = True
        
        self._hold_start_time = time.time()
        
        # 发送 hold_start 事件
        event = AnchorEvent(
            event_type="hold_start",
            hold_duration_ms=self._hold_duration_ms
        )
        self._emit_event(event)
        
        logger.debug(f"状态转换: AROUSAL → HOLDING ({self._hold_duration_ms}ms)")
    
    def _transition_to_cooldown(self) -> None:
        """转换到 COOLDOWN 状态"""
        with self._state_lock:
            self._state = AnchorState.COOLDOWN
        
        # 解除阻塞标志
        with self._holding_lock:
            self._is_holding = False
        
        self._cooldown_start_time = time.time()
        
        # 发送 cooldown 事件
        event = AnchorEvent(event_type="cooldown")
        self._emit_event(event)
        
        logger.debug(f"状态转换: HOLDING → COOLDOWN ({self.COOLDOWN_DURATION_MS}ms)")
    
    def _transition_to_idle(self) -> None:
        """转换到 IDLE 状态"""
        with self._state_lock:
            self._state = AnchorState.IDLE
        
        # 重置计时器
        self._hold_start_time = None
        self._cooldown_start_time = None
        
        # 更新人脸状态基线
        self._last_face_detected = self._check_face_detected()
        
        logger.debug("状态转换: COOLDOWN → IDLE")
    
    # ========================================================================
    # 辅助方法
    # ========================================================================
    
    def _check_face_detected(self) -> bool:
        """检查是否检测到人脸"""
        if self._observer is None:
            return False
        
        try:
            target_state = self._observer.get_social_target_state()
            return target_state.is_locked and target_state.faces_count > 0
        except Exception as e:
            logger.debug(f"检查人脸状态失败: {e}")
            return False
    
    def _emit_event(self, event: AnchorEvent) -> None:
        """发送事件到 UI 回调和历史记录"""
        # 记录历史
        with self._history_lock:
            self._event_history.append(event)
            # 限制历史大小
            if len(self._event_history) > self._max_history_size:
                self._event_history.pop(0)
        
        # 调用 UI 回调
        if self._ui_callback:
            try:
                self._ui_callback(event)
            except Exception as e:
                logger.error(f"UI 回调执行失败: {e}")
        
        logger.debug(f"事件发送: {event.event_type}")
    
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
# 独立 API 函数（供 UI 直接调用）
# ============================================================================

def trigger_visual_flash(
    geometry: str = "circle",
    flash_hz: float = 5.0,
    duration_ms: int = 800,
    color: Tuple[int, int, int] = (255, 200, 0)
) -> Dict[str, Any]:
    """
    生成视觉闪烁参数（供 UI 直接调用）
    
    这是一个无状态的工具函数，返回 UI 需要渲染视觉锚点的参数。
    
    Args:
        geometry: 几何形状 ('circle', 'square', 'triangle', 'star')
        flash_hz: 闪烁频率 (Hz)，建议 4-7Hz
        duration_ms: 动画持续时间 (ms)
        color: RGB 颜色元组
    
    Returns:
        Dict: 包含 CSS 动画参数的字典
    
    Example:
        >>> params = trigger_visual_flash(geometry="star", flash_hz=6.0)
        >>> # UI 使用 params 渲染 Overlay 动画
    """
    period_ms = 1000 / flash_hz
    
    return {
        "geometry": geometry,
        "size_px": 150,
        "color": f"rgb({color[0]}, {color[1]}, {color[2]})",
        "animation": {
            "keyframes": "0%{opacity:1} 50%{opacity:0} 100%{opacity:1}",
            "duration_ms": period_ms,
            "iteration_count": int(duration_ms / period_ms),
            "timing_function": "ease-in-out"
        },
        "total_duration_ms": duration_ms
    }


def generate_anchor_css(flash_hz: float = 5.0, color: str = "#FFC800") -> str:
    """
    生成视觉锚点的 CSS 动画代码
    
    Args:
        flash_hz: 闪烁频率 (Hz)
        color: CSS 颜色值
    
    Returns:
        str: 可直接注入页面的 CSS 代码
    """
    period_ms = 1000 / flash_hz
    
    return f"""
    @keyframes anchor-flash {{
        0%, 100% {{ opacity: 1; transform: scale(1); }}
        50% {{ opacity: 0.3; transform: scale(1.1); }}
    }}
    
    .visual-anchor {{
        position: fixed;
        top: 50%;
        left: 50%;
        transform: translate(-50%, -50%);
        width: 150px;
        height: 150px;
        background: {color};
        border-radius: 50%;
        box-shadow: 0 0 60px {color}, 0 0 100px {color};
        animation: anchor-flash {period_ms}ms ease-in-out infinite;
        z-index: 9999;
        pointer-events: none;
    }}
    """


# ============================================================================
# 模块测试入口
# ============================================================================
if __name__ == "__main__":
    """
    模块测试代码
    运行此脚本可以直接测试 PhysicalAnchor 的功能
    
    用法:
        python anchor_engine.py          # 使用真实摄像头
        python anchor_engine.py --mock   # 使用模拟模式
    """
    import sys
    
    print("=" * 60)
    print("Vibe-Lens 注意力锚定引擎 测试程序")
    print("=" * 60)
    print("功能: 检测社交对象进入视野时触发视觉/听觉锚点")
    print("按 Ctrl+C 退出测试\n")
    
    # 检查是否使用模拟模式
    use_mock = "--mock" in sys.argv or "-m" in sys.argv
    
    # 模拟 UI 回调
    def mock_ui_callback(event: AnchorEvent):
        event_icons = {
            "trigger_flash": "⚡",
            "hold_start": "⏳",
            "hold_end": "✅",
            "cooldown": "❄️"
        }
        icon = event_icons.get(event.event_type, "📌")
        print(f"  [UI] {icon} {event.event_type.upper()}")
        
        if event.visual_params:
            print(f"       视觉: {event.visual_params.geometry_type} @ {event.visual_params.flash_frequency_hz}Hz")
        if event.auditory_params and event.auditory_params.tone_type != "none":
            print(f"       听觉: {event.auditory_params.tone_type} @ {event.auditory_params.frequency_hz}Hz")
    
    if use_mock:
        print("模式: 模拟测试（无需摄像头）")
        
        # 创建模拟 Observer
        class MockObserver:
            def __init__(self):
                self._face_detected = False
                self._counter = 0
            
            def get_social_target_state(self):
                # 每 3 秒切换一次人脸检测状态
                self._counter += 1
                if self._counter % 60 == 0:  # 50ms * 60 = 3s
                    self._face_detected = not self._face_detected
                    print(f"\n[Mock] 人脸检测状态: {'检测到' if self._face_detected else '未检测到'}")
                
                class MockState:
                    is_locked = False
                    faces_count = 0
                
                state = MockState()
                state.is_locked = self._face_detected
                state.faces_count = 1 if self._face_detected else 0
                return state
        
        mock_observer = MockObserver()
        anchor = PhysicalAnchor(observer=mock_observer, visual_preset="standard")
    else:
        print("模式: 真实摄像头")
        from observer import EmotionObserver
        
        observer = EmotionObserver()
        if not observer.start():
            print("摄像头启动失败！")
            print("提示: 使用 --mock 参数可在无摄像头环境下测试")
            sys.exit(1)
        
        anchor = PhysicalAnchor(observer=observer, visual_preset="standard")
    
    # 设置 UI 回调
    anchor.set_ui_callback(mock_ui_callback)
    
    try:
        anchor.start()
        print("锚定引擎已启动，等待社交对象进入视野...")
        print("-" * 40)
        
        # 状态显示映射
        state_display = {
            AnchorState.IDLE: "⚪ 空闲",
            AnchorState.AROUSAL: "🔴 唤醒",
            AnchorState.HOLDING: "🟡 保持",
            AnchorState.COOLDOWN: "🔵 冷却"
        }
        
        last_state = None
        while True:
            current_state = anchor.current_state
            is_holding = anchor.is_holding_attention
            
            if current_state != last_state:
                print(f"\n[状态] {state_display.get(current_state, str(current_state))}")
                if is_holding:
                    print("       ⚠️ Advisor 应暂停输出")
                last_state = current_state
            
            time.sleep(0.1)
            
    except KeyboardInterrupt:
        print("\n\n收到中断信号，正在停止...")
    finally:
        anchor.stop()
        if not use_mock:
            observer.stop()
        print("测试结束")
