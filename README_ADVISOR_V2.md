# Vibe-Lens Advisor V2 模块联动说明书

## 📌 概述

Advisor V2 是 Vibe-Lens 系统的智脑决策层重构版本，实现了"全情绪覆盖"且"基于持续时间"的 AI 社交建议功能。

### 核心升级

| 特性 | V1 | V2 |
|------|----|----|
| 触发机制 | 轮询预警状态 | 回调事件驱动 |
| 参数输入 | 情绪简报文本 | (emotion, duration, scenario) |
| 情绪覆盖 | 仅危险信号 | 全部 7 种情绪 |
| 时间感知 | 无 | LLM 理解持续时间 |

---

## 🔄 新触发机制详解

### 触发时机

```
┌─────────────────────────────────────────────────────────┐
│                    Translator                            │
│                                                          │
│  ┌──────────────┐     ┌──────────────┐                   │
│  │ 情绪切换检测  │────▶│ 立即触发回调  │  duration = 0   │
│  └──────────────┘     └──────────────┘                   │
│                                                          │
│  ┌──────────────┐     ┌──────────────┐                   │
│  │ 持续时间检测  │────▶│ 时间点触发    │  5s / 15s / 30s │
│  └──────────────┘     └──────────────┘                   │
│                                                          │
└─────────────────────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│                     Advisor V2                           │
│                                                          │
│  _on_emotion_trigger(emotion, duration, scenario)        │
│         │                                                │
│         ▼                                                │
│  ┌──────────────┐     ┌──────────────┐                   │
│  │ 构建 Prompt   │────▶│ 调用 MiniMax  │                  │
│  └──────────────┘     └──────────────┘                   │
│         │                                                │
│         ▼                                                │
│  ┌──────────────┐                                        │
│  │ 更新建议文本  │                                        │
│  └──────────────┘                                        │
└─────────────────────────────────────────────────────────┘
```

### 触发条件说明

| 触发类型 | 条件 | 传参 |
|----------|------|------|
| 情绪切换 | 从 A 情绪变为 B 情绪 | `(B, 0, scenario)` |
| 5秒持续 | 同一情绪持续达到 5 秒 | `(emotion, 5, scenario)` |
| 15秒持续 | 同一情绪持续达到 15 秒 | `(emotion, 15, scenario)` |
| 30秒持续 | 同一情绪持续达到 30 秒 | `(emotion, 30, scenario)` |

---

## 📊 参数传递流程图

```mermaid
graph TB
    A[Observer 检测情绪] --> B[Translator 处理]
    B --> C{情绪状态变化?}
    C -->|是| D[触发回调 duration=0]
    C -->|否| E{达到时间点?}
    E -->|5s/15s/30s| F[触发回调 duration=N]
    E -->|否| G[继续计时]
    
    D --> H[Advisor._on_emotion_trigger]
    F --> H
    
    H --> I[获取场景上下文]
    I --> J[构建 V2 Prompt]
    J --> K[调用 MiniMax API]
    K --> L{API 成功?}
    L -->|是| M[返回 AI 建议]
    L -->|否| N[返回降级建议]
    
    M --> O[更新 _latest_advice]
    N --> O
    O --> P[UI 轮询获取]
```

---

## ⏱️ 建议生成的时间节点说明

### LLM 时间理解原则

系统 Prompt 中嵌入了时间理解指导：

| 持续时间 | 语义理解 | 建议策略 |
|----------|----------|----------|
| 0 秒 | 情绪刚刚发生变化 | 观察性建议，不急于行动 |
| 5 秒 | 情绪已稳定 | 值得关注，可以回应 |
| 15 秒 | 情绪持续较长 | 需要更积极的行动 |
| 30 秒 | 情绪很稳定 | 可以考虑更深入的互动 |

### 示例输出

```
# 情绪切换时 (duration=0)
输入: emotion=happy, duration=0, scenario=Classroom
输出: "对方开心了，可以互动"

# 情绪持续 5 秒
输入: emotion=happy, duration=5, scenario=Classroom  
输出: "对方开心稳定，继续交流"

# 情绪持续 15 秒
输入: emotion=sad, duration=15, scenario=Home
输出: "对方不快已久，安静陪伴"

# 情绪持续 30 秒
输入: emotion=neutral, duration=30, scenario=Office
输出: "氛围平静稳定，自然工作"
```

