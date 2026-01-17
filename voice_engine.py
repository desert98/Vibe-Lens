"""
Vibe-Lens 多模态情感播报层模块 (The Empathic Voice)
=====================================================
将文本建议转化为高质量的情感语音播报。

核心功能：
- MiniMax T2A V2 语音合成：温暖治愈的音色
- 异步语音流处理：不阻塞 UI
- 智能缓存机制：相同文本不重复请求
- 安全降级：网络异常时使用 pyttsx3 离线引擎

作者: Vibe-Lens Team
版本: 1.0.0
"""

import os
import threading
import hashlib
import logging
import tempfile
import time
import requests
import base64
from concurrent.futures import ThreadPoolExecutor
from typing import Optional, Dict, Callable
from pathlib import Path

# 配置日志
logger = logging.getLogger("VibeVoice")


# ============================================================================
# MiniMax T2A API 配置
# ============================================================================
MINIMAX_T2A_CONFIG = {
    "base_url": "https://api.minimax.chat/v1/t2a_v2",
    "api_key": "sk-api-Dc3UG5IHdP7l3Gyu8rfr84K8AoqAo2P0SKHoLv2ZMgAh8l4Wzm6usEDsR_8FDFuGXjHnE2Cz0ft8uFCN8NMpGOpcWmkaZiWl0Xo8uAvxGi7zUencOb_i12I",
    "timeout": 15,  # 超时时间（秒）
}

# 语音合成参数（温暖、治愈、平缓）
VOICE_CONFIG = {
    "model": "speech-01-turbo",
    "voice_id": "female-tianmei",  # 甜美女声，温暖治愈
    "speed": 0.9,                   # 语速稍慢，更平缓
    "vol": 1.0,                     # 音量
    "pitch": 0,                     # 音调
    "emotion": "happy",             # 情感：温和愉悦
    "audio_sample_rate": 32000,     # 采样率
    "bitrate": 128000,              # 比特率
}

# 缓存目录
CACHE_DIR = Path(tempfile.gettempdir()) / "vibe_lens_voice_cache"


