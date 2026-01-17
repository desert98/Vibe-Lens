# Vibe-Lens Agent 智脑层接入指南 (The Advisor)

## 模块概述

`VibeAdvisor` 是 Vibe-Lens 的 AI 决策引擎，接入 MiniMax 大模型，为自闭症用户提供简洁的**社交行动指令**。

### 核心定位
- **角色**：专业自闭症儿童社交教练
- **输入**：三参数 (emotion_type, duration_seconds, scenario_context)
- **输出**：15字以内的社交行动指令

### 核心特性 (V2 更新)
- **回调驱动** 🆕：基于 Translator 回调机制，非轮询模式
- **三参数输入** 🆕：情绪类型 + 持续时间 + 场景上下文
- **智能时间感知** 🆕：LLM 理解持续时间的语义
- **全情绪覆盖** 🆕：即使 neutral 也能提供建议
- **异步处理**：使用 ThreadPoolExecutor 确保 AI 请求不阻塞 UI
- **安全降级**：网络异常时自动返回本地预设建议

> 📝 **详细文档**：完整的 V2 模块联动说明请参考 [README_ADVISOR_V2.md](README_ADVISOR_V2.md)

## 触发机制 (V2) 🆕

Advisor V2 采用回调驱动模式，由 Translator 自动触发：

| 触发时机 | 条件 | 传参 |
|----------|------|------|
| 情绪切换 | 从 A 情绪变为 B 情绪 | `(B, 0, scenario)` |
| 5秒持续 | 同一情绪持续达到 5 秒 | `(emotion, 5, scenario)` |
| 15秒持续 | 同一情绪持续达到 15 秒 | `(emotion, 15, scenario)` |
| 30秒持续 | 同一情绪持续达到 30 秒 | `(emotion, 30, scenario)` |

---

## 快速接入

### 1. 初始化 Advisor

在 `app.py` 中，在获取 Translator 单例后初始化 Advisor：

```python
from advisor import VibeAdvisor

def get_advisor(translator: VibeTranslator) -> VibeAdvisor:
    """获取单例 VibeAdvisor 实例"""
    if 'advisor' not in st.session_state:
        advisor = VibeAdvisor(translator)
        advisor.start()
        st.session_state.advisor = advisor
    return st.session_state.advisor
```

### 2. 在主循环中调用

在 `app.py` 的主循环中，替换现有的 `get_social_suggestion()` 调用：

```python
# 获取 AI 建议
advisor = get_advisor(translator)
ai_advice = advisor.get_latest_advice()
```

---

## API 参考

### `get_latest_advice() -> Optional[str]`

获取最新的 AI 建议。**线程安全**，可在主线程中安全调用。

| 返回值 | 含义 | UI 处理建议 |
|--------|------|-------------|
| `None` | 无建议（预警未触发或已解除） | 不显示建议气泡 |
| `""` (空字符串) | 正在生成中 | 显示 "💭 正在思考..." |
| 其他字符串 | 已生成的建议内容 | 显示在建议气泡中 |

### `refresh() -> None`

手动刷新建议状态，清除当前建议并允许重新生成。

**使用场景**：用户点击"换一个建议"按钮。

### `is_generating -> bool`

属性，检查是否正在生成建议中。

---

## UI 集成示例

### 修改建议气泡显示逻辑

在 `app.py` 第 490-493 行附近，修改 `bubble_html` 生成逻辑：

```python
# ----- 6. 更新主区域 -----
# ...

# 构建建议气泡 HTML
bubble_html = ""
if is_alert:
    # 使用 AI 建议替代静态建议
    advisor = get_advisor(translator)
    ai_advice = advisor.get_latest_advice()
    
    if ai_advice is None:
        # 预警刚触发，等待生成
        bubble_html = '<div class="speech-bubble">💭 正在思考...</div>'
    elif ai_advice == "":
        # 正在生成中
        bubble_html = '<div class="speech-bubble">💭 正在思考...</div>'
    else:
        # 显示 AI 生成的建议
        bubble_html = f'<div class="speech-bubble">💡 {ai_advice}</div>'
```

### 完整集成代码片段

```python
# 在文件顶部添加导入
from advisor import VibeAdvisor

# 在 get_translator() 函数后添加
def get_advisor(translator: VibeTranslator) -> VibeAdvisor:
    """获取单例 VibeAdvisor 实例"""
    if 'advisor' not in st.session_state:
        advisor = VibeAdvisor(translator)
        advisor.start()
        st.session_state.advisor = advisor
    return st.session_state.advisor

# 在主循环的适当位置使用
advisor = get_advisor(translator)
ai_advice = advisor.get_latest_advice()
```

