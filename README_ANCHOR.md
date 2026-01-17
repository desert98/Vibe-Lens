# Vibe-Lens 注意力锚定引擎 (Physical Anchor Engine)

> **核心接入宪法**: 本模块是所有社交翻译的「前置守门人」。在任何社交建议输出之前，必须确保用户的视线已被物理信号锚定至设备屏幕。

---

## 1. 模块定位与设计原理

### 1.1 问题背景

自闭症儿童的核心社交障碍之一是**共同注意力缺陷 (Joint Attention Deficit)**：

- 难以自发跟随他人注视方向
- 对社交刺激（如人脸、语音）的注意力捕获响应迟缓
- 即使有辅助设备，也可能因"不看设备"而错过关键社交提示

### 1.2 解决方案：低阶物理显著性信号

基于计算神经科学研究，本模块利用**低阶物理显著性 (Low-level Physical Saliency)** 信号强制捕获注意力：

```
┌─────────────────────────────────────────────────────────────┐
│                    视觉注意力捕获原理                         │
│  ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━│
│                                                              │
│   外界刺激 → 视网膜 → V1初级视觉皮层 → 显著性地图 → 注意力分配│
│                        ↑                                     │
│            特征检测（边缘、颜色、运动）                        │
│                                                              │
│   高对比度边界 ──→ 强边缘检测响应                             │
│   高饱和度色块 ──→ 颜色对立通道激活                           │
│   4-7Hz闪烁   ──→ α波段视觉皮层同步                          │
└─────────────────────────────────────────────────────────────┘
```

**理论依据**:
- **Itti & Koch (1998)** - 显著性地图模型：视觉注意力受底层特征驱动
- **Theeuwes (1992)** - 突出刺激的自动捕获效应
- **自闭症知觉偏好研究** - 几何图案、规律变化、清晰边界更易被接受

---

## 2. 系统架构

### 2.1 数据流时序图

```
┌──────────────────────────────────────────────────────────────────┐
│                         时间线                                    │
│  ═══════════════════════════════════════════════════════════════│
│                                                                   │
│  T0: 社交对象进入视野                                              │
│      │                                                            │
│      ▼                                                            │
│  ┌─────────────────┐                                              │
│  │    Observer     │ ──[is_face_detected: False→True]──┐         │
│  │  (感知层)       │                                     │         │
│  └─────────────────┘                                     ▼         │
│                                                  ┌──────────────┐ │
│  T1: 触发锚定                                    │PhysicalAnchor│ │
│                                                  │ (本模块)     │ │
│                                                  └──────┬───────┘ │
│                                                         │         │
│      ┌──────────────────────────────────────────────────┤         │
│      │                                                  │         │
│      ▼                                                  ▼         │
│  ┌─────────────────┐                           ┌──────────────┐  │
│  │       UI        │ ← trigger_visual_flash ─ │hold_attention│  │
│  │  (视觉锚点)     │                           │  (500-800ms) │  │
│  └─────────────────┘                           └──────┬───────┘  │
│                                                       │ 阻塞      │
│  T2: 注意力保持期                                      ▼          │
│                                                  ┌──────────────┐ │
│      用户视线转移至设备 ←─────────────────────── │   Advisor    │ │
│                                                  │  (文字输出)  │ │
│                                                  │   [暂停]     │ │
│  T3: 保持期结束                                  └──────┬───────┘ │
│                                                         │ 解除    │
│                                                         ▼         │
│                                                  ┌──────────────┐ │
│      社交翻译开始 ←───────────────────────────── │   Advisor    │ │
│                                                  │  (正常输出)  │ │
│                                                  └──────────────┘ │
└──────────────────────────────────────────────────────────────────┘
```

### 2.2 状态机设计

```
         检测到人脸进入
              │
              ▼
┌──────┐   ┌────────┐   ┌─────────┐   ┌──────────┐
│ IDLE │ → │AROUSAL │ → │ HOLDING │ → │ COOLDOWN │
└──────┘   └────────┘   └─────────┘   └──────────┘
    ▲          │             │              │
    │          │             │              │
    │          ▼             ▼              │
    │     发送触发信号   阻塞Advisor       │
    │                   500-800ms          │
    │                                      │
    └──────────── 冷却期结束(2s) ──────────┘
```

---

## 3. API 参考

### 3.1 PhysicalAnchor 类

```python
from anchor_engine import PhysicalAnchor, AnchorEvent

# 初始化
anchor = PhysicalAnchor(
    observer=observer,              # EmotionObserver 实例
    visual_preset="standard",       # 视觉预设
    auditory_preset="standard",     # 听觉预设
    hold_duration_ms=650            # 注意力保持时间
)

# 设置 UI 回调
def on_anchor_event(event: AnchorEvent):
    if event.event_type == "trigger_flash":
        # 渲染视觉锚点
        render_visual_overlay(event.visual_params)
    elif event.event_type == "hold_start":
        # 开始阻塞期
        pass
    elif event.event_type == "hold_end":
        # 阻塞结束
        pass

anchor.set_ui_callback(on_anchor_event)

# 启动/停止
anchor.start()
anchor.stop()

# Advisor 集成 - 检查是否应暂停输出
if anchor.is_holding_attention:
    # 暂停输出社交建议
    pass
```

