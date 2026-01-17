# Vibe-Lens UI 交互层接口文档 (The Interface)

## 模块概述

`app.py` 是 Vibe-Lens 的用户界面层，基于 Streamlit 构建，专为自闭症用户设计。采用极简、大色块、高对比度的视觉风格，提供直观的**社交对象情绪反馈**。

### 核心定位
- **巨型 Emoji**：代表"社交对象的当前情绪面具"
- **背景色**：表示"社交氛围的安全等级"(绿/黄/红)
- **安全等级标签**：显示当前社交区域状态

### 核心特性
- **巨型 Emoji 展示**：占屏幕 40%+ 面积，带呼吸动效
- **动态背景颜色**：根据社交信号等级实时变化
- **社交建议气泡**：危险/警示信号时弹出 AI 建议
- **语音播报**：支持 TTS 朗读社交建议

---

## 模块依赖

### 后端依赖
- `translator.py` (VibeTranslator)
- `observer.py` (EmotionObserver) - 通过 Translator 间接调用

### Python 依赖
```
streamlit>=1.28.0
opencv-python>=4.8.0
numpy>=1.24.0
pyttsx3>=2.90
```

---

## 给 Agent 模块的集成指南

### 🎯 核心任务：更新「社交建议气泡」内容

Agent 模块需要修改 `get_social_suggestion()` 函数来提供个性化的社交建议。

### 接口位置

```python
# 文件: app.py
# 行号: 约 230-250 行

def get_social_suggestion(emotion: str) -> str:
    """
    获取社交建议文本
    
    这是供外部 Agent 模块修改的主要接口。
    Agent 可以通过修改此函数的返回逻辑来动态生成更个性化的建议。
    
    Args:
        emotion: 当前情绪状态
                可能的值: "happy", "angry", "fear", "sad", 
                         "surprise", "disgust", "neutral"
    
    Returns:
        str: 社交建议文本（将显示在气泡中）
    """
    config = EMOTION_CONFIG.get(emotion, EMOTION_CONFIG["neutral"])
    return config["suggestion"]
```

### 修改方式

**方式 1：直接修改函数（简单）**

```python
def get_social_suggestion(emotion: str) -> str:
    # 调用 LLM Agent 生成动态建议
    from your_agent_module import AgentAdvisor
    
    advisor = AgentAdvisor()
    context = get_translator().get_vibe_summary()
    
    return advisor.generate_suggestion(emotion, context)
```

**方式 2：注入回调（推荐）**

在 `app.py` 中添加全局回调钩子：

```python
# 在 app.py 顶部添加
_suggestion_callback = None

def set_suggestion_callback(callback):
    """
    设置自定义建议生成回调
    
    Args:
        callback: 函数签名 (emotion: str, summary: str) -> str
    """
    global _suggestion_callback
    _suggestion_callback = callback

def get_social_suggestion(emotion: str) -> str:
    if _suggestion_callback:
        summary = get_translator().get_vibe_summary()
        return _suggestion_callback(emotion, summary)
    
    config = EMOTION_CONFIG.get(emotion, EMOTION_CONFIG["neutral"])
    return config["suggestion"]
```

Agent 模块使用：

```python
from app import set_suggestion_callback

def my_agent_suggestion(emotion: str, summary: str) -> str:
    # 使用 LLM 生成个性化建议
    prompt = f"当前情绪: {emotion}, 历史: {summary}"
    return llm.generate(prompt)

set_suggestion_callback(my_agent_suggestion)
```

---

## UI 刷新机制

### 刷新频率
- **主循环刷新**: 每 **1 秒** 自动刷新
- **实现方式**: `time.sleep(1)` + `st.rerun()`

### 关键占位符

| 占位符 | 位置 | 用途 |
|--------|------|------|
| 摄像头预览 | 侧边栏 | `camera_placeholder = st.empty()` |
| 系统状态 | 侧边栏 | 直接渲染（每次刷新更新） |
| 情绪简报 | 侧边栏 | 直接渲染（每次刷新更新） |
| 主区域 | 中心 | 整体重绘（含 Emoji、进度条、气泡） |

### 注意事项
- UI 每秒完全重绘一次
- 社交建议气泡**仅在 `is_alert_active=True` 时显示**
- Agent 建议生成需在 **100ms 内完成**，避免阻塞 UI

