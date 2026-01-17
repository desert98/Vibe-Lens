# Vibe-Lens 模块间通信协议文档

## 概述

本文档定义了 Vibe-Lens 各模块之间的数据流向和通信接口规范，确保模块之间的低耦合和高内聚。

### 系统架构

```
┌─────────────────────────────────────────────────────────────────────────┐
│                            Vibe-Lens 系统架构                            │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│   社交对象(他人)                                                         │
│        │                                                                │
│        ▼                                                                │
│   ┌─────────────┐     ┌─────────────┐     ┌─────────────┐     ┌────────┐│
│   │  Observer   │────▶│  Translator │────▶│   Advisor   │────▶│   UI   ││
│   │ (视觉感知)   │     │ (语义翻译)   │     │ (智脑决策)   │     │(交互层) ││
│   └─────────────┘     └─────────────┘     └─────────────┘     └────────┘│
│        │                    │                   │                  │    │
│        │                    │                   │                  │    │
│        └────────────────────┴───────────────────┴──────────────────┘    │
│                                    │                                    │
│                                    ▼                                    │
│                             自闭症用户辅助                               │
└─────────────────────────────────────────────────────────────────────────┘
```

### 核心定位变化

| 对比项 | 旧定位 | 新定位 |
|--------|--------|--------|
| 监测对象 | 用户自身 | 社交对象（他人） |
| 数据描述 | "你感到..." | "对方目前呈现..." |
| 建议内容 | 自我调节 | 社交行动指令 |
| UI 含义 | 用户情绪 | 社交安全等级 |

---

## 模块通信接口

### 1. Observer → Translator

**调用方式**

```python
# 获取社交对象完整状态
state = observer.get_social_target_state()

# 向后兼容：仅获取情绪字符串
emotion = observer.get_current_state()
```

**数据结构: SocialTargetState**

```python
@dataclass
class SocialTargetState:
    emotion: str = "neutral"              # 社交对象的情绪状态
    confidence: float = 0.0               # 检测置信度 (0.0-1.0)
    face_position: Tuple[int, int] = (0, 0)  # 人脸中心坐标 (x, y)
    is_locked: bool = False               # 是否已锁定目标人脸
    faces_count: int = 0                  # 画面中的人脸总数
```

**示例返回值**

```python
{
    "emotion": "happy",
    "confidence": 0.85,
    "face_position": (320, 240),
    "is_locked": True,
    "faces_count": 2
}
```

**调用频率**: 每秒 1 次（由 Translator 内部轮询）

---

### 2. Translator → Advisor

**调用方式**

```python
# 获取社交对象情绪简报
summary = translator.get_vibe_summary()

# 获取社交信号等级
signal = translator.get_social_signal()

# 检查预警状态
is_alert = translator.is_alert_active
```

**简报格式**

```
"对方情绪轨迹(30s): Neutral(20s) -> Happy(10s) [积极信号]"
```

后缀标签含义：
- `[危险信号]` - 对方显示负面情绪（angry/fear/disgust）
- `[警示信号]` - 对方情绪低落（sad）
- `[积极信号]` - 对方情绪积极（happy/surprise）
- `[中性信号]` - 对方表情平静（neutral）

**社交信号返回值**

| 返回值 | 含义 | 触发情绪 |
|--------|------|----------|
| `'danger'` | 社交危险信号 | angry, fear, disgust |
| `'warning'` | 社交警示信号 | sad |
| `'positive'` | 社交积极信号 | happy, surprise |
| `'neutral'` | 社交中性信号 | neutral |

**调用时机**: 
- `get_vibe_summary()`: Advisor 需要生成建议时
- `get_social_signal()`: UI 需要更新背景色时
- `is_alert_active`: 每次 UI 刷新时检查

---

### 3. Advisor → UI

**调用方式**

```python
# 获取最新的 AI 建议
advice = advisor.get_latest_advice()

# 检查是否正在生成
is_generating = advisor.is_generating

# 手动刷新建议
advisor.refresh()
```

**返回值说明**

| 返回值 | 含义 | UI 处理 |
|--------|------|---------|
| `None` | 无建议（预警未触发） | 不显示建议气泡 |
| `""` (空字符串) | 正在生成中 | 显示 "💭 正在思考..." |
| 非空字符串 | 已生成的建议 | 显示在建议气泡中 |

**建议格式规范**

```
"对方[情绪描述]，[建议行动]"
```

示例：
- `"对方皱眉后退，暂停靠近"`
- `"对方微笑点头，继续交流"`
- `"对方表情紧张，保持距离"`

**调用时机**: 每次 UI 刷新（约 500ms）

---

### 4. Translator → UI（直接访问）

**调用方式**

