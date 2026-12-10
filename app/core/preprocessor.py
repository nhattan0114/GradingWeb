"""
Module Tiền xử lý ảnh chuyên dụng cho ảnh chụp bài thi bằng điện thoại (Smartphone photos).
- DUY NHẤT: Nhận diện 4 hình vuông đen góc chuẩn phôi QM 2025 (chuẩn phôi Bộ GD&ĐT).
- Kiểm tra tính hợp lệ hình học (Geometric Validation): tỷ lệ chiều rộng/cao chuẩn, đối xứng.
- Nếu không tìm đủ 4 marker góc hoặc hình học bị sai lệch -> Không đoán mò/không nắn méo,
  trả về lỗi yêu cầu chụp lại bao quát thấy đủ 4 góc định vị.
- Nắn góc phối cảnh (Perspective Warp) đưa về toạ độ chuẩn pixel-perfect (1654 x 2338).
- Khử bóng đổ tay/điện thoại bằng làm phẳng độ sáng nền (flatten_illumination).
"""

import cv2
import numpy as np
from typing import Tuple, Optional, List, Dict, Any
from app.core.template_qm2025 import SHEET_WIDTH, SHEET_HEIGHT
CORNER_NAMES = ["Trên-Trái", "Trên-Phải", "Dưới-Phải", "Dưới-Trái"]
from app.core.grid_locator import locate_by_grid

def order_points(pts: np.ndarray) -> np.ndarray:
    """
    Sắp xếp 4 điểm theo thứ tự chuẩn: [top-left, top-right, bottom-right, bottom-left]
    """
    rect = np.zeros((4, 2), dtype="float32")
    s = pts.sum(axis=1)
    rect[0] = pts[np.argmin(s)] # Top-Left
    rect[2] = pts[np.argmax(s)] # Bottom-Right

    diff = np.diff(pts, axis=1)
    rect[1] = pts[np.argmin(diff)] # Top-Right
    rect[3] = pts[np.argmax(diff)] # Bottom-Left

    return rect

def validate_marker_geometry_with_reason(pts: np.ndarray) -> Tuple[bool, str]:
    """
    Kiểm tra 4 điểm góc có tạo thành một hình chữ nhật chuẩn của phôi QM 2025 hay không,
    trả về (is_valid, reason_detail).
    """
    tl, tr, br, bl = pts
    w_top = float(np.linalg.norm(tr - tl))
    w_bot = float(np.linalg.norm(br - bl))
    h_left = float(np.linalg.norm(bl - tl))
    h_right = float(np.linalg.norm(br - tr))

    min_edge = min(w_top, w_bot, h_left, h_right)
    if min_edge < 40:
        return False, f"Cạnh khung quá ngắn ({min_edge:.1f}px < 40px)"

    ratio_w = min(w_top, w_bot) / max(w_top, w_bot)
    ratio_h = min(h_left, h_right) / max(h_left, h_right)
    if ratio_w < 0.65 or ratio_h < 0.65:
        return (
            False,
            f"Cạnh đối xứng lệch quá 35% (tỉ lệ rộng={ratio_w:.2f}, tỉ lệ cao={ratio_h:.2f})"
        )

    avg_w = (w_top + w_bot) / 2.0
    avg_h = (h_left + h_right) / 2.0
    aspect = avg_w / avg_h
    if not (0.55 <= aspect <= 1.10):
        return False, f"Tỉ lệ khung Rộng/Cao không hợp lệ ({aspect:.2f}, chuẩn 0.55..1.10)"

    return True, "Hình học 4 góc hợp lệ"

def validate_marker_geometry(pts: np.ndarray) -> bool:
    """
    Kiểm tra 4 điểm góc có tạo thành một hình chữ nhật chuẩn của phôi QM 2025 hay không.
    """
    ok, _ = validate_marker_geometry_with_reason(pts)
    return ok

