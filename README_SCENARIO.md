# Vibe-Lens 场景感知层模块 (The ScenarioHub)

## 模块概述

`ScenarioHub` 是 Vibe-Lens 项目的物理场景识别模块，负责识别用户当前所处的环境（如教室、医院、超市等）。该模块采用**高内聚低耦合**的设计原则，仅负责场景识别，不参与任何建议生成逻辑。

### 核心定位
- **目标**：识别物理环境场景，为 Advisor 提供上下文信息
- **主要方案**：Places365 深度学习场景分类
- **降级方案**：基于物体关键词的场景推断
- **性能要求**：确保场景检测不影响主情绪识别流程（<45ms）

### 支持的场景类别

| 场景标识符 | 描述 | 典型特征 |
|-----------|------|---------|
| `Classroom` | 教室/学校 | 黑板、课桌、投影仪 |
| `Office` | 办公室 | 电脑、打印机、办公椅 |
| `Hospital` | 医院 | 病床、轮椅、医疗设备 |
| `Supermarket` | 超市 | 购物车、收银台、货架 |
| `Restaurant` | 餐厅 | 餐桌、菜单、餐具 |
| `Street` | 街道 | 交通灯、斑马线、车辆 |
| `Home` | 家庭 | 沙发、电视、冰箱 |
| `Library` | 图书馆 | 书架、阅读灯 |
| `Gym` | 健身房 | 跑步机、哑铃 |
| `Park` | 公园 | 长椅、树木、喷泉 |
| `Station` | 车站 | 站台、售票机 |
| `Mall` | 商场 | 扶梯、展示柜 |
| `Unknown` | 未知 | 无法识别 |
| `General` | 一般 | 默认/通用场景 |

---

## API 接口文档

### 构造函数

```python
ScenarioHub(
    detection_interval: float = 5.0,
    confidence_threshold: float = 0.3,
    gpu_memory_threshold: int = 512,
    cpu_threshold: int = 70,
    force_fallback: bool = False,
    simulated_scene: Optional[str] = None
)
```

#### 参数说明

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `detection_interval` | float | 5.0 | 场景检测间隔（秒） |
| `confidence_threshold` | float | 0.3 | 置信度阈值，低于此值返回 General |
| `gpu_memory_threshold` | int | 512 | GPU 显存阈值（MB），低于此值启用降级模式 |
| `cpu_threshold` | int | 70 | CPU 使用率阈值（%），高于此值启用降级模式 |
| `force_fallback` | bool | False | 强制使用关键词降级方案 |
| `simulated_scene` | str | None | 模拟场景（优先级最高） |

---

### detect_context() 方法

```python
def detect_context(self) -> str
```

**核心接口**：获取当前场景上下文字符串。

#### 返回值
- `str`: 标准化场景标识符（如 `"Classroom"`, `"Hospital"`）

#### 线程安全性
此方法是线程安全的，可以从任何线程随时调用。

#### 示例
```python
hub = ScenarioHub()
hub.start()
scene = hub.detect_context()  # 返回 "Classroom"
```

---

### get_scene_state() 方法

```python
def get_scene_state(self) -> SceneState
```

获取完整的场景状态信息。

#### 返回值

```python
@dataclass
class SceneState:
    scene: str = "General"              # 场景标识符
    confidence: float = 0.0             # 检测置信度 (0.0-1.0)
    method: str = "default"             # 检测方法
    timestamp: float = 0.0              # 检测时间戳
    objects_detected: List[str] = None  # 检测到的物体
```

#### 方法类型（method）说明

| 值 | 说明 |
|----|------|
| `places365` | 使用 Places365 深度学习模型检测 |
| `keyword` | 使用关键词触发方案检测 |
| `simulated` | 命令行模拟场景 |
| `default` | 默认/初始状态 |

---

### get_context_description() 方法

```python
def get_context_description(self) -> str
```

获取场景的自然语言描述，可供 LLM 理解。

#### 返回值示例
```
"当前场景: 教室/学校环境，检测到 黑板、课桌、投影仪 等物体"
```

---

### set_simulated_scene() 方法

```python
def set_simulated_scene(self, scene: str) -> None
```

运行时动态设置模拟场景（用于 Demo 演示）。

#### 参数
- `scene`: 场景名称（如 `"Classroom"`, `"Hospital"`）

---

## 模块集成指南

### 数据流架构

