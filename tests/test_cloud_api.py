"""
Kiểm thử bản web (đăng nhập, lưu bài chấm, phân loại lỗi) với Supabase giả lập, không cần mạng.
Chạy: python tests/test_cloud_api.py   (hoặc pytest)
"""

import base64
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import httpx  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.api.cloud as cloud  # noqa: E402
from app.api.supabase_client import Supabase  # noqa: E402
from app.core.models import QuestionResult  # noqa: E402
from app.core.records import classify_error  # noqa: E402


def make_jwt(ttl: int) -> str:
    def part(d):
        return base64.urlsafe_b64encode(json.dumps(d).encode()).decode().rstrip("=")
    return f"{part({'alg': 'none'})}.{part({'exp': time.time() + ttl, 'email': 'gv@example.test'})}.x"


class FakeSupabase:
    """Ghi lại mọi yêu cầu; trả lời vừa đủ cho các luồng cần thử."""

    def __init__(self, ttl=3600):
        self.calls, self.ttl, self.refresh_ok, self.reject_data = [], ttl, True, False

    def __call__(self, req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content) if req.content else None
        self.calls.append((req.method, req.url.path, dict(req.url.params), body, req.headers.get("authorization")))
        if req.url.path == "/auth/v1/token":
            ok = body.get("password") == "dung" if "password" in body else self.refresh_ok
            if not ok:
                return httpx.Response(400, json={"error_code": "invalid_credentials"})
            return httpx.Response(200, json={"access_token": make_jwt(self.ttl), "refresh_token": "moi"})
        if self.reject_data:
            return httpx.Response(401, json={"code": "PGRST301"})
        if req.url.path == "/rest/v1/rpc/save_graded_sheet":
            return httpx.Response(200, json="batch")
        return httpx.Response(200, json=[])

    def named(self, name):
        return [c for c in self.calls if c[1].endswith(name)]


def client(fake, logged_in=True, ttl=3600):
    cloud.app.state.supabase = Supabase("https://db.example.test", "khoa", httpx.MockTransport(fake))
    c = TestClient(cloud.app)
    if logged_in:
        c.cookies.set(cloud.ACCESS_COOKIE, make_jwt(ttl))
        c.cookies.set(cloud.REFRESH_COOKIE, "cu")
    return c


def test_unconfigured_server_refuses_everything():
    cloud.app.state.supabase = None
    assert TestClient(cloud.app).get("/api/results").status_code == 503


def test_anonymous_is_blocked():
    fake = FakeSupabase()
    c = client(fake, logged_in=False)
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == cloud.LOGIN_PAGE
    assert c.get(cloud.LOGIN_PAGE).status_code == 200
    assert "text/css" in c.get("/cloud.css").headers["content-type"]
    for method, path in [("GET", "/api/results"), ("POST", "/api/grade/upload"), ("GET", "/api/history/sheets")]:
        r = c.request(method, path)
        assert r.status_code == 401 and r.headers["x-login-url"] == cloud.LOGIN_PAGE
    assert fake.calls == []


def test_login():
    c = client(FakeSupabase(), logged_in=False)
    assert c.post("/api/auth/login", json={"email": "gv@example.test", "password": "sai"}).status_code == 401
    r = c.post("/api/auth/login", json={"email": "gv@example.test", "password": "dung"})
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    assert all("SameSite=lax" in h and "Max-Age" not in h for h in cookies)  # đóng trình duyệt là hết phiên
    assert all("HttpOnly" in h for h in cookies if not h.startswith(cloud.WEB_COOKIE + "="))
    assert c.get("/api/grades").json()["email"] == "gv@example.test"


def test_paused_database_is_not_reported_as_wrong_password():
    c = client(lambda req: httpx.Response(540, text="paused"), logged_in=False)
    r = c.post("/api/auth/login", json={"email": "gv@example.test", "password": "dung"})
    assert r.status_code == 503 and "cơ sở dữ liệu" in r.json()["detail"]


def test_expired_session_is_refreshed_or_rejected():
    fake = FakeSupabase()
    r = client(fake, ttl=-10).get("/api/results")
    assert r.status_code == 200 and cloud.REFRESH_COOKIE + "=moi" in str(r.headers)
    fake.refresh_ok = False
    assert client(fake, ttl=-10).get("/api/results").status_code == 401


def test_forged_token_is_stopped_before_grading():
    fake = FakeSupabase()
    fake.reject_data = True
    r = client(fake).post("/api/grade/upload", files={"files": ("a.jpg", b"x")})
    assert r.status_code == 401 and not fake.named("save_graded_sheet")


def test_upload_saves_numbers_but_no_images():
    fake = FakeSupabase()
    with open(os.path.join(ROOT, "samples", "real_student_1.jpg"), "rb") as f:
        r = client(fake).post("/api/grade/upload", files={"files": ("bai1.jpg", f)},
                              data={"grade": "Khối 10", "batch_label": " Lớp 10/1 "})
    result = r.json()["results"][0]
    assert result["annotated_image_url"].startswith("data:image/")  # trả về để xem ngay

    _, _, _, saved, auth = fake.named("save_graded_sheet")[0]
    assert auth.startswith("Bearer ")
    text = json.dumps(saved)
    assert "data:image" not in text and "thumb" not in text
    sheet, answers = saved["p_sheet"], saved["p_answers"]
    assert sheet["student_sbd"] == "100424" and sheet["exam_code"] == "201" and sheet["status"] == "da_cham"
    assert len(answers) == 18 and sheet["correct_count"] + sheet["wrong_count"] == 18
    assert sheet["total_score"] == result["total_score"]
    assert all((a["error_type"] is None) == a["is_correct"] for a in answers)
    assert saved["p_batch"]["label"] == "Lớp 10/1"


