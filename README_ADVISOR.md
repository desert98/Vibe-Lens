# Vibe-Lens Agent 智脑层接入指南 (The Advisor)

## 模块概述

`VibeAdvisor` 是 Vibe-Lens 的 AI 决策引擎，接入 MiniMax 大模型，为自闭症用户提供简洁的**社交行动指令**。

### 核心定位
- **角色**：专业自闭症社交教练
- **输入**：来自 Translator 的社交对象情绪简报
- **输出**：10字以内的社交行动指令

### 核心特性
- **异步处理**：使用 ThreadPoolExecutor 确保 AI 请求不阻塞 UI
- **智能触发**：仅在社交危险预警激活且未生成建议时发起请求
- **安全降级**：网络异常时自动返回本地预设建议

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

1. **字数限制**：严禁超过 10 个字
2. **具体动作**：必须包含可执行的社交行动指令
3. **格式规范**："对方[情绪描述]，[建议行动]"

### System Prompt 角色定义

```
你是一位专业的自闭症社交教练。

你的输入是：来自 Translator 的社交对象情绪简报（描述对方当前的情绪状态和变化趋势）。

你的核心任务是：
1. 将复杂的社会信号转化为简单易懂的行为解释
2. 给出具体、可执行的社交行动指令

输出规则：
1. 严格控制在10字以内
2. 必须是具体的行动指令
3. 格式："对方[情绪描述]，建议[行动]"

示例输出：
- "对方皱眉后退，暂停靠近"
- "对方微笑点头，继续交流"
- "对方看起来疲惫，简短结束"
- "对方表情紧张，保持距离"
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

## 架构图

```
┌─────────────────────────────────────────────────────────┐
│                      UI Layer (app.py)                  │
│                                                         │
│   ┌─────────────────┐    ┌─────────────────────────┐   │
│   │ get_advisor()   │───▶│ advisor.get_latest_advice│   │
│   └─────────────────┘    └─────────────────────────┘   │
│                                    │                    │
└────────────────────────────────────│────────────────────┘
                                     │
                                     ▼
┌─────────────────────────────────────────────────────────┐
│                  Advisor Layer (advisor.py)             │
│                                                         │
│   ┌──────────────┐    ┌──────────────────────────────┐ │
│   │ Polling Loop │───▶│ translator.is_alert_active   │ │
│   └──────────────┘    └──────────────────────────────┘ │
│          │                                              │
│          ▼ (on alert)                                   │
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