---

## 数据流图

```
┌─────────────────┐     ┌─────────────────┐     ┌─────────────────┐
│  EmotionObserver │────▶│  VibeTranslator │────▶│    app.py (UI)  │
│  (摄像头/分析)    │     │  (状态压缩)      │     │  (展示层)        │
└─────────────────┘     └─────────────────┘     └─────────────────┘
                                                         │
                                                         ▼
                              ┌─────────────────────────────────────┐
                              │           Agent 模块 (模块4)          │
                              │  通过 get_social_suggestion() 注入建议 │
                              └─────────────────────────────────────┘
```

---

## 可用接口速查表

### 从 VibeTranslator 获取数据

```python
translator = get_translator()

# 获取社交对象情绪简报（字符串）
summary = translator.get_vibe_summary()
# 返回: "对方情绪轨迹(30s): Neutral(20s) -> Happy(10s) [积极信号]"

# 获取社交信号等级
signal = translator.get_social_signal()
# 返回: 'danger' | 'warning' | 'positive' | 'neutral'

# 检查社交危险预警状态（布尔）
is_alert = translator.is_alert_active
# 返回: True (危险/警示信号持续超过阈值) 或 False

# 获取详细历史（列表）
history = translator.get_history()
# 返回: [{"timestamp": "10:30:15", "emotion": "happy", "duration": 10}, ...]

# 获取当前社交对象情绪（字符串）
emotion = translator._observer.get_current_state()
# 返回: "happy", "angry", "fear", "sad", "surprise", "disgust", "neutral"
```

### UI 配置常量

#### 社交安全等级配色 🆕

```python
SAFETY_ZONE_COLORS = {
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
```

#### 情绪配置映射（社交对象视角）

```python
EMOTION_CONFIG = {
    "happy": {
        "emoji": "😊", "zone": "safe",
        "label": "对方开心",
        "tip": "对方心情不错，可以继续交流"
    },
    "angry": {
        "emoji": "😡", "zone": "danger",
        "label": "对方生气",
        "tip": "对方可能不开心，建议暂停或道歉"
    },
    "fear": {
        "emoji": "😨", "zone": "danger",
        "label": "对方紧张",
        "tip": "对方有些紧张，轻声说话保持距离"
    },
    "sad": {
        "emoji": "😢", "zone": "warning",
        "label": "对方难过",
        "tip": "对方情绪低落，安静陪伴即可"
    },
    "surprise": {
        "emoji": "😲", "zone": "safe",
        "label": "对方惊讶",
        "tip": "对方很惊讶，等待对方回应"
    },
    "disgust": {
        "emoji": "🤢", "zone": "danger",
        "label": "对方不适",
        "tip": "对方不太舒服，暂停当前交流"
    },
    "neutral": {
        "emoji": "😐", "zone": "neutral",
        "label": "对方平静",
        "tip": "对方表情平静，自然交流即可"
    }
}
```

#### 社交信号与安全等级映射

| 社交信号 | 安全等级 | 背景色 | 含义 |
|----------|----------|--------|------|
| positive | safe | 绿色 | 对方情绪积极，可继续交流 |
| warning | warning | 黄色 | 对方情绪低落，需要注意 |
| danger | danger | 红色 | 对方负面情绪，建议保持距离 |
| neutral | neutral | 灰蓝 | 对方表情平静，正常交流 |

---

## 启动方式

```bash
# 激活虚拟环境（如果有）
cd d:\MyTest\vibe-lens

# 启动 Streamlit 应用
streamlit run app.py
```

### 端口配置
- 默认端口: `8501`
- 自定义端口: `streamlit run app.py --server.port 8080`

---

## 资源清理

UI 层会在以下时机自动调用 `translator.stop()` 释放资源：

1. **程序正常退出**: 通过 `atexit.register(stop_translator)` 注册
2. **页面关闭/刷新**: Streamlit 会触发 Python 进程退出

### 手动停止
```python
from app import stop_translator
stop_translator()
```

---

## 版本历史

| 版本 | 日期 | 变更说明 |
|------|------|----------|
| 1.0.0 | 2024-01 | 初始版本发布 |
| 3.0.0 | 2024-12 | 新增社交安全等级配色、社交对象视角 UI |

---

## 许可证

MIT License - Vibe-Lens Project
