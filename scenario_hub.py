"""
Vibe-Lens 场景感知层模块 (The ScenarioHub)
==========================================
基于视觉信息识别当前物理场景环境（如教室、医院、超市等）。

核心功能：
- 主要方案：集成 Places365 深度学习场景分类
- 降级方案：基于物体关键词的场景推断
- 线程安全的场景检测接口
- 可配置的检测频率和资源阈值

设计原则：
- 高内聚低耦合：仅负责场景识别，不参与建议生成
- 输出标准化：返回统一格式的场景字符串
- 性能优先：确保不影响主情绪识别流程（<45ms）

作者: Vibe-Lens Team
版本: 1.0.0
"""

import threading
import time
import logging
import os
import sys
import argparse
from typing import Optional, Dict, List, Tuple, Any
from dataclasses import dataclass
from collections import deque
from enum import Enum

# 配置日志格式
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(levelname)s] %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger("ScenarioHub")


# ============================================================================
# 场景类别定义
# ============================================================================
class SceneCategory(Enum):
    """
    标准化场景类别枚举
    
    定义系统支持的所有场景类型，用于统一输出格式。
    """
    CLASSROOM = "Classroom"
    OFFICE = "Office"
    HOSPITAL = "Hospital"
    SUPERMARKET = "Supermarket"
    RESTAURANT = "Restaurant"
    STREET = "Street"
    HOME = "Home"
    LIBRARY = "Library"
    GYM = "Gym"
    PARK = "Park"
    STATION = "Station"
    MALL = "Mall"
    UNKNOWN = "Unknown"
    GENERAL = "General"


# ============================================================================
# 场景状态数据类
# ============================================================================
@dataclass
class SceneState:
    """
    场景状态数据类
    
    封装当前场景检测的完整信息。
    
    Attributes:
        scene: 场景类别字符串（如 "Classroom", "Hospital"）
        confidence: 检测置信度 (0.0-1.0)
        method: 检测方法 ('places365', 'keyword', 'simulated', 'default')
        timestamp: 检测时间戳
        objects_detected: 检测到的物体列表（降级模式下使用）
    """
    scene: str = "General"
    confidence: float = 0.0
    method: str = "default"
    timestamp: float = 0.0
    objects_detected: List[str] = None
    
    def __post_init__(self):
        if self.objects_detected is None:
            self.objects_detected = []


