"""
Định vị phiếu QM 2025 bằng cách khớp TOÀN BỘ lưới 31 ô vuông định vị (Bước 3).

Vì sao: phiếu có 31 ô vuông đen gần giống hệt nhau. Thuật toán cũ chỉ chọn 4 "góc" nên rất dễ
bắt nhầm một ô bên trong (khung SBD/Mã đề, hàng mốc Phần I/II/III) -> nắn sai cả phiếu.
Khớp cả lưới thì không thể nhầm một ô đơn lẻ: một giả thuyết sai chỉ khớp được vài mốc.

Cách làm (hypothesize & verify):
1. Dò mọi ứng viên ô vuông tối trên ảnh gốc (chưa nắn).
2. Sinh nhiều giả thuyết 4 góc (YOLO, OpenCV, tổ hợp ứng viên ngoài cùng ở 4 góc).
3. Với mỗi giả thuyết: lặp ghép mốc chuẩn <-> ứng viên gần nhất và ước lượng lại homography
   với bán kính ghép thu hẹp dần (60 -> 30 -> 15 px theo toạ độ phiếu chuẩn).
4. Chọn giả thuyết khớp được nhiều mốc nhất (hoà thì chọn sai số nhỏ hơn).
"""

from itertools import product
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np

# Toạ độ 4 điểm góc dùng để nắn (trùng với dst_pts trong preprocessor)
SEED_CORNERS = np.array([[200.0, 520.0], [1454.0, 520.0], [1454.0, 2120.0], [200.0, 2120.0]], np.float32)

MATCH_TOLERANCES = (60.0, 30.0, 15.0)   # bán kính ghép, đơn vị px phiếu chuẩn (1654 x 2338)
MIN_GRID_INLIERS = 18                   # tối thiểu để chấp nhận (đo được: khớp đúng >= 27, khớp sai <= 16)
TOP_K_PER_CORNER = 4
GOOD_ENOUGH_RATIO = 0.8                 # khớp >= 80% số mốc thì dừng thử giả thuyết
UPSCALE_MIN_SIDE = 900.0                # ảnh có cạnh ngắn < 900px được phóng to khi dò ô vuông


def detect_square_candidates(image: np.ndarray, block: int = 41, c: int = 15) -> np.ndarray:
    """
    Dò ứng viên ô vuông tối trên ảnh gốc. Trả về mảng N x 3: (cx, cy, kích_thước_px).
    Ngưỡng nới hơn bộ dò cũ: thừa ứng viên không sao vì bước khớp lưới sẽ lọc.
    Ảnh nhỏ (ảnh nén qua mạng xã hội) được phóng to trước để mốc nhỏ (~3px) không bị bỏ sót.
    """
    cands, _ = detect_square_candidates_split(image, block, c)
    return cands


def detect_square_candidates_split(image: np.ndarray, block: int = 41, c: int = 15) -> Tuple[np.ndarray, int]:
    """Như detect_square_candidates; trả thêm số ứng viên dò ở độ phân giải gốc (nằm đầu mảng)."""
    h0, w0 = image.shape[:2]
    cands = _detect_square_candidates_raw(image, block, c)
    n_base = len(cands)
    up = min(3.0, max(1.0, UPSCALE_MIN_SIDE / float(min(h0, w0))))
    if up > 1.0:
        # Gộp với kết quả dò trên ảnh phóng to (không thay thế: ảnh mờ dò tốt hơn ở độ phân giải gốc)
        big = cv2.resize(image, None, fx=up, fy=up, interpolation=cv2.INTER_CUBIC)
        extra = _detect_square_candidates_raw(big, block, c)
        if len(extra):
            extra = extra / up
            if len(cands):
                d = np.linalg.norm(extra[:, None, :2] - cands[None, :, :2], axis=2).min(axis=1)
                extra = extra[d > 0.5 * np.maximum(extra[:, 2], 2.0)]
            cands = np.vstack([cands, extra]) if len(cands) else extra
    return cands.astype(np.float32).reshape(-1, 3), n_base