### 3.2 关键属性

| 属性 | 类型 | 说明 |
|------|------|------|
| `is_holding_attention` | `bool` | **Advisor 必须检查此属性**。为 True 时应暂停文字输出 |
| `current_state` | `AnchorState` | 当前状态 (IDLE/AROUSAL/HOLDING/COOLDOWN) |

### 3.3 事件类型

| 事件类型 | 触发时机 | UI 响应 |
|----------|----------|---------|
| `trigger_flash` | 检测到人脸进入 | 显示视觉锚点动画 |
| `hold_start` | 进入保持期 | 可选：显示加载指示 |
| `hold_end` | 保持期结束 | 移除视觉锚点 |
| `cooldown` | 进入冷却期 | 无需响应 |

---

## 4. UI 接入规范

### 4.1 视觉锚点渲染要求

**必须** 在 UI 顶层画布（Overlay）预留全屏或中心位置，用于展示唤醒动效：

```python
# Streamlit 示例
import streamlit as st

# 预留锚点容器（全屏 Overlay）
anchor_container = st.empty()

def render_visual_anchor(params: VisualAnchorParams):
    """渲染视觉锚点"""
    css = f"""
    <style>
    .anchor-overlay {{
        position: fixed;
        top: 0;
        left: 0;
        width: 100vw;
        height: 100vh;
        background: rgba(0, 0, 0, 0.3);
        display: flex;
        align-items: center;
        justify-content: center;
        z-index: 9999;
        pointer-events: none;
    }}
    
    .anchor-shape {{
        width: {params.size}px;
        height: {params.size}px;
        background: rgb{params.color_primary};
        border-radius: {50 if params.geometry_type == 'circle' else 0}%;
        box-shadow: 0 0 80px rgb{params.color_primary};
        animation: flash {1000/params.flash_frequency_hz}ms ease-in-out infinite;
    }}
    
    @keyframes flash {{
        0%, 100% {{ opacity: 1; transform: scale(1); }}
        50% {{ opacity: 0.3; transform: scale(1.15); }}
    }}
    </style>
    
    <div class="anchor-overlay">
        <div class="anchor-shape"></div>
    </div>
    """
    anchor_container.markdown(css, unsafe_allow_html=True)
```

### 4.2 CSS 动画参数

```css
/* 推荐的视觉锚点样式 */
.visual-anchor {
    /* 位置：屏幕正中央 */
    position: fixed;
    top: 50%;
    left: 50%;
    transform: translate(-50%, -50%);
    
    /* 尺寸：150px 圆形 */
    width: 150px;
    height: 150px;
    border-radius: 50%;
    
    /* 颜色：高饱和度黄色 */
    background: #FFC800;
    
    /* 发光效果：增强显著性 */
    box-shadow: 
        0 0 40px #FFC800,
        0 0 80px #FFC800,
        0 0 120px #FFC800;
    
    /* 动画：5Hz 闪烁 */
    animation: anchor-pulse 200ms ease-in-out infinite;
    
    /* 确保在最顶层 */
    z-index: 9999;
    pointer-events: none;
}

@keyframes anchor-pulse {
    0%, 100% { 
        opacity: 1; 
        transform: translate(-50%, -50%) scale(1); 
    }
    50% { 
        opacity: 0.3; 
        transform: translate(-50%, -50%) scale(1.1); 
    }
}
```

### 4.3 集成检查清单

- [ ] UI 预留了全屏 Overlay 容器
- [ ] 监听 `trigger_flash` 事件并渲染视觉锚点
- [ ] 监听 `hold_end` 事件并移除视觉锚点
- [ ] 锚点 z-index 设置为最高层级 (9999)
- [ ] 锚点设置 `pointer-events: none` 不阻塞交互

---

## 5. Advisor 集成规范

### 5.1 阻塞检查（必须实现）

```python
# advisor.py 修改

class VibeAdvisor:
    def __init__(self, translator, anchor_engine=None, ...):
        self._anchor = anchor_engine
        ...
    
    def set_anchor_engine(self, anchor: PhysicalAnchor):
        """关联注意力锚定引擎"""
        self._anchor = anchor
    
    def _generate_advice_async(self) -> None:
        """异步生成建议（修改版）"""
        # ⚠️ 关键：检查是否正在保持注意力
        if self._anchor and self._anchor.is_holding_attention:
            logger.debug("注意力保持中，延迟输出建议")
            # 等待保持期结束
            while self._anchor.is_holding_attention:
                time.sleep(0.05)
        
        # 原有的建议生成逻辑...
        vibe_summary = self._translator.get_vibe_summary()
        advice = self._call_minimax_api(vibe_summary)
        ...
```

