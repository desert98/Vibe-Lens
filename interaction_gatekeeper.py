"""
Vibe-Lens 交互门控模块 (The Interaction Gatekeeper)
====================================================
用户与感知层的协议转换器 - 权限检测与引导界面

核心功能：
- 权限状态侦测：自动检测浏览器是否已获得摄像头访问权限
- 引导渲染：在 UI 显著位置生成交互卡片
- 契约化交互：通过状态标志位通知 Observer 模块何时开始抓取
- 15秒强制逻辑：开启摄像头后强制倒计时15秒，同步显示 BaselineCalibrator 运行状态

设计原则：
- 高内聚：模块逻辑封装在 interaction_gatekeeper.py 中
- 低耦合：与 app.py 逻辑解耦，仅通过接口函数通信
- 独立性：不直接操作 OpenCV 帧，仅通过状态标志位通信

作者: Vibe-Lens Team
版本: 1.0.0
"""

import streamlit as st
import time
import logging
from typing import Optional, Dict, Any
from enum import Enum

# 配置日志
logger = logging.getLogger("InteractionGatekeeper")


class PermissionStatus(Enum):
    """权限状态枚举"""
    UNKNOWN = "unknown"           # 未知状态（初始状态）
    DENIED = "denied"            # 权限被拒绝
    GRANTED = "granted"          # 权限已授予
    CALIBRATING = "calibrating"  # 正在校准中
    READY = "ready"              # 系统就绪


