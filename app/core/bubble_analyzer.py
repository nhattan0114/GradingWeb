"""
Module Phân tích Vết tô Chì (OMR Bubble Analyzer) chuẩn phôi QM 2025.
- Đo độ đậm trung bình trong từng ô tròn trên ảnh đã làm phẳng nền (flat-field).
- HIỆU CHUẨN THEO TỪNG PHIẾU: ước lượng mức "giấy trắng" và mức "ô tô chì thật" từ chính phiếu,
  rồi quy mọi ô về tỉ lệ tô f (0 = trống, 1 = đậm như ô tô điển hình của phiếu).
  -> Không còn ngưỡng tuyệt đối (135/148/155...) nên bền với bóng đổ, chì nhạt/đậm, máy ảnh khác nhau,
     và phân biệt được vết tẩy còn sót (f ~ 0.4) với ô tô thật (f ~ 1).
- Trích xuất SBD, Mã đề, Phần I, Phần II, Phần III.
- Trích xuất ảnh thumbnail viết tay của học sinh (Họ tên, SBD viết tay, Lớp).
"""

from typing import Dict, Tuple, List, Optional, Any
import base64
import numpy as np
import cv2
from app.core.template_qm2025 import QM2025Layout

# Ngưỡng theo tỉ lệ tô f (đã hiệu chuẩn theo phiếu). Đo trên 53 phiếu đã xác minh (ảnh gốc + bóng đổ):
#   ô tô thật f >= 0.42 | ô trống f <= 0.34 | vết tẩy còn sót f ~ 0.29
FILL_THRESHOLD = 0.40    # >= : ô được tô
FAINT_THRESHOLD = 0.25   # [FAINT, FILL) : vết mờ / tẩy chưa sạch -> không tính, gắn cờ xem lại

# Phần III: vết có f < ERASE_ABS_MAX và nhạt hơn ERASE_RATIO lần so với ô đậm nhất cùng câu -> vết tẩy
ERASE_ABS_MAX = 0.55
ERASE_RATIO = 2.5

RADIUS_DEFAULT = 9
RADIUS_P3 = 8