```python
# 获取社交对象当前情绪
emotion = translator._observer.get_current_state()

# 获取情绪持续时间
history = translator.get_history()
duration = history[-1]["duration"] if history else 0
```

**返回值**

情绪字符串：`"happy"` | `"angry"` | `"fear"` | `"sad"` | `"surprise"` | `"disgust"` | `"neutral"`

---

## 信号分类系统

### 情绪到信号映射

```python
# 社交危险信号 - 需要立即关注
DANGER_SIGNALS = {'angry', 'fear', 'disgust'}

# 社交警示信号 - 需要注意
WARNING_SIGNALS = {'sad'}

# 社交积极信号 - 可以继续交流
POSITIVE_SIGNALS = {'happy', 'surprise'}

# 社交中性信号
NEUTRAL_SIGNALS = {'neutral'}
```

### 信号到安全等级映射

```python
SIGNAL_TO_ZONE = {
    'positive': 'safe',     # 绿色安全区
    'warning': 'warning',   # 黄色警示区
    'danger': 'danger',     # 红色危险区
    'neutral': 'neutral'    # 灰蓝中性区
}
```

### 预警触发阈值

| 信号类型 | 阈值 | 说明 |
|----------|------|------|
| 危险信号 | 3秒 | angry/fear/disgust 持续3秒触发预警 |
| 警示信号 | 5秒 | sad 持续5秒触发预警 |

---

## UI 安全等级配色

```python
SAFETY_ZONE_COLORS = {
    "safe": {
        "bg": "#2E7D32",          # 深绿色
        "text": "#FFFFFF",
        "zone_label": "社交安全区"
    },
    "warning": {
        "bg": "#F9A825",          # 琥珀色
        "text": "#333333",
        "zone_label": "社交警示区"
    },
    "danger": {
        "bg": "#C62828",          # 深红色
        "text": "#FFFFFF",
        "zone_label": "社交危险区"
    },
    "neutral": {
        "bg": "#37474F",          # 蓝灰色
        "text": "#FFFFFF",
        "zone_label": "正常交流区"
    }
}
```

---

## 典型数据流示例

### 场景：检测到社交对象生气

```
时间线:
t=0s   Observer 检测到 angry (置信度 75%)
       └─> Translator 记录状态变化
       
t=1s   Observer 继续检测 angry (置信度 80%)
       └─> Translator 更新持续时间
       
t=3s   angry 持续 3 秒，超过危险信号阈值
       └─> Translator: is_alert_active = True
       └─> Advisor 触发 AI 建议生成
       
t=3.5s Advisor 收到 AI 响应
       └─> advice = "对方不开心，先保持距离"
       
t=4s   UI 刷新
       └─> 背景变为红色（danger zone）
       └─> 显示 "社交危险区" 标签
       └─> 气泡显示 AI 建议
       └─> 语音播报建议（如未静音）
```

### 场景：社交对象情绪好转

```
时间线:
t=0s   当前状态: angry, is_alert_active = True
       └─> UI 显示红色背景 + AI 建议

t=1s   Observer 检测到 neutral
       └─> Translator 记录状态变化
       └─> is_alert_active = False（情绪好转）
       
t=2s   UI 刷新
       └─> 背景变为灰蓝色（neutral zone）
       └─> 显示 "正常交流区" 标签
       └─> 隐藏建议气泡
```

---

## 线程安全保证

所有公开接口都是线程安全的：

| 模块 | 接口 | 线程安全 |
|------|------|----------|
| Observer | `get_current_state()` | ✅ |
| Observer | `get_social_target_state()` | ✅ |
| Translator | `get_vibe_summary()` | ✅ |
| Translator | `get_social_signal()` | ✅ |
| Translator | `is_alert_active` | ✅ |
| Translator | `get_history()` | ✅ |
| Advisor | `get_latest_advice()` | ✅ |
| Advisor | `is_generating` | ✅ |

---

## 版本兼容性

### 向后兼容接口

以下旧接口仍可使用，但建议使用新接口：

| 旧接口 | 新接口 | 说明 |
|--------|--------|------|
| `observer.get_current_state()` | `observer.get_social_target_state()` | 新接口返回更完整信息 |
| `EMOTION_CONFIG[...]["suggestion"]` | `EMOTION_CONFIG[...]["tip"]` | 字段重命名 |

### 新增接口 (v2.0+)

| 模块 | 新增接口 | 版本 |
|------|----------|------|
| Observer | `get_social_target_state()` | 2.0 |
| Observer | `SocialTargetState` 数据类 | 2.0 |
| Translator | `get_social_signal()` | 2.0 |
| UI | `SAFETY_ZONE_COLORS` 配置 | 3.0 |

---

## 许可证

MIT License - Vibe-Lens Project
