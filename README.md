---
title: Vibe-Lens
emoji: 🌈
colorFrom: green
colorTo: blue
sdk: streamlit
sdk_version: 1.28.0
app_file: app.py
python_version: "3.10"
pinned: false
license: mit
---

# Vibe-Lens 🌈

> 面向自闭症用户的智能社交辅助系统

Vibe-Lens 是一款基于计算机视觉和人工智能的实时社交辅助工具，帮助自闭症用户理解社交对象的情绪状态，提供简洁的行动指导，降低社交认知负担。

---

## 核心功能

| 功能 | 说明 |
|------|------|
| 🎭 **情绪识别** | 实时分析社交对象的面部表情，识别7种基本情绪 |
| 🚦 **安全等级** | 将情绪转化为直观的社交安全区（绿/黄/红） |
| 💬 **AI 建议** | 基于 MiniMax 大模型生成简洁的社交行动指令 |
| 🔊 **语音播报** | 自动播报重要提示，解放视觉注意力 |
| 🎯 **注意力锚定** | 社交对象出现时触发视觉锚点，引导用户关注 |
| 📍 **基准线校准** | 建立个体化情绪基准线，检测相对变化 |
| 🏠 **场景感知** | 识别当前环境，调整建议策略 |
| 🎥 **视频分析** | 支持上传 MP4/MOV 视频进行离线情绪轨迹分析 |

---

## 系统架构

```
┌─────────────────────────────────────────────────────────────────┐
│                        Vibe-Lens 系统架构                        │
└─────────────────────────────────────────────────────────────────┘

                    ┌──────────────┐
                    │   摄像头输入  │
                    └──────┬───────┘
                           │
                           ▼
┌──────────────────────────────────────────────────────────────────┐
│  Observer (视觉感知层)                                            │
│  ├─ DeepFace 情绪分析                                            │
│  ├─ 最近中心点人脸锁定                                            │
│  └─ 情绪平滑算法                                                  │
└──────────────────────────┬───────────────────────────────────────┘
                           │
          ┌────────────────┼────────────────┐
          │                │                │
          ▼                ▼                ▼
┌─────────────────┐ ┌─────────────┐ ┌───────────────┐
│ BaselineCalibrator │ │ Translator  │ │ ScenarioHub   │
│ (基准线校准)       │ │ (语义翻译)  │ │ (场景识别)    │
│ └─ 差分向量输出    │ │ └─ 信号分类 │ │ └─ 环境上下文 │
└─────────────────┘ └──────┬──────┘ └───────┬───────┘
                           │                │
                           ▼                │
                    ┌─────────────┐         │
                    │   Advisor   │◄────────┘
                    │ (AI决策层)  │
                    │ └─ MiniMax  │
                    └──────┬──────┘
                           │
          ┌────────────────┼────────────────┐
          │                │                │
          ▼                ▼                ▼
┌─────────────────┐ ┌─────────────┐ ┌───────────────┐
│  PhysicalAnchor │ │ VoiceEngine │ │     App       │
│  (注意力锚定)   │ │ (语音播报)  │ │  (Streamlit)  │
└─────────────────┘ └─────────────┘ └───────────────┘
```

---

## 快速开始

### 1. 环境要求

- Python 3.10+
- Windows 10/11（推荐）
- 摄像头设备

### 2. 安装依赖

```bash
cd vibe-lens
pip install -r requirements.txt
```

### 3. 启动应用

**方式一：使用启动脚本（推荐）**
```bash
# Windows PowerShell
.\start.ps1

# Windows CMD
start.bat
```

**方式二：直接运行**
```bash
streamlit run app.py
```

### 4. 访问界面

浏览器自动打开 `http://localhost:8501`

---

## 界面说明

### 主界面

```
┌─────────────────────────────────────────────────────────────────┐
│  [▶]                                                            │
│                        ┌─────────────┐                          │
│                        │ 社交安全区  │                          │
│                        └─────────────┘                          │
│                                                                 │
│                            😊                                   │
│                          对方开心                               │
│                                                                 │
│                    ████████████░░░░░░                           │
│                       已持续 8 秒                               │
│                                                                 │
│              ┌─────────────────────────────┐                    │
│              │ 💬 对方微笑点头，继续交流    │                    │
│              └─────────────────────────────┘                    │
└─────────────────────────────────────────────────────────────────┘
```

### 侧边栏功能

| 区域 | 功能 |
|------|------|
| 🎯 输入模式 | 切换实时摄像头/视频分析模式 |
| 📷/🎥 预览 | 实时显示摄像头/视频画面 |
| 📈 情绪轨迹 | 视频模式下显示7种情绪变化曲线 |
| 🎯 当前场景 | 显示识别到的环境类型 |
| 📊 系统状态 | 正常运行 / 需要关注 |
| 📝 情绪简报 | 对方情绪变化轨迹 |
| 🔊 语音播报 | 静音开关 / 手动播报 |
| 🎯 注意力锚定 | 锚定状态 / 测试按钮 |
| 📍 基准线校准 | 校准控制 / 差分显示 |

