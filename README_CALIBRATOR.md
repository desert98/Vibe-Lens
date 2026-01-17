# Vibe-Lens 基准线校准器 (Baseline Calibrator)

> 第7个核心模块 - 消除个体化面部特征差异，提高情绪变化检测精度

## 模块概述

BaselineCalibrator 是 Vibe-Lens 系统的情绪基准线校准组件，通过建立个体化的情绪基准线，将绝对情绪值转换为相对变化量（差分向量），帮助系统更精确地检测社交对象的情绪波动。

### 核心价值

- **消除个体差异**：不同人的"中性表情"对应的情绪数据分布不同，校准器建立个体化基线
- **相对变化检测**：输出差分向量而非绝对值，更准确反映情绪变化趋势
- **无缝降级**：未校准时自动返回原始数据，确保系统鲁棒性

---

## 1. UI 集成指南

### 1.1 触发校准流程

```python
import streamlit as st
from translator import BaselineCalibrator

# 在 session_state 中初始化校准器
if 'calibrator' not in st.session_state:
    st.session_state.calibrator = BaselineCalibrator(calibration_frames=30)

calibrator = st.session_state.calibrator

# 校准按钮
col1, col2 = st.columns(2)
with col1:
    if st.button("🎯 开始校准", disabled=calibrator.is_calibrating()):
        calibrator.start_calibration()
        st.rerun()

with col2:
    if st.button("↩️ 取消校准", disabled=not calibrator.is_calibrating()):
        calibrator.cancel_calibration()
        st.rerun()
```

### 1.2 实时进度条显示

校准过程中，UI 应显示 1-30 帧的实时采样进度：

```python
# 进度条组件
if calibrator.is_calibrating():
    progress = calibrator.get_calibration_progress()
    
    # 显示进度条
    st.progress(
        progress['percent'] / 100,
        text=f"校准中... {progress['current']}/{progress['total']} 帧"
    )
    
    # 显示已用时间
    st.caption(f"⏱️ 已用时间: {progress['elapsed_seconds']}s")
    
    # 提示用户保持静止
    st.info("📷 请让社交对象保持自然表情，正在采集基准数据...")
```

### 1.3 数据输入循环

在主循环中持续输入情绪数据：

```python
# 从 Observer 获取原始情绪数据（DeepFace 返回的 emotion 字典）
def get_raw_emotion_from_deepface(observer):
    """从 Observer 获取原始情绪百分比数据"""
    # 这里需要访问 DeepFace 的原始 emotion 分数
    # 格式: {'angry': 5.2, 'happy': 80.5, 'neutral': 10.1, ...}
    state = observer.get_social_target_state()
    # 注意：需要从 DeepFace 分析结果中获取完整的 emotion 字典
    return raw_emotion_dict

# 主循环中
if calibrator.is_calibrating():
    raw_emotion = get_raw_emotion_from_deepface(observer)
    calibrator.feed_emotion_data(raw_emotion)
```

### 1.4 校准完成反馈

```python
# 校准状态显示
if calibrator.is_calibrated():
    stats = calibrator.get_stats()
    st.success(f"✅ 基准线已建立 (校准于 {stats['last_calibration_time']})")
    
    # 显示基准线数据（可选）
    with st.expander("📊 查看基准线详情"):
        baseline = calibrator.get_baseline()
        for emotion, value in baseline.items():
            st.write(f"- {emotion}: {value:.1f}%")
else:
    st.warning("⚠️ 未校准 - 点击「开始校准」建立个体化基准线")
```

### 1.5 更新频率建议

| 场景 | 建议频率 | 说明 |
|------|---------|------|
| 进度条更新 | 每帧更新 | 实时反馈校准进度 |
| 状态检查 | 每秒 1 次 | 检查 `is_calibrated()` |
| 完整统计刷新 | 每 5 秒 | 刷新 `get_stats()` 信息 |

---

## 2. Advisor (Agent) 集成指南

### 2.1 接收差分向量数据

校准器输出的核心是"差分向量"——情绪相对于基准线的变化量：

```python
from translator import BaselineCalibrator

calibrator = BaselineCalibrator()

# 假设已完成校准，现在处理新数据
raw_emotion = {
    'angry': 8.5,
    'disgust': 0.2,
    'fear': 1.1,
    'happy': 75.3,
    'sad': 2.5,
    'surprise': 5.2,
    'neutral': 7.2
}

# 获取差分向量
diff_vector = calibrator.get_normalized_data(raw_emotion)
# 输出示例:
# {
#     'angry': +3.2,      # 比基准线高 3.2%（愤怒情绪上升）
#     'disgust': -0.5,
#     'fear': +0.1,
#     'happy': +5.8,      # 比基准线高 5.8%（更开心）
#     'sad': -1.3,
#     'surprise': +2.1,
#     'neutral': -9.4     # 比基准线低 9.4%（中性减少）
# }
```

### 2.2 基于"情绪变化量"生成建议

