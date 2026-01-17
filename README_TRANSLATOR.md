# Vibe-Lens 逻辑重构层模块 (The Translator)

## 模块概述

`VibeTranslator` 是 Vibe-Lens 的状态压缩引擎，负责将底层情绪观察器的原始状态流转化为结构化的**社交对象情绪简报**。该模块采用去重采样策略，仅在情绪状态发生变化时记录数据，有效防止后续模块（如 LLM Agent）的 Context 爆炸。

### 核心定位
- **目标**：将社交对象的情绪数据转化为可理解的社交信号
- **语言视角**：以"对方"视角描述社交对象的情绪状态
- **信号分类**：将情绪分类为 danger/warning/positive/neutral 四种社交信号

### 核心特性
- **状态压缩**：每秒采样，仅记录状态变化
- **历史追踪**：维护最近 10 条状态变化记录
- **语义简报**：生成“对方情绪轨迹”格式的摘要
- **社交信号分类**：自动将情绪转化为安全等级
- **预警触发**：自动检测社交危险信号
- **Advisor 触发机制** 🆕：基于情绪切换和持续时间的回调触发

---

## 快速开始

### 最简用法（单例调用）

```python
from translator import VibeTranslator

# 创建翻译器（自动管理 Observer 生命周期）
translator = VibeTranslator()
translator.start()

# 获取社交对象情绪简报
summary = translator.get_vibe_summary()
print(summary)
# 输出示例: "对方情绪轨迹(30s): Neutral(20s) -> Surprise(2s) -> Happy(8s) [积极信号]"

# 获取社交信号等级
signal = translator.get_social_signal()
print(signal)  # 'positive' | 'warning' | 'danger' | 'neutral'

# 检查预警状态
if translator.is_alert_active:
    print("检测到社交危险信号！")

# 完成后停止
translator.stop()
```

### 使用上下文管理器

```python
from translator import VibeTranslator

with VibeTranslator() as translator:
    # 在此块内使用翻译器
    print(translator.get_vibe_summary())
    print(f"预警状态: {translator.is_alert_active}")
# 退出时自动停止并释放资源
```

---

## API 接口文档

### 构造函数

```python
VibeTranslator(
    observer: Optional[EmotionObserver] = None,
    auto_start_observer: bool = True
)
```

#### 参数说明

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `observer` | EmotionObserver | None | Observer 实例，为 None 时自动创建 |
| `auto_start_observer` | bool | True | 是否在 start() 时自动启动 Observer |

---

### start() 方法

```python
def start(self) -> bool
```

启动翻译器，开始状态轮询线程。

#### 返回值
- `True`: 启动成功
- `False`: 启动失败（通常是 Observer 启动失败）

#### 异常
- `RuntimeError`: 如果翻译器已在运行中

---

### stop() 方法

```python
def stop(self) -> None
```

停止翻译器并释放所有资源。此方法是幂等的。

---

### get_vibe_summary() 方法

```python
def get_vibe_summary(self) -> str
```

**这是外部模块获取社交对象情绪简报的主要接口。**

获取当前社交对象的情绪变化轨迹，返回纯文本格式，适合直接传递给 LLM 或显示在 UI 上。

#### 返回值

返回格式化的字符串：

```
"对方情绪轨迹(30s): Neutral(20s) -> Surprise(2s) -> Happy(8s) [积极信号]"
```

后缀标签含义：
- `[危险信号]` - 对方显示负面情绪（angry/fear/disgust）
- `[警示信号]` - 对方情绪低落（sad）
- `[积极信号]` - 对方情绪积极（happy/surprise）
- `[中性信号]` - 对方表情平静（neutral）

若无数据则返回：`"暂无情绪数据"`

#### 线程安全性
此方法是线程安全的，可以从任何线程随时调用。

---

### get_social_signal() 方法 🆕

```python
def get_social_signal(self) -> str
```

**这是外部模块获取社交信号等级的主要接口。**

根据当前社交对象的情绪返回社交安全等级，用于 UI 背景色和行为建议。

#### 返回值

| 返回值 | 含义 | 对应情绪 |
|--------|------|----------|
| `'danger'` | 社交危险信号 | angry, fear, disgust |
| `'warning'` | 社交警示信号 | sad |
| `'positive'` | 社交积极信号 | happy, surprise |
| `'neutral'` | 社交中性信号 | neutral |

#### 使用示例

