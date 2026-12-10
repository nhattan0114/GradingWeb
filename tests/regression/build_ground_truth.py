"""
Sinh bản nháp ground truth cho bộ kiểm thử hồi quy.

Cách dùng:
    venv\\Scripts\\python.exe tests\\regression\\build_ground_truth.py [--images-root D:/Ktra_GK]

- Chạy pipeline hiện tại trên ảnh gốc (chưa biến đổi) và ghi lại SBD, mã đề, đáp án đã đọc.
- Mỗi mục được đánh dấu "verified": false. Giáo viên cần mở ảnh, đối chiếu và sửa tay
  những ô đọc sai, rồi đổi "verified" thành true. Chỉ mục đã xác minh mới được tính là chuẩn
  tuyệt đối; mục chưa xác minh vẫn dùng được để phát hiện thay đổi (hồi quy) giữa các phiên bản.
- Ảnh đã có trong ground_truth.json sẽ KHÔNG bị ghi đè (giữ phần đã sửa tay), trừ khi --overwrite.
- Ảnh không thể chấm (ví dụ bị cắt mất góc) khai báo "expect": "reject" trong KNOWN_REJECT.
"""

import argparse
import json
from pathlib import Path

from common import (DEFAULT_IMAGES_ROOT, GT_PATH, ROOT_DIR, load_config, read_image,
                    read_signature, is_rejected)

# Ảnh mà hệ thống BẮT BUỘC phải từ chối chấm (đưa vào nhóm lỗi), kèm lý do
KNOWN_REJECT = {
    "samples/real_student_3.jpg": "Góc dưới-phải bị cắt khỏi khung ảnh, ảnh có nét bút đỏ/xanh vẽ đè",
}

# Thư mục không phải bài làm học sinh
SKIP_DIRS = {"DAP_AN"}


def collect_images(images_root: Path):
    items = []
    for p in sorted(images_root.glob("*/*.jpg")):
        if p.parent.name in SKIP_DIRS:
            continue
        items.append(p.relative_to(images_root).as_posix())
    for p in sorted((ROOT_DIR / "samples").glob("*.jpg")):
        items.append(p.relative_to(ROOT_DIR).as_posix())
    return items


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images-root", default=str(DEFAULT_IMAGES_ROOT))
    ap.add_argument("--overwrite", action="store_true", help="Ghi đè cả các mục đã có")
    args = ap.parse_args()
    images_root = Path(args.images_root)

    from app.core.pipeline import OMRGradingPipeline
    pipe = OMRGradingPipeline()
    cfg = load_config()

    gt = {}
    if GT_PATH.exists():
        gt = json.loads(GT_PATH.read_text(encoding="utf-8"))
    images = gt.setdefault("images", {})
    gt.setdefault("config", "config_khối_10.json")

    added = 0
    for rel in collect_images(images_root):
        if rel in images and not args.overwrite:
            continue
        if rel in KNOWN_REJECT:
            images[rel] = {"expect": "reject", "note": KNOWN_REJECT[rel], "verified": True}
            added += 1
            continue
        path = images_root / rel if not rel.startswith("samples/") else ROOT_DIR / rel
        img = read_image(path)
        if img is None:
            print(f"[BỎ QUA] Không đọc được ảnh: {rel}")
            continue
        res, _ = pipe.process_image_cv2(img, Path(rel).name, cfg)
        if is_rejected(res):
            print(f"[CẢNH BÁO] Pipeline hiện tại từ chối ảnh gốc {rel}; ghi expect=reject (cần xác minh)")
            images[rel] = {"expect": "reject", "note": "Pipeline hiện tại từ chối", "verified": False}
        else:
            images[rel] = {"expect": "read", "verified": False, **read_signature(res)}
        added += 1
        print(f"[+] {rel}")

    GT_PATH.write_text(json.dumps(gt, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nĐã thêm/cập nhật {added} mục. Tổng {len(images)} ảnh trong {GT_PATH}")


if __name__ == "__main__":
    main()
