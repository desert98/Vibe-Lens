# Vibe-Lens 多模态情感播报层接入指南 (The Empathic Voice)

## 模块概述

`VibeVoice` 是 Vibe-Lens 的情感语音播报引擎，将 AI 生成的文字建议转化为温暖治愈的语音播报。

### 核心特性
- **MiniMax T2A V2**：高质量情感语音合成
- **异步处理**：语音合成在后台线程运行，不阻塞 UI
- **智能缓存**：相同文本直接使用缓存，避免重复请求
- **安全降级**：网络异常时自动切换到 pyttsx3 离线引擎

### 音色配置
- **音色**：`female-tianmei`（甜美女声，温暖治愈）
- **语速**：0.9（稍慢，更平缓）
- **情感**：`happy`（温和愉悦）

---

## 依赖安装

```bash
# 必需依赖
pip install pygame>=2.5.0    # 音频播放
pip install requests>=2.31.0  # API 调用

# 可选依赖（离线 TTS 降级）
pip install pyttsx3>=2.90
```

---

## 快速接入

### 方式一：手动调用 speak()

```python
from voice_engine import VibeVoice

# 创建语音引擎
voice = VibeVoice()

# 播报文本（异步，不阻塞）
voice.speak("深呼吸，慢慢吐气")

# 静音控制
voice.set_muted(True)   # 开启静音
voice.set_muted(False)  # 关闭静音

# 停止播放
voice.stop_playback()

# 清理资源
voice.stop()
```

### 方式二：自动监听 Advisor（推荐）

```python
from advisor import VibeAdvisor
from voice_engine import AutoVoiceBroadcaster

# 假设 advisor 已创建
advisor = VibeAdvisor(translator)
advisor.start()

# 创建自动播报器
broadcaster = AutoVoiceBroadcaster(advisor)
broadcaster.start()

# 静音控制
broadcaster.set_muted(True)

# 停止
broadcaster.stop()
```

---

## UI 集成指南

### 1. 在 app.py 中添加导入

```python
from voice_engine import VibeVoice, AutoVoiceBroadcaster
```

### 2. 创建单例管理函数

```python
def get_voice_broadcaster(advisor: VibeAdvisor) -> AutoVoiceBroadcaster:
    """获取单例 AutoVoiceBroadcaster 实例"""
    if 'voice_broadcaster' not in st.session_state:
        broadcaster = AutoVoiceBroadcaster(advisor)
        broadcaster.start()
        st.session_state.voice_broadcaster = broadcaster
    return st.session_state.voice_broadcaster
```

### 3. 在侧边栏添加静音控制

```python
with st.sidebar:
    st.markdown("## 🔊 语音播报")
    
    # 静音开关
    muted = st.checkbox("🔇 静音模式", value=False, key="voice_muted")
    
    # 获取播报器并设置状态
    broadcaster = get_voice_broadcaster(get_advisor(translator))
    broadcaster.set_muted(muted)
    
    # 显示状态
    if muted:
        st.info("语音已静音")
    else:
        st.success("语音播报开启")
```

### 4. 完整集成示例

```python
# 在主循环中
if is_alert:
    advisor = get_advisor(translator)
    ai_advice = advisor.get_latest_advice()
    
    # 确保播报器已启动
    broadcaster = get_voice_broadcaster(advisor)
    
    if ai_advice and ai_advice != "":
        # 建议已生成，自动播报器会处理播报
        bubble_html = f'<div class="speech-bubble">💡 {ai_advice}</div>'
    else:
        bubble_html = '<div class="speech-bubble">💭 正在思考...</div>'
```

---

## API 参考

### VibeVoice 类

#### 构造函数

```python
VibeVoice(
    use_cache: bool = True,      # 是否启用缓存
    auto_play: bool = True,      # 合成后是否自动播放
    on_speak_complete: Callable  # 播报完成回调
)
```

#### 方法

| 方法 | 说明 | 返回值 |
|------|------|--------|
| `speak(text)` | 异步播报文本 | `bool` |
| `set_muted(muted)` | 设置静音状态 | `None` |
| `stop_playback()` | 停止当前播放 | `None` |
| `clear_cache()` | 清空音频缓存 | `int` (删除数量) |
| `stop()` | 停止引擎并释放资源 | `None` |

