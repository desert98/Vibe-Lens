# Vibe-Lens 视觉感知层模块 (The Observer)

## 模块概述

`EmotionObserver` 是 Vibe-Lens 自闭症社交辅助工具的核心视觉处理模块，负责实时捕获摄像头画面并识别**社交对象（他人）的面部情绪**。该模块采用异步架构设计，通过情绪平滑算法过滤噪声数据，输出稳定可靠的社交对象情绪状态。

### 核心定位
- **目标**：识别社交对象（他人）的情绪，为自闭症用户提供社交行动指导
- **人脸锁定算法**：多人场景下，自动锁定距离画面中心最近的人脸
- **结构化输出**：通过 `SocialTargetState` 提供完整的社交对象状态

### 核心特性
- **实时视频处理**：30FPS 摄像头画面捕获
- **智能情绪识别**：基于 DeepFace 的深度学习情绪分析
- **最近中心点优先锁定**：自动追踪最重要的社交对象
- **噪声过滤**：情绪平滑算法确保输出稳定性
- **线程安全**：完整的并发访问保护机制
- **资源管理**：自动化的生命周期管理

---

## API 接口文档

### 构造函数

```python
EmotionObserver(
    camera_id: int = 0,
    analysis_interval_ms: int = 500,
    confidence_threshold: float = 0.6,
    buffer_size: int = 3,
    target_fps: int = 30
)
```

#### 参数说明

| 参数 | 类型 | 默认值 | 说明 |
|------|------|--------|------|
| `camera_id` | int | 0 | 摄像头设备ID，0为系统默认摄像头 |
| `analysis_interval_ms` | int | 500 | 情绪分析间隔（毫秒），控制分析频率 |
| `confidence_threshold` | float | 0.6 | 置信度阈值（0-1），低于此值的结果将被忽略 |
| `buffer_size` | int | 3 | 情绪缓冲区大小，用于平滑算法 |
| `target_fps` | int | 30 | 目标视频帧率 |

#### 异常

- `ValueError`: 当参数值不在有效范围内时抛出

---

### start() 方法

```python
def start(self) -> bool
```

启动情绪观察器，初始化摄像头并启动后台处理线程。

#### 返回值
- `True`: 启动成功
- `False`: 启动失败（摄像头不可用或依赖未安装）

#### 异常
- `RuntimeError`: 如果观察器已在运行中

#### 注意事项
- 首次调用会加载 DeepFace 模型，可能需要 3-10 秒
- 启动失败时会自动清理已分配的资源
- 可通过返回值判断启动是否成功，无需 try-catch

#### 示例
```python
observer = EmotionObserver()
if observer.start():
    print("启动成功")
else:
    print("启动失败，请检查摄像头")
```

---

### stop() 方法

```python
def stop(self) -> None
```

安全停止观察器并释放所有资源。

#### 资源清理说明
- 停止视频捕获线程
- 停止情绪分析线程
- 释放摄像头设备
- 清理内部状态和缓冲区

#### 注意事项
- 方法是幂等的，可以安全地多次调用
- 线程停止有 2 秒超时保护
- 停止后可以再次调用 `start()` 重新启动

---

### get_current_state() 方法

```python
def get_current_state(self) -> str
```

获取当前经过平滑处理的社交对象情绪状态。

> **注意**：此方法保留用于向后兼容，新代码建议使用 `get_social_target_state()` 获取更完整的信息。

#### 返回值
返回一个字符串，表示当前检测到的社交对象情绪状态。

#### 可能的返回值

| 值 | 含义 |
|-----|------|
| `"angry"` | 对方愚怒 |
| `"disgust"` | 对方厌恶 |
| `"fear"` | 对方紧张 |
| `"happy"` | 对方开心 |
| `"sad"` | 对方难过 |
| `"surprise"` | 对方惊讶 |
| `"neutral"` | 对方平静（默认/初始状态） |

#### 线程安全性
此方法是线程安全的，可以从任何线程随时调用。

---

### get_social_target_state() 方法 🆕

```python
def get_social_target_state(self) -> SocialTargetState
```

**这是获取社交对象完整状态的主要接口。**

返回结构化的社交对象状态，包含情绪、置信度、人脸位置、锁定状态等完整信息。

#### 返回值

