"""
Chạy bộ kiểm thử hồi quy cho pipeline chấm thi.

Cách dùng:
    venv\\Scripts\\python.exe tests\\regression\\run_regression.py
    venv\\Scripts\\python.exe tests\\regression\\run_regression.py --no-stress      # chỉ ảnh gốc
    venv\\Scripts\\python.exe tests\\regression\\run_regression.py --stride 4       # stress trên 1/4 số ảnh

Mỗi ảnh (gốc và các bản biến đổi) được xếp vào 1 trong 3 nhóm:
  - DUNG          : đọc khớp ground truth (hoặc từ chối đúng với ảnh expect=reject)
  - TU_CHOI       : hệ thống từ chối chấm, đưa vào nhóm lỗi để giáo viên xử lý (an toàn)
  - SAI_IM_LANG   : hệ thống vẫn chấm nhưng đọc khác ground truth -> NGUY HIỂM, phải bằng 0

Với ảnh biến đổi xoay 90/180 độ, ground truth vẫn là nội dung phiếu gốc.
Mã thoát khác 0 nếu có bất kỳ ca SAI_IM_LANG nào trên ảnh gốc (dùng được cho CI).
"""

import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

from common import (DEFAULT_IMAGES_ROOT, GT_PATH, TRANSFORMS, diff_fields, is_rejected,
                    load_config, read_image, read_signature, resolve_image)


def classify(entry, result):
    if entry.get("expect") == "reject":
        return ("DUNG", {}) if is_rejected(result) else ("SAI_IM_LANG", {"expect": "reject"})
    if is_rejected(result):
        return "TU_CHOI", {}
    diffs = diff_fields(entry, read_signature(result))
    return ("DUNG", {}) if not diffs else ("SAI_IM_LANG", diffs)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images-root", default=str(DEFAULT_IMAGES_ROOT))
    ap.add_argument("--no-stress", action="store_true")
    ap.add_argument("--stride", type=int, default=3, help="Chạy stress test trên 1/stride số ảnh")
    ap.add_argument("--transforms", default=",".join(TRANSFORMS.keys()))
    ap.add_argument("--report", default="", help="Ghi báo cáo JSON chi tiết ra file này")
    ap.add_argument("-v", "--verbose", action="store_true")
    args = ap.parse_args()

    from app.core.pipeline import OMRGradingPipeline
    gt = json.loads(GT_PATH.read_text(encoding="utf-8"))
    cfg = load_config(gt.get("config", "config_khối_10.json"))
    pipe = OMRGradingPipeline()
    images_root = Path(args.images_root)
    transforms = [t for t in args.transforms.split(",") if t] if not args.no_stress else []

    counts = defaultdict(lambda: defaultdict(int))
    details = []
    t0 = time.time()
    entries = sorted(gt["images"].items())
    for idx, (rel, entry) in enumerate(entries):
        img = read_image(resolve_image(rel, images_root))
        if img is None:
            print(f"[THIẾU ẢNH] {rel}")
            continue
        variants = [("orig", img)]
        if entry.get("expect") == "read" and idx % max(1, args.stride) == 0:
            variants += [(t, TRANSFORMS[t](img)) for t in transforms]
        for name, var in variants:
            res, _ = pipe.process_image_cv2(var, Path(rel).name, cfg)
            cat, diffs = classify(entry, res)
            counts[name][cat] += 1
            md = (res.raw_answers or {}).get("marker_detector", {})
            details.append({"image": rel, "variant": name, "result": cat, "diffs": diffs,
                            "method": md.get("method"), "tps": md.get("tps_anchors"),
                            "quality": md.get("quality_reason_detail", ""),
                            "grid": md.get("grid"), "align": md.get("align_stats")})
            if cat == "SAI_IM_LANG" or args.verbose:
                d = ", ".join(f"{k}: {v[0]!r}->{v[1]!r}" for k, v in list(diffs.items())[:6]) if diffs and "expect" not in diffs else str(diffs)
                print(f"  [{cat}] {rel} [{name}] method={md.get('method')} tps={md.get('tps_anchors')} {d}")

    print(f"\n{'Biến thể':16s} {'ĐÚNG':>6s} {'TỪ CHỐI':>8s} {'SAI IM LẶNG':>12s}")
    order = ["orig"] + transforms
    for name in order:
        c = counts.get(name)
        if not c:
            continue
        print(f"{name:16s} {c['DUNG']:6d} {c['TU_CHOI']:8d} {c['SAI_IM_LANG']:12d}")
    total_silent = sum(c["SAI_IM_LANG"] for c in counts.values())
    verified = sum(1 for e in gt["images"].values() if e.get("verified"))
    print(f"\nTổng SAI IM LẶNG: {total_silent} | ground truth đã xác minh: {verified}/{len(gt['images'])} | {time.time() - t0:.0f}s")

    if args.report:
        Path(args.report).write_text(json.dumps(details, ensure_ascii=False, indent=1), encoding="utf-8")
    raise SystemExit(1 if counts["orig"]["SAI_IM_LANG"] else 0)


if __name__ == "__main__":
    main()