#### 属性

| 属性 | 说明 | 类型 |
|------|------|------|
| `is_muted` | 当前是否静音 | `bool` |
| `is_speaking` | 当前是否正在播报 | `bool` |

### AutoVoiceBroadcaster 类

#### 构造函数

```python
AutoVoiceBroadcaster(
    advisor: VibeAdvisor,                    # Advisor 实例
    voice_engine: Optional[VibeVoice] = None # 可选的自定义引擎
)
```

#### 方法

| 方法 | 说明 |
|------|------|
| `start()` | 启动自动播报 |
| `stop()` | 停止自动播报 |
| `set_muted(muted)` | 设置静音状态 |

#### 属性

| 属性 | 说明 |
|------|------|
| `voice_engine` | 获取内部的 VibeVoice 实例 |

---

## 缓存机制

### 缓存位置
```
%TEMP%\vibe_lens_voice_cache\
```

### 缓存策略
- 文本通过 MD5 哈希生成唯一标识
- 相同文本直接复用缓存音频
- 缓存格式：MP3

### 手动清理缓存
```python
voice = VibeVoice()
deleted_count = voice.clear_cache()
print(f"已删除 {deleted_count} 条缓存")
```

---

## 错误降级机制

```
┌─────────────────────────────────────────────────────────┐
│                    speak(text) 调用                     │
└─────────────────────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│                    检查本地缓存                          │
│                                                         │
│   命中 ──────────────────────────────────▶ 直接播放     │
│   未命中 ──────────────────┐                            │
└─────────────────────────────│───────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────┐
│               调用 MiniMax T2A API                      │
│                                                         │
│   成功 ──────────────────────────────────▶ 保存并播放   │
│   失败（超时/网络错误/余额不足）────┐                    │
└─────────────────────────────────────│───────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────┐
│           降级到 pyttsx3 离线 TTS                       │
│                                                         │
│   成功 ──────────────────────────────────▶ 本地播报     │
│   失败 ──────────────────────────────────▶ 静默失败     │
└─────────────────────────────────────────────────────────┘
```

---

## 测试方法

```bash
# 测试在线语音合成
python voice_engine.py

# 测试离线 TTS 降级
python voice_engine.py --offline
```

---

## 注意事项

1. **首次播放延迟**：首次调用需要 API 合成，约 1-2 秒延迟
2. **缓存命中**：相同文本二次播报几乎无延迟
3. **静音不中断**：静音模式下合成仍会进行，但不播放
4. **资源释放**：应用退出前调用 `stop()` 释放 pygame 资源
5. **线程安全**：所有公开方法都是线程安全的

---

## 架构图

```
┌─────────────────────────────────────────────────────────┐
│                      UI Layer (app.py)                  │
│                                                         │
│   ┌──────────────┐    ┌────────────────────────────┐   │
│   │ 静音 Checkbox │───▶│ broadcaster.set_muted()    │   │
│   └──────────────┘    └────────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
                              │
                              ▼
┌─────────────────────────────────────────────────────────┐
│             AutoVoiceBroadcaster                        │
│                                                         │
│   ┌──────────────┐    ┌────────────────────────────┐   │
│   │ Polling Loop │───▶│ advisor.get_latest_advice()│   │
│   └──────────────┘    └────────────────────────────┘   │
│          │ (新建议检测)                                 │
│          ▼                                              │
│   ┌──────────────────────────────────────────────────┐ │
│   │                  VibeVoice                       │ │
│   │                                                  │ │
│   │   ┌─────────┐   ┌───────────┐   ┌────────────┐ │ │
│   │   │ 缓存检查 │──▶│ T2A API   │──▶│ pygame播放  │ │ │
│   │   └─────────┘   └───────────┘   └────────────┘ │ │
│   │         │              │                        │ │
│   │         │              ▼ (失败)                 │ │
│   │         │       ┌───────────┐                  │ │
│   │         └──────▶│ pyttsx3   │ (降级)           │ │
│   │                 └───────────┘                  │ │
│   └──────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────┘
```