def find_scannable_markers_opencv_with_info(image: np.ndarray) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
    """
    Thuật toán OpenCV truyền thống nhận diện 4 hình vuông đen góc kèm chẩn đoán chi tiết.
    """
    diag: Dict[str, Any] = {
        "status": "failed",
        "reason_code": "",
        "reason_detail": "",
        "candidate_count": 0,
        "mode": "full_quadrant_search",
    }

    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if len(image.shape) == 3 else image

    thresh = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 15)
    cnts, _ = cv2.findContours(thresh, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    candidates = []
    min_dim = int(min(w, h) * 0.010)
    max_dim = int(min(w, h) * 0.065)

    for c in cnts:
        a = cv2.contourArea(c)
        x, y, cw, ch = cv2.boundingRect(c)
        if min_dim <= cw <= max_dim and min_dim <= ch <= max_dim:
            solidity = a / float(cw * ch)
            ar = cw / float(ch)
            if solidity > 0.55 and 0.60 <= ar <= 1.65:
                pad = 4
                y1, y2 = max(0, y - pad), min(h, y + ch + pad)
                x1, x2 = max(0, x - pad), min(w, x + cw + pad)
                bg_mean = np.mean(gray[y1:y2, x1:x2])
                fg_mean = np.mean(gray[y:y+ch, x:x+cw])
                if fg_mean < bg_mean - 18 and fg_mean < 155:
                    candidates.append((x + cw / 2.0, y + ch / 2.0))

    # Bỏ qua vùng cực trên của ảnh (Header tên trường, tiêu đề phiếu thi)
    candidates = [p for p in candidates if p[1] >= h * 0.12]
    diag["candidate_count"] = len(candidates)

    if len(candidates) < 4:
        diag["reason_code"] = "OPENCV_TOO_FEW_CANDIDATES"
        diag["reason_detail"] = f"OpenCV chỉ lọc được {len(candidates)} ứng viên ô vuông (< 4)"
        return None, diag

    mid_x, mid_y = w / 2.0, h / 2.0
    tl = [p for p in candidates if p[0] < mid_x and p[1] < mid_y]
    tr = [p for p in candidates if p[0] >= mid_x and p[1] < mid_y]
    bl = [p for p in candidates if p[0] < mid_x and p[1] >= mid_y]
    br = [p for p in candidates if p[0] >= mid_x and p[1] >= mid_y]

    missing_quads = []
    if not tl:
        missing_quads.append(CORNER_NAMES[0])
    if not tr:
        missing_quads.append(CORNER_NAMES[1])
    if not br:
        missing_quads.append(CORNER_NAMES[2])
    if not bl:
        missing_quads.append(CORNER_NAMES[3])

    if missing_quads:
        diag["reason_code"] = "OPENCV_MISSING_QUADRANT"
        diag["reason_detail"] = f"OpenCV thiếu ứng viên ô vuông ở góc phần tư: {', '.join(missing_quads)}"
        return None, diag

    # Mốc chuẩn phôi QM 2025 là mốc ngoài cùng (biên cực đại) ở mỗi góc phần tư
    p_tl = min(tl, key=lambda p: p[0] + p[1])
    p_tr = min(tr, key=lambda p: -p[0] + p[1])
    p_bl = min(bl, key=lambda p: p[0] - p[1])
    p_br = max(br, key=lambda p: p[0] + p[1])

    candidate = np.array([p_tl, p_tr, p_br, p_bl], dtype="float32")
    geom_ok, geom_reason = validate_marker_geometry_with_reason(candidate)
    if geom_ok:
        diag["status"] = "ok"
        diag["reason_code"] = "OPENCV_OK"
        diag["reason_detail"] = f"OpenCV tìm đủ 4 góc (trong {len(candidates)} ứng viên)"
        return candidate, diag

    diag["reason_code"] = "OPENCV_INVALID_GEOMETRY"
    diag["reason_detail"] = f"OpenCV chọn 4 điểm nhưng sai hình học: {geom_reason}"
    return None, diag

def find_scannable_markers_opencv(image: np.ndarray) -> Optional[np.ndarray]:
    """
    Thuật toán OpenCV truyền thống nhận diện 4 hình vuông đen góc.
    """
    pts, _ = find_scannable_markers_opencv_with_info(image)
    return pts

def find_scannable_markers_with_info(image: np.ndarray) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
    """
    Tìm 4 hình vuông đen góc bằng OpenCV (ô ngoài cùng mỗi góc phần tư).
    Kết quả chỉ là một giả thuyết ban đầu cho bước khớp lưới 31 mốc (grid_locator).
    """
    info: Dict[str, Any] = {
        "method": "failed",
        "opencv_reason_code": "",
        "opencv_reason_detail": "",
        "opencv_mode": "",
        "tps_anchors": 0,
        "tps_applied": False,
    }
    cv_pts, cv_diag = find_scannable_markers_opencv_with_info(image)
    info["opencv_reason_code"] = cv_diag.get("reason_code", "")
    info["opencv_reason_detail"] = cv_diag.get("reason_detail", "")
    info["opencv_mode"] = cv_diag.get("mode", "")
    if cv_pts is not None:
        info["method"] = "opencv_fallback"
        return cv_pts, info
    return None, info

def find_scannable_markers(image: np.ndarray) -> Optional[np.ndarray]:
    """
    Nhận diện 4 hình vuông đen góc chuẩn phôi QM 2025 của Bộ GD&ĐT.
    """
    pts, _ = find_scannable_markers_with_info(image)
    return pts

# Toạ độ chuẩn của hệ thống ô vuông định vị trên phôi QM 2025 (dùng để bù cong vênh giấy cục bộ)
CANONICAL_ALIGN_MARKERS: List[Tuple[float, float]] = [
    # 2 góc trên
    (200.0, 520.0), (1454.0, 520.0),
    # Khung SBD & Mã đề (trên và dưới)
    (1110.0, 624.5), (1322.5, 624.5),
    (1109.0, 992.5), (1321.0, 992.5),
    # Hàng mốc trên Phần I
    (202.5, 1020.0), (516.0, 1021.0), (828.0, 1021.5), (1452.0, 1021.0),
    # Hàng mốc trên Phần II
    (202.0, 1396.5), (517.0, 1396.5), (828.5, 1396.0), (1138.5, 1396.0), (1451.0, 1397.0),
    # Hàng mốc trên Phần III
    (201.5, 1635.5), (411.0, 1635.0), (516.5, 1634.0), (621.0, 1633.0),
    (828.5, 1632.5), (1035.5, 1633.0), (1139.5, 1633.5), (1244.0, 1634.0), (1452.5, 1635.5),
    # Hàng mốc dưới Phần III (gồm 2 góc dưới)
    (199.0, 2119.5), (407.5, 2119.5), (617.0, 2119.5), (827.5, 2119.0),
    (1036.5, 2118.5), (1245.0, 2119.0), (1453.5, 2119.5),
]

# Toạ độ 4 điểm đích chuẩn trên phôi A4 (SHEET_WIDTH=1654, SHEET_HEIGHT=2338): TL, TR, BR, BL
SCANNABLE_CORNERS_DST = np.array([
    [200.0, 520.0],    # Top-Left: cạnh Điểm bài thi
    [1454.0, 520.0],   # Top-Right: cạnh Mã đề thi
    [1454.0, 2120.0],  # Bottom-Right: góc dưới phải
    [200.0, 2120.0],   # Bottom-Left: góc dưới trái
], dtype="float32")

# Đánh dấu 4 mốc riêng của khung SBD / Mã đề trong CANONICAL_ALIGN_MARKERS (xác nhận đúng chiều phiếu)
SBD_CODE_MARKER_MASK = np.array([
    1050.0 < x < 1400.0 and 600.0 < y < 1000.0 for (x, y) in CANONICAL_ALIGN_MARKERS
])


def _detect_interior_alignment_markers(
    warped: np.ndarray
) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """
    Tìm các ô vuông định vị nội bộ trên ảnh đã nắn thô 4 góc để đo độ cong vênh 3D cục bộ.
    """
    gray = cv2.cvtColor(warped, cv2.COLOR_BGR2GRAY) if len(warped.shape) == 3 else warped
    h, w = gray.shape[:2]
    matched_src: List[Tuple[float, float]] = []
    matched_dst: List[Tuple[float, float]] = []

    for (tx, ty) in CANONICAL_ALIGN_MARKERS:
        rx1 = max(0, int(tx - 50))
        rx2 = min(w, int(tx + 51))
        ry1 = max(0, int(ty - 40))
        ry2 = min(h, int(ty + 41))
        roi = gray[ry1:ry2, rx1:rx2]
        if roi.size == 0:
            continue

        bw = cv2.adaptiveThreshold(roi, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 31, 12)
        cnts, _ = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

        best_pt = None
        best_dist = 1e9
        for c in cnts:
            x, y, cw, ch = cv2.boundingRect(c)
            if not (10 <= cw <= 38 and 10 <= ch <= 38):
                continue
            ar = cw / float(ch)
            area = cv2.contourArea(c)
            sol = area / float(cw * ch)
            if not (0.60 <= ar <= 1.65 and sol > 0.60):
                continue

            pad = 5
            bg_roi = roi[
                max(0, y - pad):min(roi.shape[0], y + ch + pad),
                max(0, x - pad):min(roi.shape[1], x + cw + pad),
            ]
            fg_roi = roi[y:y + ch, x:x + cw]
            fg_m = float(np.mean(fg_roi))
            bg_m = float(np.mean(bg_roi))
            if fg_m >= bg_m - 22 or fg_m > 140:
                continue

            sub_bw = bw[y:y + ch, x:x + cw]
            m = cv2.moments(sub_bw)
            if m["m00"] > 0:
                cx = rx1 + x + m["m10"] / m["m00"]
                cy = ry1 + y + m["m01"] / m["m00"]
            else:
                cx = rx1 + x + cw / 2.0
                cy = ry1 + y + ch / 2.0

            dx, dy = abs(cx - tx), abs(cy - ty)
            if dx <= 45 and dy <= 35:
                dist = dx * dx + dy * dy
                if dist < best_dist:
                    best_dist = dist
                    best_pt = (cx, cy)

        if best_pt is not None:
            matched_src.append(best_pt)
            matched_dst.append((tx, ty))

    if len(matched_src) < 8:
        return None, None

    src_arr = np.array(matched_src, dtype=np.float64)
    dst_arr = np.array(matched_dst, dtype=np.float64)
    disp = src_arr - dst_arr

    # Lọc ngoại lai theo độ nhất quán với các mốc lân cận
    keep = []
    for i in range(len(dst_arr)):
        dists = np.linalg.norm(dst_arr - dst_arr[i], axis=1)
        nn_idx = np.argsort(dists)[:min(5, len(dst_arr))]
        med_disp = np.median(disp[nn_idx], axis=0)
        if np.linalg.norm(disp[i] - med_disp) <= 18.0:
            keep.append(i)

    if len(keep) < 8:
        return None, None

    return src_arr[keep], dst_arr[keep]

# ---------------------------------------------------------------------------
# Ngưỡng kiểm định chất lượng nắn ảnh (đo trên ảnh thật D:/Ktra_GK):
# - Ảnh nắn đúng: khớp 13..31 mốc nội bộ, >= 2 mốc khung SBD/Mã đề, lệch trung vị 1.4..5 px.
# - Ảnh nắn ngược 180 độ / bắt nhầm góc: khớp <= 12 mốc, 0 mốc khung SBD/Mã đề, lệch trung vị >= 15 px.
# - Ảnh mờ khớp 8 mốc đã đọc sai Phần I/III; ảnh mờ khớp >= 10 mốc vẫn đọc đúng.
# ---------------------------------------------------------------------------
QUALITY_MIN_ANCHORS = 10
QUALITY_MIN_SBD_CODE_ANCHORS = 2
QUALITY_MAX_MEDIAN_SHIFT_PX = 10.0
# Độ phân giải nguồn (pixel ảnh gốc / pixel phiếu chuẩn): dưới MIN thì từ chối, dưới WARN thì cảnh báo
MIN_SOURCE_SCALE = 0.09
WARN_SOURCE_SCALE = 0.12


def _alignment_stats(src_pts: Optional[np.ndarray], dst_pts: Optional[np.ndarray]) -> Dict[str, Any]:
    """Thống kê mốc nội bộ khớp được trên ảnh nắn thô 4 góc (trước TPS)."""
    if src_pts is None or dst_pts is None or len(dst_pts) == 0:
        return {"anchors": 0, "upper": 0, "lower": 0, "upper_right": 0,
                "sbd_code": 0, "median_shift": None, "max_shift": None}
    shift = np.linalg.norm(src_pts - dst_pts, axis=1)
    return {
        "anchors": int(len(dst_pts)),
        "upper": int(np.sum((dst_pts[:, 1] > 550.0) & (dst_pts[:, 1] < 1100.0))),
        "lower": int(np.sum((dst_pts[:, 1] > 1350.0) & (dst_pts[:, 1] < 2000.0))),
        "upper_right": int(np.sum((dst_pts[:, 0] > 1050.0) & (dst_pts[:, 1] > 550.0) & (dst_pts[:, 1] < 1100.0))),
        # 4 mốc riêng của khung SBD / Mã đề: chỉ có ở nửa trên bên phải phiếu -> xác nhận đúng chiều
        "sbd_code": int(np.sum((dst_pts[:, 0] > 1050.0) & (dst_pts[:, 0] < 1400.0)
                               & (dst_pts[:, 1] > 600.0) & (dst_pts[:, 1] < 1000.0))),
        "median_shift": round(float(np.median(shift)), 2),
        "max_shift": round(float(np.max(shift)), 2),
    }


def assess_warp_quality(stats: Dict[str, Any]) -> Tuple[bool, str, str]:
    """
    Quyết định ảnh đã nắn có đủ tin cậy để chấm hay không.
    Trả về (ok, reason_code, reason_detail). Không đạt -> KHÔNG chấm, đưa vào nhóm lỗi.
    """
    anchors = stats.get("anchors", 0)
    if anchors < QUALITY_MIN_ANCHORS:
        return False, "WARP_TOO_FEW_ANCHORS", (
            f"Chỉ khớp {anchors}/{len(CANONICAL_ALIGN_MARKERS)} ô vuông định vị bên trong phiếu "
            f"(cần >= {QUALITY_MIN_ANCHORS}); ảnh mờ, bị cắt góc hoặc nhận nhầm mốc góc"
        )
    sbd_code = stats.get("sbd_code", 0)
    if sbd_code < QUALITY_MIN_SBD_CODE_ANCHORS:
        return False, "WARP_WRONG_ORIENTATION", (
            f"Không thấy mốc khung SBD/Mã đề ở đúng vị trí ({sbd_code}/4 mốc); "
            f"nghi ngờ ảnh bị xoay ngược hoặc nắn sai chiều"
        )
    med = stats.get("median_shift")
    if med is not None and med > QUALITY_MAX_MEDIAN_SHIFT_PX:
        return False, "WARP_MISALIGNED", (
            f"Các ô vuông định vị lệch trung bình {med:.1f}px so với khuôn chuẩn "
            f"(cho phép <= {QUALITY_MAX_MEDIAN_SHIFT_PX:.0f}px); vùng chấm bị nắn sai"
        )
    return True, "WARP_OK", f"Khớp {anchors} mốc nội bộ, lệch trung vị {med}px"


def refine_sheet_alignment_with_info(warped: np.ndarray) -> Tuple[np.ndarray, int, int, int, int]:
    """
    Hiệu chỉnh phi tuyến bằng Thin-Plate Spline (TPS) dựa trên các ô vuông định vị nội bộ
    để triệt tiêu sai lệch do giấy bị cong vênh/nhăn khi chụp ảnh trên mặt phẳng không cứng.
    Trả về (refined_image, anchors_used, upper_interior_count, lower_interior_count, upper_right_count).
    """
    refined, stats = refine_sheet_alignment_with_stats(warped)
    return refined, stats["anchors"], stats["upper"], stats["lower"], stats["upper_right"]


def refine_sheet_alignment_with_stats(
    warped: np.ndarray,
    fallback_src: Optional[np.ndarray] = None,
    fallback_dst: Optional[np.ndarray] = None,
) -> Tuple[np.ndarray, Dict[str, Any]]:
    """
    Như refine_sheet_alignment_with_info nhưng trả về đầy đủ thống kê mốc (xem _alignment_stats).
    fallback_src/fallback_dst: mốc từ bước khớp lưới trên ảnh gốc (đã chiếu sang toạ độ ảnh nắn),
    dùng khi bộ dò mốc trên ảnh nắn tìm được quá ít (ảnh mờ, độ phân giải thấp).
    """
    src_pts, dst_pts = _detect_interior_alignment_markers(warped)
    source = "warped"
    if fallback_src is not None and len(fallback_src) > 0:
        # Gộp theo từng mốc: ưu tiên mốc dò trên ảnh nắn (tâm chính xác hơn), bổ sung mốc từ lưới
        merged: Dict[Tuple[float, float], Tuple[float, float]] = {}
        for s, d in zip(fallback_src, fallback_dst):
            merged[(float(d[0]), float(d[1]))] = (float(s[0]), float(s[1]))
        n_warped = 0
        if src_pts is not None:
            n_warped = len(src_pts)
            for s, d in zip(src_pts, dst_pts):
                merged[(float(d[0]), float(d[1]))] = (float(s[0]), float(s[1]))
        if len(merged) > n_warped:
            dst_pts = np.array(list(merged.keys()), np.float64)
            src_pts = np.array(list(merged.values()), np.float64)
            source = "warped+grid" if n_warped else "grid"
    stats = _alignment_stats(src_pts, dst_pts)
    stats["anchor_source"] = source
    if src_pts is None or dst_pts is None:
        return warped, stats

    h, w = warped.shape[:2]
    u = dst_pts[:, 0] / float(w)
    v = dst_pts[:, 1] / float(h)
    pts_n = np.stack([u, v], axis=1)
    n_pts = len(pts_n)

    diff = pts_n[:, None, :] - pts_n[None, :, :]
    r2 = np.sum(diff ** 2, axis=2)
    k_mat = r2 * np.log(r2 + 1e-8)
    reg = 1e-4 * np.eye(n_pts)

    p_mat = np.column_stack([np.ones(n_pts), u, v])
    a_mat = np.zeros((n_pts + 3, n_pts + 3), dtype=np.float64)
    a_mat[:n_pts, :n_pts] = k_mat + reg
    a_mat[:n_pts, n_pts:] = p_mat
    a_mat[n_pts:, :n_pts] = p_mat.T

    bx = np.concatenate([src_pts[:, 0], [0.0, 0.0, 0.0]])
    by = np.concatenate([src_pts[:, 1], [0.0, 0.0, 0.0]])
    try:
        wx = np.linalg.solve(a_mat, bx)
        wy = np.linalg.solve(a_mat, by)
    except np.linalg.LinAlgError:
        stats["tps_failed"] = True
        return warped, stats

    # Tính trường dịch chuyển trên lưới thô (bước 16px) rồi nội suy toàn ảnh
    step = 16
    gx = np.linspace(0, w - 1, (w + step - 1) // step + 1)
    gy = np.linspace(0, h - 1, (h + step - 1) // step + 1)
    grid_x, grid_y = np.meshgrid(gx, gy)
    gu = (grid_x / float(w)).ravel()
    gv = (grid_y / float(h)).ravel()
    g_pts = np.stack([gu, gv], axis=1)

    g_diff = g_pts[:, None, :] - pts_n[None, :, :]
    g_r2 = np.sum(g_diff ** 2, axis=2)
    g_k = g_r2 * np.log(g_r2 + 1e-8)
    g_p = np.column_stack([np.ones(len(gu)), gu, gv])

    map_x_c = (g_k @ wx[:n_pts] + g_p @ wx[n_pts:]).reshape(grid_x.shape).astype(np.float32)
    map_y_c = (g_k @ wy[:n_pts] + g_p @ wy[n_pts:]).reshape(grid_y.shape).astype(np.float32)

    map_x = cv2.resize(map_x_c, (w, h), interpolation=cv2.INTER_LINEAR)
    map_y = cv2.resize(map_y_c, (w, h), interpolation=cv2.INTER_LINEAR)
    refined = cv2.remap(warped, map_x, map_y, cv2.INTER_LANCZOS4, borderMode=cv2.BORDER_REPLICATE)
    return refined, stats

def refine_sheet_alignment(warped: np.ndarray) -> np.ndarray:
    refined, _, _, _, _ = refine_sheet_alignment_with_info(warped)
    return refined

_ROTATIONS = {
    0: None,
    90: cv2.ROTATE_90_CLOCKWISE,
    180: cv2.ROTATE_180,
    270: cv2.ROTATE_90_COUNTERCLOCKWISE,
}


def warp_perspective_sheet_with_info(image: np.ndarray) -> Tuple[Optional[np.ndarray], bool, str, Dict[str, Any]]:
    """
    Nắn góc ảnh chụp điện thoại về kích thước chuẩn A4 kèm thông tin chẩn đoán
    quá trình định vị (khớp lưới 31 mốc, OpenCV 4 góc, số mốc TPS nội bộ).

    Bước 2 - tự xoay chiều: nếu ảnh ở chiều gốc không qua được cổng kiểm định, thử xoay
    180/90/270 độ. Lưới 31 mốc không đối xứng (khung SBD/Mã đề chỉ ở góc trên-phải) nên
    chỉ đúng một chiều xoay qua được cổng kiểm định; các chiều sai bị từ chối như trước.
    marker_info["rotation"] = số độ đã xoay ảnh theo chiều kim đồng hồ.
    """
    h, w = image.shape[:2]
    # Ảnh nằm ngang (rộng > cao) gần như chắc chắn là phiếu bị xoay 90/270: thử các chiều đó trước
    order = [90, 270, 0, 180] if w > h * 1.1 else [0, 180, 90, 270]

    first: Optional[Tuple[Optional[np.ndarray], bool, str, Dict[str, Any]]] = None
    for deg in order:
        rot = image if _ROTATIONS[deg] is None else cv2.rotate(image, _ROTATIONS[deg])
        warped, ok, err, info = _warp_perspective_single(rot)
        info["rotation"] = deg
        if ok:
            if deg != 0:
                info["rotation_reason"] = (
                    f"Ảnh chụp bị xoay; đã tự xoay {deg}° theo chiều kim đồng hồ "
                    f"(khớp {info.get('tps_anchors', 0)} mốc)"
                )
            return warped, ok, err, info
        if first is None:
            first = (warped, ok, err, info)

    # Không chiều nào đạt: báo lỗi theo chiều thử đầu tiên (chiều có khả năng đúng nhất)
    warped, ok, err, info = first
    info["rotation"] = None
    info["rotations_tried"] = order
    return warped, ok, err, info


def _warp_perspective_single(image: np.ndarray) -> Tuple[Optional[np.ndarray], bool, str, Dict[str, Any]]:
    """Nắn ảnh ở đúng chiều đang có (không thử xoay)."""
    marker_pts, marker_info = find_scannable_markers_with_info(image)

    # Bước 3: khớp toàn bộ lưới 31 mốc. 4 góc của OpenCV (nếu có) chỉ là một giả thuyết ban đầu,
    # cùng với các tổ hợp ô vuông ngoài cùng do chính bộ khớp lưới sinh ra.
    seeds = {"opencv": marker_pts} if marker_pts is not None else {}
    H_grid, grid_info = locate_by_grid(image, CANONICAL_ALIGN_MARKERS, SBD_CODE_MARKER_MASK, seeds)
    pairs = grid_info.pop("pairs", [])
    marker_info["grid"] = grid_info

    if H_grid is not None:
        # Khớp được cả lưới thì vị trí phiếu đã được kiểm chứng, bất kể giả thuyết ban đầu đến từ đâu
        # (grid_info["seed"]: opencv / grid). Cờ "OpenCV dự phòng" chỉ còn khi lưới thất bại.
        marker_info["method"] = "grid"
        M = np.linalg.inv(H_grid)
    elif marker_pts is not None:
        # Không khớp được lưới: giữ cách cũ (4 góc), cổng kiểm định phía sau sẽ quyết định
        M = cv2.getPerspectiveTransform(marker_pts, SCANNABLE_CORNERS_DST)
    else:
        err_msg = (
            f"Lưới mốc: {grid_info.get('reason', '')} | "
            f"OpenCV 4 góc: {marker_info['opencv_reason_detail']}"
        )
        return None, False, err_msg, marker_info

    # Độ phân giải nguồn: số pixel ảnh gốc ứng với 1 pixel phiếu chuẩn (đo theo cạnh TL-TR, dài 1254px chuẩn)
    try:
        corners_img = cv2.perspectiveTransform(
            SCANNABLE_CORNERS_DST[None].astype(np.float64), np.linalg.inv(M).astype(np.float64)
        )[0]
        width_px = float(np.linalg.norm(corners_img[1] - corners_img[0]))
        height_px = float(np.linalg.norm(corners_img[3] - corners_img[0]))
        marker_info["source_scale"] = round(min(width_px / 1254.0, height_px / 1600.0), 3)
    except np.linalg.LinAlgError:
        marker_info["source_scale"] = None

    warped = cv2.warpPerspective(image, M, (SHEET_WIDTH, SHEET_HEIGHT), flags=cv2.INTER_LANCZOS4)

    # Mốc dự phòng cho TPS: vị trí các ô vuông đã ghép lưới, chiếu sang toạ độ ảnh nắn
    fb_src = fb_dst = None
    if H_grid is not None and pairs:
        img_pts = np.array([[p[1], p[2]] for p in pairs], np.float32)
        fb_src = cv2.perspectiveTransform(img_pts[None], M.astype(np.float64))[0]
        fb_dst = np.array([CANONICAL_ALIGN_MARKERS[p[0]] for p in pairs], np.float64)
    warped, align_stats = refine_sheet_alignment_with_stats(warped, fb_src, fb_dst)
    tps_anchors = align_stats["anchors"] if not align_stats.get("tps_failed") else 0
    upper_cnt, lower_cnt, upper_right_cnt = align_stats["upper"], align_stats["lower"], align_stats["upper_right"]
    marker_info["tps_anchors"] = tps_anchors
    marker_info["tps_applied"] = tps_anchors >= 8
    marker_info["align_stats"] = align_stats

    # Cổng kiểm định chất lượng: áp dụng cho MỌI phương pháp định vị,
    # vì vẫn có thể nắn được ảnh xoay ngược 180 độ hoặc gán nhầm góc.
    quality_ok, q_code, q_detail = assess_warp_quality(align_stats)
    marker_info["quality_ok"] = quality_ok
    marker_info["quality_reason_code"] = q_code
    marker_info["quality_reason_detail"] = q_detail
    if not quality_ok:
        marker_info["located_by"] = marker_info.get("method")
        marker_info["method"] = "failed"
        err_msg = f"Ảnh nắn không đáng tin cậy: {q_detail}"
        return None, False, err_msg, marker_info

    # Bước 7: độ phân giải nguồn quá thấp -> ô tròn chỉ còn 1-2 pixel, đọc dễ sai mà không biết.
    # Đo trên ảnh thật thu nhỏ: mọi ca đọc sai đều có source_scale < 0.09.
    src_scale = marker_info.get("source_scale")
    if src_scale is not None and src_scale < MIN_SOURCE_SCALE:
        marker_info["quality_ok"] = False
        marker_info["quality_reason_code"] = "WARP_LOW_RESOLUTION"
        marker_info["quality_reason_detail"] = (
            f"Ảnh quá nhỏ, độ phân giải quá thấp (phiếu trong ảnh chỉ rộng khoảng {int(src_scale * SHEET_WIDTH)}px, "
            f"cần tối thiểu {int(MIN_SOURCE_SCALE * SHEET_WIDTH)}px); hãy gửi ảnh gốc hoặc chụp gần hơn"
        )
        marker_info["located_by"] = marker_info.get("method")
        marker_info["method"] = "failed"
        return None, False, f"Ảnh nắn không đáng tin cậy: {marker_info['quality_reason_detail']}", marker_info

    # Nếu OpenCV dự phòng bắt nhầm mốc nội bộ (ví dụ góc TR thật bị che -> bắt nhầm ô Mã đề),
    # vùng trên hoặc vùng SBD/Mã đề (góc trên-phải) sẽ mất mốc khớp trong khi vùng dưới vẫn còn mốc.
    if marker_info.get("method") == "opencv_fallback" and tps_anchors >= 8:
        if (lower_cnt >= 4 and upper_cnt < 3) or (upper_cnt >= 4 and lower_cnt < 3) or (lower_cnt >= 4 and upper_right_cnt < 2):
            marker_info["method"] = "failed"
            marker_info["opencv_reason_code"] = "OPENCV_WARP_MISALIGNED"
            marker_info["opencv_reason_detail"] = (
                f"OpenCV bắt nhầm mốc góc nên vùng phiếu bị lệch nặng "
                f"(mốc nửa trên={upper_cnt}, góc trên-phải={upper_right_cnt}, nửa dưới={lower_cnt}; "
                f"nghi ngờ có góc thật bị che hoặc cắt mất)"
            )
            err_msg = f"OpenCV: {marker_info['opencv_reason_detail']}"
            return None, False, err_msg, marker_info

    return warped, True, "", marker_info

def warp_perspective_sheet(image: np.ndarray) -> Tuple[Optional[np.ndarray], bool, str]:
    """
    Nắn góc ảnh chụp điện thoại về kích thước chuẩn A4 (SHEET_WIDTH, SHEET_HEIGHT).
    """
    warped, ok, err_msg, _ = warp_perspective_sheet_with_info(image)
    return warped, ok, err_msg

def flatten_illumination(gray_sheet: np.ndarray, kernel: int = 41) -> np.ndarray:
    """
    Làm phẳng độ sáng nền giấy (flat-field) để khử bóng tay/điện thoại:
    ước lượng nền bằng phép đóng hình thái (xoá các nét tối nhỏ hơn kernel: ô tròn, vết chì, chữ),
    làm mượt, rồi chia ảnh cho nền. Giấy trắng -> ~240 ở mọi vùng, kể cả vùng bị bóng đổ;
    vết chì giữ nguyên độ tương phản tương đối với giấy xung quanh.
    """
    g = gray_sheet.astype(np.float32)
    se = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel, kernel))
    bg = cv2.morphologyEx(gray_sheet, cv2.MORPH_CLOSE, se).astype(np.float32)
    bg = cv2.GaussianBlur(bg, (0, 0), kernel / 2.0)
    out = g * (240.0 / np.maximum(bg, 1.0))
    return np.clip(out, 0, 255).astype(np.uint8)


def normalize_illumination(gray_sheet: np.ndarray) -> np.ndarray:
    """
    Cân bằng sáng thích ứng và loại bỏ bóng điện thoại (CLAHE).
    """
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray_sheet)
    return enhanced