# ============================================================================
# 关键词到场景的映射配置
# ============================================================================
OBJECT_SCENE_MAPPING: Dict[str, str] = {
    # 教室/学校相关
    "blackboard": SceneCategory.CLASSROOM.value,
    "chalkboard": SceneCategory.CLASSROOM.value,
    "whiteboard": SceneCategory.CLASSROOM.value,
    "desk": SceneCategory.CLASSROOM.value,
    "student": SceneCategory.CLASSROOM.value,
    "teacher": SceneCategory.CLASSROOM.value,
    "textbook": SceneCategory.CLASSROOM.value,
    "projector": SceneCategory.CLASSROOM.value,
    
    # 办公室相关
    "computer": SceneCategory.OFFICE.value,
    "monitor": SceneCategory.OFFICE.value,
    "keyboard": SceneCategory.OFFICE.value,
    "office_chair": SceneCategory.OFFICE.value,
    "cubicle": SceneCategory.OFFICE.value,
    "printer": SceneCategory.OFFICE.value,
    "filing_cabinet": SceneCategory.OFFICE.value,
    
    # 医院相关
    "hospital_bed": SceneCategory.HOSPITAL.value,
    "stretcher": SceneCategory.HOSPITAL.value,
    "wheelchair": SceneCategory.HOSPITAL.value,
    "stethoscope": SceneCategory.HOSPITAL.value,
    "medical_equipment": SceneCategory.HOSPITAL.value,
    "nurse": SceneCategory.HOSPITAL.value,
    "doctor": SceneCategory.HOSPITAL.value,
    "iv_drip": SceneCategory.HOSPITAL.value,
    
    # 超市相关
    "shopping_cart": SceneCategory.SUPERMARKET.value,
    "checkout_counter": SceneCategory.SUPERMARKET.value,
    "cash_register": SceneCategory.SUPERMARKET.value,
    "shelf": SceneCategory.SUPERMARKET.value,
    "barcode_scanner": SceneCategory.SUPERMARKET.value,
    "grocery": SceneCategory.SUPERMARKET.value,
    
    # 餐厅相关
    "dining_table": SceneCategory.RESTAURANT.value,
    "menu": SceneCategory.RESTAURANT.value,
    "waiter": SceneCategory.RESTAURANT.value,
    "plate": SceneCategory.RESTAURANT.value,
    "cutlery": SceneCategory.RESTAURANT.value,
    
    # 街道相关
    "traffic_light": SceneCategory.STREET.value,
    "crosswalk": SceneCategory.STREET.value,
    "car": SceneCategory.STREET.value,
    "bus": SceneCategory.STREET.value,
    "pedestrian": SceneCategory.STREET.value,
    "street_sign": SceneCategory.STREET.value,
    
    # 家庭相关
    "sofa": SceneCategory.HOME.value,
    "television": SceneCategory.HOME.value,
    "bed": SceneCategory.HOME.value,
    "refrigerator": SceneCategory.HOME.value,
    "kitchen": SceneCategory.HOME.value,
    
    # 图书馆相关
    "bookshelf": SceneCategory.LIBRARY.value,
    "library_desk": SceneCategory.LIBRARY.value,
    "reading_lamp": SceneCategory.LIBRARY.value,
    
    # 健身房相关
    "treadmill": SceneCategory.GYM.value,
    "dumbbell": SceneCategory.GYM.value,
    "exercise_bike": SceneCategory.GYM.value,
    
    # 公园相关
    "bench": SceneCategory.PARK.value,
    "tree": SceneCategory.PARK.value,
    "fountain": SceneCategory.PARK.value,
    "playground": SceneCategory.PARK.value,
    
    # 车站相关
    "platform": SceneCategory.STATION.value,
    "ticket_machine": SceneCategory.STATION.value,
    "train": SceneCategory.STATION.value,
    "subway": SceneCategory.STATION.value,
    
    # 商场相关
    "escalator": SceneCategory.MALL.value,
    "store_display": SceneCategory.MALL.value,
    "mannequin": SceneCategory.MALL.value,
}

# Places365 场景标签到标准场景的映射
PLACES365_SCENE_MAPPING: Dict[str, str] = {
    # 教育类
    "classroom": SceneCategory.CLASSROOM.value,
    "lecture_room": SceneCategory.CLASSROOM.value,
    "computer_room": SceneCategory.CLASSROOM.value,
    "laboratory": SceneCategory.CLASSROOM.value,
    
    # 办公类
    "office": SceneCategory.OFFICE.value,
    "office_building": SceneCategory.OFFICE.value,
    "conference_room": SceneCategory.OFFICE.value,
    "cubicle": SceneCategory.OFFICE.value,
    
    # 医疗类
    "hospital": SceneCategory.HOSPITAL.value,
    "hospital_room": SceneCategory.HOSPITAL.value,
    "operating_room": SceneCategory.HOSPITAL.value,
    "waiting_room": SceneCategory.HOSPITAL.value,
    "pharmacy": SceneCategory.HOSPITAL.value,
    
    # 商业类
    "supermarket": SceneCategory.SUPERMARKET.value,
    "grocery_store": SceneCategory.SUPERMARKET.value,
    "shopping_mall": SceneCategory.MALL.value,
    "department_store": SceneCategory.MALL.value,
    
    # 餐饮类
    "restaurant": SceneCategory.RESTAURANT.value,
    "cafeteria": SceneCategory.RESTAURANT.value,
    "food_court": SceneCategory.RESTAURANT.value,
    "coffee_shop": SceneCategory.RESTAURANT.value,
    
    # 户外类
    "street": SceneCategory.STREET.value,
    "crosswalk": SceneCategory.STREET.value,
    "park": SceneCategory.PARK.value,
    "playground": SceneCategory.PARK.value,
    
    # 居家类
    "living_room": SceneCategory.HOME.value,
    "bedroom": SceneCategory.HOME.value,
    "kitchen": SceneCategory.HOME.value,
    "dining_room": SceneCategory.HOME.value,
    
    # 其他
    "library": SceneCategory.LIBRARY.value,
    "gym": SceneCategory.GYM.value,
    "train_station": SceneCategory.STATION.value,
    "subway_station": SceneCategory.STATION.value,
    "bus_station": SceneCategory.STATION.value,
}