def _detect_square_candidates_raw(image: np.ndarray, block: int, c: int) -> np.ndarray:
    h, w = image.shape[:2]
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    th = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, block, c)
    cnts, _ = cv2.findContours(th, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)

    min_dim = max(4, int(min(w, h) * 0.006))
    max_dim = int(min(w, h) * 0.07)
    out = []
    for cnt in cnts:
        x, y, cw, ch = cv2.boundingRect(cnt)
        if not (min_dim <= cw <= max_dim and min_dim <= ch <= max_dim):
            continue
        solidity = cv2.contourArea(cnt) / float(cw * ch)
        aspect = cw / float(ch)
        if solidity < 0.55 or not (0.6 <= aspect <= 1.65):
            continue
        pad = max(3, cw // 3)
        bg = float(gray[max(0, y - pad):y + ch + pad, max(0, x - pad):x + cw + pad].mean())
        fg = float(gray[y:y + ch, x:x + cw].mean())
        if fg < bg - 18:
            out.append((x + cw / 2.0, y + ch / 2.0, (cw + ch) / 2.0))
    return np.array(out, np.float32).reshape(-1, 3)


def _match(canon: np.ndarray, cand_xy: np.ndarray, H: np.ndarray, tol: float) -> List[Tuple[int, int, float]]:
    """Ghép 1-1 mốc chuẩn với ứng viên (so trong toạ độ phiếu chuẩn), tham lam theo khoảng cách."""
    try:
        H_inv = np.linalg.inv(H)
    except np.linalg.LinAlgError:
        return []
    cand_canon = cv2.perspectiveTransform(cand_xy[None].astype(np.float32), H_inv)[0]
    if not np.all(np.isfinite(cand_canon)):
        return []
    dist = np.linalg.norm(canon[:, None, :] - cand_canon[None, :, :], axis=2)
    pairs = []
    used_m, used_c = set(), set()
    for flat in np.argsort(dist, axis=None):
        mi, ci = divmod(int(flat), dist.shape[1])
        d = float(dist[mi, ci])
        if d > tol:
            break
        if mi in used_m or ci in used_c:
            continue
        used_m.add(mi)
        used_c.add(ci)
        pairs.append((mi, ci, d))
    return pairs


def refine_homography(
    canon: np.ndarray, cand_xy: np.ndarray, H0: np.ndarray
) -> Tuple[Optional[np.ndarray], List[Tuple[int, int, float]]]:
    """Lặp ghép + ước lượng lại homography (mốc chuẩn -> ảnh) với bán kính thu hẹp dần."""
    H = H0
    pairs: List[Tuple[int, int, float]] = []
    for tol in MATCH_TOLERANCES:
        pairs = _match(canon, cand_xy, H, tol)
        if len(pairs) < 6:
            return None, pairs
        src = canon[[p[0] for p in pairs]].astype(np.float32)
        dst = cand_xy[[p[1] for p in pairs]].astype(np.float32)
        H_new, _ = cv2.findHomography(src, dst, 0)
        if H_new is None:
            return None, pairs
        H = H_new
    pairs = _match(canon, cand_xy, H, MATCH_TOLERANCES[-1])
    return H, pairs


def _corner_seeds(cands: np.ndarray, k: int = TOP_K_PER_CORNER) -> List[np.ndarray]:
    """Tổ hợp các ứng viên ngoài cùng ở 4 góc (TL, TR, BR, BL) làm giả thuyết ban đầu."""
    if len(cands) < 4:
        return []
    xy = cands[:, :2]
    # Ưu tiên ô vuông cỡ lớn (mốc góc thật to hơn mốc bên trong)
    big = cands[:, 2] >= 0.8 * np.median(cands[:, 2])
    pool = xy[big] if big.sum() >= 4 else xy
    keys = [pool[:, 0] + pool[:, 1], -pool[:, 0] + pool[:, 1], -(pool[:, 0] + pool[:, 1]), pool[:, 0] - pool[:, 1]]
    tops = [pool[np.argsort(key)[:k]] for key in keys]
    seeds = [np.array(combo, np.float32) for combo in product(*tops)]

    # Một góc bị che / nằm ngoài khung ảnh: lấy 3 góc còn lại, suy góc thứ 4 theo hình bình hành
    # (TL + BR = TR + BL). Bước khớp lưới sau đó sẽ hiệu chỉnh sai lệch phối cảnh.
    k3 = max(2, k - 1)
    tops3 = [t[:k3] for t in tops]
    for missing in range(4):
        others = [i for i in range(4) if i != missing]
        for combo in product(*[tops3[i] for i in others]):
            q = np.zeros((4, 2), np.float32)
            for i, p in zip(others, combo):
                q[i] = p
            opp = (missing + 2) % 4
            adj = [i for i in others if i != opp]
            q[missing] = q[adj[0]] + q[adj[1]] - q[opp]
            seeds.append(q)
    return seeds


def _quad_ok(q: np.ndarray) -> bool:
    """Loại nhanh giả thuyết 4 góc vô lý (tự cắt, quá nhỏ)."""
    if not cv2.isContourConvex(q.reshape(-1, 1, 2).astype(np.float32)):
        return False
    return cv2.contourArea(q.astype(np.float32)) > 100.0


def locate_by_grid(
    image: np.ndarray,
    canonical_markers: Sequence[Tuple[float, float]],
    sbd_code_mask: np.ndarray,
    extra_seeds: Optional[Dict[str, np.ndarray]] = None,
) -> Tuple[Optional[np.ndarray], Dict[str, Any]]:
    """
    Tìm homography H (toạ độ phiếu chuẩn -> ảnh) khớp nhiều mốc nhất.
    extra_seeds: {"yolo": 4x2, "opencv": 4x2, ...} theo thứ tự TL, TR, BR, BL (điểm góc ảnh).
    Trả về (H hoặc None, thông tin chẩn đoán gồm cặp ghép để làm mốc TPS).
    """
    canon = np.array(canonical_markers, np.float32)
    cands, n_base = detect_square_candidates_split(image)
    info: Dict[str, Any] = {"candidates": int(len(cands)), "inliers": 0, "seed": "", "hypotheses": 0}
    if len(cands) < 6:
        info["reason"] = f"Chỉ dò được {len(cands)} ô vuông trên ảnh"
        return None, info
    named = [(name, np.asarray(q, np.float32)) for name, q in (extra_seeds or {}).items() if q is not None]

    # Tìm trên tập ứng viên ở độ phân giải gốc trước. Ứng viên thêm từ ảnh phóng to phần lớn là nhiễu
    # nhỏ (chữ, viền giấy) dễ kéo lệch bước ghép thô, nên chỉ dùng tập gộp khi ảnh nhỏ và lấy kết quả tốt hơn.
    sets = [cands[:n_base]] if n_base >= 6 else []
    if n_base < len(cands):
        sets.append(cands)
    best = None  # (key, sbd_hits, name, H, pairs, cand_xy)
    tried = 0
    for cs in sets:
        cand_xy = cs[:, :2]
        seeds = named + [("grid", q) for q in _corner_seeds(cs)]
        for name, quad in seeds:
            if not _quad_ok(quad):
                continue
            tried += 1
            H0 = cv2.getPerspectiveTransform(SEED_CORNERS, quad)
            H, pairs = refine_homography(canon, cand_xy, H0)
            if H is None:
                continue
            resid = float(np.median([p[2] for p in pairs])) if pairs else 1e9
            sbd_hits = int(sum(sbd_code_mask[p[0]] for p in pairs))
            key = (len(pairs), -resid)
            if best is None or key > best[0]:
                best = (key, sbd_hits, name, H, pairs, cand_xy)
            if len(pairs) >= GOOD_ENOUGH_RATIO * len(canon) and sbd_hits >= 2 and resid < 4.0:
                break  # đã khớp gần trọn lưới, đúng chiều: không cần thử thêm giả thuyết
        if best is not None and best[0][0] >= GOOD_ENOUGH_RATIO * len(canon):
            break
    info["hypotheses"] = tried
    if best is None:
        info["reason"] = "Không giả thuyết nào khớp được lưới mốc"
        return None, info

    (n_in, neg_resid), sbd_hits, name, H, pairs, cand_xy = best
    info.update({
        "inliers": int(n_in),
        "residual_px": round(-neg_resid, 2),
        "sbd_code_hits": sbd_hits,
        "seed": name,
        # Cặp ghép (chỉ số mốc chuẩn, toạ độ ứng viên trên ảnh) để làm mốc TPS khi cần
        "pairs": [(int(p[0]), float(cand_xy[p[1], 0]), float(cand_xy[p[1], 1])) for p in pairs],
    })
    if n_in < MIN_GRID_INLIERS:
        info["reason"] = f"Khớp lưới tốt nhất chỉ được {n_in}/{len(canon)} mốc"
        return None, info
    return H, info