---

## 建议内容规范

AI 生成的建议遵循以下规范（由 System Prompt 约束）：

1. **字数限制**：严禁超过 15 个汉字 🆕
2. **具体动作**：必须包含可执行的社交行动指令
3. **格式规范**："对方[情绪描述]，[建议行动]"
4. **时间感知** 🆕：LLM 理解持续时间的语义（短暂/稳定/持久）

### System Prompt 角色定义 (V2)

```
你是一位专业的自闭症儿童社交教练。

你的输入包含三个核心参数：
1. 「情绪类型」：社交对象当前的情绪状态
2. 「持续时间」：该情绪已经持续的秒数
3. 「场景上下文」：当前社交发生的环境

情绪持续时间的理解原则：
- 0秒：情绪刚刚发生变化，可能只是瞬时反应
- 5秒：情绪已稳定，值得关注和回应
- 15秒：情绪持续较长，需要采取更积极的行动
- 30秒：情绪很稳定，可以考虑更深入的互动

输出规则：
1. 严格控制在 15 个汉字以内
2. 语言简单清晰，适合自闭症儿童理解
3. 必须是具体的行动指令
4. 格式："对方[情绪描述]，[建议行动]"

示例输出：
- "对方开心已久，继续交流"
- "对方紧张始现，说话放慢"
- "对方安静中，可以问候"
```

### 本地降级建议

当 API 不可用时，自动返回以下预设建议（社交对象视角）：

| 情绪 | 降级建议 |
|------|----------|
| angry | 对方不开心，先保持距离 |
| fear | 对方有些紧张，轻声说话 |
| disgust | 对方不舒服，暂停交流 |
| sad | 对方情绪低落，安静陪伴 |
| happy | 对方很开心，可以继续 |
| surprise | 对方很惊讶，等待回应 |
| neutral | 对方表情平静，自然交流 |
| default | 观察对方反应再行动 |

---

## 错误处理

Advisor 内置完整的错误处理机制：

- **网络超时**：10 秒超时后自动降级
- **API 错误**：返回本地预设建议
- **异常捕获**：所有异常都被捕获，确保 Demo 不中断

---

## 测试方法

```bash
# 使用真实摄像头测试
python advisor.py

# 使用模拟模式（无需摄像头）
python advisor.py --mock
```

---

## 架构图 (V2 回调驱动)

```
┌─────────────────────────────────────────────────────────┐
│                      UI Layer (app.py)                  │
│                                                         │
│   ┌─────────────────┐    ┌─────────────────────────┐   │
│   │ get_advisor()   │───▶│ advisor.get_latest_advice│   │
│   └─────────────────┘    └─────────────────────────┘   │
└─────────────────────────────────────────────────────────┘
                                     
┌─────────────────────────────────────────────────────────┐
│               Translator Layer (translator.py)          │
│                                                         │
│   ┌──────────────────────────────────────────────────┐ │
│   │  情绪状态计时器 + 触发点检测 (5s/15s/30s)        │ │
│   └──────────────────────────────────────────────────┘ │
│                         │                               │
│                         ▼ (触发回调)                    │
│   ┌──────────────────────────────────────────────────┐ │
│   │  _fire_advisor_callback(emotion, duration, type) │ │
│   └──────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────┘
                         │
                         ▼
┌─────────────────────────────────────────────────────────┐
│                  Advisor Layer (advisor.py)             │
│                                                         │
│   ┌──────────────────────────────────────────────────┐ │
│   │  _on_emotion_trigger(emotion, duration, scenario)│ │
│   └──────────────────────────────────────────────────┘ │
│                         │                               │
│                         ▼ (异步执行)                    │
│   ┌──────────────────────────────────────────────────┐ │
│   │        ThreadPoolExecutor (Async API Call)       │ │
│   │                                                  │ │
│   │   ┌─────────────┐    ┌─────────────────────┐    │ │
│   │   │ MiniMax API │ or │ Fallback Advice     │    │ │
│   │   └─────────────┘    └─────────────────────┘    │ │
│   └──────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────┘
```

---

## 注意事项

1. **单例模式**：确保整个应用只创建一个 Advisor 实例
2. **生命周期**：Advisor 会在应用退出时自动清理资源
3. **线程安全**：所有公开方法都是线程安全的
4. **只读调用**：UI 层仅通过 `get_latest_advice()` 读取数据，不干预内部状态

---

## 版本历史

| 版本 | 日期 | 变更说明 |
|------|------|----------|
| 1.0.0 | 2024-12 | 初始版本，轮询预警状态触发 |
| 2.0.0 | 2026-01 | 重构为回调驱动，支持三参数输入 |