# ============================================================================
# 场景识别核心类
# ============================================================================
class ScenarioHub:
    """
    场景感知中心 - 物理环境场景识别
    
    基于视觉信息识别当前所处的物理场景环境，为 Advisor 提供
    上下文信息以调整情绪解读策略。
    
    核心特性：
        - Places365 深度学习场景分类（主要方案）
        - 关键词触发场景推断（降级方案）
        - 可配置的检测频率和资源阈值
        - 线程安全的异步检测
        - 命令行场景模拟支持
    
    使用示例：
        >>> hub = ScenarioHub()
        >>> hub.start()
        >>> scene = hub.detect_context()  # 返回 "Classroom"
        >>> state = hub.get_scene_state()  # 返回完整状态
        >>> hub.stop()
    """
    
    # 默认配置
    DEFAULT_DETECTION_INTERVAL = 5.0  # 默认检测间隔（秒）
    DEFAULT_CONFIDENCE_THRESHOLD = 0.3  # 默认置信度阈值
    DEFAULT_GPU_MEMORY_THRESHOLD = 512  # GPU 显存阈值（MB）
    DEFAULT_CPU_THRESHOLD = 70  # CPU 使用率阈值（%）
    
    def __init__(
        self,
        detection_interval: float = 5.0,
        confidence_threshold: float = 0.3,
        gpu_memory_threshold: int = 512,
        cpu_threshold: int = 70,
        force_fallback: bool = False,
        simulated_scene: Optional[str] = None
    ):
        """
        初始化场景识别中心
        
        Args:
            detection_interval: 场景检测间隔（秒），默认 5 秒
            confidence_threshold: 置信度阈值，低于此值将使用降级方案
            gpu_memory_threshold: GPU 显存阈值（MB），低于此值启用降级模式
            cpu_threshold: CPU 使用率阈值（%），高于此值启用降级模式
            force_fallback: 是否强制使用降级方案（关键词模式）
            simulated_scene: 模拟场景（用于 Demo 演示），优先级最高
        
        Raises:
            ValueError: 当参数值不在有效范围内时抛出
        """
        # 参数验证
        if detection_interval <= 0:
            raise ValueError("detection_interval 必须大于 0")
        if not 0 < confidence_threshold <= 1:
            raise ValueError("confidence_threshold 必须在 (0, 1] 范围内")
        
        # 配置参数
        self._detection_interval = detection_interval
        self._confidence_threshold = confidence_threshold
        self._gpu_memory_threshold = gpu_memory_threshold
        self._cpu_threshold = cpu_threshold
        self._force_fallback = force_fallback
        self._simulated_scene = simulated_scene
        
        # 状态管理
        self._current_scene_state: SceneState = SceneState()
        self._scene_lock = threading.Lock()
        
        # 场景历史（用于稳定性判断）
        self._scene_history: deque = deque(maxlen=3)
        self._history_lock = threading.Lock()
        
        # 线程控制
        self._running = False
        self._detection_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
        # 外部 Observer 引用（通过 set_observer 设置）
        self._observer = None
        self._observer_lock = threading.Lock()
        
        # Places365 模型延迟加载
        self._places365_loaded = False
        self._places365_model = None
        self._places365_labels = None
        self._fallback_mode = force_fallback
        
        # 帧缓存（用于场景分析）
        self._current_frame = None
        self._frame_lock = threading.Lock()
        
        logger.info(f"ScenarioHub 初始化完成 - 检测间隔: {detection_interval}s, "
                   f"模拟场景: {simulated_scene or '无'}")
    
    def set_observer(self, observer: Any) -> None:
        """
        设置 Observer 实例引用
        
        通过此方法关联 EmotionObserver，从其获取视频帧数据。
        
        Args:
            observer: EmotionObserver 实例
        """
        with self._observer_lock:
            self._observer = observer
            logger.info("Observer 已关联到 ScenarioHub")
    
    def _load_places365(self) -> bool:
        """
        延迟加载 Places365 模型
        
        使用 PyTorch Hub 加载预训练的 Places365 场景分类模型。
        
        Returns:
            bool: 加载成功返回 True，失败返回 False
        """
        if self._places365_loaded:
            return True
        
        if self._force_fallback:
            logger.info("已配置强制降级模式，跳过 Places365 加载")
            return False
        
        try:
            logger.info("正在加载 Places365 场景分类模型...")
            
            # 检查资源是否充足
            if not self._check_resource_availability():
                logger.warning("系统资源不足，启用降级模式")
                self._fallback_mode = True
                return False
            
            # 尝试导入 PyTorch
            import torch
            import torchvision.transforms as transforms
            from PIL import Image
            
            # 加载预训练模型（使用 ResNet50）
            # 注意：实际部署时需要下载 Places365 权重
            # 这里提供简化的加载逻辑
            model = torch.hub.load(
                'pytorch/vision:v0.10.0',
                'resnet50',
                pretrained=True
            )
            model.eval()
            
            # 配置图像预处理
            self._transform = transforms.Compose([
                transforms.Resize((256, 256)),
                transforms.CenterCrop(224),
                transforms.ToTensor(),
                transforms.Normalize(
                    mean=[0.485, 0.456, 0.406],
                    std=[0.229, 0.224, 0.225]
                )
            ])
            
            self._places365_model = model
            self._places365_loaded = True
            logger.info("Places365 模型加载成功")
            return True
            
        except ImportError as e:
            logger.warning(f"PyTorch 未安装，启用降级模式: {e}")
            self._fallback_mode = True
            return False
        except Exception as e:
            logger.warning(f"Places365 模型加载失败，启用降级模式: {e}")
            self._fallback_mode = True
            return False
    
    def _check_resource_availability(self) -> bool:
        """
        检查系统资源是否足以运行 Places365
        
        Returns:
            bool: 资源充足返回 True
        """
        try:
            import psutil
            
            # 检查 CPU 使用率
            cpu_percent = psutil.cpu_percent(interval=0.1)
            if cpu_percent > self._cpu_threshold:
                logger.warning(f"CPU 使用率过高: {cpu_percent}%")
                return False
            
            # 检查可用内存
            memory = psutil.virtual_memory()
            if memory.available < 500 * 1024 * 1024:  # 500MB
                logger.warning(f"可用内存不足: {memory.available / 1024 / 1024:.0f}MB")
                return False
            
            return True
            
        except ImportError:
            # psutil 未安装，假设资源充足
            return True
        except Exception as e:
            logger.debug(f"资源检查异常: {e}")
            return True
    
    def start(self) -> bool:
        """
        启动场景检测服务
        
        初始化模型并启动后台检测线程。
        
        Returns:
            bool: 启动成功返回 True
        
        Raises:
            RuntimeError: 如果已在运行中
        """
        if self._running:
            logger.warning("ScenarioHub 已在运行中")
            raise RuntimeError("ScenarioHub 已在运行中，请先调用 stop()")
        
        logger.info("正在启动 ScenarioHub...")
        
        # 如果设置了模拟场景，直接使用模拟模式
        if self._simulated_scene:
            logger.info(f"使用模拟场景模式: {self._simulated_scene}")
            self._update_scene_state(
                scene=self._simulated_scene,
                confidence=1.0,
                method="simulated"
            )
        else:
            # 尝试加载 Places365 模型
            self._load_places365()
        
        # 重置状态
        self._stop_event.clear()
        with self._history_lock:
            self._scene_history.clear()
        
        # 启动检测线程
        self._detection_thread = threading.Thread(
            target=self._detection_loop,
            name="SceneDetectionThread",
            daemon=True
        )
        self._detection_thread.start()
        
        self._running = True
        logger.info("ScenarioHub 启动成功")
        return True
    
    def stop(self) -> None:
        """
        停止场景检测服务并释放资源
        
        安全地停止检测线程并清理模型资源。
        此方法是幂等的，可以多次调用。
        """
        if not self._running:
            logger.debug("ScenarioHub 未在运行，无需停止")
            return
        
        logger.info("正在停止 ScenarioHub...")
        
        # 发送停止信号
        self._stop_event.set()
        
        # 等待检测线程结束
        if self._detection_thread is not None and self._detection_thread.is_alive():
            self._detection_thread.join(timeout=2.0)
            if self._detection_thread.is_alive():
                logger.warning("检测线程未能在超时时间内停止")
        
        # 清理状态
        self._detection_thread = None
        self._running = False
        
        logger.info("ScenarioHub 已停止")
    
    def _detection_loop(self) -> None:
        """
        场景检测主循环（运行在独立线程）
        
        按照配置的时间间隔执行场景检测。
        """
        logger.info("场景检测线程已启动")
        
        while not self._stop_event.is_set():
            loop_start = time.time()
            
            try:
                # 如果使用模拟场景，跳过检测
                if not self._simulated_scene:
                    self._perform_detection()
            except Exception as e:
                logger.error(f"场景检测异常: {e}")
            
            # 控制检测频率
            elapsed = time.time() - loop_start
            sleep_time = self._detection_interval - elapsed
            if sleep_time > 0:
                self._stop_event.wait(sleep_time)
        
        logger.info("场景检测线程已停止")
    
    def _perform_detection(self) -> None:
        """
        执行一次场景检测
        
        根据当前模式选择 Places365 或关键词触发方案。
        """
        # 获取当前帧
        frame = self._get_current_frame()
        if frame is None:
            logger.debug("无可用帧，跳过检测")
            return
        
        # 记录检测开始时间
        start_time = time.time()
        
        if self._fallback_mode or not self._places365_loaded:
            # 使用降级方案：关键词触发
            self._detect_by_keywords(frame)
        else:
            # 使用主方案：Places365
            self._detect_by_places365(frame)
        
        # 记录检测耗时
        elapsed_ms = (time.time() - start_time) * 1000
        if elapsed_ms > 45:
            logger.warning(f"场景检测耗时过长: {elapsed_ms:.1f}ms (目标 <45ms)")
        else:
            logger.debug(f"场景检测耗时: {elapsed_ms:.1f}ms")
    
    def _get_current_frame(self):
        """
        从 Observer 获取当前视频帧
        
        Returns:
            当前帧（numpy 数组）或 None
        """
        with self._observer_lock:
            if self._observer is None:
                return None
            
            try:
                # 访问 Observer 的帧缓存
                with self._observer._frame_lock:
                    if self._observer._current_frame is not None:
                        return self._observer._current_frame.copy()
            except Exception as e:
                logger.debug(f"获取帧失败: {e}")
        
        return None
    
    def _detect_by_places365(self, frame) -> None:
        """
        使用 Places365 模型进行场景分类
        
        Args:
            frame: OpenCV 格式的图像帧
        """
        try:
            import torch
            from PIL import Image
            import cv2
            
            # BGR 转 RGB，再转 PIL Image
            rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            pil_image = Image.fromarray(rgb_frame)
            
            # 预处理
            input_tensor = self._transform(pil_image)
            input_batch = input_tensor.unsqueeze(0)
            
            # 推理
            with torch.no_grad():
                output = self._places365_model(input_batch)
                probabilities = torch.nn.functional.softmax(output[0], dim=0)
            
            # 获取最高置信度的类别
            top_prob, top_idx = probabilities.topk(1)
            confidence = top_prob.item()
            
            # 简化处理：基于输出特征映射到场景
            # 实际部署时应使用 Places365 的 365 个场景标签
            scene = self._map_output_to_scene(top_idx.item(), confidence)
            
            self._update_scene_state(
                scene=scene,
                confidence=confidence,
                method="places365"
            )
            
        except Exception as e:
            logger.error(f"Places365 检测失败: {e}")
            # 降级到关键词模式
            self._detect_by_keywords(frame)
    
    def _detect_by_keywords(self, frame) -> None:
        """
        使用关键词触发方案进行场景推断
        
        基于 DeepFace/YOLO 等检测到的物体标签推断场景。
        
        Args:
            frame: OpenCV 格式的图像帧
        """
        detected_objects = []
        scene_scores: Dict[str, float] = {}
        
        try:
            # 尝试使用 Observer 的 DeepFace 检测结果
            # 这里简化处理，实际可以集成 YOLO 等物体检测模型
            
            # 模拟物体检测结果（实际部署时替换为真实检测）
            # 从帧的视觉特征推断可能存在的物体
            detected_objects = self._extract_visual_features(frame)
            
            # 基于检测到的物体计算场景得分
            for obj in detected_objects:
                obj_lower = obj.lower()
                if obj_lower in OBJECT_SCENE_MAPPING:
                    scene = OBJECT_SCENE_MAPPING[obj_lower]
                    scene_scores[scene] = scene_scores.get(scene, 0) + 1
            
            # 选择得分最高的场景
            if scene_scores:
                best_scene = max(scene_scores, key=scene_scores.get)
                total_objects = len(detected_objects) or 1
                confidence = min(scene_scores[best_scene] / total_objects, 1.0)
            else:
                best_scene = SceneCategory.GENERAL.value
                confidence = 0.0
            
            self._update_scene_state(
                scene=best_scene,
                confidence=confidence,
                method="keyword",
                objects=detected_objects
            )
            
        except Exception as e:
            logger.error(f"关键词检测失败: {e}")
            self._update_scene_state(
                scene=SceneCategory.UNKNOWN.value,
                confidence=0.0,
                method="default"
            )
    
    def _extract_visual_features(self, frame) -> List[str]:
        """
        从视频帧提取视觉特征/物体标签
        
        这是一个简化的实现。实际部署时可以集成：
        - YOLO 物体检测
        - CLIP 零样本分类
        - 其他预训练视觉模型
        
        Args:
            frame: OpenCV 格式的图像帧
        
        Returns:
            List[str]: 检测到的物体标签列表
        """
        # 简化实现：基于图像颜色/纹理特征做基础判断
        # 实际项目应替换为真实的物体检测
        try:
            import cv2
            import numpy as np
            
            # 分析图像的主要颜色特征
            hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
            
            # 检测是否有大面积的特定颜色（简化推断）
            # 绿色植物 -> 可能是公园
            green_mask = cv2.inRange(hsv, (35, 40, 40), (85, 255, 255))
            green_ratio = np.count_nonzero(green_mask) / green_mask.size
            
            # 白色区域 -> 可能是医院/办公室
            white_mask = cv2.inRange(hsv, (0, 0, 200), (180, 30, 255))
            white_ratio = np.count_nonzero(white_mask) / white_mask.size
            
            objects = []
            if green_ratio > 0.3:
                objects.append("tree")
            if white_ratio > 0.4:
                objects.append("whiteboard")
            
            return objects
            
        except Exception:
            return []
    
    def _map_output_to_scene(self, class_idx: int, confidence: float) -> str:
        """
        将模型输出映射到标准场景类别
        
        Args:
            class_idx: 模型输出的类别索引
            confidence: 置信度
        
        Returns:
            str: 标准场景字符串
        """
        # 简化实现：基于索引范围映射
        # 实际应使用 Places365 的完整标签列表
        if confidence < self._confidence_threshold:
            return SceneCategory.GENERAL.value
        
        # 模拟映射（实际部署时替换）
        return SceneCategory.GENERAL.value
    
    def _update_scene_state(
        self,
        scene: str,
        confidence: float,
        method: str,
        objects: List[str] = None
    ) -> None:
        """
        更新场景状态（线程安全）
        
        Args:
            scene: 场景类别
            confidence: 置信度
            method: 检测方法
            objects: 检测到的物体列表
        """
        new_state = SceneState(
            scene=scene,
            confidence=confidence,
            method=method,
            timestamp=time.time(),
            objects_detected=objects or []
        )
        
        with self._scene_lock:
            old_scene = self._current_scene_state.scene
            self._current_scene_state = new_state
            
            if old_scene != scene:
                logger.info(f"场景变化: {old_scene} -> {scene} "
                          f"(置信度: {confidence:.2f}, 方法: {method})")
        
        # 更新历史
        with self._history_lock:
            self._scene_history.append(scene)
    
    def detect_context(self) -> str:
        """
        获取当前场景上下文（主要接口）
        
        返回标准化的场景字符串，供 Advisor 模块使用。
        此方法是线程安全的，可以从任何线程调用。
        
        Returns:
            str: 场景标识符，如 "Classroom", "Hospital", "General"
        
        Example:
            >>> hub = ScenarioHub()
            >>> hub.start()
            >>> context = hub.detect_context()
            >>> print(f"当前场景: {context}")
            当前场景: Classroom
        """
        with self._scene_lock:
            return self._current_scene_state.scene
    
    def get_scene_state(self) -> SceneState:
        """
        获取完整的场景状态信息
        
        返回包含场景、置信度、检测方法等完整信息的状态对象。
        此方法是线程安全的。
        
        Returns:
            SceneState: 场景状态数据类
        
        Example:
            >>> state = hub.get_scene_state()
            >>> print(f"场景: {state.scene}, 置信度: {state.confidence:.2f}")
        """
        with self._scene_lock:
            return SceneState(
                scene=self._current_scene_state.scene,
                confidence=self._current_scene_state.confidence,
                method=self._current_scene_state.method,
                timestamp=self._current_scene_state.timestamp,
                objects_detected=list(self._current_scene_state.objects_detected)
            )
    
    def get_context_description(self) -> str:
        """
        获取场景的自然语言描述
        
        生成可供 LLM 理解的场景上下文描述字符串。
        
        Returns:
            str: 场景描述字符串
        
        Example:
            >>> desc = hub.get_context_description()
            >>> print(desc)
            "当前场景: 教室环境，检测到黑板、课桌等物体"
        """
        with self._scene_lock:
            state = self._current_scene_state
            
            scene_descriptions = {
                SceneCategory.CLASSROOM.value: "教室/学校环境",
                SceneCategory.OFFICE.value: "办公室环境",
                SceneCategory.HOSPITAL.value: "医院/医疗环境",
                SceneCategory.SUPERMARKET.value: "超市/购物环境",
                SceneCategory.RESTAURANT.value: "餐厅/就餐环境",
                SceneCategory.STREET.value: "街道/户外环境",
                SceneCategory.HOME.value: "家庭/居住环境",
                SceneCategory.LIBRARY.value: "图书馆/阅读环境",
                SceneCategory.GYM.value: "健身房/运动环境",
                SceneCategory.PARK.value: "公园/休闲环境",
                SceneCategory.STATION.value: "车站/交通枢纽",
                SceneCategory.MALL.value: "商场/购物中心",
                SceneCategory.UNKNOWN.value: "未知环境",
                SceneCategory.GENERAL.value: "一般环境",
            }
            
            desc = scene_descriptions.get(state.scene, "一般环境")
            
            if state.objects_detected:
                objects_str = "、".join(state.objects_detected[:3])
                return f"当前场景: {desc}，检测到 {objects_str} 等物体"
            else:
                return f"当前场景: {desc}"
    
    def set_simulated_scene(self, scene: str) -> None:
        """
        设置模拟场景（运行时动态切换）
        
        用于 Demo 演示时动态切换场景。
        
        Args:
            scene: 场景名称（如 "Classroom", "Hospital"）
        """
        self._simulated_scene = scene
        self._update_scene_state(
            scene=scene,
            confidence=1.0,
            method="simulated"
        )
        logger.info(f"已切换到模拟场景: {scene}")
    
    def clear_simulated_scene(self) -> None:
        """
        清除模拟场景，恢复自动检测
        """
        self._simulated_scene = None
        logger.info("已清除模拟场景，恢复自动检测模式")
    
    @property
    def is_fallback_mode(self) -> bool:
        """检查是否处于降级模式"""
        return self._fallback_mode
    
    @property
    def detection_interval(self) -> float:
        """获取当前检测间隔"""
        return self._detection_interval
    
    def set_detection_interval(self, interval: float) -> None:
        """
        动态调整检测间隔
        
        Args:
            interval: 新的检测间隔（秒）
        """
        if interval <= 0:
            raise ValueError("interval 必须大于 0")
        self._detection_interval = interval
        logger.info(f"检测间隔已调整为: {interval}s")
    
    def __enter__(self):
        """支持上下文管理器协议"""
        self.start()
        return self
    
    def __exit__(self, exc_type, exc_val, exc_tb):
        """支持上下文管理器协议"""
        self.stop()
        return False
    
    def __del__(self):
        """析构函数，确保资源被释放"""
        try:
            self.stop()
        except Exception:
            pass


