"""
Vibe-Lens 智脑决策层模块 (The Advisor)
==========================================
接入 MiniMax 大模型，为自闭症用户提供社交行动指导。

核心功能：
- 异步决策引擎：使用线程池避免网络延迟卡顿 UI
- 社交信号解读：将对方的情绪状态转化为简单行动指令
- 安全降级：网络异常时返回本地预设建议

重要说明：
- 生成的建议帮助用户理解「社交对象（对方）」的情绪并做出恰当回应

作者: Vibe-Lens Team
版本: 2.0.0
"""

import threading
import time
import logging
import requests
from concurrent.futures import ThreadPoolExecutor
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from translator import VibeTranslator
    from scenario_hub import ScenarioHub
    from anchor_engine import PhysicalAnchor

# 配置日志
logger = logging.getLogger("VibeAdvisor")


# ============================================================================
# MiniMax API 配置
# ============================================================================
MINIMAX_CONFIG = {
    "base_url": "https://api.minimax.chat/v1/text/chatcompletion_v2",
    "api_key": "sk-api-Dc3UG5IHdP7l3Gyu8rfr84K8AoqAo2P0SKHoLv2ZMgAh8l4Wzm6usEDsR_8FDFuGXjHnE2Cz0ft8uFCN8NMpGOpcWmkaZiWl0Xo8uAvxGi7zUencOb_i12I",
    "model": "abab6.5s-chat",
    "timeout": 10  # 超时时间（秒）
}

# 系统提示词（专业自闭症社交教练）
SYSTEM_PROMPT = """你是一位专业的自闭症社交教练。

你的输入是：来自 Translator 的社交对象情绪简报（描述对方当前的情绪状态和变化趋势）。

你的核心任务是：
1. 将复杂的社会信号转化为简单易懂的行为解释
2. 给出具体、可执行的社交行动指令

输出规则：
1. 严格控制在 10 个字以内
2. 必须是具体的行动指令
3. 格式："对方[情绪描述]，[建议行动]"

示例输出：
- "对方眉头紧锁，暂停靠近"
- "对方微笑点头，继续交流"
- "对方显得疲惫，简短结束"
- "对方表情紧张，保持距离"
"""

# 场景感知系统提示词模板
SCENE_AWARE_PROMPT = """你是一位专业的自闭症社交教练。

【场景上下文】
{scene_context}

【场景解读策略】
{scene_strategy}

你的输入是：来自 Translator 的社交对象情绪简报（描述对方当前的情绪状态和变化趋势）。

你的核心任务是：
1. 结合当前场景特点，将复杂的社会信号转化为简单易懂的行为解释
2. 给出符合场景的、具体可执行的社交行动指令

输出规则：
1. 严格控制在 10 个字以内
2. 必须是具体的行动指令
3. 格式："对方[情绪描述]，[建议行动]"
"""

# 场景特定的解读策略
SCENE_STRATEGIES = {
    "Classroom": "在教室环境中，严肃/专注的表情是正常学习状态，不必过度解读",
    "Hospital": "在医院环境中，紧张/担忧的表情较为常见，属于正常反应",
    "Office": "在办公环境中，表情通常较为克制，中性表情是工作常态",
    "Restaurant": "在餐厅环境中，期望较为轻松的氛围，负面表情需要关注",
    "Supermarket": "在超市环境中，人们通常专注购物，表情相对中性",
    "Park": "在公园环境中，期望放松愉快的状态，负面情绪需要关心",
    "Home": "在家庭环境中，表情较为真实自然，可以更直接地回应",
    "Library": "在图书馆环境中，安静专注是常态，不宜过多打扰",
    "Street": "在街道环境中，人们行色匆匆，表情可能只是短暂状态",
    "General": "一般环境中，按标准情绪解读策略判断"
}

# 本地预设建议（API 失败时的降级方案，以对方视角描述）
FALLBACK_ADVICE = {
    # 危险信号
    "angry": "对方不开心，先保持距离",
    "fear": "对方有些紧张，轻声说话",
    "disgust": "对方不舒服，暂停交流",
    # 警示信号
    "sad": "对方情绪低落，安静陪伴",
    # 积极信号
    "happy": "对方很开心，可以继续",
    "surprise": "对方很惊讶，等待回应",
    # 中性信号
    "neutral": "对方表情平静，自然交流",
    "default": "观察对方反应再行动"
}