```
Observer ──────► ScenarioHub ──────► Advisor
 (视频帧)         (场景字符串)      (上下文权重)
```

### 1. 与 Observer 集成

ScenarioHub 通过 Observer 的视频帧数据进行场景分析：

```python
from observer import EmotionObserver
from scenario_hub import ScenarioHub

# 创建实例
observer = EmotionObserver()
hub = ScenarioHub()

# 关联 Observer
hub.set_observer(observer)

# 启动服务
observer.start()
hub.start()

# 获取场景
scene = hub.detect_context()  # "Classroom"
```

### 2. 与 Advisor 集成

在 `advisor.py` 中添加场景上下文权重：

```python
# advisor.py 中的修改示例

from scenario_hub import ScenarioHub

class VibeAdvisor:
    def __init__(self, translator, scenario_hub: ScenarioHub = None):
        self._translator = translator
        self._scenario_hub = scenario_hub
        # ... 其他初始化代码
    
    def _generate_advice_async(self) -> None:
        """异步生成 AI 建议"""
        # 获取情绪简报
        vibe_summary = self._translator.get_vibe_summary()
        
        # 获取场景上下文（如果可用）
        context_info = ""
        if self._scenario_hub:
            scene = self._scenario_hub.detect_context()
            context_desc = self._scenario_hub.get_context_description()
            context_info = f"\n场景上下文: {context_desc}"
        
        # 调用 AI API（包含场景信息）
        advice = self._call_minimax_api(vibe_summary + context_info)
        # ...
```

### 3. 完整集成示例

```python
from observer import EmotionObserver
from translator import VibeTranslator
from advisor import VibeAdvisor
from scenario_hub import ScenarioHub

# 创建所有模块实例
observer = EmotionObserver()
translator = VibeTranslator(observer=observer)
scenario_hub = ScenarioHub()

# 关联 Observer 到 ScenarioHub
scenario_hub.set_observer(observer)

# 启动服务
observer.start()
translator.start()
scenario_hub.start()

# 创建带场景感知的 Advisor
advisor = VibeAdvisor(translator, scenario_hub=scenario_hub)
advisor.start()

# 使用
while True:
    emotion = observer.get_current_state()
    scene = scenario_hub.detect_context()
    advice = advisor.get_latest_advice()
    
    print(f"场景: {scene}, 情绪: {emotion}")
    if advice:
        print(f"建议: {advice}")
    
    time.sleep(1)
```

---

## 场景影响策略

### LLM 上下文权重调整

不同场景下，对"脸色"的解读应有所不同：

| 场景 | 情绪解读策略 | 说明 |
|------|-------------|------|
| `Classroom` | 专注、严肃为正常 | 学生上课时表情严肃属正常 |
| `Hospital` | 担忧、焦虑为常见 | 医院环境本身易引发紧张情绪 |
| `Office` | 中性、专注为主 | 工作场合表情较为克制 |
| `Restaurant` | 轻松、愉快预期 | 就餐环境期望较好情绪 |
| `Park` | 放松、愉快预期 | 休闲场合表情应较为轻松 |

### 系统提示词集成示例

```python
# 在 Advisor 的系统提示词中集成场景上下文

CONTEXT_AWARE_PROMPT = """你是一位专业的自闭症社交教练。

场景上下文：{scene_context}

根据当前场景调整你的解读策略：
- 在【教室】中，对方专注或严肃的表情是正常的学习状态
- 在【医院】中，紧张或担忧的表情较为常见，不必过度解读
- 在【餐厅】中，对方表情应较为轻松，若显得不悦需要关注

你的输入是：来自 Translator 的社交对象情绪简报
你的任务是：结合场景特点，给出10字以内的社交行动指令
"""
```

---

## 命令行参数配置

### 启动脚本用法（推荐）

项目提供了两个启动脚本，支持场景模拟参数：

#### PowerShell 脚本 (start.ps1)

```powershell
# 正常启动（自动场景检测）
.\start.ps1

# 模拟指定场景
.\start.ps1 -scene Classroom   # 教室场景
.\start.ps1 -scene Hospital    # 医院场景
.\start.ps1 -scene Office      # 办公室场景
.\start.ps1 -scene Restaurant  # 餐厅场景

# 显示帮助
.\start.ps1 -help
```

#### CMD 批处理脚本 (start.bat)

