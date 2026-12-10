"""
Module Trực quan hoá bài chấm (Visual Annotator).
Vẽ kết quả chấm đè lên ảnh bài thi:
- Ô khoanh Xanh lá: Học sinh tô ĐÚNG.
- Ô khoanh Đỏ: Học sinh tô SAI.
- Ô khoanh Cam/Vàng: Đáp án chuẩn của câu học sinh làm sai.
- Hộp cảnh báo Vàng: Ô nghi ngờ tô đúp hoặc tẩy dơ.
- In Tổng điểm & SBD to rõ ở góc trên cùng bài thi.
"""

import cv2
import numpy as np
from typing import Dict, List, Tuple, Any, Optional
from app.core.template_qm2025 import QM2025Layout, BUBBLE_RADIUS
from app.core.models import StudentGradedResult, ExamKey

COLOR_CORRECT = (46, 175, 75)      # Xanh lá
COLOR_WRONG = (30, 30, 230)        # Đỏ
COLOR_FLAG = (0, 215, 255)         # Vàng cảnh báo

class SheetAnnotator:
    def __init__(self, layout: Optional[QM2025Layout] = None):
        self.layout = layout or QM2025Layout()

    @staticmethod
    def _draw_outlined_text(
        img: np.ndarray,
        text: str,
        org: Tuple[int, int],
        font_scale: float = 1.25,
        color: Tuple[int, int, int] = (20, 20, 230),
        thickness: int = 3
    ) -> None:
        cv2.putText(img, text, org, cv2.FONT_HERSHEY_DUPLEX, font_scale, (255, 255, 255), thickness + 5, cv2.LINE_AA)
        cv2.putText(img, text, org, cv2.FONT_HERSHEY_DUPLEX, font_scale, color, thickness, cv2.LINE_AA)

    def annotate(
        self,
        warped_sheet: np.ndarray,
        graded_result: StudentGradedResult,
        exam_key: Optional[ExamKey] = None
    ) -> np.ndarray:
        """
        Vẽ overlay trực quan lên ảnh bài thi đã được nắn thẳng (giống mẫu).
        """
        annotated = warped_sheet.copy()
        p1_qs = [q for q in graded_result.detailed_results if q.part == 1]
        p2_qs = [q for q in graded_result.detailed_results if q.part == 2]
        p3_qs = [q for q in graded_result.detailed_results if q.part == 3]

        n_p1 = len(p1_qs) or 12
        n_p2 = len(p2_qs) or 2
        n_p3 = len(p3_qs) or 4
        p1_bubbles = self.layout.get_part1_bubbles(n_p1)
        p2_bubbles = self.layout.get_part2_bubbles(n_p2)
        p3_bubbles = self.layout.get_part3_bubbles(n_p3)

        # 1. Overlay Header: Hiển thị điểm từng phần & Tổng điểm góc trên trái giống mẫu
        p1_correct = sum(1 for q in p1_qs if q.is_correct)
        p2_subs = []
        for q in p2_qs:
            stu_d = q.student_answer or {}
            key_d = q.correct_answer or {}
            cnt = sum(1 for s in ["a", "b", "c", "d"] if stu_d.get(s) is not None and stu_d.get(s) == key_d.get(s))
            p2_subs.append(f"{cnt}/4")
        p2_detail = "; ".join(p2_subs) if p2_subs else "0/0"
        p3_correct = sum(1 for q in p3_qs if q.is_correct)

        score_lines = [
            f"P1: {p1_correct}/{len(p1_qs)} = {graded_result.score_part1:.2f}",
            f"P2: {p2_detail} = {graded_result.score_part2:.2f}",
            f"P3: {p3_correct}/{len(p3_qs)} = {graded_result.score_part3:.2f}",
            f"Tong: {graded_result.total_score:.2f}",
        ]
        for idx, line in enumerate(score_lines):
            self._draw_outlined_text(annotated, line, (205, 610 + idx * 54))

        # 1b. Khoanh xanh các ô Mã đề thi đã nhận diện
        raw_code = (graded_result.raw_answers or {}).get("detected_code") or graded_result.exam_code or ""
        if len(raw_code) == 3 and raw_code.isdigit():
            code_bubbles = self.layout.get_exam_code_bubbles()
            for col_idx, ch in enumerate(raw_code):
                pos = code_bubbles.get((col_idx, int(ch)))
                if pos:
                    cv2.circle(annotated, pos, BUBBLE_RADIUS + 2, COLOR_CORRECT, 3)

        # 2. Vẽ Phần I
        for q_res in p1_qs:
            q_str = q_res.question_num
            stu_opt = q_res.student_answer
            key_opt = q_res.correct_answer

            if q_res.is_correct and stu_opt and (q_str, stu_opt) in p1_bubbles:
                s_cx, s_cy = p1_bubbles[(q_str, stu_opt)]
                cv2.circle(annotated, (s_cx, s_cy), BUBBLE_RADIUS + 2, COLOR_CORRECT, 3)
            else:
                if stu_opt and (q_str, stu_opt) in p1_bubbles:
                    s_cx, s_cy = p1_bubbles[(q_str, stu_opt)]
                    cv2.line(annotated, (s_cx - 8, s_cy - 8), (s_cx + 8, s_cy + 8), (60, 60, 60), 2)
                    cv2.line(annotated, (s_cx + 8, s_cy - 8), (s_cx - 8, s_cy + 8), (60, 60, 60), 2)
                if key_opt and (q_str, key_opt) in p1_bubbles:
                    k_cx, k_cy = p1_bubbles[(q_str, key_opt)]
                    ring_color = COLOR_FLAG if q_res.flag else COLOR_WRONG
                    cv2.circle(annotated, (k_cx, k_cy), BUBBLE_RADIUS + 2, ring_color, 3)

        # 3. Vẽ Phần II
        for q_res in p2_qs:
            q_str = q_res.question_num
            stu_dict = q_res.student_answer or {}
            key_dict = q_res.correct_answer or {}

            for sub in ['a', 'b', 'c', 'd']:
                stu_val = stu_dict.get(sub)
                key_val = key_dict.get(sub)

                if stu_val is not None and stu_val == key_val:
                    s_choice = 'D' if stu_val else 'S'
                    if (q_str, sub, s_choice) in p2_bubbles:
                        s_cx, s_cy = p2_bubbles[(q_str, sub, s_choice)]
                        cv2.circle(annotated, (s_cx, s_cy), BUBBLE_RADIUS + 2, COLOR_CORRECT, 3)
                else:
                    if stu_val is not None:
                        s_choice = 'D' if stu_val else 'S'
                        if (q_str, sub, s_choice) in p2_bubbles:
                            s_cx, s_cy = p2_bubbles[(q_str, sub, s_choice)]
                            cv2.line(annotated, (s_cx - 7, s_cy - 7), (s_cx + 7, s_cy + 7), (60, 60, 60), 2)
                            cv2.line(annotated, (s_cx + 7, s_cy - 7), (s_cx - 7, s_cy + 7), (60, 60, 60), 2)
                    if key_val is not None:
                        k_choice = 'D' if key_val else 'S'
                        if (q_str, sub, k_choice) in p2_bubbles:
                            k_cx, k_cy = p2_bubbles[(q_str, sub, k_choice)]
                            cv2.circle(annotated, (k_cx, k_cy), BUBBLE_RADIUS + 2, COLOR_WRONG, 3)

        # 3b. Cảnh báo trực quan nếu học sinh tô vào các câu ngoài phạm vi đề thi ở Phần II (ví dụ tô Câu 3, 4 khi đề chỉ có 2 câu)
        p2_warning = next((flag for flag in (graded_result.flagged_issues or []) if "ngoài phạm vi" in flag.lower() or "nghi ngờ tô nhầm vị trí câu" in flag.lower()), None)
        if p2_warning:
            q_cols = {
                1: (279, 345), 2: (411, 476),
                3: (592, 657), 4: (721, 786),
                5: (900, 965), 6: (1029, 1094),
                7: (1209, 1275), 8: (1339, 1404)
            }
            for out_q in range(n_p2 + 1, 9):
                if f"Câu {out_q}" in p2_warning:
                    c_left, c_right = q_cols[out_q]
                    x1 = c_left - 20
                    x2 = c_right + 20
                    y1 = 1485
                    y2 = 1615
                    # Vẽ khung nét màu cam/vàng cảnh báo
                    cv2.rectangle(annotated, (x1, y1), (x2, y2), (0, 140, 255), 2)
                    cv2.putText(annotated, f"! C{out_q} NGOAI DE !", (x1 - 10, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.42, (0, 30, 220), 2)

        # 4. Vẽ Phần III
        p3_coords_map = (graded_result.raw_answers or {}).get("p3_coords") or {}
        for q_res in p3_qs:
            q_str = q_res.question_num
            color = COLOR_CORRECT if q_res.is_correct else COLOR_WRONG
            for pt in p3_coords_map.get(q_str, []):
                cv2.circle(annotated, (int(pt[0]), int(pt[1])), 10, color, 2)
            # Hiển thị text điểm ngay trên câu hỏi
            cx_ref, cy_ref = p3_bubbles.get((q_str, 0, '0'), (200, 1800))
            tag = f"+{q_res.score:.2f}d" if q_res.is_correct else f"0d (DA: {q_res.correct_answer})"
            cv2.putText(annotated, tag, (cx_ref + 40, cy_ref - 45), cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 2)

        return annotated