# 场景感知的降级建议（场景 + 情绪 -> 建议）
SCENE_FALLBACK_ADVICE = {
    "Classroom": {
        "angry": "老师可能严厉，保持专注",
        "fear": "不用紧张，认真听讲",
        "sad": "同学可能遇困难，课后关心",
        "neutral": "正常上课状态，继续听讲",
    },
    "Hospital": {
        "angry": "对方可能焦虑，耐心等待",
        "fear": "紧张很正常，轻声安慰",
        "sad": "给予支持，安静陪伴",
        "neutral": "医院常态，保持冷静",
    },
    "Office": {
        "angry": "工作压力大，稍后再谈",
        "fear": "可能有压力，适当关心",
        "sad": "关心同事，适时帮助",
        "neutral": "正常工作状态，继续交流",
    },
    "Restaurant": {
        "angry": "用餐不愉快，关心询问",
        "happy": "气氛很好，享受用餐",
        "sad": "对方心情不好，关心询问",
        "neutral": "自然用餐，轻松交流",
    },
}

# 轮询间隔（秒）
POLLING_INTERVAL = 0.5


class VibeAdvisor:
    """
    社交指导智脑层 - 异步 AI 建议生成器
    
    通过轮询 Translator 的预警状态，在社交危险信号触发时
    异步调用 MiniMax 大模型生成简洁的社交行动指令。
    
    特性：
        - 异步处理：AI 请求不会阻塞主线程
        - 去重请求：同一预警事件仅生成一次建议
        - 安全降级：网络异常自动返回本地建议
        - 对方视角：生成的建议帮助理解社交对象的情绪
    
    使用示例:
        >>> from translator import VibeTranslator
        >>> translator = VibeTranslator()
        >>> translator.start()
        >>> advisor = VibeAdvisor(translator)
        >>> advisor.start()
        >>> print(advisor.get_latest_advice())  # "对方紧张，保持距离"
        >>> advisor.stop()
    """
    
    def __init__(self, translator: "VibeTranslator", scenario_hub: "ScenarioHub" = None):
        """
        初始化 Advisor
        
        Args:
            translator: VibeTranslator 实例，用于读取预警状态和情绪简报
            scenario_hub: ScenarioHub 实例（可选），用于获取场景上下文
        """
        self._translator = translator
        self._scenario_hub = scenario_hub
        
        # 注意力锚定引擎（用于阻塞检查）
        self._anchor_engine: Optional["PhysicalAnchor"] = None
        
        # 状态管理
        self._latest_advice: Optional[str] = None
        self._is_generating: bool = False
        self._advice_generated_for_current_alert: bool = False
        self._advice_lock = threading.Lock()
        
        # 线程控制
        self._running = False
        self._stop_event = threading.Event()
        self._polling_thread: Optional[threading.Thread] = None
        
        # 线程池（用于异步 API 调用）
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="AdvisorWorker")
        
        # 场景上下文缓存
        self._current_scene: str = "General"
        self._scene_lock = threading.Lock()
        
        if scenario_hub:
            logger.info("VibeAdvisor 初始化完成（已启用场景感知）")
        else:
            logger.info("VibeAdvisor 初始化完成")
    
    def start(self) -> bool:
        """
        启动 Advisor 服务
        
        开始轮询 Translator 的预警状态。
        
        Returns:
            bool: 启动成功返回 True
        
        Raises:
            RuntimeError: 如果已在运行中
        """
        if self._running:
            logger.warning("VibeAdvisor 已在运行中")
            raise RuntimeError("VibeAdvisor 已在运行中，请先调用 stop()")
        
        logger.info("正在启动 VibeAdvisor...")
        
        # 重置状态
        self._stop_event.clear()
        with self._advice_lock:
            self._latest_advice = None
            self._is_generating = False
            self._advice_generated_for_current_alert = False
        
        # 启动轮询线程
        self._polling_thread = threading.Thread(
            target=self._polling_loop,
            name="AdvisorPollingThread",
            daemon=True
        )
        self._polling_thread.start()
        
        self._running = True
        logger.info("VibeAdvisor 启动成功")
        return True
    
    def stop(self) -> None:
        """
        停止 Advisor 服务并释放资源
        
        安全地停止轮询线程并关闭线程池。
        此方法是幂等的，可以多次调用。
        """
        if not self._running:
            logger.debug("VibeAdvisor 未在运行，无需停止")
            return
        
        logger.info("正在停止 VibeAdvisor...")
        
        # 发送停止信号
        self._stop_event.set()
        
        # 等待轮询线程结束
        if self._polling_thread is not None and self._polling_thread.is_alive():
            self._polling_thread.join(timeout=2.0)
        
        # 关闭线程池
        self._executor.shutdown(wait=False)
        
        # 清理状态
        self._polling_thread = None
        self._running = False
        
        logger.info("VibeAdvisor 已停止")
    
    def _polling_loop(self) -> None:
        """
        预警状态轮询主循环
        
        持续检查 Translator 的预警状态，
        在适当时机触发 AI 建议生成。
        """
        logger.info("Advisor 轮询线程已启动")
        
        while not self._stop_event.is_set():
            try:
                self._check_and_trigger()
            except Exception as e:
                logger.error(f"轮询处理异常: {e}")
            
            self._stop_event.wait(POLLING_INTERVAL)
        
        logger.info("Advisor 轮询线程已停止")
    
    def _check_and_trigger(self) -> None:
        """
        检查预警状态并触发建议生成
        
        触发条件：
        1. Translator 预警激活 (is_alert_active == True)
        2. 当前预警事件尚未生成过建议
        3. 当前没有正在进行的生成任务
        """
        is_alert = self._translator.is_alert_active
        
        with self._advice_lock:
            if is_alert:
                # 预警激活：检查是否需要生成建议
                if not self._advice_generated_for_current_alert and not self._is_generating:
                    self._is_generating = True
                    # 异步提交 AI 生成任务
                    self._executor.submit(self._generate_advice_async)
                    logger.info("预警触发，已提交 AI 建议生成任务")
            else:
                # 预警解除：重置状态，清空建议
                if self._advice_generated_for_current_alert:
                    self._latest_advice = None
                    self._advice_generated_for_current_alert = False
                    logger.info("预警解除，已清空建议")
    
    def _generate_advice_async(self) -> None:
        """
        异步生成 AI 建议（运行在线程池中）
        
        调用 MiniMax API 生成建议，失败时返回本地预设建议。
        支持场景感知：如果 ScenarioHub 可用，会将场景上下文传递给 LLM。
        支持注意力阻塞：如果 PhysicalAnchor 正在保持注意力，等待解除后再输出。
        """
        try:
            # 等待注意力保持期结束（确保用户视线已转移至设备）
            if self._anchor_engine and self._anchor_engine.is_holding_attention:
                logger.debug("注意力保持中，等待解除阻塞...")
                while self._anchor_engine.is_holding_attention:
                    time.sleep(0.05)
                    if self._stop_event.is_set():
                        return
                logger.debug("阻塞解除，继续生成建议")
            
            # 获取情绪简报作为输入
            vibe_summary = self._translator.get_vibe_summary()
            
            # 获取场景上下文（如果可用）
            scene_context = None
            if self._scenario_hub:
                try:
                    scene = self._scenario_hub.detect_context()
                    scene_desc = self._scenario_hub.get_context_description()
                    with self._scene_lock:
                        self._current_scene = scene
                    scene_context = {
                        "scene": scene,
                        "description": scene_desc
                    }
                    logger.debug(f"场景上下文: {scene}")
                except Exception as e:
                    logger.warning(f"获取场景上下文失败: {e}")
            
            # 尝试调用 AI API（带场景上下文）
            advice = self._call_minimax_api(vibe_summary, scene_context)
            
            if advice:
                logger.info(f"AI 建议生成成功: {advice}")
            else:
                # API 失败，使用本地降级建议
                advice = self._get_fallback_advice()
                logger.warning(f"API 调用失败，使用本地建议: {advice}")
            
            # 更新状态
            with self._advice_lock:
                self._latest_advice = advice
                self._is_generating = False
                self._advice_generated_for_current_alert = True
                
        except Exception as e:
            logger.error(f"建议生成异常: {e}")
            # 异常时使用降级建议
            with self._advice_lock:
                self._latest_advice = self._get_fallback_advice()
                self._is_generating = False
                self._advice_generated_for_current_alert = True
    
    def _call_minimax_api(self, user_input: str, scene_context: dict = None) -> Optional[str]:
        """
        调用 MiniMax API 生成建议
        
        Args:
            user_input: 用户输入（情绪简报）
            scene_context: 场景上下文字典（可选），包含 scene 和 description
        
        Returns:
            Optional[str]: 生成的建议文本，失败返回 None
        """
        try:
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {MINIMAX_CONFIG['api_key']}"
            }
            
            # 构建系统提示词（根据是否有场景上下文）
            if scene_context:
                scene = scene_context.get("scene", "General")
                scene_desc = scene_context.get("description", "一般环境")
                strategy = SCENE_STRATEGIES.get(scene, SCENE_STRATEGIES["General"])
                system_prompt = SCENE_AWARE_PROMPT.format(
                    scene_context=scene_desc,
                    scene_strategy=strategy
                )
                user_content = f"社交对象情绪简报：{user_input}\n请结合【{scene}】场景特点，给出一个10字以内的社交行动指令。"
            else:
                system_prompt = SYSTEM_PROMPT
                user_content = f"社交对象情绪简报：{user_input}\n请根据对方的情绪状态，给出一个10字以内的社交行动指令。"
            
            payload = {
                "model": MINIMAX_CONFIG["model"],
                "messages": [
                    {
                        "role": "system",
                        "content": system_prompt
                    },
                    {
                        "role": "user",
                        "content": user_content
                    }
                ],
                "max_tokens": 50,
                "temperature": 0.7
            }
            
            logger.debug(f"API 请求: {user_input}")
            
            response = requests.post(
                MINIMAX_CONFIG["base_url"],
                headers=headers,
                json=payload,
                timeout=MINIMAX_CONFIG["timeout"]
            )
            
            response.raise_for_status()
            result = response.json()
            
            # 解析响应
            if "choices" in result and len(result["choices"]) > 0:
                content = result["choices"][0].get("message", {}).get("content", "")
                # 截取前 15 个字符（确保输出简洁）
                content = content.strip()
                if len(content) > 15:
                    content = content[:15]
                return content if content else None
            
            logger.warning(f"API 响应格式异常: {result}")
            return None
            
        except requests.exceptions.Timeout:
            logger.warning("网络请求超时")
            return None
        except requests.exceptions.RequestException as e:
            logger.warning(f"网络请求失败: {e}")
            return None
        except Exception as e:
            logger.error(f"API 调用异常: {e}")
            return None
    
    def _get_fallback_advice(self) -> str:
        """
        获取本地降级建议
        
        根据社交对象当前的情绪和场景返回预设的社交指导建议。
        如果有场景信息，优先使用场景感知的降级建议。
        
        Returns:
            str: 本地预设建议文本（以对方视角描述）
        """
        try:
            history = self._translator.get_history()
            if history:
                current_emotion = history[-1].get("emotion", "neutral")
                
                # 尝试获取场景感知的降级建议
                with self._scene_lock:
                    current_scene = self._current_scene
                
                if current_scene in SCENE_FALLBACK_ADVICE:
                    scene_advice = SCENE_FALLBACK_ADVICE[current_scene]
                    if current_emotion in scene_advice:
                        return scene_advice[current_emotion]
                
                # 回退到通用降级建议
                return FALLBACK_ADVICE.get(current_emotion, FALLBACK_ADVICE["default"])
        except Exception:
            pass
        return FALLBACK_ADVICE["default"]
    
    def set_scenario_hub(self, scenario_hub: "ScenarioHub") -> None:
        """
        设置或更新 ScenarioHub 实例
        
        允许在运行时动态关联场景识别模块。
        
        Args:
            scenario_hub: ScenarioHub 实例
        """
        self._scenario_hub = scenario_hub
        logger.info("已关联 ScenarioHub，启用场景感知模式")
    
    def set_anchor_engine(self, anchor: "PhysicalAnchor") -> None:
        """
        关联注意力锚定引擎
        
        启用注意力保持阻塞机制：在 PhysicalAnchor 的 hold_attention 期间，
        Advisor 将暂停输出社交建议，确保用户视线已转移至设备。
        
        Args:
            anchor: PhysicalAnchor 实例
        """
        self._anchor_engine = anchor
        logger.info("已关联 PhysicalAnchor，启用注意力阻塞机制")
    
    def get_current_scene(self) -> str:
        """
        获取当前缓存的场景
        
        Returns:
            str: 当前场景标识符
        """
        with self._scene_lock:
            return self._current_scene
    
    def get_latest_advice(self) -> Optional[str]:
        """
        获取最新的 AI 建议
        
        线程安全方法，UI 层可安全调用。
        
        Returns:
            Optional[str]: 返回值含义：
                - None: 无建议（预警未触发或已解除）
                - "": 正在生成中（可显示“正在思考...”）
                - 字符串: 已生成的建议内容
        
        Example:
            >>> advice = advisor.get_latest_advice()
            >>> if advice is None:
            ...     pass  # 不显示建议气泡
            >>> elif advice == "":
            ...     st.write("💭 正在思考...")
            >>> else:
            ...     st.write(advice)
        """
        with self._advice_lock:
            if self._is_generating:
                return ""  # 生成中状态
            return self._latest_advice
    
    def refresh(self) -> None:
        """
        手动刷新建议
        
        强制清除当前建议并重置状态，
        允许下次预警重新触发 AI 生成。
        
        调用场景：
            - 用户点击“刷新建议”按钮
            - 情绪发生变化需要新建议
        """
        with self._advice_lock:
            self._latest_advice = None
            self._advice_generated_for_current_alert = False
            self._is_generating = False
        logger.info("建议已刷新，等待下次预警触发")
    
    @property
    def is_generating(self) -> bool:
        """检查是否正在生成建议"""
        with self._advice_lock:
            return self._is_generating
    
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
    运行此脚本可以直接测试 VibeAdvisor 的功能
    
    用法:
        python advisor.py          # 使用真实摄像头
        python advisor.py --mock   # 使用模拟模式
    
    功能说明:
        - 根据社交对象（对方）的情绪生成社交行动指导
        - 帮助用户理解对方并做出恰当回应
    """
    import sys
    from translator import VibeTranslator, MockEmotionObserver
    from datetime import datetime
    
    print("=" * 60)
    print("Vibe-Lens 社交指导智脑 测试程序")
    print("=" * 60)
    print("注意: 根据「对方」的情绪生成社交行动指导")
    
    # 检查是否使用模拟模式
    use_mock = "--mock" in sys.argv or "-m" in sys.argv
    
    if use_mock:
        print("模式: 模拟测试（无需摄像头）")
        mock_observer = MockEmotionObserver()
        translator = VibeTranslator(observer=mock_observer, auto_start_observer=False)
        mock_observer.start()
    else:
        print("模式: 真实摄像头")
        translator = VibeTranslator()
    
    print("按 Ctrl+C 退出测试\n")
    
    try:
        # 启动 Translator
        if not translator.start():
            print("启动失败，请检查摄像头连接和依赖安装")
            print("提示: 使用 --mock 参数可在无摄像头环境下测试")
            sys.exit(1)
        
        # 创建并启动 Advisor
        advisor = VibeAdvisor(translator)
        advisor.start()
        
        print("Advisor 已启动，开始分析对方情绪并生成指导...")
        print("-" * 40)
        
        # 社交信号显示映射
        signal_display = {
            "danger": "🔴 危险区",
            "warning": "🟡 警示区",
            "positive": "🟢 安全区",
            "neutral": "⚪ 中性区"
        }
        
        while True:
            # 每 2 秒输出一次状态
            summary = translator.get_vibe_summary()
            signal = translator.get_social_signal()
            alert_status = "⚠️ 危险预警" if translator.is_alert_active else "✓ 正常"
            advice = advisor.get_latest_advice()
            
            print(f"\n[{datetime.now().strftime('%H:%M:%S')}]")
            print(f"  简报: {summary}")
            print(f"  信号: {signal_display.get(signal, signal)}")
            print(f"  状态: {alert_status}")
            
            if advice is None:
                print("  指导: (暂无)")
            elif advice == "":
                print("  指导: 💭 正在分析对方情绪...")
            else:
                print(f"  指导: 💡 {advice}")
            
            time.sleep(2)
            
    except KeyboardInterrupt:
        print("\n\n收到中断信号，正在停止...")
    finally:
        advisor.stop()
        translator.stop()
        if use_mock:
            mock_observer.stop()
        print("测试结束")