**核心思路**：Advisor 应关注情绪的**相对变化**而非**绝对值**。

```python
def generate_social_advice(diff_vector: dict, threshold: float = 5.0) -> str:
    """
    基于差分向量生成社交建议
    
    Args:
        diff_vector: 差分向量数据
        threshold: 显著变化阈值（默认 5%）
    
    Returns:
        str: 社交建议文本
    """
    advice_parts = []
    
    # 检测显著变化
    significant_changes = {
        emotion: change
        for emotion, change in diff_vector.items()
        if abs(change) >= threshold
    }
    
    if not significant_changes:
        return "对方情绪稳定，可以继续当前话题。"
    
    # 根据变化类型生成建议
    for emotion, change in significant_changes.items():
        if emotion == 'angry' and change > 0:
            advice_parts.append(f"⚠️ 对方愤怒情绪上升了 {change:.1f}%，建议放慢语速、降低音量")
        elif emotion == 'happy' and change > 0:
            advice_parts.append(f"✅ 对方开心程度提升了 {change:.1f}%，当前话题效果很好")
        elif emotion == 'sad' and change > 0:
            advice_parts.append(f"💭 对方悲伤情绪增加了 {change:.1f}%，考虑表达关心")
        elif emotion == 'fear' and change > 0:
            advice_parts.append(f"🔸 对方紧张程度上升了 {change:.1f}%，尝试让气氛轻松一些")
        elif emotion == 'neutral' and change < -10:
            advice_parts.append("📢 对方情绪有明显波动，注意观察变化趋势")
    
    return "\n".join(advice_parts) if advice_parts else "情绪变化在正常范围内。"
```

### 2.3 完整数据获取

使用 `get_raw_with_diff()` 同时获取原始数据和差分数据：

```python
# 获取完整数据包
full_data = calibrator.get_raw_with_diff(raw_emotion)

# full_data 结构:
# {
#     'raw': {'angry': 8.5, 'happy': 75.3, ...},        # 原始数据
#     'baseline': {'angry': 5.3, 'happy': 69.5, ...},  # 基准线
#     'diff': {'angry': +3.2, 'happy': +5.8, ...},     # 差分向量
#     'is_calibrated': True,
#     'dominant_change': 'happy'  # 变化最大的情绪
# }

# 在 prompt 中使用
prompt = f"""
当前情绪分析（已校准）:
- 原始情绪: {full_data['raw']}
- 个体基准线: {full_data['baseline']}
- 情绪变化: {full_data['diff']}
- 主要变化: {full_data['dominant_change']} 情绪

请基于上述"情绪变化量"而非绝对值，生成针对性的社交建议。
注意：正值表示该情绪相对于对方的正常状态有所增强，负值表示减弱。
"""
```

### 2.4 差分数据在建议生成中的应用示例

```python
class EmotionAwareAdvisor:
    """情绪感知型社交建议生成器"""
    
    EMOTION_CHANGE_PROMPTS = {
        'angry': {
            'increase': "对方的愤怒情绪正在上升，这可能是因为谈话内容触及敏感点。",
            'decrease': "对方的愤怒情绪正在消退，继续保持当前的沟通方式。"
        },
        'happy': {
            'increase': "对方变得更加开心，说明当前互动很成功。",
            'decrease': "对方的愉悦感在降低，考虑调整话题或表达方式。"
        },
        'sad': {
            'increase': "对方似乎变得有些难过，可能需要更多的情感支持。",
            'decrease': "对方的悲伤情绪在缓解，这是积极的信号。"
        }
    }
    
    def build_context(self, diff_vector: dict, threshold: float = 3.0) -> str:
        """构建差分上下文描述"""
        context_parts = []
        
        for emotion, change in diff_vector.items():
            if abs(change) < threshold:
                continue
            
            direction = 'increase' if change > 0 else 'decrease'
            prompts = self.EMOTION_CHANGE_PROMPTS.get(emotion, {})
            
            if direction in prompts:
                context_parts.append(
                    f"- {prompts[direction]} (变化量: {change:+.1f}%)"
                )
        
        return "\n".join(context_parts) if context_parts else "对方情绪平稳，无显著变化。"
```

---

## 3. 技术规格说明

### 3.1 类方法签名