class InteractionGatekeeper:
    """
    交互门控器 - 用户与感知层的协议转换器
    
    负责检测摄像头权限状态，引导用户开启权限，并在权限开启后
    执行15秒强制校准流程，确保系统建立个体化基准线。
    
    使用示例：
        >>> gatekeeper = InteractionGatekeeper()
        >>> gatekeeper.init_interaction()
        >>> if gatekeeper.check_system_ready():
        ...     # 系统已就绪，可以开始使用
        ...     pass
    """
    
    # 强制校准时长（秒）
    FORCED_CALIBRATION_DURATION = 15
    
    # 状态标志位键名（在 session_state 中）
    STATUS_FLAG_KEY = "gatekeeper_system_ready"
    PERMISSION_STATUS_KEY = "gatekeeper_permission_status"
    CALIBRATION_START_TIME_KEY = "gatekeeper_calibration_start_time"
    
    def __init__(self):
        """初始化交互门控器"""
        # 初始化状态
        if self.PERMISSION_STATUS_KEY not in st.session_state:
            st.session_state[self.PERMISSION_STATUS_KEY] = PermissionStatus.UNKNOWN
        
        if self.STATUS_FLAG_KEY not in st.session_state:
            st.session_state[self.STATUS_FLAG_KEY] = False
        
        if self.CALIBRATION_START_TIME_KEY not in st.session_state:
            st.session_state[self.CALIBRATION_START_TIME_KEY] = None
        
        logger.info("InteractionGatekeeper 初始化完成")
    
    def init_interaction(self) -> None:
        """
        初始化引导界面
        
        在 UI 显著位置生成交互卡片，根据权限状态显示不同的引导内容。
        此方法应在主循环中持续调用以更新界面状态。
        """
        # 检测权限状态
        self._detect_permission_status()
        
        # 根据状态渲染不同的界面
        status = st.session_state.get(self.PERMISSION_STATUS_KEY, PermissionStatus.UNKNOWN)
        
        if status == PermissionStatus.UNKNOWN or status == PermissionStatus.DENIED:
            self._render_permission_request_card()
        elif status == PermissionStatus.GRANTED:
            self._render_calibration_progress_card()
        elif status == PermissionStatus.CALIBRATING:
            self._render_calibration_progress_card()
        elif status == PermissionStatus.READY:
            # 系统就绪，不显示引导卡片
            pass
    
    def _detect_permission_status(self) -> None:
        """
        检测摄像头权限状态
        
        通过检查 Observer 是否成功启动来判断权限状态。
        如果 Observer 已启动且正在运行，则认为权限已授予。
        """
        current_status = st.session_state.get(self.PERMISSION_STATUS_KEY, PermissionStatus.UNKNOWN)
        
        # 检查 Translator 和 Observer 状态
        try:
            if 'translator' in st.session_state and st.session_state.translator:
                translator = st.session_state.translator
                # 检查 Observer 是否已启动
                if hasattr(translator, '_observer') and translator._observer:
                    observer = translator._observer
                    if observer._running:
                        # Observer 正在运行，权限已授予
                        if current_status == PermissionStatus.UNKNOWN:
                            # 首次检测到权限授予，开始15秒强制校准
                            st.session_state[self.PERMISSION_STATUS_KEY] = PermissionStatus.GRANTED
                            st.session_state[self.CALIBRATION_START_TIME_KEY] = time.time()
                            logger.info("检测到摄像头权限已授予，开始15秒强制校准流程")
                        elif current_status == PermissionStatus.GRANTED:
                            # 检查是否应该进入校准状态
                            start_time = st.session_state.get(self.CALIBRATION_START_TIME_KEY)
                            if start_time:
                                elapsed = time.time() - start_time
                                if elapsed < self.FORCED_CALIBRATION_DURATION:
                                    # 仍在15秒强制校准期内
                                    st.session_state[self.PERMISSION_STATUS_KEY] = PermissionStatus.CALIBRATING
                                else:
                                    # 15秒已过，检查校准器状态
                                    if self._check_calibrator_ready():
                                        st.session_state[self.PERMISSION_STATUS_KEY] = PermissionStatus.READY
                                        st.session_state[self.STATUS_FLAG_KEY] = True
                                        logger.info("系统就绪，15秒强制校准完成")
                                    else:
                                        # 校准器未就绪，继续等待
                                        pass
                    else:
                        # Observer 未运行，权限可能被拒绝
                        if current_status not in [PermissionStatus.DENIED, PermissionStatus.UNKNOWN]:
                            st.session_state[self.PERMISSION_STATUS_KEY] = PermissionStatus.DENIED
                            st.session_state[self.STATUS_FLAG_KEY] = False
                            logger.warning("检测到摄像头权限可能被拒绝")
        except Exception as e:
            logger.debug(f"权限检测异常: {e}")
            if current_status != PermissionStatus.DENIED:
                st.session_state[self.PERMISSION_STATUS_KEY] = PermissionStatus.DENIED
    
    def _check_calibrator_ready(self) -> bool:
        """
        检查校准器是否已就绪
        
        Returns:
            bool: 校准器已就绪返回 True
        """
        try:
            if 'calibrator' in st.session_state and st.session_state.calibrator:
                calibrator = st.session_state.calibrator
                return calibrator.is_calibrated()
        except Exception:
            pass
        return False
    
    def _render_permission_request_card(self) -> None:
        """渲染权限请求卡片（未开启权限时）"""
        card_html = """
        <div style="
            position: fixed;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            z-index: 10000;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            border-radius: 24px;
            padding: 40px 50px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            max-width: 500px;
            text-align: center;
            color: white;
        ">
            <div style="font-size: 3rem; margin-bottom: 20px;">🔍</div>
            <h2 style="margin: 0 0 15px 0; font-size: 1.8rem; font-weight: 600;">
                发现社交噪音
            </h2>
            <p style="margin: 0 0 30px 0; font-size: 1.1rem; line-height: 1.6; opacity: 0.95;">
                请开启 Vibe-Lens 摄像头权限，为您找回消失的信号。
            </p>
            <button onclick="window.location.reload()" style="
                background: rgba(255,255,255,0.2);
                border: 2px solid rgba(255,255,255,0.5);
                border-radius: 12px;
                padding: 12px 32px;
                font-size: 1.1rem;
                font-weight: 600;
                color: white;
                cursor: pointer;
                transition: all 0.3s;
            " onmouseover="this.style.background='rgba(255,255,255,0.3)'" 
               onmouseout="this.style.background='rgba(255,255,255,0.2)'">
                🌟 激活数字感官
            </button>
        </div>
        """
        st.markdown(card_html, unsafe_allow_html=True)
    
    def _render_calibration_progress_card(self) -> None:
        """渲染校准进度卡片（正在建立个体基准时）"""
        # 计算进度
        start_time = st.session_state.get(self.CALIBRATION_START_TIME_KEY)
        if not start_time:
            return
        
        elapsed = time.time() - start_time
        remaining = max(0, self.FORCED_CALIBRATION_DURATION - elapsed)
        progress = min(100, (elapsed / self.FORCED_CALIBRATION_DURATION) * 100)
        
        # 获取校准器进度（如果可用）
        calibrator_progress = None
        calibrator_text = ""
        try:
            if 'calibrator' in st.session_state and st.session_state.calibrator:
                calibrator = st.session_state.calibrator
                if calibrator.is_calibrating():
                    cal_progress = calibrator.get_calibration_progress()
                    calibrator_progress = cal_progress.get('percent', 0)
                    calibrator_text = f"已采样 {cal_progress.get('current', 0)}/{cal_progress.get('total', 30)} 帧"
        except Exception:
            pass
        
        # 倒计时文本
        countdown_text = f"{int(remaining)} 秒" if remaining > 0 else "完成中..."
        
        card_html = f"""
        <div style="
            position: fixed;
            top: 50%;
            left: 50%;
            transform: translate(-50%, -50%);
            z-index: 10000;
            background: linear-gradient(135deg, #f093fb 0%, #f5576c 100%);
            border-radius: 24px;
            padding: 40px 50px;
            box-shadow: 0 20px 60px rgba(0,0,0,0.3);
            max-width: 500px;
            text-align: center;
            color: white;
        ">
            <div style="font-size: 3rem; margin-bottom: 20px;">⚙️</div>
            <h2 style="margin: 0 0 15px 0; font-size: 1.8rem; font-weight: 600;">
                正在建立个体基准...
            </h2>
            <p style="margin: 0 0 20px 0; font-size: 1.1rem; line-height: 1.6; opacity: 0.95;">
                正在读取您的个体特征底色。我们拒绝标准答案，正在为您生成专属的社交翻译基准...
            </p>
            
            <!-- 15秒倒计时进度条 -->
            <div style="margin: 20px 0;">
                <div style="
                    background: rgba(255,255,255,0.2);
                    border-radius: 12px;
                    height: 12px;
                    overflow: hidden;
                    margin-bottom: 10px;
                ">
                    <div style="
                        width: {progress}%;
                        height: 100%;
                        background: rgba(255,255,255,0.9);
                        transition: width 0.3s;
                        border-radius: 12px;
                    "></div>
                </div>
                <div style="font-size: 0.9rem; opacity: 0.9;">
                    倒计时: {countdown_text}
                </div>
            </div>
            
            <!-- 校准器进度（如果可用） -->
            {f'''
            <div style="margin-top: 20px; padding-top: 20px; border-top: 1px solid rgba(255,255,255,0.2);">
                <div style="font-size: 0.9rem; opacity: 0.9; margin-bottom: 8px;">
                    {calibrator_text}
                </div>
                <div style="
                    background: rgba(255,255,255,0.2);
                    border-radius: 8px;
                    height: 8px;
                    overflow: hidden;
                ">
                    <div style="
                        width: {calibrator_progress}%;
                        height: 100%;
                        background: rgba(255,255,255,0.7);
                        transition: width 0.3s;
                        border-radius: 8px;
                    "></div>
                </div>
            </div>
            ''' if calibrator_progress is not None else ''}
        </div>
        """
        st.markdown(card_html, unsafe_allow_html=True)
    
    def check_system_ready(self) -> bool:
        """
        检查系统是否就绪
        
        这是与 app.py 通信的主要接口函数。
        返回 True 表示系统已就绪，Observer 可以开始抓取帧。
        
        Returns:
            bool: 系统就绪返回 True，否则返回 False
        """
        status = st.session_state.get(self.PERMISSION_STATUS_KEY, PermissionStatus.UNKNOWN)
        return status == PermissionStatus.READY and st.session_state.get(self.STATUS_FLAG_KEY, False)
    
    def is_calibrated(self) -> bool:
        """
        返回布尔值，告知 Advisor 模块基准校准是否完成
        
        此方法供 Advisor 模块调用，用于判断是否可以开始生成建议。
        
        Returns:
            bool: 校准完成返回 True，否则返回 False
        """
        return self.check_system_ready()
    
    def get_status(self) -> Dict[str, Any]:
        """
        获取当前状态信息（用于调试）
        
        Returns:
            Dict[str, Any]: 状态信息字典
        """
        status = st.session_state.get(self.PERMISSION_STATUS_KEY, PermissionStatus.UNKNOWN)
        start_time = st.session_state.get(self.CALIBRATION_START_TIME_KEY)
        
        elapsed = 0
        remaining = 0
        if start_time:
            elapsed = time.time() - start_time
            remaining = max(0, self.FORCED_CALIBRATION_DURATION - elapsed)
        
        return {
            "permission_status": status.value,
            "system_ready": st.session_state.get(self.STATUS_FLAG_KEY, False),
            "calibration_elapsed": elapsed,
            "calibration_remaining": remaining,
            "calibrator_ready": self._check_calibrator_ready()
        }


# ============================================================================
# 便捷函数（供 app.py 调用）
# ============================================================================

def get_gatekeeper() -> InteractionGatekeeper:
    """
    获取单例 InteractionGatekeeper 实例
    
    使用 st.session_state 确保在整个会话中只创建一次。
    
    Returns:
        InteractionGatekeeper: 门控器实例
    """
    if 'gatekeeper' not in st.session_state:
        st.session_state.gatekeeper = InteractionGatekeeper()
    return st.session_state.gatekeeper


def check_system_ready() -> bool:
    """
    检查系统是否就绪（便捷函数）
    
    这是 app.py 调用的主要接口函数。
    
    Returns:
        bool: 系统就绪返回 True
    """
    gatekeeper = get_gatekeeper()
    return gatekeeper.check_system_ready()