```python
signal = translator.get_social_signal()

if signal == 'danger':
    print("⚠️ 社交危险区 - 对方可能不开心")
elif signal == 'warning':
    print("⚠️ 社交警示区 - 对方情绪低落")
elif signal == 'positive':
    print("✅ 社交安全区 - 对方情绪积极")
else:
    print("◯ 正常交流区 - 对方表情平静")
```

#### 线程安全性
此方法是线程安全的，可以从任何线程随时调用。

---

### is_alert_active 属性

```python
@property
def is_alert_active(self) -> bool
```

**这是外部模块查询社交危险预警状态的主要接口。**

#### 返回值
- `True`: 社交危险/警示信号持续超过阈值
- `False`: 当前无预警

#### 触发条件
- 危险信号 (angry/fear/disgust) 持续超过 3 秒
- 警示信号 (sad) 持续超过 5 秒

#### 线程安全性
此属性是线程安全的，可以从任何线程随时访问。

---

### get_history() 方法

```python
def get_history(self) -> List[Dict]
```

获取历史队列的完整副本（高级用法）。

#### 返回值

```python
[
    {"timestamp": "10:30:15", "emotion": "neutral", "duration": 20},
    {"timestamp": "10:30:35", "emotion": "happy", "duration": 8},
    ...
]
```

---

### register_advisor_callback() 方法 🆕

```python
def register_advisor_callback(self, callback: callable) -> None
```

注册 Advisor 触发回调函数，在情绪变化或持续时间达到触发点时被调用。

#### 参数

| 参数 | 类型 | 说明 |
|------|------|------|
| `callback` | callable | 回调函数，签名为 `(emotion: str, duration: int, scenario: str) -> None` |

#### 触发条件

1. **情绪切换时**：从 A 情绪变为 B 情绪，`duration=0`
2. **持续时间触发**：同一情绪稳定持续达到 5s/15s/30s

#### 使用示例

```python
def my_advisor_handler(emotion: str, duration: int, scenario: str):
    print(f"情绪: {emotion}, 持续: {duration}秒, 场景: {scenario}")
    # 调用 AI API 生成建议...

translator.register_advisor_callback(my_advisor_handler)
```

---

### unregister_advisor_callback() 方法 🆕

```python
def unregister_advisor_callback(self, callback: callable) -> bool
```

取消注册 Advisor 触发回调函数。

#### 返回值
- `True`: 取消成功
- `False`: 未找到该回调

---

### set_scenario() 方法 🆕

```python
def set_scenario(self, scenario: str) -> None
```

设置当前场景上下文，将被传递给 Advisor 回调。

#### 参数

| 参数 | 类型 | 说明 |
|------|------|------|
| `scenario` | str | 场景标识符，如 'Classroom', 'Hospital', 'General' 等 |

---

### get_current_emotion_info() 方法 🆕

```python
def get_current_emotion_info(self) -> dict
```

获取当前情绪的详细信息，包含情绪类型、持续时间、场景和社交信号。

#### 返回值

```python
{
    "emotion": "happy",     # 当前情绪
    "duration": 12,         # 持续时间（秒）
    "scenario": "Classroom",# 场景上下文
    "signal": "positive"    # 社交信号
}
```

---

## 数据结构说明

### 社交信号分类系统 🆕

情绪状态映射到四种社交信号：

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

### 历史记录格式

每条记录包含以下字段：

| 字段 | 类型 | 说明 |
|------|------|------|
| `timestamp` | str | 状态开始时间 (HH:MM:SS) |
| `emotion` | str | 情绪状态 |
| `duration` | int | 持续时间（秒） |

### 社交信号定义

以下情绪被分类为不同的社交信号：

| 信号类型 | 情绪 | 含义 | 建议行动 |
|----------|------|------|----------|
| 危险 | angry, fear, disgust | 对方显示负面情绪 | 保持距离、暂停交流 |
| 警示 | sad | 对方情绪低落 | 安静陪伴、简短回应 |
| 积极 | happy, surprise | 对方情绪积极 | 继续交流、可以互动 |
| 中性 | neutral | 对方表情平静 | 自然交流 |

### 预警触发条件

当以上社交危险/警示信号**连续持续超过阈值**时，`is_alert_active` 变为 `True`：
- 危险信号: 3 秒阈值
- 警示信号: 5 秒阈值

---

## 集成示例

### 与 UI 模块集成