```python
@dataclass
class SocialTargetState:
    emotion: str = "neutral"       # 社交对象的情绪状态
    confidence: float = 0.0        # 检测置信度 (0.0-1.0)
    face_position: Tuple[int, int] = (0, 0)  # 人脸中心坐标 (x, y)
    is_locked: bool = False        # 是否已锁定目标人脸
    faces_count: int = 0           # 画面中的人脸总数
```

#### 字段说明

| 字段 | 类型 | 说明 |
|------|------|------|
| `emotion` | str | 社交对象的情绪状态（经过平滑处理） |
| `confidence` | float | 情绪检测的置信度，范围 0.0-1.0 |
| `face_position` | Tuple[int, int] | 锁定人脸的中心坐标 (x, y) |
| `is_locked` | bool | 是否成功锁定了社交对象 |
| `faces_count` | int | 当前画面中检测到的人脸数量 |

#### 使用示例

```python
state = observer.get_social_target_state()

if state.is_locked:
    print(f"已锁定社交对象，情绪: {state.emotion}")
    print(f"置信度: {state.confidence:.2f}")
    print(f"人脸位置: {state.face_position}")
    print(f"画面中共有 {state.faces_count} 个人")
else:
    print("未检测到社交对象")
```

#### 线程安全性
此方法是线程安全的，可以从任何线程随时调用。

---

## 数据结构说明

### SocialTargetState 数据类 🆕

用于封装社交对象的完整状态信息：

```python
from dataclasses import dataclass
from typing import Tuple

@dataclass
class SocialTargetState:
    emotion: str = "neutral"              # 社交对象的情绪状态
    confidence: float = 0.0               # 检测置信度 (0.0-1.0)
    face_position: Tuple[int, int] = (0, 0)  # 人脸中心坐标 (x, y)
    is_locked: bool = False               # 是否已锁定目标人脸
    faces_count: int = 0                  # 画面中的人脸总数
```

### 情绪状态字符串格式

返回值为纯小写英文字符串，共 7 种可能值，与 DeepFace 输出保持一致：

```python
SUPPORTED_EMOTIONS = {'angry', 'disgust', 'fear', 'happy', 'sad', 'surprise', 'neutral'}
```

### 人脸锁定算法说明 🆕

当画面中出现多个人脸时，观察器采用**最近中心点优先锁定**算法：

1. 计算画面中心点 `(frame_width/2, frame_height/2)`
2. 计算每个人脸中心点到画面中心的欧几里得距离
3. 选择距离最小的人脸作为社交对象
4. 进行情绪分析并更新状态

```
场景示例：
┌────────────────────────────┐
│  👤              👤         │
│  (远)                        │
│                               │
│           ✖ 画面中心          │
│            👤                │
│           (最近) <- 锁定目标   │
│                               │
└────────────────────────────┘
```

### 状态更新延迟特性

由于采用了情绪平滑算法，状态更新存在以下延迟特性：

1. **分析延迟**：每 500ms（默认）执行一次情绪分析
2. **平滑延迟**：需要连续 3 次（默认）检测到相同情绪才会更新状态
3. **最大响应延迟**：约 1.5 秒（3 × 500ms）

```
时间轴示例：
t=0ms    检测到 happy (置信度 75%) → 缓冲区: [happy]
t=500ms  检测到 happy (置信度 80%) → 缓冲区: [happy, happy]
t=1000ms 检测到 happy (置信度 70%) → 缓冲区: [happy, happy, happy]
                                    → 状态更新为 "happy"
```

### 状态更新规则

状态更新需同时满足以下条件：
1. 同一情绪连续出现 `buffer_size` 次
2. 每次检测的置信度均大于 `confidence_threshold`

---

## 集成示例

### 基础用法

```python
from observer import EmotionObserver
import time

# 创建观察器实例
observer = EmotionObserver()

# 启动观察器
if not observer.start():
    print("无法启动观察器")
    exit(1)

try:
    # 轮询获取情绪状态
    while True:
        emotion = observer.get_current_state()
        print(f"当前情绪: {emotion}")
        time.sleep(0.5)
except KeyboardInterrupt:
    pass
finally:
    # 确保资源被释放
    observer.stop()
```

### 使用上下文管理器

