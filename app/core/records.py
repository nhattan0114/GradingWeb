"""
Chuyển kết quả chấm thành dữ liệu lưu database: phân loại lỗi từng câu, đếm đúng/sai/bỏ trống.
Không đưa ảnh (ảnh bài làm, ảnh cắt chữ viết tay) vào dữ liệu lưu.
"""

from typing import Any, Dict, List, Optional, Tuple

from app.core.models import QuestionResult, StudentGradedResult

SUBS = ("a", "b", "c", "d")


def _tf(value: Optional[bool]) -> str:
    return "trống" if value is None else ("Đ" if value else "S")


def _classify_part2(q: QuestionResult, double_subs: set) -> Tuple[str, str]:
    student, key = q.student_answer or {}, q.correct_answer or {}
    if any(key.get(s) is None for s in SUBS):
        return "thieu_dap_an", "Đáp án của câu này chưa nhập đủ 4 ý"
    details, right = [], 0
    for s in SUBS:
        if s in double_subs:
            details.append(f"ý {s}: tô cả Đ và S (đáp án {_tf(key[s])})")
        elif student.get(s) is None:
            details.append(f"ý {s}: bỏ trống (đáp án {_tf(key[s])})")
        elif student[s] != key[s]:
            details.append(f"ý {s}: tô {_tf(student[s])} (đáp án {_tf(key[s])})")
        else:
            right += 1
    text = f"Đúng {right}/4 ý; " + "; ".join(details)
    if not double_subs and all(student.get(s) is None for s in SUBS):
        return "bo_trong", "Bỏ trống cả 4 ý"
    if right:
        return "sai_mot_phan", text
    return ("to_dup" if len(double_subs) == 4 else "sai_dap_an"), text


def classify_error(q: QuestionResult, invalid: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """(loại lỗi, mô tả) của một câu; câu đúng trả về (None, None)."""
    if q.is_correct:
        return None, None
    num = str(q.question_num)
    if q.part == 2:
        return _classify_part2(q, set((invalid.get("p2") or {}).get(num, [])))
    key, answer = q.correct_answer, q.student_answer
    if q.part == 1 and num in map(str, invalid.get("p1") or []):
        return "to_dup", f"Tô từ 2 phương án trở lên (đáp án {key or 'chưa nhập'})"
    if q.part == 3 and num in map(str, invalid.get("p3") or []):
        return "khong_hop_le", f"Tô '{answer}' không hợp lệ: tô đúp trong cột hoặc sai định dạng số (đáp án {key or 'chưa nhập'})"
    if not key:
        return "thieu_dap_an", "Câu này chưa nhập đáp án"
    if not answer:
        return "bo_trong", f"Bỏ trống (đáp án {key})"
    return "sai_dap_an", f"Tô '{answer}', đáp án '{key}'"


def sheet_status(r: StudentGradedResult) -> str:
    if r.detailed_results:
        return "da_cham"
    return "sai_ma_de" if r.exam_code and r.exam_code != "LỖI_4_GÓC" else "loi_anh"


def to_rows(r: StudentGradedResult) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    """Trả về (dòng bài làm, các dòng chi tiết từng câu) đúng tên cột trong database."""
    raw = r.raw_answers or {}
    invalid = raw.get("invalid") or {}
    answers = []
    for q in r.detailed_results:
        error_type, description = classify_error(q, invalid)
        answers.append({
            "part": q.part, "question_num": int(q.question_num),
            "student_answer": q.student_answer, "correct_answer": q.correct_answer,
            "is_correct": q.is_correct, "score": q.score, "max_score": q.max_score,
            "error_type": error_type, "error_description": description, "flag": q.flag,
        })
    correct = sum(a["is_correct"] for a in answers)
    sheet = {
        "id": r.id, "grade_level": r.grade_level, "file_name": r.file_name,
        "student_sbd": r.student_sbd, "detected_sbd": raw.get("detected_sbd", r.student_sbd),
        "exam_code": r.exam_code, "detected_exam_code": raw.get("detected_code", r.exam_code),
        "score_part1": r.score_part1, "score_part2": r.score_part2, "score_part3": r.score_part3,
        "total_score": r.total_score, "max_possible_score": r.max_possible_score,
        "status": sheet_status(r),
        "correct_count": correct, "wrong_count": len(answers) - correct,
        "blank_count": sum(a["error_type"] == "bo_trong" for a in answers),
        "incorrect_summary": r.incorrect_summary, "flagged_issues": r.flagged_issues,
        "raw_answers": raw,
    }
    return sheet, answers