def test_unreadable_image_is_recorded_as_error():
    fake = FakeSupabase()
    r = client(fake).post("/api/grade/upload", files={"files": ("hong.jpg", b"khong phai anh")})
    assert r.status_code == 200
    assert fake.named("save_graded_sheet")[0][3]["p_sheet"]["status"] == "loi_anh"


def test_clear_only_hides_results():
    fake = FakeSupabase()
    client(fake).post("/api/grade/clear", params={"grade": "Khối 10", "exam_code": "SAI_MA_DE"})
    assert not [c for c in fake.calls if c[0] == "DELETE"]
    method, _, params, body, _ = fake.named("graded_sheets")[-1]
    assert method == "PATCH" and body["removed_at"]
    assert params["exam_code"] == 'not.in.("201","202","203","204")' and params["grade_level"] == "eq.Khối 10"


def question(part, student, key):
    return QuestionResult(question_num="1", part=part, student_answer=student, correct_answer=key,
                          is_correct=False, score=0, max_score=1)


def test_error_classification():
    key = {"a": True, "b": False, "c": True, "d": False}
    cases = [
        (question(1, "B", "A"), {}, "sai_dap_an"),
        (question(1, "", "A"), {}, "bo_trong"),
        (question(1, "A", "A"), {"p1": ["1"]}, "to_dup"),
        (question(1, "A", ""), {}, "thieu_dap_an"),
        (question(3, "0,5", "5"), {"p3": ["1"]}, "khong_hop_le"),
        (question(2, {"a": True, "b": True}, key), {}, "sai_mot_phan"),
        (question(2, {}, key), {}, "bo_trong"),
        (question(2, {k: not v for k, v in key.items()}, key), {}, "sai_dap_an"),
        (question(2, {"a": True}, key), {"p2": {"1": ["a"]}}, "sai_dap_an"),
    ]
    for q, invalid, expected in cases:
        assert classify_error(q, invalid)[0] == expected, (q, invalid)
    text = classify_error(question(2, {"a": True, "b": True}, key), {})[1]
    assert text == "Đúng 1/4 ý; ý b: tô Đ (đáp án S); ý c: bỏ trống (đáp án Đ); ý d: bỏ trống (đáp án S)"


def test_public_account_pages_and_forms():
    seen = []

    def fake(req):
        seen.append((req.url.path, json.loads(req.content)))
        return httpx.Response(400, json={"code": "captcha_failed"}) if seen[-1][1]["captcha"] == "sai" \
            else httpx.Response(200, json={"status": "ok"})

    c = client(fake, logged_in=False)
    for page in ("request-account", "forgot-password", "set-password"):
        assert c.get(f"/{page}.html", follow_redirects=False).status_code == 200
    assert c.get("/api/auth/public-config").status_code == 200
    form = {"full_name": "A", "school": "B", "email": "a@example.test", "captcha": "dung"}
    assert c.post("/api/auth/request-account", json=form).status_code == 200
    assert seen[0][0] == "/functions/v1/account-requests/request"
    r = c.post("/api/auth/request-account", json={**form, "captcha": "sai"})
    assert r.status_code == 400 and "robot" in r.json()["detail"]
    assert c.post("/api/auth/forgot-password", json={"email": "a@example.test", "captcha": "x"}).status_code == 200


def test_set_password_from_email_link():
    verified = []

    def fake(req):
        body = json.loads(req.content)
        if req.url.path == "/auth/v1/verify":
            verified.append(body)
            if len(verified) > 1:  # link chỉ dùng được một lần
                return httpx.Response(403, json={"error_code": "otp_expired"})
            return httpx.Response(200, json={"access_token": make_jwt(3600), "refresh_token": "r"})
        if body["password"] == "matkhauyeu":
            return httpx.Response(422, json={"error_code": "weak_password"})
        return httpx.Response(200, json={})

    c = client(fake, logged_in=False)
    body = {"type": "invite", "token_hash": "a" * 40, "new_password": "matkhauyeu"}
    r = c.post("/api/auth/set-password", json=body)
    assert r.status_code == 400 and "yếu" in r.json()["detail"] and cloud.ACCESS_COOKIE not in c.cookies
    # link khác không được dùng ké phiên đang giữ
    assert c.post("/api/auth/set-password", json={**body, "token_hash": "b" * 40}).status_code == 400
    r = c.post("/api/auth/set-password", json={**body, "new_password": "mat khau tot"})
    assert r.status_code == 200 and len(verified) == 2 and cloud.ACCESS_COOKIE in c.cookies
    assert c.post("/api/auth/set-password", json=body).status_code == 400  # link đã dùng
    assert c.post("/api/auth/set-password", json={**body, "type": "signup"}).status_code == 422


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print(f"OK  {name}")