```cmd
REM 正常启动（自动场景检测）
start.bat

REM 模拟指定场景
start.bat Classroom   # 教室场景
start.bat Hospital    # 医院场景
start.bat Office      # 办公室场景
start.bat Restaurant  # 餐厅场景

REM 显示帮助
start.bat help
```

#### 支持的场景列表

| 场景参数 | 描述 | 图标 |
|---------|------|------|
| `Classroom` | 教室/学校环境 | 🏫 |
| `Office` | 办公室环境 | 🏢 |
| `Hospital` | 医院环境 | 🏥 |
| `Supermarket` | 超市环境 | 🛒 |
| `Restaurant` | 餐厅环境 | 🍽️ |
| `Street` | 街道环境 | 🛣️ |
| `Home` | 家庭环境 | 🏠 |
| `Library` | 图书馆环境 | 📚 |
| `Gym` | 健身房环境 | 🏋️ |
| `Park` | 公园环境 | 🌳 |
| `Station` | 车站环境 | 🚉 |
| `Mall` | 商场环境 | 🏬 |

---

### Python 直接运行

```bash
# 自动检测模式
python scenario_hub.py

# 模拟教室场景
python scenario_hub.py --simulate-scene=Classroom

# 覆盖为医院场景（同 --simulate-scene）
python scenario_hub.py --scene-override=Hospital

# 强制使用降级方案
python scenario_hub.py --force-fallback

# 自定义检测间隔（每10秒检测一次）
python scenario_hub.py --interval=10

# 调整置信度阈值
python scenario_hub.py --confidence=0.5

# 列出所有支持的场景
python scenario_hub.py --list-scenes
```

### 参数优先级

```
命令行参数 > 自动检测 > 默认值
```

| 参数 | 优先级 | 说明 |
|------|--------|------|
| `--scene-override` | 最高 | 完全覆盖检测结果 |
| `--simulate-scene` | 次高 | 模拟场景模式 |
| 自动检测 | 中 | Places365 或关键词检测 |
| 默认值 | 最低 | 返回 "General" |

### 在应用启动脚本中集成

```python
# start.py 或 app.py 中

import argparse
from scenario_hub import ScenarioHub

# 解析场景相关参数
parser = argparse.ArgumentParser()
parser.add_argument("--simulate-scene", type=str, default=None)
parser.add_argument("--scene-interval", type=float, default=5.0)
args = parser.parse_args()

# 创建带命令行参数的 ScenarioHub
hub = ScenarioHub(
    detection_interval=args.scene_interval,
    simulated_scene=args.simulate_scene
)
```

---

## 性能参数配置

### 检测频率调优

| 场景 | 推荐间隔 | 说明 |
|------|---------|------|
| 实时 Demo | 2-3秒 | 快速响应，CPU 占用高 |
| 标准使用 | 5秒（默认） | 平衡性能与响应 |
| 后台运行 | 10-15秒 | 节省资源 |
| 节能模式 | 30秒+ | 最低资源消耗 |

```python
# 高响应模式
hub = ScenarioHub(detection_interval=2.0)

# 节能模式
hub = ScenarioHub(detection_interval=15.0)

# 运行时动态调整
hub.set_detection_interval(10.0)
```

### 资源阈值配置

```python
# 高端设备配置
hub = ScenarioHub(
    gpu_memory_threshold=1024,  # 1GB GPU 阈值
    cpu_threshold=80            # 80% CPU 阈值
)

# 低端设备配置（更早降级）
hub = ScenarioHub(
    gpu_memory_threshold=256,   # 256MB GPU 阈值
    cpu_threshold=50,           # 50% CPU 阈值
    force_fallback=True         # 直接使用降级方案
)
```

### 性能监控

```python
hub = ScenarioHub()
hub.start()

# 检查当前模式
if hub.is_fallback_mode:
    print("正在使用降级模式（关键词触发）")
else:
    print("正在使用 Places365 模型")

# 获取检测间隔
print(f"当前检测间隔: {hub.detection_interval}s")
```

---

## 错误处理和异常情况

### 常见错误及应对

| 错误情况 | 表现 | 处理方式 |
|---------|------|---------|
| Observer 未关联 | 检测返回 General | 调用 `set_observer()` |
| Places365 加载失败 | 自动降级到关键词模式 | 无需处理 |
| 帧获取失败 | 跳过本次检测 | 等待下次检测周期 |
| 置信度过低 | 返回 General | 可调整 `confidence_threshold` |
| 检测超时（>45ms） | 记录警告日志 | 考虑使用降级模式 |

