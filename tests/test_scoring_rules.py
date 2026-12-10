"""
Kiểm thử quy chế chấm (Bước 5): tô đúp, định dạng Phần III, gợi ý mã đề.

Chạy:  venv\\Scripts\\python.exe tests\\test_scoring_rules.py      (hoặc: pytest tests)
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.models import ExamConfig, ExamKey
from app.core.scorer import grade_student_exam, suggest_exam_code
from app.core.bubble_analyzer import validate_short_answer_columns


def _config():
    key = ExamKey(
        exam_code="201",
        part1={str(i): "A" for i in range(1, 13)},
        part2={"1": {"a": True, "b": False, "c": True, "d": False},
               "2": {"a": True, "b": True, "c": True, "d": True}},
        part3={"1": "3,5", "2": "55", "3": "-2", "4": "12"},
    )
    return ExamConfig(keys={"201": key, "202": key.model_copy(update={"exam_code": "202"}),
                            "214": key.model_copy(update={"exam_code": "214"})})


def _grade(p1=None, p2=None, p3=None, invalid=None, code="201"):
    cfg = _config()
    return grade_student_exam(
        student_id="t", file_name="t.jpg", detected_sbd="000001", detected_exam_code=code,
        detected_p1=p1 or {str(i): "A" for i in range(1, 13)},
        detected_p2=p2 or {"1": {"a": True, "b": False, "c": True, "d": False},
                           "2": {"a": True, "b": True, "c": True, "d": True}},
        detected_p3=p3 or {"1": "3,5", "2": "55", "3": "-2", "4": "12"},
        flags={}, config=cfg, invalid_answers=invalid,
    )


def test_full_marks_without_invalid():
    r = _grade()
    assert r.total_score == 7.0, r.total_score


def test_p1_double_fill_scores_zero_even_if_darkest_matches_key():
    r = _grade(invalid={"p1": ["3"]})
    assert r.score_part1 == 2.75, r.score_part1
    q3 = next(q for q in r.detailed_results if q.part == 1 and q.question_num == "3")
    assert not q3.is_correct and q3.score == 0
    assert any("tô đúp" in s for s in r.incorrect_summary)


def test_p2_both_true_and_false_marked_counts_as_wrong_sub():
    # Câu 2 có 4 ý đúng -> 1.0 điểm; ý b tô cả Đ và S -> còn 3/4 ý đúng -> 0.5 điểm
    r = _grade(invalid={"p2": {"2": ["b"]}})
    assert r.score_part2 == 1.5, r.score_part2


def test_p3_invalid_scores_zero():
    r = _grade(invalid={"p3": ["2"]})
    assert r.score_part3 == 1.5, r.score_part3


def test_short_answer_format_rules():
    ok = lambda cols: validate_short_answer_columns(cols)[0]
    assert ok(["3", ",", "5", ""])
    assert ok(["-", "2", "", ""])
    assert ok(["", "", "1", "2"])          # căn phải vẫn hợp lệ
    assert ok(["", "", "", ""])            # để trống: hợp lệ (0 điểm vì không trả lời)
    assert not ok(["5", "", "5", ""])      # bỏ trống cột giữa: không được ghép thành 55
    assert not ok(["-", "", "", ""])       # chỉ có dấu trừ
    assert not ok(["", ",", "5", ""])      # bắt đầu bằng dấu phẩy
    assert not ok(["3", ",", ",", "5"])    # hai dấu phẩy
    assert not ok(["3", "5", ",", ""])     # dấu phẩy ở cuối
    assert not ok(["-", ",", "5", ""])     # '-' rồi ','


def test_exam_code_suggestion():
    codes = ["201", "202", "203", "204"]
    assert suggest_exam_code("214", codes) == "204"
    assert suggest_exam_code("2?4", codes) == "204"
    assert suggest_exam_code("201", codes) is None      # đã hợp lệ
    assert suggest_exam_code("205", codes) is None      # khác 1 chữ số với cả 4 mã -> không đoán
    assert suggest_exam_code("315", codes) is None


def test_invalid_code_keeps_suggestion_flag():
    cfg = _config()
    r = grade_student_exam(
        student_id="t", file_name="t.jpg", detected_sbd="1", detected_exam_code="999",
        detected_p1={}, detected_p2={}, detected_p3={},
        flags={"CODE_SUGGESTION": "Gợi ý: ..."}, config=cfg,
    )
    assert "Gợi ý: ..." in r.flagged_issues


if __name__ == "__main__":
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_") and callable(f)]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"PASS {name}")
        except AssertionError as e:
            failed += 1
            print(f"FAIL {name}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} test đạt")
    raise SystemExit(1 if failed else 0)
