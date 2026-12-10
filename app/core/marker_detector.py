import os
import sys
import cv2
import numpy as np
from typing import Optional, Tuple, Dict, Any, List
from pathlib import Path

CORNER_NAMES: Dict[int, str] = {
    0: "Trên-Trái (TL)",
    1: "Trên-Phải (TR)",
    2: "Dưới-Phải (BR)",
    3: "Dưới-Trái (BL)",
}

# Tự động nạp thư viện DLL cho PyTorch trên Windows nếu có
if sys.platform == "win32":
    for p in sys.path:
        torch_lib = os.path.join(p, "torch", "lib")
        if os.path.isdir(torch_lib):
            try:
                os.add_dll_directory(torch_lib)
            except Exception:
                pass

from ultralytics import YOLO

class MarkerDetectorYOLO:
    """
    Detector định vị 4 mốc góc của phiếu thi trắc nghiệm QM 2025 sử dụng YOLOv8-nano.
    Mục tiêu:
    - Bỏ qua 100% nền bàn gỗ, bóng đổ, cạnh giấy bị cong vênh hoặc chụp nghiêng.
    - Nhận diện 4 lớp mốc chuẩn:
        0: marker_tl (Top-Left, cạnh Điểm bài thi)
        1: marker_tr (Top-Right, cạnh Mã đề thi)
        2: marker_br (Bottom-Right, góc dưới phải cạnh QM 2025 - A4)
        3: marker_bl (Bottom-Left, góc dưới trái)
    """
    _instance = None

    def __new__(cls, model_path: Optional[str] = None):
        if cls._instance is None:
            cls._instance = super(MarkerDetectorYOLO, cls).__new__(cls)
            cls._instance._initialized = False
        return cls._instance

    def __init__(self, model_path: Optional[str] = None):
        if getattr(self, "_initialized", False):
            return

        if model_path is None:
            default_path = Path(__file__).resolve().parent.parent / "models" / "yolov8_qm2025_markers.pt"
            self.model_path = str(default_path)
        else:
            self.model_path = model_path

        self.model = None
        if os.path.exists(self.model_path):
            try:
                self.model = YOLO(self.model_path)
                print(f"[MarkerDetectorYOLO] Loaded model successfully: {self.model_path}")
            except Exception as e:
                print(f"[MarkerDetectorYOLO] Lỗi tải model YOLO: {e}")
                self.model = None
        else:
            print(f"[MarkerDetectorYOLO] Model chưa tồn tại tại: {self.model_path}")

        self._initialized = True

    def is_available(self) -> bool:
        return self.model is not None

    def detect_markers_with_diagnostics(
        self,
        image: np.ndarray,
        conf_threshold: float = 0.25
    ) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
        """
        Nhận diện 4 mốc góc bằng YOLOv8-nano kèm chẩn đoán chi tiết từng trường hợp thất bại.
        Trả về (points_4x2_or_None, diagnostics_dict).
        """
        diag: Dict[str, Any] = {
            "status": "unknown",
            "reason_code": "",
            "reason_detail": "",
            "detected_corners": {},
            "missing_corners": [],
            "low_conf_corners": {},
            "partial_points": {},
        }

        if image is None:
            diag["status"] = "failed"
            diag["reason_code"] = "YOLO_EMPTY_IMAGE"
            diag["reason_detail"] = "Ảnh đầu vào rỗng"
            return None, diag

        if not self.is_available():
            diag["status"] = "failed"
            diag["reason_code"] = "YOLO_MODEL_UNAVAILABLE"
            diag["reason_detail"] = f"Không tải được mô hình YOLOv8 tại {self.model_path}"
            return None, diag

        h, w = image.shape[:2]

        try:
            # Chạy ở ngưỡng thấp 0.05 để biết góc nào bị yếu độ tin cậy thay vì mất hẳn
            results = self.model.predict(
                image,
                imgsz=640,
                conf=0.05,
                verbose=False
            )
        except Exception as e:
            diag["status"] = "failed"
            diag["reason_code"] = "YOLO_INFERENCE_ERROR"
            diag["reason_detail"] = f"Lỗi chạy inference YOLOv8: {e}"
            return None, diag

        if not results or len(results) == 0 or len(results[0].boxes) == 0:
            diag["status"] = "failed"
            diag["reason_code"] = "YOLO_NO_DETECTIONS"
            diag["reason_detail"] = "YOLOv8 không phát hiện được mốc góc nào trên ảnh"
            diag["missing_corners"] = [CORNER_NAMES[i] for i in range(4)]
            return None, diag

        boxes = results[0].boxes
        best_per_class: Dict[int, Tuple[float, float, float]] = {}
        low_conf_per_class: Dict[int, Tuple[float, float, float]] = {}
        quadrant_rejected: List[str] = []
        mid_x, mid_y = w / 2.0, h / 2.0

        for box in boxes:
            cls_id = int(box.cls[0].item())
            conf = float(box.conf[0].item())
            if cls_id not in (0, 1, 2, 3):
                continue

            xywh = box.xywh[0].cpu().numpy()
            cx, cy = float(xywh[0]), float(xywh[1])

            # Kiểm tra góc phần tư tương ứng (Quadrant check)
            in_quadrant = (
                (cls_id == 0 and cx < mid_x * 1.15 and cy < mid_y * 1.15)
                or (cls_id == 1 and cx >= mid_x * 0.85 and cy < mid_y * 1.15)
                or (cls_id == 2 and cx >= mid_x * 0.85 and cy >= mid_y * 0.85)
                or (cls_id == 3 and cx < mid_x * 1.15 and cy >= mid_y * 0.85)
            )
            if not in_quadrant:
                if conf >= conf_threshold:
                    quadrant_rejected.append(f"{CORNER_NAMES[cls_id]} (conf={conf:.2f}, sai góc phần tư)")
                continue

            if conf < conf_threshold:
                if cls_id not in low_conf_per_class or conf > low_conf_per_class[cls_id][0]:
                    low_conf_per_class[cls_id] = (conf, cx, cy)
                continue

            if cls_id not in best_per_class or conf > best_per_class[cls_id][0]:
                best_per_class[cls_id] = (conf, cx, cy)

        diag["detected_corners"] = {
            CORNER_NAMES[k]: round(v[0], 3) for k, v in sorted(best_per_class.items())
        }
        diag["partial_points"] = {
            k: (v[1], v[2]) for k, v in best_per_class.items()
        }
        diag["partial_confs"] = {
            k: round(v[0], 3) for k, v in best_per_class.items()
        }
        diag["low_conf_points"] = {
            k: (v[1], v[2]) for k, v in low_conf_per_class.items()
        }

        missing_ids = [i for i in range(4) if i not in best_per_class]
        if missing_ids:
            diag["status"] = "failed"
            diag["missing_corners"] = [CORNER_NAMES[i] for i in missing_ids]
            diag["low_conf_corners"] = {
                CORNER_NAMES[i]: round(low_conf_per_class[i][0], 3)
                for i in missing_ids if i in low_conf_per_class
            }

            if diag["low_conf_corners"] and len(diag["low_conf_corners"]) == len(missing_ids):
                diag["reason_code"] = "YOLO_LOW_CONFIDENCE"
                low_desc = ", ".join(
                    f"{name} (conf={c:.2f} < {conf_threshold:.2f})"
                    for name, c in diag["low_conf_corners"].items()
                )
                diag["reason_detail"] = f"Độ tin cậy YOLOv8 thấp ở góc: {low_desc}"
            else:
                diag["reason_code"] = "YOLO_MISSING_CORNERS"
                parts = []
                for i in missing_ids:
                    if i in low_conf_per_class:
                        parts.append(f"{CORNER_NAMES[i]} (conf={low_conf_per_class[i][0]:.2f} < {conf_threshold:.2f})")
                    else:
                        parts.append(f"{CORNER_NAMES[i]} (không phát hiện)")
                found_desc = ", ".join(diag["detected_corners"].keys()) or "không có"
                extra = f"; bị loại sai vùng: {', '.join(quadrant_rejected)}" if quadrant_rejected else ""
                diag["reason_detail"] = (
                    f"YOLOv8 chỉ tìm thấy {len(best_per_class)}/4 góc ({found_desc}); "
                    f"thiếu: {', '.join(parts)}{extra}"
                )
            return None, diag

        p_tl = (best_per_class[0][1], best_per_class[0][2])
        p_tr = (best_per_class[1][1], best_per_class[1][2])
        p_br = (best_per_class[2][1], best_per_class[2][2])
        p_bl = (best_per_class[3][1], best_per_class[3][2])

        candidate = np.array([p_tl, p_tr, p_br, p_bl], dtype="float32")
        diag["status"] = "ok"
        diag["reason_code"] = "YOLO_OK"
        diag["reason_detail"] = "YOLOv8 nhận diện đủ 4 góc chuẩn"
        return candidate, diag

    def detect_markers(self, image: np.ndarray, conf_threshold: float = 0.40) -> Optional[np.ndarray]:
        """
        Nhận diện 4 mốc góc bằng mô hình YOLOv8-nano.
        Trả về np.ndarray 4x2 theo thứ tự: [p_tl, p_tr, p_br, p_bl] (pixel coordinates float32)
        hoặc None nếu không phát hiện đủ 4 mốc tin cậy.
        """
        candidate, _ = self.detect_markers_with_diagnostics(image, conf_threshold=conf_threshold)
        return candidate
