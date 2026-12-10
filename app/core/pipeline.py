"""
Pipeline Chấm Thi Trọn Vẹn: Từ Ảnh Gốc Điện Thoại -> Kết Quả Điểm Số & Ảnh Chấm Trực Quan.
- Duy nhất định vị qua 4 ô vuông đen góc chuẩn QM 2025.
- Nếu thiếu góc/lỗi định vị -> Đẩy ngay sang nhóm Lỗi (Sai mã đề / Lỗi quét) kèm giải thích yêu cầu chụp lại.
"""

import base64
import cv2
import numpy as np
from typing import Tuple, Optional
from app.core.template_qm2025 import QM2025Layout
from app.core.preprocessor import warp_perspective_sheet_with_info, flatten_illumination, WARN_SOURCE_SCALE
from app.core.bubble_analyzer import BubbleAnalyzer
from app.core.scorer import grade_student_exam, suggest_exam_code
from app.core.annotator import SheetAnnotator
from app.core.models import ExamConfig, StudentGradedResult

class OMRGradingPipeline:
    def __init__(self):
        self.layout = QM2025Layout()
        self.analyzer = BubbleAnalyzer(self.layout)
        self.annotator = SheetAnnotator(self.layout)

    def process_image_bytes(
        self,
        image_bytes: bytes,
        file_name: str,
        config: ExamConfig,
        student_id: str = "",
        force_exam_code: Optional[str] = None,
        warped_save_path: Optional[str] = None,
    ) -> Tuple[StudentGradedResult, np.ndarray]:
        """
        Xử lý ảnh từ bytes (tải lên từ browser hoặc smartphone).
        """
        nparr = np.frombuffer(image_bytes, np.uint8)
        raw_img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)
        if raw_img is None:
            raise ValueError(f"Không thể giải mã file ảnh: {file_name}")

        return self.process_image_cv2(
            raw_img,
            file_name,
            config,
            student_id,
            force_exam_code,
            warped_save_path=warped_save_path,
        )

    def process_image_cv2(
        self,
        raw_img: np.ndarray,
        file_name: str,
        config: ExamConfig,
        student_id: str = "",
        force_exam_code: Optional[str] = None,
        warped_save_path: Optional[str] = None,
    ) -> Tuple[StudentGradedResult, np.ndarray]:
        # 1. Nắn góc phối cảnh dựa DUY NHẤT trên 4 ô vuông đen góc chuẩn QM 2025
        warped_sheet, is_warped_ok, err_msg, marker_info = warp_perspective_sheet_with_info(raw_img)

        # TRƯỜNG HỢP LỖI 1: Không quét được đủ 4 ô vuông đen góc định vị (khớp lưới mốc và OpenCV 4 góc đều thất bại)
        # TRƯỜNG HỢP LỖI 2: Tìm được 4 góc nhưng ảnh nắn không qua kiểm định chất lượng
        #                    (xoay ngược, bắt nhầm mốc, mờ/cắt góc) -> không chấm để tránh sai điểm im lặng
        if not is_warped_ok or warped_sheet is None:
            quality_fail = marker_info.get("quality_ok") is False
            title_txt = (
                "BAI THI LOI: ANH NAN KHONG DANG TIN CAY" if quality_fail
                else "BAI THI LOI: KHONG THE QUET 4 GOC DINH VI"
            )
            annotated_preview = raw_img.copy()
            ph, pw = annotated_preview.shape[:2]
            
            # Vẽ banner cảnh báo màu đỏ nổi bật phía trên ảnh
            bar_h = max(80, int(ph * 0.12))
            cv2.rectangle(annotated_preview, (10, 10), (pw - 10, bar_h), (0, 0, 220), -1)
            cv2.rectangle(annotated_preview, (10, 10), (pw - 10, bar_h), (255, 255, 255), 2)
            cv2.putText(
                annotated_preview,
                title_txt,
                (25, int(bar_h * 0.45)),
                cv2.FONT_HERSHEY_DUPLEX,
                max(0.5, 0.7 * (pw / 768.0)),
                (255, 255, 255),
                2
            )
            cv2.putText(
                annotated_preview,
                "YEU CAU: CHUP LAI ANH THAY RO 4 O VUONG DEN GOC",
                (25, int(bar_h * 0.85)),
                cv2.FONT_HERSHEY_DUPLEX,
                max(0.4, 0.6 * (pw / 768.0)),
                (255, 255, 255),
                2
            )

            preview_h = int(annotated_preview.shape[0] * (1100.0 / annotated_preview.shape[1]))
            preview_img = cv2.resize(annotated_preview, (1100, preview_h), interpolation=cv2.INTER_AREA)
            _, buffer = cv2.imencode(".jpg", preview_img, [cv2.IMWRITE_JPEG_QUALITY, 85])
            b64_str = base64.b64encode(buffer).decode("utf-8")

            if quality_fail:
                summary = "Ảnh nắn không đáng tin cậy, hệ thống không chấm để tránh sai điểm."
                issues = [
                    f"Kiểm định: {marker_info.get('quality_reason_detail', '')}",
                    f"Định vị góc bằng: {marker_info.get('located_by', 'không rõ')}",
                ]
            else:
                summary = "Không tìm thấy đủ 4 ô vuông đen góc định vị."
                issues = [
                    f"Lưới mốc: {(marker_info.get('grid') or {}).get('reason', 'Không xác định')}",
                    f"OpenCV: {marker_info.get('opencv_reason_detail', 'Không xác định')}",
                ]

            err_result = StudentGradedResult(
                id=student_id or file_name,
                file_name=file_name,
                student_sbd="CHƯA_RÕ",
                exam_code="LỖI_4_GÓC",
                score_part1=0.0,
                score_part2=0.0,
                score_part3=0.0,
                total_score=0.0,
                max_possible_score=config.part1_max_score + config.part2_max_score + config.part3_max_score,
                detailed_results=[],
                incorrect_summary=[summary],
                flagged_issues=issues,
                annotated_image_url=f"data:image/jpeg;base64,{b64_str}",
                raw_answers={
                    "p1": {},
                    "p2": {},
                    "p3": {},
                    "detected_code": "LỖI_4_GÓC",
                    "detected_sbd": "CHƯA_RÕ",
                    "marker_detector": marker_info,
                }
            )
            return err_result, annotated_preview

        # Lưu ảnh nắn phẳng sạch nếu cần dùng lại khi đổi mã đề (Chấm lại)
        if warped_save_path:
            cv2.imwrite(warped_save_path, warped_sheet, [cv2.IMWRITE_JPEG_QUALITY, 90])

        # 2. Khử nét bút đỏ giáo viên (nét đỏ sáng ở kênh R) & làm phẳng nền giấy (khử bóng đổ)
        gray_sheet = cv2.cvtColor(warped_sheet, cv2.COLOR_BGR2GRAY)
        # Than chì tối đều ở cả 3 kênh màu; bút đỏ sáng ở kênh R, bút xanh sáng ở kênh B
        # -> lấy kênh sáng nhất của mỗi điểm ảnh để xoá nét bút màu giáo viên vẽ đè
        ink_immune_sheet = np.maximum(gray_sheet, warped_sheet.max(axis=2))
        norm_sheet = flatten_illumination(ink_immune_sheet)

        # 3. Hiệu chuẩn mức giấy trống / mức tô chì của riêng phiếu này, rồi trích xuất vết tô
        fill_calibration = self.analyzer.calibrate(norm_sheet)
        header_snippets = self.analyzer.extract_header_snippets(warped_sheet)
        detected_sbd, sbd_flags = self.analyzer.extract_sbd(norm_sheet)
        detected_code, code_flags = self.analyzer.extract_exam_code(norm_sheet)
        detected_p1, p1_flags, p1_coords, p1_invalid = self.analyzer.extract_part1(norm_sheet, config.part1_num_questions)
        detected_p2, p2_flags, p2_coords, p2_invalid = self.analyzer.extract_part2(norm_sheet, config.part2_num_questions)
        detected_p3, p3_flags, p3_coords, p3_invalid = self.analyzer.extract_part3(norm_sheet, config.part3_num_questions)
        invalid_answers = {"p1": p1_invalid, "p2": p2_invalid, "p3": p3_invalid}

        all_flags = {}
        if marker_info.get("method") == "opencv_fallback":
            tps_n = marker_info.get("tps_anchors", 0)
            grid_reason = (marker_info.get("grid") or {}).get("reason", "")
            all_flags["MARKER_FALLBACK"] = f"Định vị OpenCV dự phòng (không khớp được lưới mốc: {grid_reason}; căn chỉnh {tps_n} mốc)"
        src_scale = marker_info.get("source_scale")
        if src_scale is not None and src_scale < WARN_SOURCE_SCALE:
            all_flags["LOW_RESOLUTION"] = (
                f"Ảnh độ phân giải thấp (phiếu trong ảnh chỉ rộng khoảng {int(src_scale * 1654)}px); "
                f"nên kiểm tra lại hoặc gửi ảnh gốc chất lượng cao hơn"
            )
        if not marker_info.get("tps_applied", False):
            all_flags["MARKER_TPS_WARNING"] = (
                f"Căn chỉnh nội bộ yếu ({marker_info.get('tps_anchors', 0)} mốc < 8)"
            )
        all_flags.update(sbd_flags)
        all_flags.update(code_flags)
        all_flags.update(p1_flags)
        all_flags.update(p2_flags)
        all_flags.update(p3_flags)

        # Nếu giáo viên chọn chấm cố định theo mã đề
        effective_code = detected_code
        if force_exam_code and force_exam_code.strip():
            effective_code = force_exam_code.strip()
            if detected_code != effective_code:
                all_flags["FORCED_CODE"] = f"Bài thi tô mã {detected_code}, đã chấm theo mã chỉ định {effective_code}"

        # Mã đề tô không có trong cấu hình -> gợi ý mã hợp lệ duy nhất khác 1 chữ số (giáo viên xác nhận)
        suggested_code = suggest_exam_code(effective_code, list(config.keys.keys()))
        if suggested_code:
            all_flags["CODE_SUGGESTION"] = (
                f"Gợi ý: mã đề '{effective_code}' gần với mã '{suggested_code}' (khác 1 chữ số), "
                f"kiểm tra mã viết tay rồi bấm Chấm Lại"
            )

        # 4. Chấm điểm theo chuẩn Bộ GD&ĐT 2025
        exam_key = config.keys.get(effective_code)
        graded_result = grade_student_exam(
            student_id=student_id or file_name,
            file_name=file_name,
            detected_sbd=detected_sbd,
            detected_exam_code=effective_code,
            detected_p1=detected_p1,
            detected_p2=detected_p2,
            detected_p3=detected_p3,
            flags=all_flags,
            config=config,
            invalid_answers=invalid_answers,
        )

        graded_result.grade_level = getattr(config, "grade_level", "Khối 10")

        # Gán ảnh thông tin viết tay và câu trả lời thô
        graded_result.name_thumb = header_snippets.get("name_thumb")
        graded_result.sbd_thumb = header_snippets.get("sbd_thumb")
        graded_result.class_thumb = header_snippets.get("class_thumb")
        graded_result.raw_answers = {
            "p1": detected_p1,
            "p2": detected_p2,
            "p3": detected_p3,
            "p3_coords": {k: [list(pt) for pt in pts] for k, pts in p3_coords.items()},
            "detected_code": detected_code,
            "detected_sbd": detected_sbd,
            "marker_detector": marker_info,
            "fill_calibration": fill_calibration,
            # Lưu lại để "Chấm lại" (đổi mã đề) giữ nguyên cờ cảnh báo & quy chế câu không hợp lệ
            "invalid": invalid_answers,
            "flags": {k: v for k, v in all_flags.items()
                      if k not in ("FORCED_CODE", "CODE_SUGGESTION", "MARKER_FALLBACK", "MARKER_TPS_WARNING")},
            "suggested_code": suggested_code,
        }

        # 5. Vẽ overlay trực quan lên ảnh
        annotated_sheet = self.annotator.annotate(warped_sheet, graded_result, exam_key)

        # Encode ảnh kết quả sang base64 URL cho web hiển thị tức thì
        preview_h = int(annotated_sheet.shape[0] * (1100.0 / annotated_sheet.shape[1]))
        preview_img = cv2.resize(annotated_sheet, (1100, preview_h), interpolation=cv2.INTER_AREA)
        _, buffer = cv2.imencode(".jpg", preview_img, [cv2.IMWRITE_JPEG_QUALITY, 85])
        b64_str = base64.b64encode(buffer).decode("utf-8")
        graded_result.annotated_image_url = f"data:image/jpeg;base64,{b64_str}"

        return graded_result, annotated_sheet
