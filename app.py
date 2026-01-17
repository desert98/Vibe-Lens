"""
Vibe-Lens UI 交互层 (The Interface) v3.0
==========================================
面向自闭症用户的社交辅助界面，极简、高对比度设计。

核心定位：
- 识别社交对象（他人）的情绪，为用户提供社交行动指导
- 巨型 Emoji 代表"社交对象的当前情绪面具"
- 背景色表示"社交氛围的安全等级"(绿/黄/红)

重构说明：
- 使用主线程轮询模式，彻底解决 ScriptRunContext 线程冲突
- 使用 st.empty() 占位符实现无刷新更新
- 优化 CSS Flexbox 布局确保 Emoji 绝对居中
- 集成 Translator 社交信号分类系统

作者: Vibe-Lens Team
版本: 3.0.0
"""

import streamlit as st
import time
import cv2
import numpy as np
import pandas as pd
from typing import Optional, Dict, List

# 导入后端模块（仅作为数据生产者）
from translator import VibeTranslator, BaselineCalibrator
from advisor import VibeAdvisor
from voice_engine import AutoVoiceBroadcaster
from scenario_hub import ScenarioHub
from anchor_engine import PhysicalAnchor, AnchorEvent
from video_gateway import VideoProcessor

# ============================================================================
# 页面配置（必须在最前面，只能调用一次）
# ============================================================================
st.set_page_config(
    page_title="Vibe-Lens",
    page_icon="🌈",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ============================================================================
# 社交安全等级配色
# ============================================================================
SAFETY_ZONE_COLORS: Dict[str, Dict] = {
    # 绿色系 - 社交安全区（对方情绪积极）
    "safe": {
        "bg": "#2E7D32",
        "text": "#FFFFFF",
        "zone_label": "社交安全区"
    },
    # 黄色系 - 社交警示区（对方可能疲劳/分心）
    "warning": {
        "bg": "#F9A825",
        "text": "#333333",
        "zone_label": "社交警示区"
    },
    # 红色系 - 社交危险区（对方显示负面情绪）
    "danger": {
        "bg": "#C62828",
        "text": "#FFFFFF",
        "zone_label": "社交危险区"
    },
    # 中性 - 默认状态
    "neutral": {
        "bg": "#37474F",
        "text": "#FFFFFF",
        "zone_label": "正常交流区"
    }
}

# ============================================================================
# 情绪配置映射（社交对象视角）
# ============================================================================
EMOTION_CONFIG: Dict[str, Dict] = {
    "happy": {
        "emoji": "😊",
        "zone": "safe",
        "label": "对方开心",
        "tip": "对方心情不错，可以继续交流"
    },
    "angry": {
        "emoji": "😡",
        "zone": "danger",
        "label": "对方生气",
        "tip": "对方可能不开心，建议暂停或道歉"
    },
    "fear": {
        "emoji": "😨",
        "zone": "danger",
        "label": "对方紧张",
        "tip": "对方有些紧张，轻声说话保持距离"
    },
    "sad": {
        "emoji": "😢",
        "zone": "warning",
        "label": "对方难过",
        "tip": "对方情绪低落，安静陪伴即可"
    },
    "surprise": {
        "emoji": "😲",
        "zone": "safe",
        "label": "对方惊讶",
        "tip": "对方很惊讶，等待对方回应"
    },
    "disgust": {
        "emoji": "🤢",
        "zone": "danger",
        "label": "对方不适",
        "tip": "对方不太舒服，暂停当前交流"
    },
    "neutral": {
        "emoji": "😐",
        "zone": "neutral",
        "label": "对方平静",
        "tip": "对方表情平静，自然交流即可"
    }
}

# ============================================================================
# 全局 CSS 样式（静态部分，只注入一次）
# ============================================================================
STATIC_CSS = """
<style>
    /* ===== 隐藏 Streamlit 默认装饰 ===== */
    #MainMenu {visibility: hidden !important;}
    footer {visibility: hidden !important;}
    .stDeployButton {display: none !important;}
    
    /* ===== 侧边栏切换按钮样式 ===== */
    [data-testid="collapsedControl"] {
        display: flex !important;
        visibility: visible !important;
        position: fixed !important;
        top: 12px !important;
        left: 12px !important;
        z-index: 999999 !important;
        background: rgba(255, 255, 255, 0.95) !important;
        border-radius: 8px !important;
        padding: 8px !important;
        box-shadow: 0 2px 10px rgba(0,0,0,0.2) !important;
        cursor: pointer !important;
    }
    
    [data-testid="collapsedControl"]:hover {
        background: #ffffff !important;
        box-shadow: 0 4px 15px rgba(0,0,0,0.3) !important;
    }
    
    [data-testid="collapsedControl"] svg {
        width: 24px !important;
        height: 24px !important;
        color: #333 !important;
    }
    
    /* ===== 强制主区域居中 (Streamlit 2026+) ===== */
    [data-testid="stMain"] {
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
    }
    
    [data-testid="stMainBlockContainer"] {
        display: flex !important;
        flex-direction: column !important;
        align-items: center !important;
        justify-content: center !important;
        width: 100% !important;
        max-width: 100% !important;
        padding: 0 !important;
    }
    
    /* ===== 主容器全屏布局 ===== */
    .main .block-container {
        padding: 0 !important;
        max-width: 100% !important;
    }
    
    /* ===== 情绪展示主容器 - 绝对居中 ===== */
    .main-container {
        display: flex;
        flex-direction: column;
        align-items: center;
        justify-content: center;
        min-height: 100vh;
        width: 100%;
        text-align: center;
        padding: 20px;
        box-sizing: border-box;
        position: relative;
    }
    
    /* ===== 巨型 Emoji ===== */
    .giant-emoji {
        font-size: 250px;
        line-height: 1;
        animation: pulse 2s ease-in-out infinite;
        filter: drop-shadow(0 15px 40px rgba(0,0,0,0.3));
        margin: 0;
        padding: 0;
        /* 情绪切换渐变动画 */
        transition: transform 0.5s ease-out, opacity 0.3s ease-in-out;
    }
    
    /* Emoji 切换时的淡入效果 */
    .giant-emoji.emotion-transition {
        animation: emoji-fade-in 0.5s ease-out;
    }
    
    @keyframes emoji-fade-in {
        0% { 
            opacity: 0.3; 
            transform: scale(0.85) translateY(10px); 
        }
        50% {
            opacity: 0.8;
            transform: scale(1.05);
        }
        100% { 
            opacity: 1; 
            transform: scale(1) translateY(0); 
        }
    }
    
    /* ===== 呼吸缩放动画 ===== */
    @keyframes pulse {
        0%, 100% { transform: scale(1); }
        50% { transform: scale(1.1); }
    }
    
    /* ===== 情绪标签 ===== */
    .emotion-label {
        font-size: clamp(1.8rem, 4vw, 3.5rem);
        font-weight: bold;
        margin-top: 1rem;
        text-shadow: 2px 2px 8px rgba(0,0,0,0.3);
        letter-spacing: 0.1em;
        /* 情绪切换渐变 */
        transition: color 0.5s ease, transform 0.3s ease;
    }
    
    /* 情绪标签切换动画 */
    .emotion-label.label-transition {
        animation: label-slide-in 0.4s ease-out;
    }
    
    @keyframes label-slide-in {
        0% { 
            opacity: 0; 
            transform: translateY(15px); 
        }
        100% { 
            opacity: 1; 
            transform: translateY(0); 
        }
    }
    
    /* ===== 社交安全等级指示器 ===== */
    .zone-indicator {
        font-size: clamp(1rem, 2vw, 1.5rem);
        font-weight: 600;
        padding: 8px 24px;
        border-radius: 20px;
        background: rgba(255,255,255,0.2);
        backdrop-filter: blur(10px);
        margin-bottom: 1rem;
        letter-spacing: 0.15em;
        text-transform: uppercase;
        border: 2px solid rgba(255,255,255,0.3);
        /* 区域切换渐变 */
        transition: background 0.5s ease, border-color 0.5s ease, transform 0.3s ease;
    }
    
    /* 区域指示器切换动画 */
    .zone-indicator.zone-transition {
        animation: zone-pulse 0.6s ease-out;
    }
    
    @keyframes zone-pulse {
        0% { 
            transform: scale(0.95); 
            opacity: 0.7; 
        }
        50% {
            transform: scale(1.05);
            opacity: 1;
        }
        100% { 
            transform: scale(1); 
            opacity: 1;
        }
    }
    
    /* ===== 智脑计算状态指示器 ===== */
    .ai-computing-indicator {
        display: flex;
        align-items: center;
        justify-content: center;
        gap: 12px;
        padding: 12px 24px;
        background: linear-gradient(135deg, rgba(33,150,243,0.3) 0%, rgba(156,39,176,0.3) 100%);
        border-radius: 30px;
        margin: 1rem auto;
        max-width: 300px;
        border: 2px solid rgba(255,255,255,0.4);
        backdrop-filter: blur(8px);
        animation: ai-glow 1.5s ease-in-out infinite;
    }
    
    .ai-computing-indicator .ai-icon {
        font-size: 1.5rem;
        animation: ai-spin 2s linear infinite;
    }
    
    .ai-computing-indicator .ai-text {
        font-size: 1rem;
        font-weight: 600;
        color: #fff;
        text-shadow: 0 2px 4px rgba(0,0,0,0.3);
    }
    
    .ai-computing-dots {
        display: inline-flex;
        gap: 3px;
    }
    
    .ai-computing-dots span {
        width: 6px;
        height: 6px;
        background: #fff;
        border-radius: 50%;
        animation: ai-dot-bounce 1.4s ease-in-out infinite;
    }
    
    .ai-computing-dots span:nth-child(1) { animation-delay: 0s; }
    .ai-computing-dots span:nth-child(2) { animation-delay: 0.2s; }
    .ai-computing-dots span:nth-child(3) { animation-delay: 0.4s; }
    
    @keyframes ai-glow {
        0%, 100% { 
            box-shadow: 0 0 20px rgba(33,150,243,0.4), 0 0 40px rgba(156,39,176,0.2); 
        }
        50% { 
            box-shadow: 0 0 30px rgba(33,150,243,0.6), 0 0 60px rgba(156,39,176,0.4); 
        }
    }
    
    @keyframes ai-spin {
        0% { transform: rotate(0deg); }
        100% { transform: rotate(360deg); }
    }
    
    @keyframes ai-dot-bounce {
        0%, 80%, 100% { 
            transform: scale(0.6); 
            opacity: 0.5; 
        }
        40% { 
            transform: scale(1); 
            opacity: 1; 
        }
    }
    
    /* ===== 持续时间进度条 ===== */
    .duration-bar-container {
        width: 50%;
        max-width: 400px;
        min-width: 200px;
        margin: 2rem auto 0.5rem;
        background: rgba(255,255,255,0.25);
        border-radius: 25px;
        padding: 6px;
        box-shadow: inset 0 2px 8px rgba(0,0,0,0.2);
    }
    
    .duration-bar-fill {
        height: 24px;
        background: linear-gradient(90deg, #4CAF50, #8BC34A);
        border-radius: 20px;
        transition: width 0.3s ease;
        box-shadow: 0 2px 10px rgba(76,175,80,0.5);
    }
    
    .duration-text {
        font-size: 1.2rem;
        text-align: center;
        margin-top: 0.5rem;
        opacity: 0.9;
    }
    
    /* ===== 社交建议气泡 ===== */
    .speech-bubble {
        position: relative;
        background: linear-gradient(135deg, #FFFFFF 0%, #F5F5F5 100%);
        border-radius: 24px;
        padding: 25px 35px;
        margin: 1.5rem auto 0;
        max-width: 480px;
        box-shadow: 0 10px 40px rgba(0,0,0,0.3);
        font-size: 1.3rem;
        color: #333;
        line-height: 1.7;
        animation: bubble-pop 0.4s ease-out;
        z-index: 100;
        /* 确保气泡在视口内可见 */
        margin-top: 1.5rem;
        margin-bottom: 1rem;
    }
    
    .speech-bubble::before {
        content: "💡";
        position: absolute;
        top: -20px;
        left: 25px;
        font-size: 1.8rem;
    }
    
    @keyframes bubble-pop {
        0% { opacity: 0; transform: translateY(20px) scale(0.9); }
        100% { opacity: 1; transform: translateY(0) scale(1); }
    }
    
    /* ===== 侧边栏样式 ===== */
    [data-testid="stSidebar"] {
        background: linear-gradient(180deg, #1a1a2e 0%, #16213e 100%);
    }
    
    [data-testid="stSidebar"] .stMarkdown {
        color: #e0e0e0;
    }
    
    /* ===== 状态指示器 ===== */
    .status-indicator {
        display: inline-block;
        width: 12px;
        height: 12px;
        border-radius: 50%;
        margin-right: 10px;
        vertical-align: middle;
    }
    
    .status-active {
        background-color: #4CAF50;
        box-shadow: 0 0 10px #4CAF50;
        animation: pulse-green 2s infinite;
    }
    
    .status-alert {
        background-color: #FF5722;
        box-shadow: 0 0 15px #FF5722;
        animation: pulse-red 0.8s infinite;
    }
    
    @keyframes pulse-green {
        0%, 100% { opacity: 1; box-shadow: 0 0 10px #4CAF50; }
        50% { opacity: 0.6; box-shadow: 0 0 5px #4CAF50; }
    }
    
    @keyframes pulse-red {
        0%, 100% { opacity: 1; box-shadow: 0 0 20px #FF5722; }
        50% { opacity: 0.8; box-shadow: 0 0 10px #FF5722; }
    }
    
    /* ===== 信息卡片 ===== */
    .info-card {
        padding: 15px;
        background: rgba(255,255,255,0.08);
        border-radius: 12px;
        margin: 10px 0;
        border: 1px solid rgba(255,255,255,0.1);
    }
    
    /* ===== 视觉锚点动画 (PhysicalAnchor) ===== */
    .anchor-overlay {
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: rgba(0, 0, 0, 0.5);
        display: flex;
        align-items: center;
        justify-content: center;
        z-index: 9999;
        pointer-events: none;
    }
    
    .anchor-shape {
        width: 200px;
        height: 200px;
        background: radial-gradient(circle, #FFD700 0%, #FFA500 50%, #FF6B00 100%);
        border-radius: 50%;
        box-shadow: 
            0 0 60px #FFD700, 
            0 0 120px #FFA500, 
            0 0 180px #FF6B00,
            inset 0 0 60px rgba(255,255,255,0.5);
        animation: anchor-flash 180ms ease-in-out infinite, anchor-pulse 600ms ease-in-out infinite;
    }
    
    @keyframes anchor-flash {
        0%, 100% { opacity: 1; }
        50% { opacity: 0.4; }
    }
    
    @keyframes anchor-pulse {
        0%, 100% { transform: scale(1); }
        50% { transform: scale(1.2); }
    }
</style>
"""


def get_dynamic_css(social_signal: str) -> str:
    """
    根据社交信号生成动态 CSS（背景色和文字颜色）
    
    基于 Translator 返回的社交信号设置安全等级背景色：
    - 'positive' -> 绿色安全区
    - 'warning' -> 黄色警示区  
    - 'danger' -> 红色危险区
    - 'neutral' -> 灰蓝色中性区
    
    Args:
        social_signal: 社交信号 ('danger'|'warning'|'positive'|'neutral')
    
    Returns:
        str: CSS 样式字符串
    """
    # 信号到安全等级的映射
    signal_to_zone = {
        'positive': 'safe',
        'warning': 'warning',
        'danger': 'danger',
        'neutral': 'neutral'
    }
    
    zone = signal_to_zone.get(social_signal, 'neutral')
    zone_config = SAFETY_ZONE_COLORS.get(zone, SAFETY_ZONE_COLORS['neutral'])
    
    bg_color = zone_config['bg']
    text_color = zone_config['text']
    
    return f"""
    <style>
        .stApp {{
            background-color: {bg_color} !important;
            transition: background-color 0.5s ease;
        }}
        .emotion-label, .duration-text, .zone-indicator {{
            color: {text_color};
        }}
    </style>
    """


# ============================================================================
# 单例 Translator 管理
# ============================================================================
# 全局锁，防止并发创建
import threading
_translator_lock = threading.Lock()


def get_translator() -> VibeTranslator:
    """
    获取单例 VibeTranslator 实例
    
    使用 st.session_state 确保在整个会话中只创建一次。
    Translator 仅作为数据生产者，不在其线程中调用任何 st.* 函数。
    
    Returns:
        VibeTranslator: 已启动的翻译器实例
    """
    with _translator_lock:
        # 修复：检查 key 存在且值不为 None，并使用锁防止并发创建
        if 'translator' not in st.session_state or st.session_state.translator is None:
            translator = VibeTranslator()
            if translator.start():
                st.session_state.translator = translator
                st.session_state.translator_started = True
            else:
                st.session_state.translator = translator
                st.session_state.translator_started = False
        return st.session_state.translator


def is_translator_running() -> bool:
    """检查 Translator 是否正常运行"""
    return st.session_state.get('translator_started', False)


def stop_translator() -> None:
    """
    停止 Translator 和相关模块
    
    在切换到视频模式时调用，释放摄像头资源。
    """
    import logging
    logger = logging.getLogger(__name__)
    
    # 停止 Translator
    if 'translator' in st.session_state and st.session_state.translator:
        try:
            translator = st.session_state.translator
            # 先停止内部的 observer
            if hasattr(translator, '_observer') and translator._observer:
                try:
                    translator._observer.stop()
                    logger.info("已停止 Observer")
                except Exception as e:
                    logger.warning(f"停止 Observer 失败: {e}")
            # 再停止 translator 本身
            translator.stop()
            logger.info("已停止 Translator")
        except Exception as e:
            logger.warning(f"停止 Translator 失败: {e}")
        finally:
            st.session_state.translator_started = False
            # 清除引用
            st.session_state.translator = None
    
    # 停止 ScenarioHub
    if 'scenario_hub' in st.session_state and st.session_state.scenario_hub:
        try:
            st.session_state.scenario_hub.stop()
        except Exception:
            pass
        st.session_state.scenario_hub = None
    
    # 停止 Anchor Engine
    if 'anchor_engine' in st.session_state and st.session_state.anchor_engine:
        try:
            st.session_state.anchor_engine.stop()
        except Exception:
            pass
        st.session_state.anchor_engine = None
    
    # 停止 Advisor
    if 'advisor' in st.session_state and st.session_state.advisor:
        try:
            st.session_state.advisor.stop()
        except Exception:
            pass
        st.session_state.advisor = None
    
    # 停止 Voice Broadcaster
    if 'voice_broadcaster' in st.session_state and st.session_state.voice_broadcaster:
        try:
            st.session_state.voice_broadcaster.stop()
        except Exception:
            pass
        st.session_state.voice_broadcaster = None


def get_scenario_hub(translator: VibeTranslator) -> ScenarioHub:
    """
    获取单例 ScenarioHub 实例
    
    使用 st.session_state 确保在整个会话中只创建一次。
    ScenarioHub 负责场景识别，为 Advisor 提供上下文信息。
    
    Args:
        translator: VibeTranslator 实例（用于获取 Observer）
    
    Returns:
        ScenarioHub: 已启动的场景识别器实例
    """
    if 'scenario_hub' not in st.session_state:
        # 获取命令行参数中的模拟场景（如果有）
        import sys
        simulated_scene = None
        for arg in sys.argv:
            if arg.startswith('--simulate-scene='):
                simulated_scene = arg.split('=')[1]
            elif arg.startswith('--scene-override='):
                simulated_scene = arg.split('=')[1]
        
        hub = ScenarioHub(
            detection_interval=5.0,
            force_fallback=True,  # 默认使用降级方案，避免加载重模型
            simulated_scene=simulated_scene
        )
        
        # 关联 Observer
        try:
            hub.set_observer(translator._observer)
        except Exception:
            pass
        
        hub.start()
        st.session_state.scenario_hub = hub
    return st.session_state.scenario_hub


def get_advisor(translator: VibeTranslator, scenario_hub: ScenarioHub = None) -> VibeAdvisor:
    """
    获取单例 VibeAdvisor 实例
    
    使用 st.session_state 确保在整个会话中只创建一次。
    Advisor 仅作为 AI 建议生产者，异步处理不阻塞 UI。
    
    Args:
        translator: VibeTranslator 实例
        scenario_hub: ScenarioHub 实例（可选），用于场景感知
    
    Returns:
        VibeAdvisor: 已启动的 Advisor 实例
    """
    if 'advisor' not in st.session_state:
        advisor = VibeAdvisor(translator, scenario_hub=scenario_hub)
        advisor.start()
        st.session_state.advisor = advisor
    return st.session_state.advisor


def get_voice_broadcaster(advisor: VibeAdvisor) -> AutoVoiceBroadcaster:
    """
    获取单例 AutoVoiceBroadcaster 实例
    
    自动监听 Advisor 的建议更新并触发语音播报。
    
    Args:
        advisor: VibeAdvisor 实例
    
    Returns:
        AutoVoiceBroadcaster: 已启动的播报器实例
    """
    if 'voice_broadcaster' not in st.session_state:
        broadcaster = AutoVoiceBroadcaster(advisor)
        broadcaster.start()
        st.session_state.voice_broadcaster = broadcaster
    return st.session_state.voice_broadcaster


def get_anchor_engine(observer) -> PhysicalAnchor:
    """
    获取单例 PhysicalAnchor 实例
    
    使用 st.session_state 确保在整个会话中只创建一次。
    PhysicalAnchor 负责在社交对象进入视野时触发视觉锚点，
    强制捕获用户注意力。
    
    Args:
        observer: EmotionObserver 实例
    
    Returns:
        PhysicalAnchor: 已启动的锚定引擎实例
    """
    if 'anchor_engine' not in st.session_state:
        anchor = PhysicalAnchor(
            observer=observer,
            visual_preset="standard",
            auditory_preset="standard"
        )
        anchor.start()
        st.session_state.anchor_engine = anchor
        st.session_state.anchor_visible = False
    return st.session_state.anchor_engine


def get_calibrator() -> BaselineCalibrator:
    """
    获取单例 BaselineCalibrator 实例
    
    用于建立个体化情绪基准线，输出差分向量。
    
    Returns:
        BaselineCalibrator: 校准器实例
    """
    if 'calibrator' not in st.session_state:
        st.session_state.calibrator = BaselineCalibrator(
            calibration_frames=30,
            auto_recalibrate=False
        )
    return st.session_state.calibrator


def get_video_processor() -> Optional[VideoProcessor]:
    """
    获取 VideoProcessor 实例
    
    仅在视频模式下创建和返回。
    
    Returns:
        Optional[VideoProcessor]: 视频处理器实例，未初始化时返回 None
    """
    return st.session_state.get('video_processor', None)


def create_video_processor(uploaded_file) -> Optional[VideoProcessor]:
    """
    创建并初始化 VideoProcessor
    
    Args:
        uploaded_file: Streamlit 上传的文件对象
    
    Returns:
        Optional[VideoProcessor]: 初始化成功的处理器，失败返回 None
    """
    import logging
    logger = logging.getLogger(__name__)
    
    # 清理旧的处理器
    if 'video_processor' in st.session_state and st.session_state.video_processor:
        try:
            st.session_state.video_processor.stop()
        except Exception as e:
            logger.warning(f"停止旧处理器失败: {e}")
    
    try:
        # 云端环境使用更快的分析频率和较慢的播放速度
        import os
        is_cloud = os.environ.get('MODELSCOPE_ENVIRONMENT') or os.environ.get('SPACE_ID')
        
        # 云端: 分析间隔 300ms, 播放速度 0.7x
        # 本地: 分析间隔 500ms, 播放速度 1.0x
        analysis_interval = 300 if is_cloud else 500
        playback_speed = 0.7 if is_cloud else 1.0
        
        processor = VideoProcessor(
            analysis_interval_ms=analysis_interval,
            confidence_threshold=0.5,  # 降低置信度阈值，更容易检测
            playback_speed=playback_speed
        )
        
        if is_cloud:
            logger.info(f"云端模式: 分析间隔={analysis_interval}ms, 播放速度={playback_speed}x")
        
        logger.info(f"正在加载视频: {uploaded_file.name}, 大小: {uploaded_file.size / 1024 / 1024:.2f} MB")
        
        if processor.load_video(uploaded_file):
            st.session_state.video_processor = processor
            st.session_state.video_load_error = None
            return processor
        else:
            error_msg = "视频加载失败，请检查文件格式是否支持"
            st.session_state.video_load_error = error_msg
            logger.error(error_msg)
            return None
            
    except Exception as e:
        error_msg = f"视频处理器初始化失败: {str(e)}"
        st.session_state.video_load_error = error_msg
        logger.error(error_msg)
        import traceback
        logger.error(traceback.format_exc())
        return None


def get_video_frame(processor: VideoProcessor) -> Optional[np.ndarray]:
    """
    从 VideoProcessor 获取当前视频帧
    
    Args:
        processor: VideoProcessor 实例
    
    Returns:
        Optional[np.ndarray]: 视频帧（RGB格式，已缩放）或 None
    """
    try:
        if processor._current_frame is not None:
            with processor._frame_lock:
                frame = processor._current_frame.copy()
            # BGR 转 RGB
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            # 缩小预览尺寸
            h, w = frame_rgb.shape[:2]
            new_w = 280
            new_h = int(h * new_w / w)
            return cv2.resize(frame_rgb, (new_w, new_h))
    except Exception:
        pass
    return None


def build_emotion_trajectory_chart(trajectory: List[Dict]) -> Optional[object]:
    """
    构建情绪轨迹可视化图表
    
    使用 Plotly 绘制 7 种基本情绪的变化曲线。
    
    Args:
        trajectory: 情绪轨迹数据列表
    
    Returns:
        Plotly Figure 对象，数据不足时返回 None
    """
    if not trajectory or len(trajectory) < 2:
        return None
    
    try:
        import plotly.graph_objects as go
        from plotly.subplots import make_subplots
        
        # 情绪配色和中文名称
        emotion_config = {
            'happy': {'color': '#4CAF50', 'name': '开心'},
            'sad': {'color': '#2196F3', 'name': '难过'},
            'angry': {'color': '#F44336', 'name': '愤怒'},
            'fear': {'color': '#9C27B0', 'name': '恐惧'},
            'surprise': {'color': '#FF9800', 'name': '惊讶'},
            'disgust': {'color': '#795548', 'name': '厌恶'},
            'neutral': {'color': '#607D8B', 'name': '平静'}
        }
        
        # 提取时间序列和情绪分数
        timestamps = [p['timestamp_ms'] / 1000 for p in trajectory]  # 转换为秒
        
        fig = go.Figure()
        
        # 为每种情绪添加曲线
        for emotion, config in emotion_config.items():
            values = []
            for p in trajectory:
                scores = p.get('scores', {})
                values.append(scores.get(emotion, 0))
            
            fig.add_trace(go.Scatter(
                x=timestamps,
                y=values,
                mode='lines',
                name=config['name'],
                line=dict(color=config['color'], width=2),
                hovertemplate=f"{config['name']}: %{{y:.1f}}%<br>时间: %{{x:.1f}}s<extra></extra>"
            ))
        
        # 更新布局
        fig.update_layout(
            title=dict(
                text='📈 情绪轨迹 (The Mood Tracker)',
                font=dict(size=16)
            ),
            xaxis_title='时间 (秒)',
            yaxis_title='情绪强度 (%)',
            hovermode='x unified',
            legend=dict(
                orientation='h',
                yanchor='bottom',
                y=1.02,
                xanchor='center',
                x=0.5
            ),
            height=350,
            margin=dict(l=50, r=20, t=80, b=50),
            plot_bgcolor='rgba(0,0,0,0)',
            paper_bgcolor='rgba(0,0,0,0)',
            font=dict(color='#e0e0e0')
        )
        
        fig.update_xaxes(showgrid=True, gridcolor='rgba(255,255,255,0.1)')
        fig.update_yaxes(showgrid=True, gridcolor='rgba(255,255,255,0.1)', range=[0, 100])
        
        return fig
        
    except ImportError:
        return None
    except Exception:
        return None


# ============================================================================
# 社交建议内容生成
# ============================================================================
def get_social_suggestion(emotion: str) -> str:
    """
    获取社交建议文本
    
    这是供外部 Agent 模块修改的主要接口。
    Agent 可以通过修改此函数的返回逻辑来动态生成更个性化的建议。
    
    Args:
        emotion: 当前情绪状态
    
    Returns:
        str: 社交建议文本
    """
    config = EMOTION_CONFIG.get(emotion, EMOTION_CONFIG["neutral"])
    return config["tip"]


# ============================================================================
# 摄像头帧获取（纯数据操作，无 st.* 调用）
# ============================================================================
def get_camera_frame(translator: VibeTranslator) -> Optional[np.ndarray]:
    """
    从 Translator 内部的 Observer 获取当前摄像头帧
    
    Args:
        translator: VibeTranslator 实例
    
    Returns:
        Optional[np.ndarray]: 摄像头帧（RGB格式，已缩放）或 None
    """
    try:
        observer = translator._observer
        if observer._current_frame is not None:
            with observer._frame_lock:
                frame = observer._current_frame.copy()
            # BGR 转 RGB
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            # 缩小预览尺寸
            h, w = frame_rgb.shape[:2]
            new_w = 280
            new_h = int(h * new_w / w)
            return cv2.resize(frame_rgb, (new_w, new_h))
    except Exception:
        pass
    return None


# ============================================================================
# TTS 语音播报（在主线程中执行）
# ============================================================================
def speak_text(text: str) -> bool:
    """
    使用 pyttsx3 进行语音播报
    
    Args:
        text: 要播报的文本
    
    Returns:
        bool: 播报成功返回 True
    """
    try:
        import pyttsx3
        engine = pyttsx3.init()
        engine.setProperty('rate', 150)
        engine.setProperty('volume', 0.9)
        engine.say(text)
        engine.runAndWait()
        engine.stop()
        return True
    except Exception:
        return False


# ============================================================================
# 主程序入口 - 主线程轮询模式
# ============================================================================
def main():
    """
    Streamlit 应用主入口
    
    采用主线程轮询模式：
    1. 所有 st.* 调用都在主线程中执行
    2. 使用 st.empty() 占位符实现局部更新
    3. 使用 while True 循环 + time.sleep() 控制刷新频率
    
    支持两种输入模式：
    - 实时模式: 使用摄像头输入（仅限本地）
    - 视频分析: 上传视频文件进行离线分析
    """
    # 注入静态 CSS（只执行一次）
    st.markdown(STATIC_CSS, unsafe_allow_html=True)
    
    # ===================== 模式切换（页面顶部） =====================
    st.markdown("""<style>
        .mode-selector { 
            position: fixed; top: 60px; right: 20px; z-index: 9999; 
            background: rgba(255,255,255,0.95); padding: 10px 15px; 
            border-radius: 10px; box-shadow: 0 2px 10px rgba(0,0,0,0.2);
        }
        .mode-selector .stRadio > div { flex-direction: row !important; gap: 10px; }
    </style>""", unsafe_allow_html=True)
    
    # 初始化模式状态（云端环境默认视频模式）
    import os
    is_cloud_env = os.environ.get('MODELSCOPE_ENVIRONMENT') or os.environ.get('SPACE_ID')
    default_mode = "上传视频分析" if is_cloud_env else "实时模式(仅限本地)"
    
    if 'input_mode' not in st.session_state:
        st.session_state.input_mode = default_mode
    
    # 模式切换放在侧边栏最上方
    with st.sidebar:
        st.markdown("## 🎯 输入模式")
        input_mode = st.radio(
            "选择数据源",
            ["实时模式(仅限本地)", "上传视频分析"],
            index=0 if st.session_state.input_mode == "实时模式(仅限本地)" else 1,
            key="mode_radio",
            help="实时模式使用摄像头，视频模式支持上传MP4/MOV文件"
        )
        st.session_state.input_mode = input_mode
        
        is_video_mode = (input_mode == "上传视频分析")
        
        # 模式切换时的资源清理
        if is_video_mode:
            # 切换到视频模式时，停止实时模式的摄像头捕获
            if 'translator' in st.session_state and st.session_state.translator:
                stop_translator()
        else:
            # 切换到实时模式时，停止视频处理器释放资源
            if 'video_processor' in st.session_state and st.session_state.video_processor:
                try:
                    st.session_state.video_processor.stop()
                    st.session_state.video_processor = None
                    st.session_state.current_video_name = None  # 清除视频名称缓存
                except Exception:
                    pass
        
        # 视频模式下的文件上传
        uploaded_file = None
        video_processor = None
        
        if is_video_mode:
            st.markdown("---")
            st.markdown("## 📹 视频文件")
            uploaded_file = st.file_uploader(
                "上传视频",
                type=['mp4', 'mov', 'avi', 'mkv'],
                key="video_uploader",
                help="支持 MP4, MOV, AVI, MKV 格式"
            )
            
            if uploaded_file:
                # 检查是否需要重新加载视频
                current_name = st.session_state.get('current_video_name', None)
                if current_name != uploaded_file.name:
                    st.session_state.current_video_name = uploaded_file.name
                    with st.spinner("正在加载视频..."):
                        video_processor = create_video_processor(uploaded_file)
                        if video_processor:
                            info = video_processor.get_video_info()
                            st.success(f"✅ 视频加载成功: {uploaded_file.name}")
                            st.caption(f"分辨率: {info['width']}x{info['height']} | 时长: {info['duration_seconds']:.1f}s")
                        else:
                            # 显示详细错误信息
                            error_msg = st.session_state.get('video_load_error', '未知错误')
                            st.error(f"❌ 视频加载失败")
                            st.warning(f"错误详情: {error_msg}")
                            st.info("""
                            **可能的解决方案:**
                            1. 尝试使用 MP4 (H.264) 格式
                            2. 确保视频文件未损坏
                            3. 视频分辨率不要超过 1080p
                            """)
                else:
                    video_processor = get_video_processor()
                
                # 视频控制按钮
                if video_processor:
                    video_info = video_processor.get_video_info()
                    st.caption(f"时长: {video_info['duration_seconds']:.1f}s | FPS: {video_info['fps']:.1f}")
                    
                    # 第一行：播放/暂停
                    col1, col2 = st.columns(2)
                    with col1:
                        is_playing = video_processor.is_running and not video_processor.is_paused()
                        if st.button("▶️ 播放" if not is_playing else "⏸️ 暂停", 
                                    key="play_pause_btn", use_container_width=True):
                            if not video_processor.is_running:
                                # 还没开始播放，尝试启动
                                if not video_processor.start():
                                    # start 失败，可能需要重播
                                    video_processor.replay()
                            elif video_processor.is_paused():
                                video_processor.resume()
                            else:
                                video_processor.pause()
                    with col2:
                        if st.button("🔄 重播", key="replay_btn", use_container_width=True):
                            video_processor.replay()
                    
                    # 显示分析功能状态
                    if video_processor.is_running:
                        if video_processor.is_analysis_enabled:
                            st.success("✅ 情绪分析已启用")
                        else:
                            st.warning("⚠️ 情绪分析不可用 - DeepFace 加载失败")
                            st.caption("视频可正常播放，但无法进行情绪识别")
                    
                    # 进度条占位符（在主循环中更新）
                    video_progress_placeholder = st.empty()
                    st.session_state.video_progress_placeholder = video_progress_placeholder
        
        st.markdown("---")
    
    # ===================== 根据模式初始化数据源 =====================
    translator = None
    observer_source = None  # 统一的数据源接口
    
    if is_video_mode:
        video_processor = get_video_processor()
        if video_processor and video_processor.is_running:
            observer_source = video_processor
    else:
        # 实时模式 - 使用 Translator
        translator = get_translator()
        if is_translator_running():
            observer_source = translator._observer
    
    # ===================== 侧边栏布局（静态结构） =====================
    with st.sidebar:
        # 摄像头/视频预览
        if is_video_mode:
            st.markdown("## 🎥 视频预览")
        else:
            st.markdown("## 📷 摄像头预览")
        camera_placeholder = st.empty()
        
        # 视频模式下的情绪轨迹图表
        trajectory_placeholder = st.empty()
        
        st.markdown("---")
        st.markdown("## 🎯 当前场景")
        scene_placeholder = st.empty()
        
        st.markdown("---")
        st.markdown("## 📊 系统状态")
        status_placeholder = st.empty()
        
        st.markdown("---")
        st.markdown("## 📝 情绪简报")
        summary_placeholder = st.empty()
        
        st.markdown("---")
        st.markdown("## 🔊 语音播报")
        
        # 初始化静音状态
        if 'voice_muted' not in st.session_state:
            st.session_state.voice_muted = False
        
        # 静音开关
        voice_muted = st.checkbox("🔇 静音模式", value=st.session_state.voice_muted, key="voice_mute_cb")
        st.session_state.voice_muted = voice_muted
        
        # 显示状态
        if voice_muted:
            st.caption("🔈 AI 语音已静音")
        else:
            st.caption("🔊 AI 语音已开启")
        
        st.markdown("---")
        tts_clicked = st.button("🔊 手动播报状态", key="tts_btn")
        
        st.markdown("---")
        st.markdown("## 🎯 注意力锚定")
        anchor_status_placeholder = st.empty()
        test_anchor_clicked = st.button("⚡ 测试视觉锚点", key="test_anchor_btn")
        
        st.markdown("---")
        st.markdown("## 🎯 基准线校准")
        calibration_status_placeholder = st.empty()
        calibration_progress_placeholder = st.empty()
        calibration_diff_placeholder = st.empty()
        
        # 校准按钮
        col_cal1, col_cal2 = st.columns(2)
        with col_cal1:
            calibrate_clicked = st.button("📍 开始校准", key="calibrate_btn")
        with col_cal2:
            reset_cal_clicked = st.button("↩️ 重置", key="reset_cal_btn")
    
    # ===================== 主区域布局（静态结构） =====================
    # 动态背景 CSS 占位符
    bg_css_placeholder = st.empty()
    
    # 视觉锚点 Overlay 占位符
    anchor_overlay = st.empty()
    
    # 主内容占位符
    main_placeholder = st.empty()
    
    # Streamlit 原生组件占位符（代替自定义 HTML 进度条）
    progress_col1, progress_col2, progress_col3 = st.columns([1, 2, 1])
    with progress_col2:
        duration_progress_bar = st.empty()
        duration_text_display = st.empty()
        ai_status_display = st.empty()
        advice_display = st.empty()
    
    # ===================== 主循环 - 数据轮询与 UI 更新 =====================
    # 初始化 ScenarioHub（场景识别）- 仅实时模式
    scenario_hub = None
    if not is_video_mode and is_translator_running():
        scenario_hub = get_scenario_hub(translator)
    
    # 初始化 PhysicalAnchor（注意力锚定）- 仅实时模式
    anchor_engine = None
    if not is_video_mode and is_translator_running():
        try:
            anchor_engine = get_anchor_engine(translator._observer)
        except Exception as e:
            pass  # 锚定引擎初始化失败不影响主流程
    
    # 初始化 BaselineCalibrator（基准线校准）
    calibrator = get_calibrator()
    
    while True:
        # ----- 1. 从后端获取数据（纯数据操作） -----
        # 视频模式的情绪轨迹数据
        emotion_trajectory = []
        video_progress = None
        
        if is_video_mode:
            # 视频模式 - 从 VideoProcessor 获取数据
            video_processor = get_video_processor()
            if video_processor and video_processor.is_running:
                current_emotion = video_processor.get_current_state()
                target_state = video_processor.get_social_target_state()
                is_alert = False  # 视频模式不触发预警
                summary = f"视频分析中 - 当前情绪: {current_emotion.capitalize()}"
                social_signal = "neutral"  # 默认中性
                
                # 根据情绪设置社交信号
                if current_emotion in {'angry', 'fear', 'disgust'}:
                    social_signal = 'danger'
                    is_alert = True
                elif current_emotion in {'sad'}:
                    social_signal = 'warning'
                elif current_emotion in {'happy', 'surprise'}:
                    social_signal = 'positive'
                
                current_duration = 0
                frame = get_video_frame(video_processor)
                
                # 获取情绪轨迹数据
                emotion_trajectory = video_processor.get_emotion_trajectory()
                video_progress = video_processor.get_progress()
                
                current_scene = "Video"
                scene_desc = f"视频分析 ({video_progress['percent']:.1f}%)"
            else:
                current_emotion = "neutral"
                is_alert = False
                summary = "等待视频播放..."
                social_signal = "neutral"
                current_duration = 0
                frame = None
                current_scene = "Video"
                scene_desc = "请上传视频并点击播放"
        elif is_translator_running():
            # 实时模式 - 从 Translator 获取数据
            current_emotion = translator._observer.get_current_state()
            is_alert = translator.is_alert_active
            summary = translator.get_vibe_summary()
            social_signal = translator.get_social_signal()
            history = translator.get_history()
            current_duration = history[-1].get("duration", 0) if history else 0
            frame = get_camera_frame(translator)
            
            # 获取场景信息
            if scenario_hub:
                current_scene = scenario_hub.detect_context()
                scene_desc = scenario_hub.get_context_description()
            else:
                current_scene = "General"
                scene_desc = "一般环境"
        else:
            # 系统启动中
            current_emotion = "neutral"
            is_alert = False
            summary = "系统启动中..." if not is_video_mode else "等待视频播放..."
            social_signal = "neutral"
            current_duration = 0
            frame = None
            current_scene = "Video" if is_video_mode else "General"
            scene_desc = "系统启动中..."
        
        config = EMOTION_CONFIG.get(current_emotion, EMOTION_CONFIG["neutral"])
        zone = config.get("zone", "neutral")
        zone_config = SAFETY_ZONE_COLORS.get(zone, SAFETY_ZONE_COLORS["neutral"])
        
        # ----- 2. 更新动态背景色（基于社交信号） -----
        bg_css_placeholder.markdown(get_dynamic_css(social_signal), unsafe_allow_html=True)
        
        # ----- 2.5 更新视觉锚点 Overlay -----
        # 手动测试按钮触发
        if test_anchor_clicked:
            st.session_state.test_anchor_until = time.time() + 1.5  # 显示 1.5 秒
        
        # 检查是否应显示锚点（自动触发或手动测试）
        show_anchor = False
        anchor_state_text = "空闲"
        
        if anchor_engine:
            anchor_state = anchor_engine.current_state
            if anchor_engine.is_holding_attention:
                show_anchor = True
                anchor_state_text = "🟡 注意力保持中"
            elif hasattr(anchor_state, 'name'):
                state_names = {
                    'IDLE': '⭕ 空闲',
                    'AROUSAL': '🔴 唤醒',
                    'HOLDING': '🟡 保持',
                    'COOLDOWN': '🟢 冷却'
                }
                anchor_state_text = state_names.get(anchor_state.name, str(anchor_state))
        
        # 手动测试模式
        if st.session_state.get('test_anchor_until', 0) > time.time():
            show_anchor = True
            anchor_state_text = "⚡ 测试中"
        
        if show_anchor:
            # 显示视觉锚点动画
            anchor_overlay.markdown('''
            <div class="anchor-overlay">
                <div class="anchor-shape"></div>
            </div>
            ''', unsafe_allow_html=True)
        else:
            # 隐藏视觉锚点
            anchor_overlay.empty()
        
        # 更新侧边栏锚定状态
        anchor_status_placeholder.markdown(f'''
        <div class="info-card">
            <span style="font-size: 1rem;">{anchor_state_text}</span>
        </div>
        ''', unsafe_allow_html=True)
        
        # ----- 2.8 基准线校准器处理 -----
        # 处理校准按钮点击
        if calibrate_clicked and not calibrator.is_calibrating():
            calibrator.start_calibration()
        
        if reset_cal_clicked:
            calibrator.reset()
        
        # 获取原始情绪数据并输入校准器
        raw_emotion_scores = None
        emotion_diff = None
        
        # 根据模式获取原始情绪分数
        if is_video_mode:
            video_processor = get_video_processor()
            if video_processor and video_processor.is_running:
                raw_emotion_scores = video_processor.get_raw_emotion_scores()
        elif is_translator_running():
            raw_emotion_scores = translator._observer.get_raw_emotion_scores()
        
        if raw_emotion_scores:
            # 校准过程中持续输入数据
            if calibrator.is_calibrating():
                calibrator.feed_emotion_data(raw_emotion_scores)
            # 获取差分向量
            emotion_diff = calibrator.get_normalized_data(raw_emotion_scores)
        
        # 获取校准进度
        cal_progress = calibrator.get_calibration_progress()
        
        # 更新校准状态显示
        if calibrator.is_calibrated():
            cal_status_html = '<span style="color: #4CAF50;">✅ 已校准</span>'
        elif calibrator.is_calibrating():
            cal_status_html = '<span style="color: #FFB300;">⏳ 校准中...</span>'
        else:
            cal_status_html = '<span style="color: #9E9E9E;">⚪ 未校准</span>'
        
        calibration_status_placeholder.markdown(f'''
        <div class="info-card">
            {cal_status_html}
        </div>
        ''', unsafe_allow_html=True)
        
        # 更新校准进度条
        if calibrator.is_calibrating():
            progress_pct = cal_progress['percent']
            calibration_progress_placeholder.markdown(f'''
            <div style="margin: 8px 0;">
                <div style="background: rgba(255,255,255,0.2); border-radius: 10px; overflow: hidden;">
                    <div style="width: {progress_pct}%; height: 8px; background: linear-gradient(90deg, #4CAF50, #8BC34A); transition: width 0.3s;"></div>
                </div>
                <div style="font-size: 0.8rem; text-align: center; margin-top: 4px; opacity: 0.8;">
                    {cal_progress['current']}/{cal_progress['total']} 帧
                </div>
            </div>
            ''', unsafe_allow_html=True)
        else:
            calibration_progress_placeholder.empty()
        
        # 更新差分向量显示（只在已校准时显示）
        if calibrator.is_calibrated() and emotion_diff:
            # 找出变化最大的情绪
            max_change_emotion = max(emotion_diff.keys(), key=lambda k: abs(emotion_diff[k]))
            max_change_value = emotion_diff[max_change_emotion]
            
            # 根据变化方向设置颜色
            if max_change_value > 3:
                change_color = "#4CAF50"  # 绿色表示增强
                change_icon = "⬆️"
            elif max_change_value < -3:
                change_color = "#F44336"  # 红色表示减弱
                change_icon = "⬇️"
            else:
                change_color = "#9E9E9E"  # 灰色表示稳定
                change_icon = "➖"
            
            # 情绪名称翻译
            emotion_names = {
                'angry': '愤怒', 'disgust': '厌恶', 'fear': '恐惧',
                'happy': '开心', 'sad': '悲伤', 'surprise': '惊讶', 'neutral': '平静'
            }
            
            calibration_diff_placeholder.markdown(f'''
            <div class="info-card" style="font-size: 0.85rem;">
                <div style="margin-bottom: 4px;">主要变化:</div>
                <div style="color: {change_color}; font-weight: bold;">
                    {change_icon} {emotion_names.get(max_change_emotion, max_change_emotion)}: {max_change_value:+.1f}%
                </div>
            </div>
            ''', unsafe_allow_html=True)
        else:
            calibration_diff_placeholder.empty()
        
        # ----- 3. 更新侧边栏 - 摄像头/视频预览 -----
        if frame is not None:
            camera_placeholder.image(frame, width="stretch")
        else:
            if is_video_mode:
                camera_placeholder.info("🎥 等待视频播放...")
            else:
                camera_placeholder.info("📷 等待摄像头连接...")
        
        # ----- 3.1 更新视频进度条（仅视频模式） -----
        if is_video_mode and 'video_progress_placeholder' in st.session_state:
            progress_ph = st.session_state.video_progress_placeholder
            video_processor = get_video_processor()
            if video_processor:
                progress = video_processor.get_progress()
                info = video_processor.get_video_info()
                duration_sec = info['duration_seconds']
                current_sec = progress['current_ms'] / 1000
                percent = progress['percent']
                
                # 格式化时间显示
                time_display = f"{int(current_sec//60)}:{int(current_sec%60):02d} / {int(duration_sec//60)}:{int(duration_sec%60):02d}"
                
                if video_processor.is_finished():
                    progress_ph.success(f"✅ 播放完成 | {time_display}")
                else:
                    # 显示进度条和时间
                    progress_ph.markdown(f'''
                    <div style="margin: 8px 0;">
                        <div style="background: rgba(255,255,255,0.2); border-radius: 10px; overflow: hidden; height: 8px;">
                            <div style="width: {percent}%; height: 100%; background: linear-gradient(90deg, #2196F3, #4CAF50); transition: width 0.3s;"></div>
                        </div>
                        <div style="display: flex; justify-content: space-between; font-size: 0.8rem; margin-top: 4px; opacity: 0.9;">
                            <span>{time_display}</span>
                            <span>{percent:.1f}%</span>
                        </div>
                    </div>
                    ''', unsafe_allow_html=True)
        
        # ----- 3.2 更新情绪轨迹图表（仅视频模式） -----
        if is_video_mode and emotion_trajectory and len(emotion_trajectory) >= 2:
            trajectory_chart = build_emotion_trajectory_chart(emotion_trajectory)
            if trajectory_chart:
                trajectory_placeholder.plotly_chart(
                    trajectory_chart, 
                    use_container_width=True,
                    config={'displayModeBar': False}
                )
        else:
            trajectory_placeholder.empty()
        
        # ----- 3.5 更新侧边栏 - 当前场景 -----
        scene_icons = {
            "Classroom": "🏫", "Office": "🏢", "Hospital": "🏥",
            "Supermarket": "🛒", "Restaurant": "🍽️", "Street": "🛣️",
            "Home": "🏠", "Library": "📚", "Gym": "🏋️", "Park": "🌳",
            "Station": "🚉", "Mall": "🏬", "General": "🌐", "Unknown": "❓",
            "Video": "🎥"  # 视频分析模式
        }
        scene_icon = scene_icons.get(current_scene, "🌐")
        scene_placeholder.markdown(f"""
        <div class="info-card">
            <span style="font-size: 1.5rem;">{scene_icon}</span>
            <span style="font-size: 1.1rem; margin-left: 8px;">{current_scene}</span>
            <div style="font-size: 0.85rem; opacity: 0.8; margin-top: 4px;">{scene_desc}</div>
        </div>
        """, unsafe_allow_html=True)
        
        # ----- 4. 更新侧边栏 - 系统状态 -----
        status_class = "status-alert" if is_alert else "status-active"
        status_text = "⚠️ 需要关注" if is_alert else "✓ 正常运行"
        
        # 视频模式显示更详细的分析状态
        extra_status = ""
        if is_video_mode:
            video_processor = get_video_processor()
            if video_processor and video_processor.is_running:
                target_state = video_processor.get_social_target_state()
                trajectory = video_processor.get_emotion_trajectory()
                faces_count = target_state.faces_count
                confidence = target_state.confidence
                analyzed_frames = len(trajectory)
                
                # 显示分析详情
                analysis_enabled = "✅" if video_processor.is_analysis_enabled else "❌"
                face_icon = "👤" if faces_count > 0 else "❓"
                
                extra_status = f"""
                <div style="font-size: 0.8rem; margin-top: 8px; opacity: 0.9;">
                    <div>{analysis_enabled} 分析: {analyzed_frames} 帧</div>
                    <div>{face_icon} 人脸: {faces_count} | 置信度: {confidence:.0%}</div>
                </div>
                """
        
        status_placeholder.markdown(f"""
        <div class="info-card">
            <span class="status-indicator {status_class}"></span>
            <span style="font-size: 1.1rem;">{status_text}</span>
            {extra_status}
        </div>
        """, unsafe_allow_html=True)
        
        # ----- 5. 更新侧边栏 - 情绪简报 -----
        summary_placeholder.markdown(f"""
        <div class="info-card" style="font-size: 0.95rem; line-height: 1.6;">
            {summary}
        </div>
        """, unsafe_allow_html=True)
        
        # ----- 6. 更新主区域 -----
        # 计算进度条百分比
        max_duration = 30
        progress_percent = min(current_duration / max_duration * 100, 100)
        
        # 检测情绪切换，触发渐变动画
        last_emotion = st.session_state.get('last_displayed_emotion', None)
        emotion_changed = (last_emotion != current_emotion and last_emotion is not None)
        st.session_state.last_displayed_emotion = current_emotion
        
        # 动画类名（情绪切换时添加）
        emoji_class = "giant-emoji emotion-transition" if emotion_changed else "giant-emoji"
        label_class = "emotion-label label-transition" if emotion_changed else "emotion-label"
        zone_class = "zone-indicator zone-transition" if emotion_changed else "zone-indicator"
        
        # 构建主区域 HTML - 使用 AI 建议替代静态建议
        bubble_html = ""
        is_ai_computing = False  # 智脑计算状态标志
        ai_advice_text = ""  # AI 建议文本
        
        if not is_video_mode and translator:
            # 实时模式 - 使用 AI Advisor
            if is_alert:
                # 获取带场景感知的 Advisor（仅实时模式）
                advisor = get_advisor(translator, scenario_hub)
                
                # 关联注意力锚定引擎（启用阻塞机制）
                if anchor_engine:
                    advisor.set_anchor_engine(anchor_engine)
                
                ai_advice = advisor.get_latest_advice()
                
                # 初始化语音播报器并同步静音状态
                broadcaster = get_voice_broadcaster(advisor)
                broadcaster.set_muted(st.session_state.get('voice_muted', False))
                
                if ai_advice is None or ai_advice == "":
                    # 正在生成中 - 设置智脑计算状态
                    is_ai_computing = True
                else:
                    # 有 AI 建议
                    ai_advice_text = ai_advice
            else:
                # 非警报状态，显示基础建议
                ai_advice_text = get_social_suggestion(current_emotion)
        elif is_video_mode:
            # 视频模式下显示静态建议
            ai_advice_text = get_social_suggestion(current_emotion)
        
        # 构建主区域 HTML - 包含 AI 建议
        main_html_parts = [
            '<div class="main-container">',
            f'<div class="{zone_class}">{zone_config["zone_label"]}</div>',
            f'<div class="{emoji_class}">{config["emoji"]}</div>',
            f'<div class="{label_class}">{config["label"]}</div>',
        ]
        
        # 将 AI 建议集成到主区域 HTML 中（放在标签下方，确保可见）
        if is_ai_computing:
            main_html_parts.append('<div class="ai-computing-indicator">')
            main_html_parts.append('<span class="ai-icon">🧠</span>')
            main_html_parts.append('<span class="ai-text">智脑解析中')
            main_html_parts.append('<span class="ai-computing-dots">')
            main_html_parts.append('<span></span><span></span><span></span>')
            main_html_parts.append('</span></span></div>')
        elif ai_advice_text:
            main_html_parts.append(f'<div class="speech-bubble">{ai_advice_text}</div>')
        
        main_html_parts.append('</div>')
        
        # 合并为完整 HTML
        main_html = ''.join(main_html_parts)
        main_placeholder.markdown(main_html, unsafe_allow_html=True)
        
        # ----- 6.1 使用 Streamlit 原生组件显示进度和状态 -----
        # 显示持续时间进度条
        progress_value = progress_percent / 100.0
        duration_progress_bar.progress(progress_value)
        duration_text_display.caption(f"已持续 {current_duration} 秒 / {max_duration} 秒")
        
        # AI 状态和建议已集成到主区域 HTML 中，清空原生组件占位符
        ai_status_display.empty()
        advice_display.empty()
        
        # ----- 7. 处理 TTS 按钮点击 -----
        if tts_clicked:
            speech_text = f"{config['label']}。{get_social_suggestion(current_emotion)}"
            speak_text(speech_text)
        
        # ----- 8. 控制刷新频率 -----
        time.sleep(0.5)


# ============================================================================
# 程序入口
# ============================================================================
if __name__ == "__main__":
    main()