---

## ⚠️ 错误处理和降级策略

### 错误处理流程

```
API 调用
    │
    ├── 成功 ──▶ 返回 AI 生成建议（截取前 15 字）
    │
    └── 失败
         │
         ├── 超时 (10s) ──▶ 使用本地降级建议
         ├── 网络错误 ──▶ 使用本地降级建议
         └── 其他异常 ──▶ 使用本地降级建议
```

### 降级建议策略 (V2)

V2 版本的降级建议支持时间感知：

```python
# 基于持续时间的后缀
duration >= 30: 后缀 = "已久"
duration >= 15: 后缀 = "较长"  
duration >= 5:  后缀 = "中"
duration < 5:   后缀 = ""

# 示例
base_advice = "对方很开心，可以继续"
duration = 15
final_advice = "对方很开心，可以继续较长"
```

### 场景感知降级

优先级：场景特定建议 > 通用建议

```python
SCENE_FALLBACK_ADVICE = {
    "Classroom": {
        "angry": "老师可能严厉，保持专注",
        "neutral": "正常上课状态，继续听讲",
    },
    "Hospital": {
        "fear": "紧张很正常，轻声安慰",
    }
}
```

---

## 🚀 性能优化建议

### 1. 线程池配置

```python
# V2 使用 2 个工作线程，支持并发生成
self._executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="AdvisorWorker")
```

### 2. 回调异步化

Translator 的回调触发是异步的，不会阻塞主循环：

```python
threading.Thread(
    target=callback,
    args=(emotion, duration, scenario),
    daemon=True
).start()
```

### 3. API 超时配置

```python
MINIMAX_CONFIG = {
    "timeout": 10  # 超时时间（秒）
}
```

### 4. 建议缓存

当前建议会被缓存在 `_latest_advice` 中，UI 可以随时获取而不触发新的 API 调用。

---

## 🔗 模块接口说明

### Translator 新增接口

```python
# 注册 Advisor 回调
translator.register_advisor_callback(callback_fn)

# 取消回调
translator.unregister_advisor_callback(callback_fn)

# 设置场景上下文
translator.set_scenario(scenario: str)

# 获取当前情绪详情
translator.get_current_emotion_info() -> dict
# 返回: {"emotion": "happy", "duration": 12, "scenario": "Classroom", "signal": "positive"}
```

### Advisor V2 接口

```python
# 启动（自动注册回调）
advisor.start() -> bool

# 停止（自动取消回调）
advisor.stop()

# 获取最新建议
advisor.get_latest_advice() -> Optional[str]
# 返回: None (无建议) | "" (生成中) | "建议文本"

# 检查是否正在生成
advisor.is_generating -> bool
```

---

## 📝 配置参数说明

### Translator 配置

```python
# 触发时间点（秒）
ADVISOR_TRIGGER_POINTS = [5, 15, 30]

# 冷却时间（防抖）
EMOTION_SWITCH_COOLDOWN = 0.5  # 500ms
```

### Advisor 配置

```python
# API 配置
MINIMAX_CONFIG = {
    "timeout": 10,
    "model": "abab6.5s-chat",
    "max_tokens": 50
}

# 输出限制
MAX_ADVICE_LENGTH = 15  # 汉字
```

---

## 🧪 测试验证

### 单元测试命令

```bash
# 测试 Translator 触发机制
python -m pytest tests/test_translator_triggers.py -v

# 测试 Advisor V2 API 调用
python -m pytest tests/test_advisor_v2.py -v
```

### 集成测试

```bash
# 使用模拟模式测试完整流程
python advisor.py --mock

# 验证输出：
# [HH:MM:SS] Advisor 触发: happy/0s/General - 情绪发生变化
# [HH:MM:SS] AI 建议生成成功: 对方开心了，继续交流
```

---

## 📌 版本历史

| 版本 | 日期 | 变更说明 |
|------|------|----------|
| 2.0.0 | 2026-01-17 | 重构为回调触发机制，支持三参数输入 |
| 1.0.0 | - | 初始版本，轮询预警状态 |
