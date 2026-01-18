# Vibe-Lens 交互门控模块 (Interaction Gatekeeper)

> 用户与感知层的协议转换器 - 权限检测与引导界面

## 模块概述

InteractionGatekeeper 是 Vibe-Lens 系统的交互门控组件，负责检测摄像头权限状态，引导用户开启权限，并在权限开启后执行15秒强制校准流程，确保系统建立个体化基准线。

### 核心价值

- **权限状态侦测**：自动检测浏览器是否已获得摄像头访问权限
- **引导渲染**：在 UI 显著位置生成交互卡片，提供清晰的用户引导
- **契约化交互**：通过状态标志位通知 Observer 模块何时开始抓取
- **15秒强制逻辑**：开启摄像头后强制倒计时15秒，同步显示 BaselineCalibrator 运行状态

---

## 1. 模块描述

**定义为"用户与感知层的协议转换器"**

InteractionGatekeeper 作为用户界面与底层感知模块（Observer、Calibrator）之间的桥梁，负责：

1. 检测摄像头权限状态
2. 在权限未授予时显示引导界面
3. 在权限授予后执行15秒强制校准流程
4. 通过状态标志位通知其他模块系统就绪状态

---

## 2. 接口规范

### 2.1 初始化接口

#### `init_interaction() -> None`

初始化引导界面，在 UI 显著位置生成交互卡片。

**调用时机**：
- 在 `app.py` 主循环中持续调用
- 每次页面刷新时调用

**功能**：
- 自动检测权限状态
- 根据状态渲染不同的引导界面：
  - 未开启权限：显示"激活数字感官"按钮
  - 已开启权限：显示"正在建立个体基准..."的进度反馈

**示例**：
```python
from interaction_gatekeeper import get_gatekeeper

gatekeeper = get_gatekeeper()
gatekeeper.init_interaction()
```

---

### 2.2 系统就绪检查接口

#### `check_system_ready() -> bool`

检查系统是否就绪，这是与 `app.py` 通信的主要接口函数。

**返回值**：
- `True`：系统已就绪，Observer 可以开始抓取帧
- `False`：系统未就绪，应继续显示引导界面

**调用时机**：
- 在 `app.py` 中决定是否启动 Observer 时调用
- 在需要判断系统状态时调用

**示例**：
```python
from interaction_gatekeeper import check_system_ready

if check_system_ready():
    # 系统已就绪，可以开始使用
    observer.start()
else:
    # 系统未就绪，继续显示引导界面
    pass
```

---

### 2.3 校准状态检查接口

#### `is_calibrated() -> bool`

返回布尔值，告知 Advisor 模块基准校准是否完成。

**返回值**：
- `True`：校准完成，可以开始生成建议
- `False`：校准未完成，应等待或显示校准进度

**调用时机**：
- Advisor 模块在生成建议前调用
- 用于判断是否可以开始提供社交指导

**示例**：
```python
from interaction_gatekeeper import get_gatekeeper

gatekeeper = get_gatekeeper()
if gatekeeper.is_calibrated():
    # 可以开始生成建议
    advice = advisor.get_latest_advice()
else:
    # 等待校准完成
    pass
```

---

## 3. 依赖声明

### 3.1 模块依赖

本模块仅依赖于前端 UI 状态，不耦合底层的 Translator 或 ScenarioHub 逻辑。

**依赖项**：
- `streamlit`：用于 UI 渲染
- `st.session_state`：用于状态管理

**不依赖**：
- ❌ 不直接操作 OpenCV 帧
- ❌ 不调用 Translator 或 ScenarioHub 的方法
- ❌ 不直接操作 Observer 的帧数据

### 3.2 状态标志位

模块通过以下 `session_state` 键与其他模块通信：

- `gatekeeper_system_ready`：系统就绪标志位（bool）
- `gatekeeper_permission_status`：权限状态（PermissionStatus 枚举）
- `gatekeeper_calibration_start_time`：校准开始时间（float）

---

## 4. 集成指南

### 4.1 在 app.py 中集成

#### 步骤 1：导入模块

```python
from interaction_gatekeeper import get_gatekeeper, check_system_ready
```

#### 步骤 2：在主循环中初始化引导界面

```python
def main():
    # ... 其他初始化代码 ...
    
    # 初始化交互门控器
    gatekeeper = get_gatekeeper()
    
    while True:
        # 初始化引导界面（持续调用以更新状态）
        gatekeeper.init_interaction()
        
        # 检查系统是否就绪
        if check_system_ready():
            # 系统已就绪，可以开始使用 Observer
            if not is_translator_running():
                translator = get_translator()
                translator.start()
        else:
            # 系统未就绪，不启动 Observer
            pass
        
        # ... 其他主循环代码 ...
        time.sleep(0.5)
```

#### 步骤 3：在 Observer 启动前检查状态