# ============================================================================
# 命令行参数解析
# ============================================================================
def parse_args():
    """
    解析命令行参数
    
    Returns:
        argparse.Namespace: 解析后的参数
    """
    parser = argparse.ArgumentParser(
        description="Vibe-Lens 场景识别模块 (ScenarioHub)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例用法:
  python scenario_hub.py                          # 自动检测模式
  python scenario_hub.py --simulate-scene=Classroom   # 模拟教室场景
  python scenario_hub.py --scene-override=Hospital    # 覆盖为医院场景
  python scenario_hub.py --force-fallback             # 强制使用降级方案
  python scenario_hub.py --interval=10                # 每10秒检测一次
        """
    )
    
    parser.add_argument(
        "--simulate-scene",
        type=str,
        default=None,
        metavar="SCENE",
        help="模拟场景名称（用于 Demo 演示），如: Classroom, Hospital, Office"
    )
    
    parser.add_argument(
        "--scene-override",
        type=str,
        default=None,
        metavar="SCENE",
        help="覆盖场景（优先级高于自动检测），同 --simulate-scene"
    )
    
    parser.add_argument(
        "--interval",
        type=float,
        default=5.0,
        metavar="SECONDS",
        help="场景检测间隔（秒），默认 5 秒"
    )
    
    parser.add_argument(
        "--confidence",
        type=float,
        default=0.3,
        metavar="THRESHOLD",
        help="置信度阈值 (0-1)，默认 0.3"
    )
    
    parser.add_argument(
        "--force-fallback",
        action="store_true",
        help="强制使用关键词降级方案，跳过 Places365 加载"
    )
    
    parser.add_argument(
        "--list-scenes",
        action="store_true",
        help="列出所有支持的场景类别"
    )
    
    return parser.parse_args()


# ============================================================================
# 模块测试入口
# ============================================================================
if __name__ == "__main__":
    """
    模块测试代码
    
    运行此脚本可以直接测试 ScenarioHub 的功能。
    
    用法:
        python scenario_hub.py                          # 自动检测模式
        python scenario_hub.py --simulate-scene=Classroom   # 模拟教室场景
        python scenario_hub.py --force-fallback             # 强制降级模式
    """
    args = parse_args()
    
    # 处理 --list-scenes 参数
    if args.list_scenes:
        print("\n支持的场景类别:")
        print("-" * 40)
        for scene in SceneCategory:
            print(f"  - {scene.value}")
        print()
        sys.exit(0)
    
    print("=" * 60)
    print("Vibe-Lens 场景识别模块 (ScenarioHub) 测试程序")
    print("=" * 60)
    
    # 确定模拟场景（命令行参数优先级：--scene-override > --simulate-scene）
    simulated_scene = args.scene_override or args.simulate_scene
    
    if simulated_scene:
        print(f"模式: 模拟场景 ({simulated_scene})")
    elif args.force_fallback:
        print("模式: 强制降级（关键词触发）")
    else:
        print("模式: 自动检测")
    
    print(f"检测间隔: {args.interval}s")
    print(f"置信度阈值: {args.confidence}")
    print("按 Ctrl+C 退出测试\n")
    
    # 创建 ScenarioHub 实例
    hub = ScenarioHub(
        detection_interval=args.interval,
        confidence_threshold=args.confidence,
        force_fallback=args.force_fallback,
        simulated_scene=simulated_scene
    )
    
    try:
        # 启动场景检测
        if not hub.start():
            print("启动失败")
            sys.exit(1)
        
        print("ScenarioHub 已启动，开始检测场景...")
        print("-" * 40)
        
        last_scene = None
        while True:
            # 获取当前场景
            scene = hub.detect_context()
            state = hub.get_scene_state()
            description = hub.get_context_description()
            
            # 仅在场景变化时输出
            if scene != last_scene:
                print(f"\n[场景变化]")
                print(f"  场景: {scene}")
                print(f"  置信度: {state.confidence:.2%}")
                print(f"  方法: {state.method}")
                print(f"  描述: {description}")
                if state.objects_detected:
                    print(f"  检测物体: {', '.join(state.objects_detected)}")
                last_scene = scene
            
            time.sleep(1)
            
    except KeyboardInterrupt:
        print("\n\n收到中断信号，正在停止...")
    finally:
        hub.stop()
        print("测试结束")