```python
from translator import VibeTranslator

class VibeLensUI:
    def __init__(self):
        # 创建单例翻译器
        self.translator = VibeTranslator()
    
    def start(self):
        self.translator.start()
        self._update_loop()
    
    def _update_loop(self):
        while True:
            # 获取简报并更新 UI
            summary = self.translator.get_vibe_summary()
            self.display_summary(summary)
            
            # 检查预警
            if self.translator.is_alert_active:
                self.show_alert_notification()
            
            time.sleep(1)
```

### 与 LLM Agent 集成

```python
from translator import VibeTranslator

class EmotionAwareAgent:
    def __init__(self):
        self.translator = VibeTranslator()
        self.translator.start()
    
    def get_context_for_llm(self) -> str:
        """
        生成传递给 LLM 的上下文信息
        简报格式紧凑，不会造成 Context 爆炸
        """
        summary = self.translator.get_vibe_summary()
        alert = "⚠️ 用户情绪需要关注" if self.translator.is_alert_active else ""
        return f"用户情绪状态: {summary}\n{alert}"
```

### 共享 Observer 实例

如果其他模块已创建 Observer，可以共享使用：

```python
from observer import EmotionObserver
from translator import VibeTranslator

# 外部创建并管理 Observer
observer = EmotionObserver()
observer.start()

# 传入已有 Observer，翻译器不会自动启停它
translator = VibeTranslator(
    observer=observer,
    auto_start_observer=False  # 不自动管理 Observer
)
translator.start()

# ... 使用翻译器 ...

# 需要手动停止 Observer
translator.stop()
observer.stop()
```

---

## 重要说明

### 1. 本模块自动管理线程

- **无需手动创建线程**：调用 `start()` 后，轮询线程自动在后台运行
- **无需手动同步**：所有公开方法都是线程安全的
- **自动资源清理**：支持上下文管理器，也可手动调用 `stop()`

### 2. 推荐的单例模式

```python
# 应用全局只需要一个翻译器实例
class App:
    _translator = None
    
    @classmethod
    def get_translator(cls) -> VibeTranslator:
        if cls._translator is None:
            cls._translator = VibeTranslator()
            cls._translator.start()
        return cls._translator
```

### 外部模块接口速查

| 需求 | 接口 | 返回类型 |
|------|------|----------|
| 获取情绪简报 | `get_vibe_summary()` | str |
| 获取社交信号 | `get_social_signal()` | str |
| 查询预警状态 | `is_alert_active` | bool |
| 获取详细历史 | `get_history()` | List[Dict] |
| 获取当前情绪详情 🆕 | `get_current_emotion_info()` | dict |
| 注册 Advisor 回调 🆕 | `register_advisor_callback()` | None |
| 设置场景上下文 🆕 | `set_scenario()` | None |

---

## 配置参数

以下参数在类中定义为常量，如需修改可继承覆盖：

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `SAMPLING_INTERVAL` | 1.0 秒 | 状态采样间隔 |
| `HISTORY_MAX_LENGTH` | 10 | 历史队列最大长度 |
| `DANGER_ALERT_THRESHOLD` | 3 秒 | 危险信号预警阈值 |
| `WARNING_ALERT_THRESHOLD` | 5 秒 | 警示信号预警阈值 |
| `DANGER_SIGNALS` | {angry, fear, disgust} | 危险信号集合 |
| `WARNING_SIGNALS` | {sad} | 警示信号集合 |
| `POSITIVE_SIGNALS` | {happy, surprise} | 积极信号集合 |
| `ADVISOR_TRIGGER_POINTS` 🆕 | [5, 15, 30] | Advisor 触发时间点（秒） |
| `EMOTION_SWITCH_COOLDOWN` 🆕 | 0.5 秒 | 情绪切换冷却时间 |

---

## 依赖项

### 必需依赖

本模块依赖 `observer.py` (The Observer 模块)

```python
from observer import EmotionObserver
```

### 标准库依赖

- `threading`
- `time`
- `collections.deque`
- `datetime`
- `logging`

---

## 版本历史

| 版本 | 日期 | 变更说明 |
|------|------|----------|
| 1.0.0 | 2024-01 | 初始版本发布 |
| 2.0.0 | 2024-12 | 新增社交信号分类系统、get_social_signal() 方法，更新简报格式 |
| 3.0.0 | 2026-01 | 新增 Advisor 回调触发机制，支持情绪切换/持续时间触发 |

---

## 许可证

MIT License - Vibe-Lens Project