---

## 社交安全等级

| 等级 | 背景色 | 情绪 | 建议 |
|------|--------|------|------|
| 🟢 **安全区** | 绿色 | 开心、惊讶 | 可以继续交流 |
| 🟡 **警示区** | 黄色 | 悲伤 | 注意对方情绪 |
| 🔴 **危险区** | 红色 | 愤怒、恐惧、厌恶 | 暂停或调整交流方式 |
| ⚪ **中性区** | 灰蓝 | 平静 | 自然交流 |

---

## 模块文档

| 模块 | 文档 | 说明 |
|------|------|------|
| Observer | [README_OBSERVER.md](README_OBSERVER.md) | 视觉感知层，DeepFace 情绪分析 |
| Translator | [README_TRANSLATOR.md](README_TRANSLATOR.md) | 语义翻译层，信号分类与预警，触发机制 |
| Advisor | [README_ADVISOR.md](README_ADVISOR.md) | AI 决策层，MiniMax 建议生成 |
| **Advisor V2** | [README_ADVISOR_V2.md](README_ADVISOR_V2.md) | **V2 模块联动说明书** 🆕 |
| ScenarioHub | [README_SCENARIO.md](README_SCENARIO.md) | 场景识别，环境感知 |
| VoiceEngine | [README_VOICE.md](README_VOICE.md) | 语音播报引擎 |
| PhysicalAnchor | [README_ANCHOR.md](README_ANCHOR.md) | 注意力锚定系统 |
| BaselineCalibrator | [README_CALIBRATOR.md](README_CALIBRATOR.md) | 基准线校准器 |
| VideoGateway | [README_GATEWAY.md](README_GATEWAY.md) | 视频分析网关 |
| App (UI) | [README_UI.md](README_UI.md) | Streamlit 界面层 |

---

## 配置说明

### MiniMax API（可选）

编辑 `advisor.py` 中的配置：

```python
MINIMAX_CONFIG = {
    "base_url": "https://api.minimax.chat/v1/text/chatcompletion_v2",
    "api_key": "your-api-key-here",
    "model": "abab6.5s-chat",
    "timeout": 10
}
```

> 未配置 API 时，系统会使用本地预设建议（降级模式）

### 摄像头配置

编辑 `observer.py` 中的参数：

```python
observer = EmotionObserver(
    camera_id=0,              # 摄像头ID
    analysis_interval_ms=500, # 分析间隔
    confidence_threshold=0.6, # 置信度阈值
    buffer_size=3             # 平滑缓冲区大小
)
```

---

## 使用技巧

### 基准线校准

1. 点击侧边栏 **📍 开始校准**
2. 让社交对象保持自然表情约 15 秒
3. 校准完成后，系统显示情绪**相对变化**而非绝对值
4. 更换社交对象时需**重新校准**

### 场景模拟

启动时指定模拟场景：

```bash
streamlit run app.py -- --simulate-scene=Hospital
```

支持的场景：`Classroom`, `Hospital`, `Office`, `Restaurant`, `Home`, `Library`, `Park` 等

### 视频分析模式

适用于云端部署或无摄像头环境：

1. 在侧边栏选择 **"上传视频分析"模式**
2. 点击上传区域，选择 MP4/MOV 视频文件
3. 点击 **"▶️ 播放"** 开始分析
4. 查看实时情绪轨迹图表

```
视频模式特有功能：
├─ 🎥 视频预览窗口
├─ ▶️⏸️⏹️ 播放控制
├─ 📈 情绪轨迹图表 (7种情绪曲线)
└─ 📊 播放进度条
```

---

## 技术栈

| 类别 | 技术 |
|------|------|
| 视觉分析 | OpenCV + DeepFace |
| 大语言模型 | MiniMax API |
| Web 框架 | Streamlit |
| 语音合成 | pyttsx3 + pygame |
| 并发模型 | 多线程 + 线程池 |

---

## 项目结构

```
vibe-lens/
├── app.py              # Streamlit 主程序
├── observer.py         # 视觉感知层
├── translator.py       # 语义翻译层 + 基准线校准器
├── advisor.py          # AI 决策层
├── scenario_hub.py     # 场景识别模块
├── voice_engine.py     # 语音播报引擎
├── anchor_engine.py    # 注意力锚定系统
├── video_gateway.py    # 视频分析网关
├── requirements.txt    # 项目依赖
├── start.ps1           # PowerShell 启动脚本
├── start.bat           # CMD 启动脚本
├── data/               # 数据文件
└── README_*.md         # 模块文档
```

---

## 许可证

MIT License

---

## 致谢

- [DeepFace](https://github.com/serengil/deepface) - 面部情绪分析
- [Streamlit](https://streamlit.io/) - Web 应用框架
- [MiniMax](https://www.minimaxi.com/) - 大语言模型 API

---

<p align="center">
  <b>Vibe-Lens</b> - 让社交沟通更简单 🌈
</p>