```python
class BaselineCalibrator:
    """情绪基准线校准器"""
    
    def __init__(
        self,
        calibration_frames: int = 30,       # 校准帧数（建议20-60）
        auto_recalibrate: bool = False,     # 是否自动重新校准
        recalibrate_interval: int = 300     # 自动校准间隔（秒）
    ) -> None: ...
    
    def start_calibration(self) -> bool:
        """开始校准，返回是否成功开始"""
    
    def feed_emotion_data(self, emotion_data: Dict[str, float]) -> bool:
        """输入一帧情绪数据，返回是否成功"""
    
    def get_normalized_data(self, emotion_data: Dict[str, float]) -> Dict[str, float]:
        """获取差分向量，未校准时返回原始数据"""
    
    def get_raw_with_diff(self, emotion_data: Dict[str, float]) -> Dict[str, any]:
        """获取完整数据包（原始+基准线+差分）"""
    
    def is_calibrated(self) -> bool:
        """检查是否已完成校准"""
    
    def is_calibrating(self) -> bool:
        """检查是否正在校准中"""
    
    def get_calibration_progress(self) -> Dict[str, any]:
        """获取校准进度信息"""
    
    def get_baseline(self) -> Optional[Dict[str, float]]:
        """获取当前基准线数据"""
    
    def reset(self) -> None:
        """重置校准状态"""
    
    def cancel_calibration(self) -> bool:
        """取消当前校准过程"""
    
    def get_stats(self) -> Dict[str, any]:
        """获取校准器统计信息"""
```

### 3.2 数据流图

```
┌─────────────────────────────────────────────────────────────────────┐
│                        数据流转过程                                   │
└─────────────────────────────────────────────────────────────────────┘

    ┌──────────┐        ┌──────────────────┐        ┌──────────────┐
    │ DeepFace │ ──────►│ BaselineCalibrator│───────►│   Advisor    │
    │ 原始数据  │        │                  │        │   差分建议   │
    └──────────┘        └──────────────────┘        └──────────────┘
         │                      │
         │                      ▼
         │              ┌──────────────┐
         │              │   校准阶段    │
         │              │ ┌──────────┐ │
         │              │ │ deque    │ │ ◄─── 存储 N 帧样本
         │              │ │ 采样数据  │ │
         │              │ └──────────┘ │
         │              │      │       │
         │              │      ▼       │
         │              │ ┌──────────┐ │
         │              │ │计算均值   │ │ ◄─── 建立基准线
         │              │ │ baseline │ │
         │              │ └──────────┘ │
         │              └──────────────┘
         │
         ▼
    ┌─────────────────────────────────────────────┐
    │              标准化阶段                       │
    │                                             │
    │   原始数据: {angry: 8.5, happy: 75.3, ...}  │
    │                    │                        │
    │                    ▼                        │
    │   基准线:   {angry: 5.3, happy: 69.5, ...}  │
    │                    │                        │
    │                    ▼                        │
    │   差分向量: {angry: +3.2, happy: +5.8, ...} │ ◄─── 输出
    │                                             │
    └─────────────────────────────────────────────┘
```

### 3.3 性能指标

| 指标 | 值 | 说明 |
|------|------|------|
| 校准时间 | 15-30s | 取决于帧率（默认30帧，约0.5s/帧） |
| 内存占用 | ~2KB | 30帧 × 7情绪 × float(8字节) |
| 计算延迟 | <1ms | 差分计算为简单减法 |
| 线程安全 | ✅ | 内部使用 Lock 保护 |

### 3.4 配置参数

| 参数 | 默认值 | 范围 | 说明 |
|------|--------|------|------|
| `calibration_frames` | 30 | 10-100 | 校准帧数，越多越稳定 |
| `auto_recalibrate` | False | - | 是否自动重新校准 |
| `recalibrate_interval` | 300 | 60-3600 | 自动校准间隔（秒） |

### 3.5 情绪数据格式

**输入格式** (DeepFace 原始数据)：
```python
{
    'angry': 5.2,      # 百分比 0-100
    'disgust': 0.1,
    'fear': 2.3,
    'happy': 80.5,
    'sad': 1.2,
    'surprise': 3.1,
    'neutral': 7.6
}
```

**输出格式** (差分向量)：
```python
{
    'angry': -2.1,     # 负值 = 比基准线低
    'disgust': +0.5,   # 正值 = 比基准线高
    'fear': +0.0,
    'happy': +15.3,
    'sad': -0.8,
    'surprise': +1.2,
    'neutral': -14.1
}
```

---

## 4. 常见问题

### Q: 未校准时系统会崩溃吗？

**A:** 不会。未校准时 `get_normalized_data()` 会自动返回原始数据，系统降级到无校准模式正常运行。

### Q: 校准过程中社交对象离开画面怎么办？

**A:** 校准器会验证每帧数据的有效性，无效数据会被忽略。如果有效帧数不足，可以取消校准并重新开始。

### Q: 差分向量的正负值代表什么？

**A:** 
- **正值**：当前情绪比基准线更强（如 `happy: +10` 表示比平时更开心）
- **负值**：当前情绪比基准线更弱（如 `angry: -5` 表示比平时更平静）

### Q: 什么时候需要重新校准？

**A:** 
- 社交对象更换时（不同人的基准线不同）
- 光线环境显著变化时
- 系统运行时间过长时（可启用 `auto_recalibrate`）

---

## 5. 版本历史

| 版本 | 日期 | 变更 |
|------|------|------|
| 1.0.0 | 2026-01 | 初始版本，实现核心校准功能 |
