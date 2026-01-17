# Vibe-Lens UI 线程问题修复说明

## 问题描述

### 错误信息
```
Thread 'TranslatorPollingThread': missing ScriptRunContext!
This warning usually means that streamlit.X was called on a thread 
other than the main thread.
```

### 问题根源

Streamlit 采用单线程脚本执行模型，所有 `st.*` 函数调用必须在 **ScriptRunContext（脚本运行上下文）** 中执行。当后台线程尝试调用任何 `st.*` 函数时，会触发此警告或错误。

**原始代码的问题：**

```python
# ❌ 错误做法：使用 st.rerun() 触发页面刷新
def main():
    translator = get_translator()
    render_sidebar(translator)
    render_main_area(translator)
    
    time.sleep(1)
    st.rerun()  # 每次 rerun 都会重新执行整个脚本
```

这种模式存在以下问题：

1. **频繁脚本重启**：`st.rerun()` 会中断当前脚本并完全重新执行，可能导致后台线程的 `st.*` 调用时机与主线程冲突

2. **session_state 竞态**：Translator 的后台轮询线程与 UI 刷新存在竞态条件

3. **资源重复创建**：每次 rerun 可能触发重复的资源初始化

---

## 解决方案：主线程轮询模式

### 核心原则

```
┌────────────────────────────────────────────────────────────┐
│                      主线程 (Streamlit)                     │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  while True:                                         │   │
│  │      data = translator.get_data()  # 纯数据获取      │   │
│  │      st.empty().markdown(...)      # UI 更新         │   │
│  │      time.sleep(0.5)               # 控制频率        │   │
│  └─────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────┘
                            ↑
                     纯数据传递（无 st.* 调用）
                            ↑
┌────────────────────────────────────────────────────────────┐
│                   后台线程 (Translator)                     │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  def _polling_loop():                                │   │
│  │      while running:                                  │   │
│  │          emotion = observer.get_state()              │   │
│  │          self._history.append(emotion)  # 纯数据操作  │   │
│  └─────────────────────────────────────────────────────┘   │
└────────────────────────────────────────────────────────────┘
```

### 实现方式

```python
# ✅ 正确做法：主线程轮询 + st.empty() 占位符
def main():
    # 1. 创建固定的占位符结构
    with st.sidebar:
        camera_placeholder = st.empty()
        status_placeholder = st.empty()
    main_placeholder = st.empty()
    
    # 2. 主线程无限循环
    while True:
        # 3. 从后端获取数据（纯 Python 操作，无 st.* 调用）
        emotion = translator._observer.get_current_state()
        summary = translator.get_vibe_summary()
        frame = get_camera_frame(translator)
        
        # 4. 使用占位符更新 UI（所有 st.* 调用都在主线程）
        camera_placeholder.image(frame)
        main_placeholder.markdown(build_html(emotion))
        
        # 5. 控制刷新频率
        time.sleep(0.5)
```

### 关键改动对比

| 方面 | 旧方案 (st.rerun) | 新方案 (主线程轮询) |
|------|------------------|-------------------|
| UI 更新方式 | 整页重新执行 | 局部占位符更新 |
| 线程模型 | 脚本反复重启 | 单次执行 + 无限循环 |
| st.* 调用位置 | 可能在 rerun 间隙出问题 | 始终在主线程 |
| 性能 | 每次重新初始化 | 占位符原地更新 |
| 视频流闪烁 | 可能闪烁 | 平滑更新 |

---

## CSS 布局修复

### 问题：Emoji 偏移、被截断

原因：Streamlit 默认的 `.block-container` 有 padding 和 max-width 限制，导致自定义 Flexbox 布局失效。

### 解决方案

```css
/* 移除 Streamlit 默认容器限制 */
.main .block-container {
    padding: 0 !important;
    max-width: 100% !important;
}

/* 真正的全屏居中容器 */
.main-container {
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    min-height: 100vh;    /* 占满视口高度 */
    width: 100%;
    text-align: center;
}

/* 响应式 Emoji 大小 */
.giant-emoji {
    font-size: clamp(150px, 25vw, 320px);  /* 自适应缩放 */
    animation: breathe 3s ease-in-out infinite;
}
```

### 隐藏 Streamlit 默认装饰

```css
#MainMenu {visibility: hidden !important;}
footer {visibility: hidden !important;}
header {visibility: hidden !important;}
.stDeployButton {display: none !important;}
```

---

## 视频流防闪烁

### 问题
使用 `st.rerun()` 时，每次页面刷新都会重新创建 `st.image()` 组件，导致视频流闪烁。

### 解决方案
使用 `st.empty()` 创建固定占位符，在循环中更新同一个占位符：

```python
# 创建一次，永久复用
camera_placeholder = st.empty()

while True:
    frame = get_camera_frame(translator)
    # 更新同一个占位符，不会闪烁
    camera_placeholder.image(frame, use_container_width=True)
    time.sleep(0.5)
```

---

## 后端代码检查清单

确保 `observer.py` 和 `translator.py` 中 **没有任何 `st.*` 函数调用**：

```python
# ❌ 禁止在后端代码中出现
import streamlit as st
st.write(...)
st.warning(...)
st.session_state[...]

# ✅ 只使用标准 Python 日志
import logging
logger.info("状态更新...")
```

---

## 性能建议

| 参数 | 推荐值 | 说明 |
|------|--------|------|
| 主循环 sleep | 0.5s | 平衡响应速度与 CPU 占用 |
| 摄像头预览分辨率 | 280px 宽 | 侧边栏预览足够 |
| 进度条最大时长 | 30s | 超过后进度条满格 |

---

## 版本历史

| 版本 | 日期 | 变更说明 |
|------|------|---------|
| 1.0.0 | 2024-01 | 初始版本，使用 st.rerun() |
| 2.0.0 | 2024-01 | 重构为主线程轮询模式，修复线程冲突 |

---

## 参考资料

- [Streamlit Threading Model](https://docs.streamlit.io/library/api-reference/utilities/st.experimental_fragment)
- [st.empty() 官方文档](https://docs.streamlit.io/library/api-reference/layout/st.empty)
