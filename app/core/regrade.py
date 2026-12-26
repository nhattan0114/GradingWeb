"""Chấm lại một bài đã đọc phiếu theo mã đề khác (không cần ảnh gốc)."""

from app.core.models import ExamConfig, StudentGradedResult
from app.core.scorer import grade_student_exam


def regrade_result(
    r: StudentGradedResult, target_code: str, active_cfg: ExamConfig, g_name: str
) -> StudentGradedResult:
    raw = r.raw_answers or {}
    p1 = raw.get("p1", {})
    p2 = raw.get("p2", {})
    p3 = raw.get("p3", {})
    # Giữ lại cờ từng câu (tô đúp, vết tẩy, SBD...) đã phát hiện lúc chấm lần đầu
    regrade_flags = dict(raw.get("flags") or {})
    regrade_flags["CHẤM_LẠI"] = f"Đã chuyển sang mã đề {target_code}"
    md = raw.get("marker_detector") or {}
    if md.get("method") == "opencv_fallback":
        grid_reason = (md.get("grid") or {}).get("reason", "")
        regrade_flags["MARKER_FALLBACK"] = (
            f"Định vị OpenCV dự phòng (không khớp được lưới mốc: {grid_reason}; "
            f"căn chỉnh {md.get('tps_anchors', 0)} mốc)"
        )

    regraded = grade_student_exam(
        student_id=r.id,
        file_name=r.file_name,
        detected_sbd=r.student_sbd,
        detected_exam_code=target_code,
        detected_p1=p1,
        detected_p2=p2,
        detected_p3=p3,
        flags=regrade_flags,
        config=active_cfg,
        annotated_image_url=r.annotated_image_url,
        invalid_answers=raw.get("invalid"),
    )
    regraded.grade_level = g_name
    regraded.name_thumb = r.name_thumb
    regraded.class_thumb = r.class_thumb
    regraded.sbd_thumb = r.sbd_thumb
    regraded.student_name = r.student_name
    regraded.student_class = r.student_class
    regraded.raw_answers = raw
    regraded.raw_answers["corrected_code"] = target_code
    return regraded
