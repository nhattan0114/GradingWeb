"""
Kiểm thử truy cập từ điện thoại: mã PIN, khoá khi nhập sai, đổi PIN, mã QR.
Chạy: python tests/test_phone_access.py   (hoặc pytest)
"""

import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

import app.api.main as main  # noqa: E402
from app.api.access import AccessManager, COOKIE_NAME  # noqa: E402

PHONE_IP = ("10.11.12.13", 50000)   # địa chỉ giả lập của điện thoại trong mạng LAN
LOCAL_IP = ("127.0.0.1", 50000)


def _fresh_access():
    """Dùng file PIN tạm để không đụng tới PIN thật trong app/data."""
    main.access = AccessManager(tempfile.mkdtemp(prefix="gw_access_"))
    return main.access


def test_local_needs_no_pin():
    _fresh_access()
    c = TestClient(main.app, client=LOCAL_IP)
    assert c.get("/").status_code == 200
    assert c.get("/api/results").status_code == 200
    info = c.get("/api/access/info").json()
    assert len(info["pin"]) == 6 and info["pin"].isdigit()


def test_phone_is_redirected_and_blocked():
    _fresh_access()
    c = TestClient(main.app, client=PHONE_IP)
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login.html"
    assert c.get("/login.html").status_code == 200
    assert c.get("/api/results").status_code == 401
    assert c.post("/api/grade/clear").status_code == 401


def test_phone_login_flow():
    acc = _fresh_access()
    c = TestClient(main.app, client=PHONE_IP)
    assert c.post("/api/auth/login", json={"pin": "000000" if acc.pin != "000000" else "111111"}).status_code == 401
    r = c.post("/api/auth/login", json={"pin": acc.pin})
    assert r.status_code == 200 and COOKIE_NAME in r.cookies
    assert c.get("/").status_code == 200
    assert c.get("/api/results").status_code == 200
    # Điện thoại đã đăng nhập vẫn KHÔNG xem được PIN / không đổi được PIN
    assert c.get("/api/access/info").status_code == 403
    assert c.post("/api/access/regenerate-pin").status_code == 403


def test_wrong_pin_lockout():
    acc = _fresh_access()
    c = TestClient(main.app, client=("10.11.12.99", 50000))
    wrong = "000000" if acc.pin != "000000" else "111111"
    codes = [c.post("/api/auth/login", json={"pin": wrong}).status_code for _ in range(5)]
    assert codes[:4] == [401] * 4 and codes[4] == 429
    # Đang bị khoá thì PIN đúng cũng bị từ chối
    r = c.post("/api/auth/login", json={"pin": acc.pin})
    assert r.status_code == 429 and r.json()["retry_after"] > 0


def test_regenerate_logs_out_phones():
    acc = _fresh_access()
    phone = TestClient(main.app, client=PHONE_IP)
    phone.post("/api/auth/login", json={"pin": acc.pin})
    assert phone.get("/api/results").status_code == 200
    local = TestClient(main.app, client=LOCAL_IP)
    new_pin = local.post("/api/access/regenerate-pin").json()["pin"]
    # Đổi PIN là đổi khoá ký phiên: điện thoại đang đăng nhập bị đăng xuất
    assert phone.get("/api/results").status_code == 401
    assert phone.post("/api/auth/login", json={"pin": new_pin}).status_code == 200


def test_qr_for_each_address():
    _fresh_access()
    info = TestClient(main.app, client=LOCAL_IP).get("/api/access/info").json()
    for addr in info["addresses"]:
        assert addr["url"].startswith("http://") and addr["url"].endswith(":8000")
        assert addr["qr_svg"].lstrip().startswith("<")


if __name__ == "__main__":
    tests = [v for k, v in dict(globals()).items() if k.startswith("test_") and callable(v)]
    for t in tests:
        t()
        print("OK ", t.__name__)
    print(f"{len(tests)}/{len(tests)} test đạt")