### 5.2 时间线保证

```
┌────────────────────────────────────────────────────────────┐
│  PhysicalAnchor 保证：                                      │
│                                                             │
│  1. 视觉信号发出后的 500-800ms 内                           │
│  2. is_holding_attention == True                           │
│  3. Advisor 应暂停所有文字输出                              │
│                                                             │
│  目的：确保用户视线已成功转移至设备                          │
└────────────────────────────────────────────────────────────┘
```

---

## 6. 参数调优指南

### 6.1 感官敏感度适配

不同感官敏感度的儿童需要不同的锚点参数：

| 类型 | 视觉寻求型 | 视觉回避型 | 一般类型 |
|------|-----------|-----------|---------|
| 预设 | `high_intensity` | `low_intensity` | `standard` |
| 闪烁频率 | 7Hz | 4Hz | 5Hz |
| 对比度 | 10:1 | 4.5:1 | 7:1 |
| 锚点尺寸 | 200px | 100px | 150px |
| 颜色饱和度 | 100% | 60% | 80% |

```python
# 切换预设
anchor.set_visual_preset("low_intensity")  # 高敏感度儿童
anchor.set_visual_preset("high_intensity") # 低敏感度儿童

# 微调闪烁频率
anchor.set_flash_frequency(4.5)  # 4.5Hz
```

### 6.2 闪烁频率安全范围

```
⚠️ 警告：闪烁频率设置不当可能引发风险

安全范围：3Hz - 10Hz

- < 3Hz：可能无法有效捕获注意力
- 3-7Hz：α 波段，最佳效果
- 7-10Hz：仍然安全，但接近敏感区域
- > 10Hz：存在光敏性癫痫风险，禁止使用
```

### 6.3 注意力保持时间调整

```python
# 根据儿童注意力转移速度调整
anchor.set_hold_duration(500)   # 快速响应型
anchor.set_hold_duration(800)   # 需要更多时间
anchor.set_hold_duration(1000)  # 注意力转移较慢
```

---

## 7. 完整集成示例

### 7.1 app.py 集成

```python
# app.py

from anchor_engine import PhysicalAnchor, AnchorEvent
from observer import EmotionObserver
from translator import VibeTranslator
from advisor import VibeAdvisor

# 获取单例
def get_anchor_engine(observer) -> PhysicalAnchor:
    if 'anchor_engine' not in st.session_state:
        anchor = PhysicalAnchor(
            observer=observer,
            visual_preset="standard"
        )
        anchor.set_ui_callback(handle_anchor_event)
        anchor.start()
        st.session_state.anchor_engine = anchor
    return st.session_state.anchor_engine

# UI 事件处理
anchor_overlay = st.empty()

def handle_anchor_event(event: AnchorEvent):
    if event.event_type == "trigger_flash":
        # 显示视觉锚点
        params = event.visual_params
        anchor_overlay.markdown(f'''
        <div class="anchor-overlay">
            <div class="anchor-shape" style="
                background: rgb{params.color_primary};
                animation: flash {1000/params.flash_frequency_hz}ms infinite;
            "></div>
        </div>
        ''', unsafe_allow_html=True)
    
    elif event.event_type == "hold_end":
        # 移除视觉锚点
        anchor_overlay.empty()

# 主流程
translator = get_translator()
anchor = get_anchor_engine(translator._observer)
advisor = get_advisor(translator)
advisor.set_anchor_engine(anchor)  # 关联锚定引擎
```

---

## 8. 故障排查

### 8.1 常见问题

| 问题 | 可能原因 | 解决方案 |
|------|----------|----------|
| 锚点不触发 | Observer 未检测到人脸 | 检查摄像头和 DeepFace |
| 锚点闪烁太快 | 频率设置过高 | 降低至 4-5Hz |
| Advisor 未暂停 | 未关联 anchor_engine | 调用 `advisor.set_anchor_engine()` |
| 视觉锚点不显示 | UI 回调未设置 | 调用 `anchor.set_ui_callback()` |

### 8.2 调试日志

```python
import logging
logging.getLogger("PhysicalAnchor").setLevel(logging.DEBUG)
```

---

## 9. 科学参考文献

1. **Itti, L., & Koch, C. (1998)**. A model of saliency-based visual attention for rapid scene analysis. *IEEE TPAMI*.

2. **Theeuwes, J. (1992)**. Perceptual selectivity for color and form. *Perception & Psychophysics*.

3. **Keehn, B., Müller, R. A., & Townsend, J. (2013)**. Atypical attentional networks and the emergence of autism. *Neuroscience & Biobehavioral Reviews*.

4. **Dawson, G., et al. (2004)**. Early social attention impairments in autism. *Developmental Psychology*.

---

## 10. 版本历史

| 版本 | 日期 | 变更 |
|------|------|------|
| 1.0.0 | 2026-01-17 | 初始版本 |

---

**维护者**: Vibe-Lens Team  
**协议**: MIT License