class VibeVoice:
    """
    多模态情感播报引擎
    
    将文本转化为温暖治愈的语音播报，专为自闭症用户设计。
    
    特性：
        - 异步合成：语音合成在后台线程运行
        - 智能缓存：相同文本直接使用缓存音频
        - 安全降级：API 失败时使用离线 TTS
        - 静音控制：支持全局静音开关
    
    使用示例:
        >>> voice = VibeVoice()
        >>> voice.speak("深呼吸，慢慢吐气")
        >>> voice.set_muted(True)  # 静音
        >>> voice.stop()
    """
    
    def __init__(
        self,
        use_cache: bool = True,
        auto_play: bool = True,
        on_speak_complete: Optional[Callable[[str], None]] = None
    ):
        """
        初始化语音引擎
        
        Args:
            use_cache: 是否启用缓存（默认 True）
            auto_play: 合成后是否自动播放（默认 True）
            on_speak_complete: 播报完成回调函数
        """
        self._use_cache = use_cache
        self._auto_play = auto_play
        self._on_speak_complete = on_speak_complete
        
        # 状态管理
        self._muted = False
        self._is_speaking = False
        self._current_text: Optional[str] = None
        self._state_lock = threading.Lock()
        
        # 线程池（用于异步合成）
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="VoiceWorker")
        
        # 音频缓存
        self._cache: Dict[str, str] = {}  # text_hash -> file_path
        self._cache_lock = threading.Lock()
        
        # 确保缓存目录存在
        if use_cache:
            CACHE_DIR.mkdir(parents=True, exist_ok=True)
            self._load_cache_index()
        
        # 初始化音频播放器
        self._player_available = self._init_audio_player()
        
        # 初始化离线 TTS 引擎
        self._offline_tts_available = self._init_offline_tts()
        
        logger.info(f"VibeVoice 初始化完成 - 缓存: {use_cache}, 播放器: {self._player_available}, 离线TTS: {self._offline_tts_available}")
    
    def _init_audio_player(self) -> bool:
        """
        初始化音频播放器 (pygame)
        
        Returns:
            bool: 初始化成功返回 True
        """
        try:
            import pygame
            pygame.mixer.init(frequency=32000)
            self._pygame = pygame
            logger.info("pygame 音频播放器初始化成功")
            return True
        except Exception as e:
            logger.warning(f"pygame 初始化失败: {e}，将使用系统默认播放器")
            self._pygame = None
            return False
    
    def _init_offline_tts(self) -> bool:
        """
        初始化离线 TTS 引擎 (pyttsx3)
        
        Returns:
            bool: 初始化成功返回 True
        """
        try:
            import pyttsx3
            self._pyttsx3 = pyttsx3
            logger.info("pyttsx3 离线 TTS 引擎可用")
            return True
        except Exception as e:
            logger.warning(f"pyttsx3 初始化失败: {e}")
            self._pyttsx3 = None
            return False
    
    def _load_cache_index(self) -> None:
        """加载缓存索引"""
        try:
            for file_path in CACHE_DIR.glob("*.mp3"):
                text_hash = file_path.stem
                self._cache[text_hash] = str(file_path)
            logger.info(f"已加载 {len(self._cache)} 条缓存音频")
        except Exception as e:
            logger.warning(f"加载缓存索引失败: {e}")
    
    def _get_text_hash(self, text: str) -> str:
        """生成文本的 MD5 哈希"""
        return hashlib.md5(text.encode('utf-8')).hexdigest()[:16]
    
    def _get_cached_audio(self, text: str) -> Optional[str]:
        """
        获取缓存的音频文件路径
        
        Args:
            text: 文本内容
        
        Returns:
            Optional[str]: 缓存文件路径，不存在返回 None
        """
        if not self._use_cache:
            return None
        
        text_hash = self._get_text_hash(text)
        with self._cache_lock:
            cached_path = self._cache.get(text_hash)
            if cached_path and os.path.exists(cached_path):
                logger.debug(f"命中缓存: {text[:10]}...")
                return cached_path
        return None
    
    def _save_to_cache(self, text: str, audio_data: bytes) -> str:
        """
        保存音频到缓存
        
        Args:
            text: 文本内容
            audio_data: 音频二进制数据
        
        Returns:
            str: 保存的文件路径
        """
        text_hash = self._get_text_hash(text)
        file_path = CACHE_DIR / f"{text_hash}.mp3"
        
        try:
            with open(file_path, 'wb') as f:
                f.write(audio_data)
            
            with self._cache_lock:
                self._cache[text_hash] = str(file_path)
            
            logger.debug(f"音频已缓存: {file_path}")
            return str(file_path)
        except Exception as e:
            logger.error(f"保存缓存失败: {e}")
            # 保存到临时文件
            temp_file = tempfile.NamedTemporaryFile(suffix='.mp3', delete=False)
            temp_file.write(audio_data)
            temp_file.close()
            return temp_file.name
    
    def speak(self, text: str) -> bool:
        """
        异步播报文本
        
        将文本提交到后台线程进行合成和播放。
        如果正在播报中，会取消当前播报并开始新的。
        
        Args:
            text: 要播报的文本
        
        Returns:
            bool: 提交成功返回 True
        """
        if not text or not text.strip():
            logger.warning("播报文本为空")
            return False
        
        with self._state_lock:
            if self._muted:
                logger.debug("当前处于静音模式，跳过播报")
                return False
            
            self._current_text = text.strip()
        
        # 提交异步任务
        self._executor.submit(self._speak_async, text.strip())
        logger.info(f"已提交播报任务: {text[:15]}...")
        return True
    
    def _speak_async(self, text: str) -> None:
        """
        异步执行语音合成和播放
        
        Args:
            text: 要播报的文本
        """
        with self._state_lock:
            self._is_speaking = True
        
        try:
            # 1. 检查缓存
            audio_path = self._get_cached_audio(text)
            
            # 2. 如果没有缓存，调用 API 合成
            if audio_path is None:
                audio_data = self._call_t2a_api(text)
                
                if audio_data:
                    audio_path = self._save_to_cache(text, audio_data)
                else:
                    # API 失败，使用离线 TTS
                    logger.warning("API 合成失败，使用离线 TTS")
                    self._speak_offline(text)
                    return
            
            # 3. 播放音频
            if audio_path and self._auto_play:
                self._play_audio(audio_path)
            
            # 4. 回调
            if self._on_speak_complete:
                self._on_speak_complete(text)
                
        except Exception as e:
            logger.error(f"播报异常: {e}")
            # 降级到离线 TTS
            self._speak_offline(text)
        finally:
            with self._state_lock:
                self._is_speaking = False
    
    def _call_t2a_api(self, text: str) -> Optional[bytes]:
        """
        调用 MiniMax T2A V2 API
        
        Args:
            text: 要合成的文本
        
        Returns:
            Optional[bytes]: 音频二进制数据，失败返回 None
        """
        try:
            headers = {
                "Content-Type": "application/json",
                "Authorization": f"Bearer {MINIMAX_T2A_CONFIG['api_key']}"
            }
            
            payload = {
                "model": VOICE_CONFIG["model"],
                "text": text,
                "stream": False,
                "voice_setting": {
                    "voice_id": VOICE_CONFIG["voice_id"],
                    "speed": VOICE_CONFIG["speed"],
                    "vol": VOICE_CONFIG["vol"],
                    "pitch": VOICE_CONFIG["pitch"],
                },
                "audio_setting": {
                    "sample_rate": VOICE_CONFIG["audio_sample_rate"],
                    "bitrate": VOICE_CONFIG["bitrate"],
                    "format": "mp3"
                }
            }
            
            logger.debug(f"T2A API 请求: {text}")
            
            response = requests.post(
                MINIMAX_T2A_CONFIG["base_url"],
                headers=headers,
                json=payload,
                timeout=MINIMAX_T2A_CONFIG["timeout"]
            )
            
            response.raise_for_status()
            result = response.json()
            
            # 调试日志：查看响应结构
            logger.debug(f"T2A API 响应键: {list(result.keys())}")
            
            # MiniMax T2A V2 响应格式解析
            audio_data = None
            
            # 格式 1: {"data": {"audio": "hex_string"}}
            if "data" in result and isinstance(result["data"], dict):
                data = result["data"]
                if "audio" in data:
                    audio_str = data["audio"]
                    # MiniMax T2A V2 返回的是 hex 编码，不是 base64
                    try:
                        audio_data = bytes.fromhex(audio_str)
                        logger.info(f"T2A 合成成功 (data.audio hex): {len(audio_data)} bytes")
                    except ValueError:
                        # 如果 hex 解码失败，尝试 base64
                        try:
                            audio_data = base64.b64decode(audio_str)
                            logger.info(f"T2A 合成成功 (data.audio base64): {len(audio_data)} bytes")
                        except Exception:
                            pass
            
            # 格式 2: {"audio_file": "hex..."}
            if audio_data is None and "audio_file" in result:
                try:
                    audio_data = bytes.fromhex(result["audio_file"])
                    logger.info(f"T2A 合成成功 (audio_file hex): {len(audio_data)} bytes")
                except Exception:
                    pass
            
            # 格式 3: {"extra_info": {...}, "data": {"audio_file": "hex..."}}
            if audio_data is None and "data" in result:
                data = result["data"]
                if isinstance(data, dict) and "audio_file" in data:
                    try:
                        audio_data = bytes.fromhex(data["audio_file"])
                        logger.info(f"T2A 合成成功 (data.audio_file hex): {len(audio_data)} bytes")
                    except Exception:
                        pass
            
            # 格式 4: 直接返回 base64
            if audio_data is None and "audio" in result:
                audio_data = base64.b64decode(result["audio"])
                logger.info(f"T2A 合成成功 (audio): {len(audio_data)} bytes")
            
            if audio_data:
                return audio_data
            
            # 输出完整响应以便调试
            logger.warning(f"T2A API 响应格式未识别: {str(result)[:500]}")
            return None
            
        except requests.exceptions.Timeout:
            logger.warning("T2A API 请求超时")
            return None
        except requests.exceptions.RequestException as e:
            logger.warning(f"T2A API 网络错误: {e}")
            return None
        except Exception as e:
            logger.error(f"T2A API 调用异常: {e}")
            return None
    
    def _play_audio(self, audio_path: str) -> bool:
        """
        播放音频文件
        
        Args:
            audio_path: 音频文件路径
        
        Returns:
            bool: 播放成功返回 True
        """
        with self._state_lock:
            if self._muted:
                return False
        
        if self._pygame:
            return self._play_with_pygame(audio_path)
        else:
            return self._play_with_system(audio_path)
    
    def _play_with_pygame(self, audio_path: str) -> bool:
        """使用 pygame 播放音频"""
        try:
            self._pygame.mixer.music.load(audio_path)
            self._pygame.mixer.music.play()
            
            # 等待播放完成
            while self._pygame.mixer.music.get_busy():
                with self._state_lock:
                    if self._muted:
                        self._pygame.mixer.music.stop()
                        return False
                time.sleep(0.1)
            
            logger.debug("pygame 播放完成")
            return True
        except Exception as e:
            logger.error(f"pygame 播放失败: {e}")
            return False
    
    def _play_with_system(self, audio_path: str) -> bool:
        """使用系统默认播放器播放音频"""
        try:
            import subprocess
            import platform
            
            system = platform.system()
            if system == "Windows":
                # Windows 使用 wmplayer
                subprocess.Popen(
                    ['powershell', '-c', f'(New-Object Media.SoundPlayer "{audio_path}").PlaySync()'],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
            elif system == "Darwin":
                # macOS 使用 afplay
                subprocess.call(['afplay', audio_path])
            else:
                # Linux 使用 aplay
                subprocess.call(['aplay', audio_path])
            
            return True
        except Exception as e:
            logger.error(f"系统播放器失败: {e}")
            return False
    
    def _speak_offline(self, text: str) -> None:
        """
        使用离线 TTS 引擎播报（降级方案）
        
        Args:
            text: 要播报的文本
        """
        if not self._offline_tts_available:
            logger.error("离线 TTS 不可用")
            return
        
        try:
            with self._state_lock:
                if self._muted:
                    return
            
            engine = self._pyttsx3.init()
            engine.setProperty('rate', 130)  # 语速稍慢
            engine.setProperty('volume', 0.9)
            
            # 尝试设置中文语音
            voices = engine.getProperty('voices')
            for voice in voices:
                if 'chinese' in voice.name.lower() or 'zh' in voice.id.lower():
                    engine.setProperty('voice', voice.id)
                    break
            
            engine.say(text)
            engine.runAndWait()
            engine.stop()
            
            logger.info("离线 TTS 播报完成")
        except Exception as e:
            logger.error(f"离线 TTS 失败: {e}")
    
    def set_muted(self, muted: bool) -> None:
        """
        设置静音状态
        
        Args:
            muted: True 为静音，False 为开启
        """
        with self._state_lock:
            self._muted = muted
            if muted and self._pygame and self._pygame.mixer.music.get_busy():
                self._pygame.mixer.music.stop()
        logger.info(f"静音状态: {'开启' if muted else '关闭'}")
    
    @property
    def is_muted(self) -> bool:
        """获取当前静音状态"""
        with self._state_lock:
            return self._muted
    
    @property
    def is_speaking(self) -> bool:
        """获取当前是否正在播报"""
        with self._state_lock:
            return self._is_speaking
    
    def stop_playback(self) -> None:
        """停止当前播放"""
        if self._pygame:
            try:
                self._pygame.mixer.music.stop()
            except Exception:
                pass
        logger.debug("播放已停止")
    
    def clear_cache(self) -> int:
        """
        清空音频缓存
        
        Returns:
            int: 删除的缓存文件数量
        """
        count = 0
        with self._cache_lock:
            for file_path in list(self._cache.values()):
                try:
                    if os.path.exists(file_path):
                        os.remove(file_path)
                        count += 1
                except Exception:
                    pass
            self._cache.clear()
        logger.info(f"已清空 {count} 条缓存")
        return count
    
    def stop(self) -> None:
        """停止语音引擎并释放资源"""
        self.stop_playback()
        self._executor.shutdown(wait=False)
        
        if self._pygame:
            try:
                self._pygame.mixer.quit()
            except Exception:
                pass
        
        logger.info("VibeVoice 已停止")
    
    def __enter__(self):
        """支持上下文管理器"""
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """支持上下文管理器"""
        self.stop()
        return False
    
    def __del__(self):
        """析构函数"""
        try:
            self.stop()
        except Exception:
            pass


# ============================================================================
# 与 Advisor 集成的自动播报器
# ============================================================================
class AutoVoiceBroadcaster:
    """
    自动语音播报器
    
    监听 Advisor 的建议更新，自动触发语音播报。
    
    使用示例:
        >>> from advisor import VibeAdvisor
        >>> advisor = VibeAdvisor(translator)
        >>> broadcaster = AutoVoiceBroadcaster(advisor)
        >>> broadcaster.start()
    """
    
    def __init__(self, advisor, voice_engine: Optional[VibeVoice] = None):
        """
        初始化自动播报器
        
        Args:
            advisor: VibeAdvisor 实例
            voice_engine: VibeVoice 实例，为 None 则自动创建
        """
        self._advisor = advisor
        self._voice = voice_engine or VibeVoice()
        
        # 状态管理
        self._last_advice: Optional[str] = None
        self._running = False
        self._stop_event = threading.Event()
        self._polling_thread: Optional[threading.Thread] = None
        
        logger.info("AutoVoiceBroadcaster 初始化完成")
    
    def start(self) -> bool:
        """启动自动播报"""
        if self._running:
            return False
        
        self._stop_event.clear()
        self._polling_thread = threading.Thread(
            target=self._polling_loop,
            name="VoiceBroadcasterThread",
            daemon=True
        )
        self._polling_thread.start()
        self._running = True
        logger.info("AutoVoiceBroadcaster 已启动")
        return True
    
    def stop(self) -> None:
        """停止自动播报"""
        if not self._running:
            return
        
        self._stop_event.set()
        if self._polling_thread and self._polling_thread.is_alive():
            self._polling_thread.join(timeout=2.0)
        
        self._voice.stop()
        self._running = False
        logger.info("AutoVoiceBroadcaster 已停止")
    
    def _polling_loop(self) -> None:
        """轮询 Advisor 建议并触发播报"""
        while not self._stop_event.is_set():
            try:
                advice = self._advisor.get_latest_advice()
                
                # 检测到新建议
                if advice and advice != "" and advice != self._last_advice:
                    self._last_advice = advice
                    self._voice.speak(advice)
                elif advice is None:
                    # 预警解除，重置
                    self._last_advice = None
                    
            except Exception as e:
                logger.error(f"自动播报异常: {e}")
            
            self._stop_event.wait(0.5)
    
    @property
    def voice_engine(self) -> VibeVoice:
        """获取语音引擎实例"""
        return self._voice
    
    def set_muted(self, muted: bool) -> None:
        """设置静音状态"""
        self._voice.set_muted(muted)


# ============================================================================
# 模块测试入口
# ============================================================================
if __name__ == "__main__":
    """
    模块测试代码
    
    用法:
        python voice_engine.py                 # 测试语音合成
        python voice_engine.py --offline       # 测试离线 TTS
        python voice_engine.py --debug         # 调试模式，显示详细日志
    """
    import sys
    
    # 检查调试模式
    if "--debug" in sys.argv:
        logging.basicConfig(
            level=logging.DEBUG,
            format='[%(levelname)s] %(message)s'
        )
    else:
        logging.basicConfig(
            level=logging.INFO,
            format='[%(levelname)s] %(message)s'
        )
    
    print("=" * 60)
    print("Vibe-Lens VibeVoice 测试程序")
    print("=" * 60)
    
    use_offline = "--offline" in sys.argv
    
    voice = VibeVoice(use_cache=False)  # 测试时禁用缓存以确保每次都调用 API
    
    # 清空旧缓存
    print("\n清空旧缓存...")
    voice.clear_cache()
    
    test_texts = [
        "深呼吸，慢慢吐气。",
        "喝口水，让心情平静。",
        "轻轻数到五，你很安全。"
    ]
    
    try:
        for text in test_texts:
            print(f"\n播报: {text}")
            
            if use_offline:
                voice._speak_offline(text)
            else:
                voice.speak(text)
                # 等待播放完成
                time.sleep(5)
        
        print("\n测试完成")
        
    except KeyboardInterrupt:
        print("\n测试中断")
    finally:
        voice.stop()