### 推荐的错误处理模式

```python
from scenario_hub import ScenarioHub, SceneCategory

def safe_get_scene(hub: ScenarioHub) -> str:
    """安全获取场景，带错误处理"""
    try:
        scene = hub.detect_context()
        
        # 验证场景有效性
        valid_scenes = {s.value for s in SceneCategory}
        if scene not in valid_scenes:
            return SceneCategory.GENERAL.value
        
        return scene
        
    except Exception as e:
        logging.error(f"场景检测错误: {e}")
        return SceneCategory.UNKNOWN.value
```

### 降级处理策略

```python
hub = ScenarioHub()
hub.start()

# 获取场景状态
state = hub.get_scene_state()

if state.method == "default":
    # 尚未检测到有效场景
    print("等待场景检测...")
elif state.method == "simulated":
    # 使用模拟场景
    print(f"模拟场景: {state.scene}")
elif state.confidence < 0.5:
    # 低置信度，建议不依赖场景信息
    print(f"低置信度场景 ({state.confidence:.0%}): {state.scene}")
else:
    # 正常使用
    print(f"当前场景: {state.scene}")
```

---

## 不同场景下的建议生成差异

### 场景-情绪-建议矩阵

| 场景 | 情绪 | 建议差异 |
|------|------|---------|
| `Classroom` | angry | "老师可能在批评，保持安静" |
| `Hospital` | fear | "医院环境易紧张，正常现象" |
| `Restaurant` | sad | "对方心情不好，关心询问" |
| `Office` | neutral | "工作中表情克制，继续交流" |
| `Park` | happy | "对方心情愉快，可以多聊" |

### 集成到 Advisor 的建议生成

```python
# 场景特定的降级建议映射
SCENE_FALLBACK_ADVICE = {
    "Classroom": {
        "angry": "老师可能严厉，保持专注",
        "fear": "不用紧张，认真听讲",
        "sad": "同学可能遇到困难，课后关心"
    },
    "Hospital": {
        "angry": "对方可能焦虑，耐心等待",
        "fear": "紧张很正常，轻声安慰",
        "sad": "给予支持，安静陪伴"
    },
    "Office": {
        "angry": "工作压力大，稍后再谈",
        "neutral": "正常工作状态，继续交流",
        "sad": "关心同事，适时帮助"
    }
}

def get_scene_aware_fallback(scene: str, emotion: str) -> str:
    """获取场景感知的降级建议"""
    scene_advice = SCENE_FALLBACK_ADVICE.get(scene, {})
    return scene_advice.get(emotion, FALLBACK_ADVICE.get(emotion, "观察后再行动"))
```

---

## 依赖项

### 必需依赖

```txt
# 已包含在 requirements.txt 中
opencv-python>=4.8.0
numpy>=1.24.0
```

### 可选依赖（Places365 主方案）

```bash
# 如需使用 Places365 深度学习方案
pip install torch torchvision

# 资源监控（自动降级判断）
pip install psutil
```

### 最小化运行（仅关键词方案）

```bash
# 强制使用降级方案，无需额外依赖
python scenario_hub.py --force-fallback
```

---

## 故障排除

### 1. 场景始终返回 "General"

**可能原因**：
- Observer 未关联
- 置信度阈值过高
- 降级模式下无有效物体特征

**解决方案**：
```python
# 检查 Observer 关联
hub.set_observer(observer)

# 降低置信度阈值
hub = ScenarioHub(confidence_threshold=0.2)

# 检查是否处于降级模式
print(f"降级模式: {hub.is_fallback_mode}")
```

### 2. 检测延迟过高

**可能原因**：
- Places365 模型过重
- CPU 资源不足

**解决方案**：
```bash
# 使用降级方案
python scenario_hub.py --force-fallback

# 或增加检测间隔
python scenario_hub.py --interval=10
```

### 3. 模拟场景不生效

**检查**：
```python
# 确认模拟场景已设置
print(f"模拟场景: {hub._simulated_scene}")

# 运行时动态设置
hub.set_simulated_scene("Classroom")

# 清除模拟场景
hub.clear_simulated_scene()
```

---

## 版本历史

| 版本 | 日期 | 变更说明 |
|------|------|---------|
| 1.0.0 | 2026-01 | 初始版本发布，支持 Places365 和关键词降级方案 |

---

## 许可证

MIT License - Vibe-Lens Project