```python
from observer import EmotionObserver
import time

with EmotionObserver() as observer:
    for _ in range(10):
        print(f"情绪: {observer.get_current_state()}")
        time.sleep(1)
# 退出 with 块时自动调用 stop()
```

### 自定义配置

```python
from observer import EmotionObserver

# 更灵敏的配置（响应更快但可能不稳定）
fast_observer = EmotionObserver(
    analysis_interval_ms=200,    # 更频繁的分析
    confidence_threshold=0.5,    # 更低的置信度要求
    buffer_size=2                # 更小的缓冲区
)

# 更稳定的配置（响应较慢但结果更可靠）
stable_observer = EmotionObserver(
    analysis_interval_ms=800,    # 较低的分析频率
    confidence_threshold=0.75,   # 更高的置信度要求
    buffer_size=5                # 更大的缓冲区
)
```

### 与其他模块集成

```python
# 假设存在其他 Vibe-Lens 模块
from observer import EmotionObserver
from feedback_generator import FeedbackGenerator
from ui_controller import UIController

class VibeLensApp:
    def __init__(self):
        self.observer = EmotionObserver()
        self.feedback = FeedbackGenerator()
        self.ui = UIController()
    
    def run(self):
        if not self.observer.start():
            raise RuntimeError("无法启动情绪观察器")
        
        try:
            while self.ui.is_running():
                # 获取当前情绪状态
                emotion = self.observer.get_current_state()
                
                # 生成反馈建议
                suggestion = self.feedback.generate(emotion)
                
                # 更新 UI 显示
                self.ui.update(emotion, suggestion)
        finally:
            self.observer.stop()
```

---

## 异常处理

### 常见错误及应对措施

| 错误情况 | 表现 | 应对措施 |
|---------|------|---------|
| 摄像头不可用 | `start()` 返回 `False` | 检查摄像头连接，确认无其他程序占用 |
| DeepFace 未安装 | `start()` 返回 `False` | 执行 `pip install deepface` |
| 模型下载失败 | 首次启动卡住或报错 | 检查网络连接，模型会自动下载 |
| 重复启动 | 抛出 `RuntimeError` | 先调用 `stop()` 再启动 |

### 推荐的错误处理模式

```python
from observer import EmotionObserver
import logging

logger = logging.getLogger(__name__)

def create_observer() -> EmotionObserver | None:
    """安全创建并启动观察器"""
    try:
        observer = EmotionObserver()
        if observer.start():
            return observer
        else:
            logger.error("观察器启动失败")
            return None
    except ValueError as e:
        logger.error(f"参数配置错误: {e}")
        return None
    except Exception as e:
        logger.error(f"未知错误: {e}")
        return None
```

---

## 性能特征

### 资源占用

| 指标 | 典型值 | 说明 |
|------|--------|------|
| CPU 使用率 | 15-30% | 取决于分析频率和 CPU 性能 |
| 内存占用 | ~300-500MB | 主要为 DeepFace 模型 |
| GPU 使用 | 可选 | 如果安装了 CUDA，会自动使用 GPU |

### 响应时间

| 阶段 | 时间 |
|------|------|
| 首次启动（含模型加载） | 3-10 秒 |
| 再次启动（模型已缓存） | <1 秒 |
| 单次情绪分析 | 50-200ms |
| 状态更新延迟 | 1-2 秒（取决于配置） |

### 优化建议

1. **降低分析频率**：如果不需要高实时性，增加 `analysis_interval_ms`
2. **使用 GPU**：安装 TensorFlow GPU 版本可显著提升性能
3. **调整置信度阈值**：根据实际场景调整 `confidence_threshold`

---

## 依赖项

### 必需依赖

```txt
opencv-python>=4.5.0
deepface>=0.0.75
```

### 安装命令

```bash
pip install opencv-python deepface
```

### 可选依赖（提升性能）

```bash
# GPU 加速支持
pip install tensorflow-gpu

# 或使用更快的后端
pip install onnxruntime-gpu
```

---

## 版本历史

| 版本 | 日期 | 变更说明 |
|------|------|---------|
| 1.0.0 | 2024-01 | 初始版本发布 |
| 2.0.0 | 2024-12 | 新增人脸锁定算法、SocialTargetState 数据结构 |

---

## 许可证

MIT License - Vibe-Lens Project
