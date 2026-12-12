# -*- mode: python ; coding: utf-8 -*-
# Cấu hình PyInstaller cho bản desktop. Build bằng: build_desktop.bat
# Kết quả: dist\ChamThi\ChamThi.exe (chép nguyên thư mục dist\ChamThi sang máy khác là dùng được).

from PyInstaller.utils.hooks import collect_submodules

hiddenimports = (
    collect_submodules("uvicorn")
    + collect_submodules("app")
    + ["multipart", "python_multipart", "qrcode.image.svg"]
)

# Thư viện có trong venv (huấn luyện YOLO) nhưng app chấm thi không dùng: bỏ ra cho gói nhẹ.
excludes = [
    "torch", "torchvision", "ultralytics", "ultralytics_thop", "matplotlib",
    "pandas", "scipy", "tkinter", "IPython", "notebook", "pytest",
]

a = Analysis(
    ["desktop_app.py"],
    pathex=["."],
    binaries=[],
    # Chỉ đóng gói giao diện; KHÔNG đóng gói app/data (đáp án, bài làm của học sinh).
    datas=[("app/static", "app/static")],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ChamThi",
    console=False,  # không hiện cửa sổ đen
    upx=False,
    icon=None,
)

coll = COLLECT(exe, a.binaries, a.datas, strip=False, upx=False, name="ChamThi")
