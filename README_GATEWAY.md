# Vibe-Lens 视频网关模块 (Video Gateway)

## 模块概述

`video_gateway.py` 模块为 Vibe-Lens 系统提供视频文件分析能力，支持用户上传 MP4/MOV 等视频进行离线情绪轨迹分析。此功能主要用于云端部署（魔搭）环境，展示系统对离线视频的全链路处理能力。

### 核心特性

- **接口兼容**：`VideoProcessor` 类实现与 `EmotionObserver` 完全相同的公开 API
- **透明替换**：下游模块（VibeTranslator、PhysicalAnchor、BaselineCalibrator）无需修改代码
- **FPS 同步**：按视频原始帧率播放，支持速度调节
- **情绪轨迹**：记录每帧情绪分析结果，支持时间轴可视化
- **异常处理**：自动处理无效视频格式和损坏文件

---

## API 文档

### VideoProcessor 类

#### 初始化

```python
from video_gateway import VideoProcessor

processor = VideoProcessor(
    analysis_interval_ms=500,    # 情绪分析间隔（毫秒）
    confidence_threshold=0.6,    # 置信度阈值（0-1）
    buffer_size=3,               # 情绪平滑缓冲区大小
    playback_speed=1.0           # 播放速度倍率
)
```

#### 视频加载

```python
# 方式 1: Streamlit 上传文件
uploaded_file = st.file_uploader("上传视频", type=['mp4', 'mov'])
if uploaded_file:
    if processor.load_video(uploaded_file):
        st.success("视频加载成功")

# 方式 2: 文件路径
processor.load_video("/path/to/video.mp4")

# 方式 3: 文件流对象
with open("video.mp4", "rb") as f:
    processor.load_video(f)
```

#### 生命周期控制

```python
# 启动处理器
processor.start()

# 暂停/恢复播放
processor.pause()
processor.resume()

# 跳转到指定时间
processor.seek(position_ms=5000)  # 跳转到第 5 秒

# 设置播放速度
processor.set_playback_speed(2.0)  # 两倍速

# 停止并释放资源
processor.stop()
```

#### 与 EmotionObserver 兼容的 API

```python
# 获取当前情绪状态（与 EmotionObserver 一致）
emotion = processor.get_current_state()
# 返回: 'happy', 'sad', 'angry', 'fear', 'surprise', 'disgust', 'neutral'

# 获取社交对象完整状态
state = processor.get_social_target_state()
# 返回 SocialTargetState 对象:
#   - emotion: str
#   - confidence: float (0-1)
#   - face_position: Tuple[int, int]
#   - is_locked: bool
#   - faces_count: int

# 获取原始情绪分数（用于 BaselineCalibrator）
scores = processor.get_raw_emotion_scores()
# 返回: {'happy': 80.5, 'sad': 2.1, 'angry': 5.2, ...}
```

#### 视频特有 API

```python
# 获取视频信息
info = processor.get_video_info()
# 返回: {
#   'fps': 30.0,
#   'total_frames': 900,
#   'duration_ms': 30000,
#   'duration_seconds': 30.0,
#   'frame_center': (640, 360),
#   'playback_speed': 1.0
# }

# 获取播放进度
progress = processor.get_progress()
# 返回: {
#   'current_ms': 15000,
#   'total_ms': 30000,
#   'percent': 50.0,
#   'current_frame': 450,
#   'total_frames': 900
# }

# 获取情绪轨迹数据（用于可视化）
trajectory = processor.get_emotion_trajectory()
# 返回: [
#   {
#     'timestamp_ms': 0,
#     'emotion': 'neutral',
#     'confidence': 0.85,
#     'scores': {'happy': 5, 'neutral': 85, ...},
#     'frame_index': 0
#   },
#   ...
# ]

# 检查视频是否播放完毕
if processor.is_finished():
    st.info("视频分析完成")
```

---

## 数据契约

### 帧格式规范

`VideoProcessor` 输出的帧格式与 `EmotionObserver` 完全一致：

| 属性 | 格式 | 说明 |
|------|------|------|
| `_current_frame` | `np.ndarray` (BGR) | OpenCV 格式，通过 `_frame_lock` 保护 |
| `_frame_lock` | `threading.Lock` | 帧访问互斥锁 |

### 线程安全保证

所有公开 API 都是线程安全的：
- `get_current_state()` - 通过 `_state_lock` 保护
- `get_social_target_state()` - 通过 `_social_target_lock` 保护
- `get_raw_emotion_scores()` - 通过 `_raw_emotion_lock` 保护
- `get_emotion_trajectory()` - 通过 `_trajectory_lock` 保护

---

## 与 BaselineCalibrator 集成

视频帧可以正确传递给 `BaselineCalibrator` 进行自动校准：

```python
from video_gateway import VideoProcessor
from translator import BaselineCalibrator

# 初始化
processor = VideoProcessor()
calibrator = BaselineCalibrator(calibration_frames=30)

# 加载视频并启动
processor.load_video("test_video.mp4")
processor.start()

# 开始校准
calibrator.start_calibration()

# 校准循环
while not calibrator.is_calibrated():
    raw_scores = processor.get_raw_emotion_scores()
    if raw_scores:
        calibrator.feed_emotion_data(raw_scores)
    time.sleep(0.5)

print("校准完成！基准线:", calibrator.get_baseline())

# 获取差分向量
new_scores = processor.get_raw_emotion_scores()
diff = calibrator.get_normalized_data(new_scores)
print("情绪变化:", diff)
```