class BubbleAnalyzer:
    def __init__(self, layout: Optional[QM2025Layout] = None):
        self.layout = layout or QM2025Layout()
        self._calib_key: Optional[Tuple[int, Tuple[int, ...]]] = None
        self.calibration: Dict[str, Any] = {}

    # ------------------------------------------------------------------
    # Đo & hiệu chuẩn
    # ------------------------------------------------------------------
    def evaluate_bubble_fill(self, norm_img: np.ndarray, cx: int, cy: int, radius: int = RADIUS_DEFAULT) -> float:
        """
        Độ sáng trung bình trong ô tròn (0.0 đến 255.0, càng nhỏ càng đậm).
        """
        h, w = norm_img.shape[:2]
        r = max(4, radius)
        x1 = max(0, cx - r)
        y1 = max(0, cy - r)
        x2 = min(w, cx + r + 1)
        y2 = min(h, cy + r + 1)

        roi = norm_img[y1:y2, x1:x2]
        if roi.size == 0:
            return 255.0

        mask = np.zeros(roi.shape[:2], dtype=np.uint8)
        cv2.circle(mask, (cx - x1, cy - y1), r, 255, -1)
        return float(cv2.mean(roi, mask=mask)[0])

    def _all_bubble_positions(self) -> List[Tuple[int, int, int]]:
        """Toàn bộ ô tròn in trên phiếu (kể cả câu ngoài cấu hình đề) kèm bán kính đo."""
        pts = [(x, y, RADIUS_DEFAULT) for (x, y) in self.layout.get_sbd_bubbles().values()]
        pts += [(x, y, RADIUS_DEFAULT) for (x, y) in self.layout.get_exam_code_bubbles().values()]
        pts += [(x, y, RADIUS_DEFAULT) for (x, y) in self.layout.get_part1_bubbles(40).values()]
        pts += [(x, y, RADIUS_DEFAULT) for (x, y) in self.layout.get_part2_bubbles(8).values()]
        pts += [(x, y, RADIUS_P3) for (x, y) in self.layout.get_part3_bubbles(6).values()]
        return pts

    def calibrate(self, img: np.ndarray) -> Dict[str, Any]:
        """
        Ước lượng mức giấy trống (empty) và mức ô tô chì thật (filled) của riêng phiếu này.
        - empty  = trung vị độ sáng của tất cả ô (đa số ô trên phiếu là ô trống).
        - filled = trung vị các ô tối rõ rệt (thấp hơn empty ít nhất max(30, 6 sigma)).
        Kết quả lưu ở self.calibration và được dùng tự động bởi các hàm extract_*.
        """
        scores = np.array([self.evaluate_bubble_fill(img, x, y, r) for (x, y, r) in self._all_bubble_positions()])
        empty = float(np.median(scores))
        sigma = float(1.4826 * np.median(np.abs(scores - empty))) or 1.0
        gap = max(30.0, 6.0 * sigma)
        dark = scores[scores < empty - gap]
        if len(dark) >= 3:
            filled = float(np.median(dark))
            source = "sheet"
        else:
            filled = empty - 90.0   # phiếu gần như trống: dùng mức tô mặc định
            source = "default"
        # Không để biên độ quá nhỏ (tránh phóng đại nhiễu thành vết tô)
        filled = min(filled, empty - 45.0)
        self.calibration = {
            "empty_level": round(empty, 1),
            "filled_level": round(filled, 1),
            "noise_sigma": round(sigma, 2),
            "dark_count": int(len(dark)),
            "source": source,
        }
        self._calib_key = self._img_key(img)
        return self.calibration

    @staticmethod
    def _img_key(img: np.ndarray) -> Tuple[int, Tuple[int, ...]]:
        return (id(img), img.shape)

    def _ensure_calibrated(self, img: np.ndarray) -> None:
        if self._calib_key != self._img_key(img):
            self.calibrate(img)

    def fill_ratio(self, img: np.ndarray, cx: int, cy: int, radius: int = RADIUS_DEFAULT) -> float:
        """Tỉ lệ tô f: 0 = giấy trống, 1 = đậm như ô tô điển hình của phiếu (có thể > 1)."""
        self._ensure_calibrated(img)
        s = self.evaluate_bubble_fill(img, cx, cy, radius)
        empty = self.calibration["empty_level"]
        filled = self.calibration["filled_level"]
        return float(np.clip((empty - s) / max(1.0, empty - filled), 0.0, 1.5))

    # ------------------------------------------------------------------
    # Thông tin viết tay (ảnh thumbnail)
    # ------------------------------------------------------------------
    def extract_header_snippets(self, warped_sheet: np.ndarray) -> Dict[str, str]:
        """
        Cắt ảnh thumbnail thông tin viết tay của học sinh ở phần Header:
        - Họ và tên
        - Số báo danh viết tay
        - Lớp
        """
        snippets = {}

        crop_name = warped_sheet[210:280, 310:880]
        if crop_name.size > 0:
            _, buf = cv2.imencode(".jpg", crop_name, [cv2.IMWRITE_JPEG_QUALITY, 85])
            snippets["name_thumb"] = f"data:image/jpeg;base64,{base64.b64encode(buf).decode('utf-8')}"

        crop_sbd = warped_sheet[270:340, 310:590]
        if crop_sbd.size > 0:
            _, buf = cv2.imencode(".jpg", crop_sbd, [cv2.IMWRITE_JPEG_QUALITY, 85])
            snippets["sbd_thumb"] = f"data:image/jpeg;base64,{base64.b64encode(buf).decode('utf-8')}"

        crop_class = warped_sheet[270:340, 670:880]
        if crop_class.size > 0:
            _, buf = cv2.imencode(".jpg", crop_class, [cv2.IMWRITE_JPEG_QUALITY, 85])
            snippets["class_thumb"] = f"data:image/jpeg;base64,{base64.b64encode(buf).decode('utf-8')}"

        return snippets

    # ------------------------------------------------------------------
    # SBD & Mã đề
    # ------------------------------------------------------------------
    def _extract_digit_columns(
        self, img: np.ndarray, bubbles: Dict[Tuple[int, int], Tuple[int, int]],
        n_cols: int, flag_prefix: str, label: str
    ) -> Tuple[str, Dict[str, str]]:
        digits = []
        flags: Dict[str, str] = {}
        for col in range(n_cols):
            raw_f = [(d, self.fill_ratio(img, *bubbles[(col, d)])) for d in range(10)]
            # Khung SBD/Mã đề có lưới kẻ dày làm ô trống hơi tối: trừ mức nền (trung vị) của riêng cột
            base = float(np.median([f for _, f in raw_f]))
            col_f = sorted(((d, max(0.0, f - base)) for d, f in raw_f), key=lambda x: -x[1])
            (top_d, top_f), (sec_d, sec_f) = col_f[0], col_f[1]
            if top_f >= FILL_THRESHOLD:
                digits.append(str(top_d))
                if sec_f >= FILL_THRESHOLD:
                    flags[f"{flag_prefix}_col_{col}"] = f"Nghi ngờ tô đúp {label} cột {col + 1} ({top_d} và {sec_d})"
            elif top_f >= FAINT_THRESHOLD and top_f - sec_f >= 0.2:
                # SBD/Mã đề: chấp nhận vết mờ duy nhất trong cột (tốt hơn trả '?'), nhưng gắn cờ
                digits.append(str(top_d))
                flags[f"{flag_prefix}_col_{col}"] = f"{label} cột {col + 1} tô mờ (đọc là {top_d}), cần xem lại"
            else:
                digits.append("?")
                flags[f"{flag_prefix}_col_{col}"] = "Chưa tô rõ số nào"
        return "".join(digits), flags

    def extract_sbd(self, gray_img: np.ndarray) -> Tuple[str, Dict[str, str]]:
        """Trích xuất Số Báo Danh (6 chữ số)."""
        return self._extract_digit_columns(gray_img, self.layout.get_sbd_bubbles(), 6, "SBD", "SBD")

    def extract_exam_code(self, gray_img: np.ndarray) -> Tuple[str, Dict[str, str]]:
        """Trích xuất Mã đề thi (3 chữ số)."""
        return self._extract_digit_columns(gray_img, self.layout.get_exam_code_bubbles(), 3, "ExamCode", "Mã đề")

    # ------------------------------------------------------------------
    # Phần I
    # ------------------------------------------------------------------
    def extract_part1(self, gray_img: np.ndarray, num_questions: int = 12) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, Tuple[int, int]], List[str]]:
        """
        Trích xuất Phần I: Trắc nghiệm nhiều lựa chọn.
        Trả về (đáp án đọc được, cờ, toạ độ ô chọn, danh sách câu không hợp lệ do tô đúp).
        """
        bubbles = self.layout.get_part1_bubbles(num_questions)
        results: Dict[str, str] = {}
        flags: Dict[str, str] = {}
        chosen_coords: Dict[str, Tuple[int, int]] = {}
        invalid: List[str] = []

        for q in range(1, num_questions + 1):
            q_str = str(q)
            opts = []
            for opt in ['A', 'B', 'C', 'D']:
                cx, cy = bubbles[(q_str, opt)]
                opts.append((opt, self.fill_ratio(gray_img, cx, cy), cx, cy))
            opts.sort(key=lambda x: -x[1])
            top_opt, top_f, top_cx, top_cy = opts[0]
            sec_opt, sec_f, _, _ = opts[1]

            if top_f >= FILL_THRESHOLD:
                results[q_str] = top_opt
                chosen_coords[q_str] = (top_cx, top_cy)
                if sec_f >= FILL_THRESHOLD:
                    # Quy chế: tô từ 2 phương án trở lên -> câu không hợp lệ, không tính điểm
                    invalid.append(q_str)
                    flags[f"P1_C{q_str}"] = (
                        f"Tô đúp phương án {top_opt} và {sec_opt}: không tính điểm (giáo viên có thể chấm tay)"
                    )
            else:
                results[q_str] = ""
                if top_f >= FAINT_THRESHOLD:
                    flags[f"P1_C{q_str}"] = f"Có vết mờ/tẩy ở phương án {top_opt} (không tính), cần xem lại"

        return results, flags, chosen_coords, invalid

    # ------------------------------------------------------------------
    # Phần II
    # ------------------------------------------------------------------
    def extract_part2(self, gray_img: np.ndarray, num_questions: int = 2) -> Tuple[Dict[str, Dict[str, Optional[bool]]], Dict[str, str], Dict[str, Dict[str, Tuple[int, int]]], Dict[str, List[str]]]:
        """
        Trích xuất Phần II: Đúng / Sai.
        Trả về (đáp án, cờ, toạ độ, {câu: [ý không hợp lệ do tô cả Đ và S]}).
        """
        bubbles = self.layout.get_part2_bubbles(num_questions)
        results: Dict[str, Dict[str, Optional[bool]]] = {}
        flags: Dict[str, str] = {}
        chosen_coords: Dict[str, Dict[str, Tuple[int, int]]] = {}
        invalid: Dict[str, List[str]] = {}

        for q in range(1, num_questions + 1):
            q_str = str(q)
            results[q_str] = {}
            chosen_coords[q_str] = {}

            for sub in ['a', 'b', 'c', 'd']:
                cx_d, cy_d = bubbles[(q_str, sub, 'D')]
                cx_s, cy_s = bubbles[(q_str, sub, 'S')]
                f_d = self.fill_ratio(gray_img, cx_d, cy_d)
                f_s = self.fill_ratio(gray_img, cx_s, cy_s)
                pick_d = f_d >= f_s

                if f_d >= FILL_THRESHOLD and f_s >= FILL_THRESHOLD:
                    results[q_str][sub] = pick_d
                    chosen_coords[q_str][sub] = (cx_d, cy_d) if pick_d else (cx_s, cy_s)
                    invalid.setdefault(q_str, []).append(sub)
                    flags[f"P2_C{q_str}_{sub}"] = f"Ý {sub} tô cả Đ và S: ý này không tính điểm"
                elif max(f_d, f_s) >= FILL_THRESHOLD:
                    results[q_str][sub] = pick_d
                    chosen_coords[q_str][sub] = (cx_d, cy_d) if pick_d else (cx_s, cy_s)
                    if min(f_d, f_s) >= FAINT_THRESHOLD:
                        flags[f"P2_C{q_str}_{sub}"] = f"Ý {sub} còn vết mờ ở ô {'S' if pick_d else 'Đ'}"
                else:
                    results[q_str][sub] = None
                    if max(f_d, f_s) >= FAINT_THRESHOLD:
                        flags[f"P2_C{q_str}_{sub}"] = f"Ý {sub} chỉ có vết mờ/tẩy (không tính), cần xem lại"

        # Phát hiện học sinh tô nhầm vào các câu ngoài phạm vi cấu hình đề (ví dụ tô ở Câu 3, 4)
        if num_questions < 8:
            all_part2_bubbles = self.layout.get_part2_bubbles(8)
            out_of_range_filled = []
            for out_q in range(num_questions + 1, 9):
                out_q_str = str(out_q)
                filled_count = 0
                for sub in ['a', 'b', 'c', 'd']:
                    f_d = self.fill_ratio(gray_img, *all_part2_bubbles[(out_q_str, sub, 'D')])
                    f_s = self.fill_ratio(gray_img, *all_part2_bubbles[(out_q_str, sub, 'S')])
                    if max(f_d, f_s) >= FILL_THRESHOLD:
                        filled_count += 1
                if filled_count >= 2:
                    out_of_range_filled.append(out_q_str)

            if out_of_range_filled:
                q_names = ", ".join([f"Câu {c}" for c in out_of_range_filled])
                flags["P2_OUT_OF_RANGE"] = f"Học sinh có tô ở {q_names} (ngoài phạm vi {num_questions} câu của đề). Nghi ngờ tô nhầm vị trí câu!"

        return results, flags, chosen_coords, invalid

    # ------------------------------------------------------------------
    # Phần III
    # ------------------------------------------------------------------
    def extract_part3(self, gray_img: np.ndarray, num_questions: int = 4) -> Tuple[Dict[str, str], Dict[str, str], Dict[str, List[Tuple[int, int]]], List[str]]:
        """
        Trích xuất Phần III: Trả lời ngắn.
        Trả về (chuỗi đã tô, cờ, toạ độ, danh sách câu không hợp lệ: tô đúp trong cột hoặc sai định dạng số).
        """
        bubbles = self.layout.get_part3_bubbles(num_questions)
        results: Dict[str, str] = {}
        flags: Dict[str, str] = {}
        chosen_coords: Dict[str, List[Tuple[int, int]]] = {}
        invalid: List[str] = []

        for q in range(1, num_questions + 1):
            q_str = str(q)
            col_chars = []
            q_coords = []
            notes = []
            has_double = False

            # Pass 1: đo tỉ lệ tô mọi ô của câu, tìm vết tô đậm nhất (mức tô của chính học sinh ở câu này)
            col_cands = []
            for c_idx in range(4):
                chars = (['-'] if c_idx == 0 else [','] if c_idx in (1, 2) else []) + [str(d) for d in range(10)]
                cands = []
                for ch in chars:
                    cx, cy = bubbles[(q_str, c_idx, ch)]
                    cands.append((ch, self.fill_ratio(gray_img, cx, cy, radius=RADIUS_P3), cx, cy))
                col_cands.append(cands)
            q_strongest = max(f for cands in col_cands for _, f, _, _ in cands)

            for c_idx in range(4):
                cands = sorted(col_cands[c_idx], key=lambda x: -x[1])
                # Cột có cả ô dấu ('-' / ',') và ô chữ số cùng được tô: ưu tiên chữ số, vẫn gắn cờ tô đúp
                if (cands[0][0] in "-," and cands[1][1] >= FILL_THRESHOLD and cands[1][0].isdigit()):
                    cands[0], cands[1] = cands[1], cands[0]
                top_ch, top_f, t_cx, t_cy = cands[0]
                sec_ch, sec_f, _, _ = cands[1]

                # Vết nhạt hơn hẳn (< 1/2.5) so với ô đậm nhất của cùng câu -> vết tẩy, không tính
                is_erased_like = top_f < ERASE_ABS_MAX and q_strongest >= ERASE_RATIO * top_f
                if top_f >= FILL_THRESHOLD and is_erased_like:
                    col_chars.append("")
                    notes.append(f"vết tẩy cột {c_idx + 1} ('{top_ch}', nhạt hơn hẳn các ô khác, không tính)")
                elif top_f >= FILL_THRESHOLD:
                    col_chars.append(top_ch)
                    q_coords.append((t_cx, t_cy))
                    if sec_f >= FILL_THRESHOLD:
                        has_double = True
                        notes.append(f"tô đúp cột {c_idx + 1} ('{top_ch}' và '{sec_ch}')")
                else:
                    col_chars.append("")
                    if top_f >= FAINT_THRESHOLD:
                        notes.append(f"vết mờ/tẩy cột {c_idx + 1} ('{top_ch}', không tính)")

            results[q_str] = "".join(col_chars).strip()
            chosen_coords[q_str] = q_coords

            fmt_ok, fmt_reason = validate_short_answer_columns(col_chars)
            if has_double or not fmt_ok:
                invalid.append(q_str)
                reason = fmt_reason if not fmt_ok else "tô đúp trong một cột"
                notes.insert(0, f"câu không hợp lệ ({reason}), không tính điểm")
            if notes:
                flags[f"P3_C{q_str}"] = "Nghi ngờ " + "; ".join(notes)

        return results, flags, chosen_coords, invalid


def validate_short_answer_columns(col_chars: List[str]) -> Tuple[bool, str]:
    """
    Kiểm tra định dạng đáp án Phần III theo từng cột đã tô (chuỗi rỗng = cột không tô).
    Hợp lệ: các cột được tô liền nhau; '-' chỉ đứng đầu và phải có chữ số theo sau;
    tối đa 1 dấu ',' và dấu ',' phải nằm giữa hai chữ số.
    """
    filled = [i for i, c in enumerate(col_chars) if c]
    if not filled:
        return True, ""
    if filled != list(range(filled[0], filled[-1] + 1)):
        return False, "bỏ trống cột ở giữa"
    s = "".join(col_chars)
    body = s[1:] if s.startswith("-") else s
    if not body or not body[0].isdigit():
        return False, "dấu '-' hoặc ',' không có chữ số đi kèm"
    if "-" in body:
        return False, "dấu '-' không ở cột đầu"
    if body.count(",") > 1:
        return False, "có nhiều hơn một dấu ','"
    if body.endswith(","):
        return False, "dấu ',' ở cuối"
    return True, ""
