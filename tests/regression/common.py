"""
Tiện ích dùng chung cho bộ kiểm thử hồi quy chấm thi QM 2025.

- Đọc ảnh (hỗ trợ đường dẫn có dấu tiếng Việt trên Windows).
- Các phép biến đổi ảnh mô phỏng điều kiện chụp xấu (stress test).
- Rút gọn kết quả pipeline về dạng "chữ ký" để so sánh với ground truth.
"""

import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, Optional

import cv2
import numpy as np

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

GT_PATH = Path(__file__).resolve().parent / "ground_truth.json"
DEFAULT_IMAGES_ROOT = Path("D:/Ktra_GK")

# Mã trả về khi pipeline từ chối chấm (không định vị được hoặc nắn ảnh không đáng tin)
REJECT_CODES = {"LỖI_4_GÓC"}


def read_image(path: Path) -> Optional[np.ndarray]:
    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


def resolve_image(rel_path: str, images_root: Path) -> Path:
    """Đường dẫn trong ground truth: 'samples/...' nằm trong repo, còn lại nằm dưới images_root."""
    if rel_path.startswith("samples/"):
        return ROOT_DIR / rel_path
    return images_root / rel_path


def load_config(grade_file: str = "config_khối_10.json"):
    from app.core.models import ExamConfig
    with open(ROOT_DIR / "app" / "data" / grade_file, encoding="utf-8") as f:
        return ExamConfig(**json.load(f))


def read_signature(result) -> Dict[str, Any]:
    """Các trường đọc được từ phiếu (không phụ thuộc đáp án) dùng để so khớp."""
    raw = result.raw_answers or {}
    return {
        "exam_code": raw.get("detected_code", result.exam_code),
        "sbd": raw.get("detected_sbd", result.student_sbd),
        "p1": raw.get("p1", {}),
        "p2": {q: {s: v for s, v in subs.items()} for q, subs in (raw.get("p2") or {}).items()},
        "p3": raw.get("p3", {}),
    }


def is_rejected(result) -> bool:
    return result.exam_code in REJECT_CODES


def diff_fields(expected: Dict[str, Any], actual: Dict[str, Any]) -> Dict[str, Any]:
    """Liệt kê từng ô khác nhau giữa ground truth và kết quả đọc."""
    diffs: Dict[str, Any] = {}
    for key in ("exam_code", "sbd"):
        if expected.get(key) != actual.get(key):
            diffs[key] = (expected.get(key), actual.get(key))
    for q, ans in (expected.get("p1") or {}).items():
        got = (actual.get("p1") or {}).get(q)
        if got != ans:
            diffs[f"p1.{q}"] = (ans, got)
    for q, subs in (expected.get("p2") or {}).items():
        got_subs = (actual.get("p2") or {}).get(q) or {}
        for s, v in subs.items():
            if got_subs.get(s) != v:
                diffs[f"p2.{q}{s}"] = (v, got_subs.get(s))
    for q, ans in (expected.get("p3") or {}).items():
        got = (actual.get("p3") or {}).get(q)
        if got != ans:
            diffs[f"p3.{q}"] = (ans, got)
    return diffs


# ---------------------------------------------------------------------------
# Biến đổi ảnh mô phỏng điều kiện chụp xấu
# ---------------------------------------------------------------------------
_BG = (60, 80, 120)


def _perspective(img: np.ndarray, k: float) -> np.ndarray:
    h, w = img.shape[:2]
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[w * k, 0], [w * (1 - k), 0], [w, h], [0, h]])
    return cv2.warpPerspective(img, cv2.getPerspectiveTransform(src, dst), (w, h), borderValue=_BG)


def _rotate_small(img: np.ndarray, deg: float) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), deg, 1.0)
    return cv2.warpAffine(img, m, (w, h), borderValue=_BG)


def _shadow(img: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    m = np.ones((h, w), np.float32)
    cv2.circle(m, (int(w * 0.7), int(h * 0.55)), int(w * 0.35), 0.55, -1)
    m = cv2.GaussianBlur(m, (0, 0), w * 0.08)
    return (img * m[..., None]).astype(np.uint8)


def _small_in_frame(img: np.ndarray) -> np.ndarray:
    small = cv2.resize(img, None, fx=0.6, fy=0.6, interpolation=cv2.INTER_AREA)
    h, w = small.shape[:2]
    f = 0.6
    out = np.full((int(h * (1 + f)), int(w * (1 + f)), 3), (40, 70, 110), np.uint8)
    oy, ox = int(h * f / 2), int(w * f / 2)
    out[oy:oy + h, ox:ox + w] = small
    return out


def _jpeg(img: np.ndarray, q: int) -> np.ndarray:
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, q])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


TRANSFORMS: Dict[str, Callable[[np.ndarray], np.ndarray]] = {
    "rot90": lambda im: cv2.rotate(im, cv2.ROTATE_90_CLOCKWISE),
    "rot180": lambda im: cv2.rotate(im, cv2.ROTATE_180),
    "rot8deg": lambda im: _rotate_small(im, 8),
    "tilt15": lambda im: _perspective(im, 0.15),
    "shadow": _shadow,
    "blur": lambda im: cv2.GaussianBlur(im, (0, 0), 2.0),
    "half_res": lambda im: cv2.resize(im, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA),
    "jpeg_q30": lambda im: _jpeg(im, 30),
    "small_in_frame": _small_in_frame,
}