---

## 与 app.py 集成示例

### 模式切换实现

```python
# 在侧边栏添加模式选择
input_mode = st.radio(
    "选择数据源",
    ["实时模式(仅限本地)", "上传视频分析"]
)

is_video_mode = (input_mode == "上传视频分析")

if is_video_mode:
    # 视频模式
    uploaded_file = st.file_uploader("上传视频", type=['mp4', 'mov'])
    if uploaded_file:
        processor = create_video_processor(uploaded_file)
        if processor:
            processor.start()
else:
    # 实时模式
    translator = get_translator()
```

### 统一数据获取

```python
# 根据模式获取数据
if is_video_mode and processor and processor.is_running:
    emotion = processor.get_current_state()
    raw_scores = processor.get_raw_emotion_scores()
    frame = get_video_frame(processor)
elif translator and is_translator_running():
    emotion = translator._observer.get_current_state()
    raw_scores = translator._observer.get_raw_emotion_scores()
    frame = get_camera_frame(translator)
```

---

## 情绪轨迹可视化

使用 Plotly 绘制 7 种基本情绪的变化曲线：

```python
import plotly.graph_objects as go

def build_emotion_trajectory_chart(trajectory):
    if len(trajectory) < 2:
        return None
    
    timestamps = [p['timestamp_ms'] / 1000 for p in trajectory]
    
    emotion_config = {
        'happy': {'color': '#4CAF50', 'name': '开心'},
        'sad': {'color': '#2196F3', 'name': '难过'},
        'angry': {'color': '#F44336', 'name': '愤怒'},
        'fear': {'color': '#9C27B0', 'name': '恐惧'},
        'surprise': {'color': '#FF9800', 'name': '惊讶'},
        'disgust': {'color': '#795548', 'name': '厌恶'},
        'neutral': {'color': '#607D8B', 'name': '平静'}
    }
    
    fig = go.Figure()
    
    for emotion, config in emotion_config.items():
        values = [p['scores'].get(emotion, 0) for p in trajectory]
        fig.add_trace(go.Scatter(
            x=timestamps,
            y=values,
            mode='lines',
            name=config['name'],
            line=dict(color=config['color'], width=2)
        ))
    
    fig.update_layout(
        title='📈 情绪轨迹 (The Mood Tracker)',
        xaxis_title='时间 (秒)',
        yaxis_title='情绪强度 (%)',
        height=350
    )
    
    return fig

# 在 Streamlit 中显示
trajectory = processor.get_emotion_trajectory()
chart = build_emotion_trajectory_chart(trajectory)
if chart:
    st.plotly_chart(chart, use_container_width=True)
```

---

## 视频模式与实时模式对比

| 特性 | 实时模式 | 视频模式 |
|------|----------|----------|
| 数据源 | 摄像头 | 上传的视频文件 |
| 部署环境 | 本地 | 本地/云端 |
| ScenarioHub | ✅ 支持 | ❌ 不支持 |
| PhysicalAnchor | ✅ 支持 | ❌ 不支持 |
| BaselineCalibrator | ✅ 支持 | ✅ 支持 |
| AI Advisor | ✅ 支持 | ❌ 使用静态建议 |
| 情绪轨迹可视化 | ❌ 不支持 | ✅ 支持 |
| 播放控制 | ❌ 不适用 | ✅ 播放/暂停/跳转 |

---

## 错误处理

### 常见问题

#### 1. 视频加载失败

```python
if not processor.load_video(file):
    # 可能原因：
    # - 文件格式不支持
    # - 文件已损坏
    # - 文件过大内存不足
    st.error("视频加载失败，请检查文件格式")
```

#### 2. DeepFace 模块未安装

```python
if not processor.start():
    # 可能原因：deepface 未安装
    # 解决方案：pip install deepface
    st.error("启动失败，请确保已安装 deepface")
```

#### 3. 播放卡顿

```python
# 降低分析频率
processor = VideoProcessor(
    analysis_interval_ms=1000  # 每秒分析一次
)

# 或降低播放速度
processor.set_playback_speed(0.5)
```

### 资源清理

```python
# 使用上下文管理器自动清理
with VideoProcessor() as processor:
    processor.load_video("video.mp4")
    processor.start()
    # ... 处理逻辑
# 自动调用 stop() 释放资源

# 或手动清理
try:
    processor.start()
    # ... 处理逻辑
finally:
    processor.stop()  # 确保资源释放
```

---

## 技术约束

1. **内存管理**：视频文件会被写入临时文件，处理完成后自动清理
2. **线程模型**：使用独立的播放线程和分析线程，不阻塞 UI
3. **帧率同步**：按视频原始 FPS 播放，分析频率独立控制
4. **格式支持**：MP4, MOV, AVI, MKV, WebM

---

## 版本历史

- **v1.0.0** - 初始版本
  - 实现 VideoProcessor 类
  - 兼容 EmotionObserver 接口
  - 支持情绪轨迹记录
  - 集成 BaselineCalibrator
