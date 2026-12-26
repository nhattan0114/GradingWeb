"""Cấu hình đề và đáp án mẫu cho người dùng mới (dùng chung cho bản chạy trên máy và bản web)."""

from typing import Dict

from app.core.models import ExamConfig, ExamKey

GRADES = ["Khối 10", "Khối 11", "Khối 12"]


def default_configs() -> Dict[str, ExamConfig]:
    """Trả về bản mới mỗi lần gọi để nơi gọi có thể sửa mà không ảnh hưởng nhau."""
    # Đáp án mặc định cho các mã đề 201..204 của bộ đề mẫu
    default_keys_201_204 = {
        "201": ExamKey(
            exam_code="201",
            part1={
                "1": "A", "2": "C", "3": "A", "4": "A", "5": "A", "6": "C",
                "7": "B", "8": "B", "9": "D", "10": "B", "11": "C", "12": "D"
            },
            part2={
                "1": {"a": True, "b": True, "c": False, "d": False},
                "2": {"a": False, "b": False, "c": True, "d": True}
            },
            part3={
                "1": "4", "2": "1", "3": "6,5", "4": "3"
            }
        ),
        "202": ExamKey(
            exam_code="202",
            part1={
                "1": "B", "2": "B", "3": "D", "4": "D", "5": "A", "6": "C",
                "7": "B", "8": "C", "9": "D", "10": "C", "11": "A", "12": "D"
            },
            part2={
                "1": {"a": False, "b": True, "c": True, "d": False},
                "2": {"a": False, "b": True, "c": False, "d": True}
            },
            part3={
                "1": "14", "2": "0,5", "3": "8,5", "4": "1,5"
            }
        ),
        "203": ExamKey(
            exam_code="203",
            part1={
                "1": "C", "2": "A", "3": "C", "4": "B", "5": "B", "6": "D",
                "7": "A", "8": "A", "9": "A", "10": "B", "11": "D", "12": "C"
            },
            part2={
                "1": {"a": False, "b": False, "c": True, "d": True},
                "2": {"a": True, "b": True, "c": False, "d": False}
            },
            part3={
                "1": "6,5", "2": "3", "3": "4", "4": "1"
            }
        ),
        "204": ExamKey(
            exam_code="204",
            part1={
                "1": "B", "2": "D", "3": "C", "4": "C", "5": "C", "6": "D",
                "7": "B", "8": "D", "9": "A", "10": "B", "11": "D", "12": "A"
            },
            part2={
                "1": {"a": False, "b": True, "c": False, "d": True},
                "2": {"a": False, "b": True, "c": True, "d": False}
            },
            part3={
                "1": "8,5", "2": "1,5", "3": "14", "4": "0,5"
            }
        )
    }

    return {
        "Khối 10": ExamConfig(
            exam_id="vat_li_10_gk1",
            grade_level="Khối 10",
            subject_name="Vật lí 10",
            exam_name="Giữa học kì I",
            academic_year="2026 - 2027",
            school_name="Trường THPT Quế Sơn",
            enable_handwriting_ocr=False,
            part1_num_questions=12,
            part1_max_score=3.0,
            part2_num_questions=2,
            part2_max_score=2.0,
            part3_num_questions=4,
            part3_max_score=2.0,
            keys=default_keys_201_204
        ),
        "Khối 11": ExamConfig(
            exam_id="vat_li_11_gk1",
            grade_level="Khối 11",
            subject_name="Vật lí 11",
            exam_name="Giữa học kì I",
            academic_year="2026 - 2027",
            school_name="Trường THPT Quế Sơn",
            enable_handwriting_ocr=False,
            part1_num_questions=12,
            part1_max_score=3.0,
            part2_num_questions=2,
            part2_max_score=2.0,
            part3_num_questions=4,
            part3_max_score=2.0,
            keys={
                "101": ExamKey(
                    exam_code="101",
                    part1={"1": "A", "2": "B", "3": "C", "4": "D", "5": "A", "6": "B", "7": "C", "8": "D", "9": "A", "10": "B", "11": "C", "12": "D"},
                    part2={"1": {"a": True, "b": False, "c": True, "d": False}, "2": {"a": False, "b": True, "c": False, "d": True}},
                    part3={"1": "12", "2": "3,5", "3": "0,8", "4": "25"}
                )
            }
        ),
        "Khối 12": ExamConfig(
            exam_id="vat_li_12_gk1",
            grade_level="Khối 12",
            subject_name="Vật lí 12",
            exam_name="Giữa học kì I",
            academic_year="2026 - 2027",
            school_name="Trường THPT Quế Sơn",
            enable_handwriting_ocr=False,
            part1_num_questions=12,
            part1_max_score=3.0,
            part2_num_questions=2,
            part2_max_score=2.0,
            part3_num_questions=4,
            part3_max_score=2.0,
            keys={
                "301": ExamKey(
                    exam_code="301",
                    part1={"1": "A", "2": "C", "3": "D", "4": "B", "5": "B", "6": "C", "7": "A", "8": "D", "9": "C", "10": "A", "11": "B", "12": "D"},
                    part2={"1": {"a": False, "b": True, "c": True, "d": False}, "2": {"a": True, "b": False, "c": True, "d": False}},
                    part3={"1": "4", "2": "2,5", "3": "100", "4": "1,2"}
                )
            }
        )
    }
