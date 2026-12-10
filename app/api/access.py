"""
Truy cập từ điện thoại: mã PIN đăng nhập, địa chỉ mạng LAN và mã QR.

- Máy tính chạy hệ thống (truy cập từ chính nó) KHÔNG cần PIN.
- Thiết bị khác (điện thoại cùng WiFi) phải nhập PIN 6 số; đăng nhập đúng được cấp cookie
  HttpOnly ký bằng HMAC, hiệu lực 30 ngày.
- PIN và khoá ký lưu ở app/data/access.json (không đưa lên git). Đổi PIN = đổi khoá ký
  -> mọi điện thoại đang đăng nhập bị đăng xuất.
- Nhập sai 5 lần liên tiếp từ một địa chỉ -> khoá tạm, thời gian khoá tăng dần.
"""

import hashlib
import hmac
import io
import json
import os
import secrets
import socket
import threading
import time
from typing import Dict, List, Optional, Tuple

COOKIE_NAME = "gw_auth"
COOKIE_MAX_AGE = 30 * 24 * 3600
MAX_FAILS = 5
LOCK_BASE_SECONDS = 60

# Đường dẫn ai cũng mở được (để hiện trang đăng nhập)
PUBLIC_PATHS = {"/login.html", "/api/auth/login", "/favicon.ico"}

_LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"}


class AccessManager:
    def __init__(self, data_dir: str, port: int = 8000):
        self.path = os.path.join(data_dir, "access.json")
        self.port = port
        self._lock = threading.Lock()
        self._fails: Dict[str, Tuple[int, float]] = {}  # ip -> (số lần sai, khoá đến thời điểm)
        self.pin, self._secret = self._load_or_create()
        self._own_ips = set(self.lan_ips())

    # ------------------------------------------------------------------ lưu trữ
    def _load_or_create(self) -> Tuple[str, str]:
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            pin, secret = str(data["pin"]), str(data["secret"])
            if len(pin) == 6 and pin.isdigit() and len(secret) >= 32:
                return pin, secret
        except (OSError, ValueError, KeyError):
            pass
        return self._new_credentials()

    def _new_credentials(self) -> Tuple[str, str]:
        pin = f"{secrets.randbelow(1_000_000):06d}"
        secret = secrets.token_hex(32)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"pin": pin, "secret": secret}, f)
        os.replace(tmp, self.path)
        return pin, secret

    def regenerate(self) -> str:
        with self._lock:
            self.pin, self._secret = self._new_credentials()
            self._fails.clear()
        return self.pin

    # ------------------------------------------------------------------ phiên đăng nhập
    def session_token(self) -> str:
        return hmac.new(self._secret.encode(), b"gradingweb-session-v1", hashlib.sha256).hexdigest()

    def is_valid_token(self, token: Optional[str]) -> bool:
        return bool(token) and hmac.compare_digest(token, self.session_token())

    def is_local(self, client_ip: Optional[str]) -> bool:
        if not client_ip:
            return False
        return client_ip in _LOCAL_HOSTS or client_ip.startswith("127.") or client_ip in self._own_ips

    def check_pin(self, client_ip: str, pin: str) -> Tuple[bool, str, int]:
        """Trả về (đúng?, thông báo, số giây còn bị khoá)."""
        now = time.time()
        with self._lock:
            count, locked_until = self._fails.get(client_ip, (0, 0.0))
            if locked_until > now:
                wait = int(locked_until - now) + 1
                return False, f"Nhập sai quá nhiều lần. Thử lại sau {wait} giây.", wait
            if hmac.compare_digest(str(pin).strip(), self.pin):
                self._fails.pop(client_ip, None)
                return True, "", 0
            count += 1
            if count >= MAX_FAILS:
                # Khoá tăng dần: 60s, 120s, 240s... (tối đa 1 giờ)
                lock_s = min(3600, LOCK_BASE_SECONDS * (2 ** (count - MAX_FAILS)))
                self._fails[client_ip] = (count, now + lock_s)
                return False, f"Nhập sai quá nhiều lần. Thử lại sau {lock_s} giây.", lock_s
            self._fails[client_ip] = (count, 0.0)
            return False, f"Mã PIN không đúng (còn {MAX_FAILS - count} lần thử).", 0

    # ------------------------------------------------------------------ mạng LAN & QR
    @staticmethod
    def lan_ips() -> List[str]:
        """Các địa chỉ IPv4 của máy (bỏ loopback / tự cấp). Địa chỉ ra Internet chính đứng đầu."""
        ips: List[str] = []
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))  # UDP: không gửi gói tin, chỉ để hỏi bảng định tuyến
            ips.append(s.getsockname()[0])
            s.close()
        except OSError:
            pass
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
                ip = info[4][0]
                if ip not in ips:
                    ips.append(ip)
        except OSError:
            pass
        return [ip for ip in ips if not ip.startswith("127.") and not ip.startswith("169.254.")]

    def phone_urls(self) -> List[str]:
        self._own_ips = set(self.lan_ips())
        return [f"http://{ip}:{self.port}" for ip in self.lan_ips()]


def qr_svg(text: str) -> str:
    """Mã QR dạng SVG (không cần Internet). Trả chuỗi rỗng nếu thiếu thư viện qrcode."""
    try:
        import qrcode
        import qrcode.image.svg
    except ImportError:
        return ""
    img = qrcode.make(text, image_factory=qrcode.image.svg.SvgPathImage, border=2)
    buf = io.BytesIO()
    img.save(buf)
    return buf.getvalue().decode("utf-8")