```python
def get_translator() -> VibeTranslator:
    """获取单例 VibeTranslator 实例"""
    if 'translator' not in st.session_state or st.session_state.translator is None:
        # 检查系统是否就绪
        if not check_system_ready():
            logger.info("系统未就绪，等待权限授予和校准完成")
            return None
        
        translator = VibeTranslator()
        if translator.start():
            st.session_state.translator = translator
            st.session_state.translator_started = True
        else:
            st.session_state.translator = translator
            st.session_state.translator_started = False
    return st.session_state.translator
```

---

### 4.2 在 Advisor 中集成

#### 检查校准状态

```python
from interaction_gatekeeper import get_gatekeeper

class VibeAdvisor:
    def get_latest_advice(self) -> Optional[str]:
        """获取最新的 AI 建议"""
        # 检查校准是否完成
        gatekeeper = get_gatekeeper()
        if not gatekeeper.is_calibrated():
            # 校准未完成，返回 None 或提示信息
            return None
        
        # 校准完成，可以生成建议
        # ... 生成建议的逻辑 ...
```

---

## 5. 交互文案

### 5.1 初始状态文案

**未开启权限时显示**：

```
🔍
发现社交噪音

请开启 Vibe-Lens 摄像头权限，为您找回消失的信号。

[🌟 激活数字感官]
```

### 5.2 校准状态文案

**正在建立个体基准时显示**：

```
⚙️
正在建立个体基准...

正在读取您的个体特征底色。我们拒绝标准答案，正在为您生成专属的社交翻译基准...

[进度条：倒计时 X 秒]
[校准器进度：已采样 X/30 帧]
```

---

## 6. 15秒强制逻辑

### 6.1 设计哲学

在用户开启摄像头后，系统强制执行15秒倒计时，并同步显示 BaselineCalibrator 的运行状态，确保游客理解"动态校准"的设计哲学。

### 6.2 执行流程

1. **权限授予检测**：检测到 Observer 成功启动后，记录开始时间
2. **强制倒计时**：显示15秒倒计时进度条
3. **校准器同步**：同时显示 BaselineCalibrator 的采样进度
4. **状态转换**：15秒后，检查校准器是否就绪，如果就绪则设置系统就绪标志

### 6.3 状态转换图

```
UNKNOWN → GRANTED → CALIBRATING → READY
   ↓         ↓           ↓           ↓
 DENIED    (检测到权限)  (15秒倒计时)  (系统就绪)
```

---

## 7. 技术细节

### 7.1 权限检测机制

模块通过检查 Observer 的运行状态来判断权限：

```python
if translator._observer._running:
    # 权限已授予
    status = PermissionStatus.GRANTED
else:
    # 权限可能被拒绝
    status = PermissionStatus.DENIED
```

### 7.2 状态标志位通信

模块通过 `session_state` 中的状态标志位与其他模块通信：

- **Observer 模块**：检查 `gatekeeper_system_ready` 标志位，决定是否开始抓取帧
- **Advisor 模块**：调用 `is_calibrated()` 方法，判断是否可以生成建议
- **Calibrator 模块**：通过检查校准器状态，同步显示校准进度

### 7.3 UI 渲染

引导界面使用固定定位的卡片，覆盖在主界面之上：

- **z-index: 10000**：确保卡片显示在最上层
- **居中定位**：使用 `position: fixed` 和 `transform: translate(-50%, -50%)` 实现居中
- **渐变背景**：使用渐变色增强视觉吸引力

---

## 8. 故障排查

### 8.1 权限检测失败

**问题**：权限已授予但模块未检测到

**解决方案**：
1. 检查 Observer 是否成功启动
2. 检查 `translator._observer._running` 状态
3. 查看日志中的权限检测信息

### 8.2 15秒倒计时不显示

**问题**：权限已授予但倒计时卡片未显示

**解决方案**：
1. 检查 `gatekeeper_calibration_start_time` 是否已设置
2. 检查 `init_interaction()` 是否在主循环中调用
3. 检查权限状态是否为 `GRANTED` 或 `CALIBRATING`

### 8.3 系统就绪标志未设置

**问题**：15秒已过但系统就绪标志仍为 `False`

**解决方案**：
1. 检查 BaselineCalibrator 是否已校准完成
2. 调用 `gatekeeper.get_status()` 查看详细状态
3. 检查校准器是否在15秒内完成了校准

---

## 9. 版本历史

| 版本 | 日期 | 变更说明 |
|------|------|---------|
| 1.0.0 | 2024-01 | 初始版本，实现权限检测、引导界面和15秒强制逻辑 |

---

## 10. 参考资料

- [Streamlit Session State](https://docs.streamlit.io/library/api-reference/session-state)
- [BaselineCalibrator 文档](./README_CALIBRATOR.md)
- [Observer 模块文档](./README_OBSERVER.md)
