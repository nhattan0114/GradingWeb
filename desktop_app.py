"""
Bản DESKTOP của Hệ thống Chấm Thi Trắc Nghiệm THPT (QM 2025).

Bấm đúp ChamThi.exe là dùng: máy chủ FastAPI chạy ngầm trong chương trình và giao diện web hiện
trong một cửa sổ riêng (Edge WebView2 có sẵn trên Windows 10/11). Đóng cửa sổ là tắt hệ thống.
Điện thoại cùng mạng WiFi vẫn chụp phiếu được qua mã QR + PIN như bản web.

Chạy từ mã nguồn:   venv\\Scripts\\python.exe desktop_app.py
Đóng gói thành exe: build_desktop.bat
"""

import ctypes
import json
import multiprocessing
import os
import socket
import sys
import threading
import time
import urllib.request

APP_NAME = "ChamThi"
APP_TITLE = "Chấm Thi Trắc Nghiệm THPT - QM 2025"
PREFERRED_PORT = 8000
FROZEN = getattr(sys, "frozen", False)


def _app_home() -> str:
    """Thư mục dữ liệu của bản desktop: %LOCALAPPDATA%\\ChamThi."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(base, APP_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def _setup_environment() -> str:
    home = _app_home()
    if FROZEN:
        # Bản exe: dữ liệu (đáp án, kết quả, ảnh) nằm ngoài thư mục chương trình.
        os.environ.setdefault("GRADINGWEB_DATA_DIR", os.path.join(home, "data"))
        # Bản exe dạng cửa sổ không có console: ghi nhật ký ra file để uvicorn/print không lỗi.
        log_path = os.path.join(home, "chamthi.log")
        mode = "w" if os.path.exists(log_path) and os.path.getsize(log_path) > 2_000_000 else "a"
        log = open(log_path, mode, encoding="utf-8", buffering=1)
        sys.stdout = log
        sys.stderr = log
    else:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        for stream in (sys.stdout, sys.stderr):  # in tiếng Việt không lỗi khi console/file là cp1252
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    return home


def _ensure_shortcuts(home: str) -> None:
    """Lần đầu chạy bản exe trên một máy: tạo shortcut ngoài Desktop và trong Start Menu.

    Chỉ làm một lần (đánh dấu bằng file), nên nếu người dùng xoá shortcut thì không tạo lại.
    Chép thư mục chương trình sang chỗ khác thì chạy exe ở chỗ mới sẽ tạo lại cho đúng đường dẫn.
    """
    if not FROZEN:
        return
    exe = sys.executable
    marker = os.path.join(home, "shortcut_created.txt")
    try:
        if os.path.exists(marker) and open(marker, encoding="utf-8").read().strip() == exe:
            return
    except Exception:
        pass
    ps = (
        "$s=New-Object -ComObject WScript.Shell;"
        "$exe=$env:CT_EXE;"
        "foreach($d in @([Environment]::GetFolderPath('Desktop'),"
        "[Environment]::GetFolderPath('Programs')))"
        "{ $l=$s.CreateShortcut((Join-Path $d 'Cham Thi Trac Nghiem.lnk'));"
        "$l.TargetPath=$exe; $l.WorkingDirectory=(Split-Path $exe);"
        "$l.Description='Chấm Thi Trắc Nghiệm THPT - QM 2025'; $l.Save() }"
    )
    try:
        import subprocess

        subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
            env={**os.environ, "CT_EXE": exe},
            creationflags=0x08000000,  # CREATE_NO_WINDOW
            timeout=30,
            check=True,
        )
        with open(marker, "w", encoding="utf-8") as f:
            f.write(exe)
        print("[DESKTOP] Đã tạo shortcut ngoài Desktop và Start Menu.")
    except Exception as exc:
        print(f"[DESKTOP] Không tạo được shortcut: {exc}")


def _message_box(text: str, title: str = APP_TITLE) -> None:
    try:
        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10)
    except Exception:
        print(text)


def _is_our_server(port: int) -> bool:
    """Cổng đã có hệ thống chấm thi đang chạy (ví dụ run_web.bat hoặc lần mở trước)?"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/grades", timeout=1.5) as r:
            json.loads(r.read().decode("utf-8"))
            return r.status == 200
    except Exception:
        return False


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("0.0.0.0", port))
            return True
        except OSError:
            return False


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("0.0.0.0", 0))
        return s.getsockname()[1]


LOADING_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"><style>
body{margin:0;height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;
font-family:'Segoe UI',sans-serif;background:#f8fafc;color:#1e293b}
.s{width:44px;height:44px;border:4px solid #cbd5e1;border-top-color:#2563eb;border-radius:50%;
animation:r 0.9s linear infinite;margin-bottom:18px}@keyframes r{to{transform:rotate(360deg)}}
h2{margin:0 0 6px;font-weight:600}p{margin:0;color:#64748b}</style></head><body>
<div class="s"></div><h2>Chấm Thi Trắc Nghiệm THPT</h2><p>Đang khởi động hệ thống...</p></body></html>"""


def main() -> None:
    home = _setup_environment()
    threading.Thread(target=_ensure_shortcuts, args=(home,), daemon=True).start()

    # 1. Chọn cổng: ưu tiên 8000 (điện thoại và tường lửa đã quen cổng này)
    port = PREFERRED_PORT
    server = None
    if _is_our_server(port):
        print(f"[DESKTOP] Hệ thống đã chạy sẵn ở cổng {port}, chỉ mở cửa sổ.")
    else:
        if not _port_free(port):
            port = _free_port()
            print(f"[DESKTOP] Cổng {PREFERRED_PORT} bận, dùng cổng {port}.")
        os.environ["GRADINGWEB_PORT"] = str(port)

        import uvicorn
        from app.api.main import app as fastapi_app

        config = uvicorn.Config(fastapi_app, host="0.0.0.0", port=port, log_level="info")
        server = uvicorn.Server(config)
        threading.Thread(target=server.run, name="uvicorn", daemon=True).start()

    url = f"http://localhost:{port}"

    import webview

    webview.settings["ALLOW_DOWNLOADS"] = True
    window = webview.create_window(
        APP_TITLE, html=LOADING_HTML, width=1366, height=860, min_size=(1000, 650), maximized=True
    )

    def wait_and_load():
        deadline = time.time() + 60
        while time.time() < deadline:
            if server is None or server.started:
                window.load_url(url)
                return
            time.sleep(0.2)
        _message_box(
            "Không khởi động được máy chủ chấm thi.\n"
            f"Xem nhật ký tại: {os.path.join(home, 'chamthi.log')}"
        )
        window.destroy()

    webview.start(
        wait_and_load,
        private_mode=False,  # giữ cookie/localStorage giữa các lần mở
        storage_path=os.path.join(home, "webview"),
    )

    # Cửa sổ đã đóng -> tắt máy chủ
    if server is not None:
        server.should_exit = True
        time.sleep(0.5)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        main()
    except Exception as exc:  # hiện lỗi thay vì exe tắt im lặng
        import traceback

        traceback.print_exc()
        _message_box(f"Lỗi khởi động: {exc}")
        sys.exit(1)
