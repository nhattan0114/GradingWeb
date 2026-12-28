"""
Gọi Supabase (Auth + Data API) qua HTTPS bằng phiên đăng nhập của CHÍNH giáo viên.

Máy chủ chỉ giữ khoá publishable (không có khoá quản trị): mọi truy vấn đi qua RLS,
nên kể cả khi API có lỗi thì một tài khoản cũng không đọc được dữ liệu của tài khoản khác.
"""

import base64
import json
import os
from typing import Any, Dict, List, Optional, Tuple

import httpx

PAGE_SIZE = 1000  # giới hạn số dòng mặc định mỗi lần gọi của Supabase


class SupabaseError(Exception):
    def __init__(self, status: int, detail: str, code: str = ""):
        super().__init__(detail)
        self.status, self.detail, self.code = status, detail, code


def token_claims(token: Optional[str]) -> Dict[str, Any]:
    """Đọc nội dung JWT, KHÔNG kiểm chữ ký. Chỉ dùng để biết hạn/email; Supabase mới là nơi xác thực."""
    try:
        payload = token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return claims if isinstance(claims, dict) else {}
    except (AttributeError, IndexError, ValueError):
        return {}


class Supabase:
    def __init__(self, url: str, key: str, transport: Optional[httpx.BaseTransport] = None):
        self.key = key
        self.http = httpx.Client(base_url=url.rstrip("/"), timeout=20, transport=transport)

    @classmethod
    def from_env(cls) -> Optional["Supabase"]:
        url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_PUBLISHABLE_KEY")
        return cls(url, key) if url and key else None

    def _send(self, method: str, path: str, token: Optional[str] = None, **kw) -> httpx.Response:
        headers = {"apikey": self.key, **kw.pop("headers", {})}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            try:
                res = self.http.request(method, path, headers=headers, **kw)
            except httpx.RemoteProtocolError:
                # Kết nối cũ bị đóng khi hàm Vercel ngủ. Gọi lại an toàn vì mọi thao tác ghi đều lặp được.
                res = self.http.request(method, path, headers=headers, **kw)
        except httpx.HTTPError as e:
            raise SupabaseError(503, "Không kết nối được cơ sở dữ liệu. Vui lòng thử lại.") from e
        if res.is_error:
            try:
                body = res.json()
            except ValueError:
                body = {}
            code = str(body.get("error_code") or body.get("code") or "")
            print(f"[SUPABASE] {method} {path} -> {res.status_code} {code} {body.get('message') or body.get('msg') or ''}")
            raise SupabaseError(res.status_code, "Lỗi cơ sở dữ liệu", code)
        return res

    # ------------------------------------------------------------------ đăng nhập
    def sign_in(self, email: str, password: str) -> Dict[str, Any]:
        return self._send("POST", "/auth/v1/token", params={"grant_type": "password"},
                          json={"email": email, "password": password}).json()

    def refresh(self, refresh_token: str) -> Dict[str, Any]:
        return self._send("POST", "/auth/v1/token", params={"grant_type": "refresh_token"},
                          json={"refresh_token": refresh_token}).json()

    def sign_out(self, token: str) -> None:
        self._send("POST", "/auth/v1/logout", token, params={"scope": "local"})

    def set_password(self, token: str, password: str) -> None:
        self._send("PUT", "/auth/v1/user", token, json={"password": password})

    def verify_link(self, link_type: str, token_hash: str) -> Dict[str, Any]:
        """Đổi mã dùng một lần trong email (mời / quên mật khẩu) lấy phiên đăng nhập."""
        return self._send("POST", "/auth/v1/verify", json={"type": link_type, "token_hash": token_hash}).json()

    def account_request(self, action: str, body: Dict[str, Any]) -> None:
        """Gọi Edge Function account-requests (nơi duy nhất giữ khoá quản trị)."""
        self._send("POST", f"/functions/v1/account-requests/{action}", json=body)

    # ------------------------------------------------------------------ dữ liệu
    def select(self, token: str, table: str, params: List[Tuple[str, str]]) -> List[Dict[str, Any]]:
        """Đọc hết các dòng khớp điều kiện (tự lật trang). params phải có 'order' ổn định."""
        rows: List[Dict[str, Any]] = []
        while True:
            page = self._send("GET", f"/rest/v1/{table}", token,
                              params=params + [("limit", str(PAGE_SIZE)), ("offset", str(len(rows)))]).json()
            rows += page
            if len(page) < PAGE_SIZE:
                return rows

    def select_page(self, token: str, table: str, params: List[Tuple[str, str]],
                    limit: int, offset: int) -> Tuple[List[Dict[str, Any]], int]:
        """Đọc một trang, kèm tổng số dòng khớp điều kiện."""
        res = self._send("GET", f"/rest/v1/{table}", token, headers={"Prefer": "count=exact"},
                         params=params + [("limit", str(limit)), ("offset", str(offset))])
        total = res.headers.get("content-range", "").rpartition("/")[2]
        rows = res.json()
        return rows, int(total) if total.isdigit() else len(rows)

    def upsert(self, token: str, table: str, on_conflict: str, row: Dict[str, Any]) -> None:
        self._send("POST", f"/rest/v1/{table}", token, params={"on_conflict": on_conflict}, json=row,
                   headers={"Prefer": "resolution=merge-duplicates,return=minimal"})

    def update(self, token: str, table: str, params: List[Tuple[str, str]], row: Dict[str, Any]) -> int:
        """Cập nhật, trả về số dòng đã đổi."""
        return len(self._send("PATCH", f"/rest/v1/{table}", token, params=params + [("select", "id")], json=row,
                              headers={"Prefer": "return=representation"}).json())

    def delete(self, token: str, table: str, params: List[Tuple[str, str]]) -> int:
        return len(self._send("DELETE", f"/rest/v1/{table}", token, params=params + [("select", "id")],
                              headers={"Prefer": "return=representation"}).json())

    def rpc(self, token: str, name: str, args: Dict[str, Any]) -> Any:
        return self._send("POST", f"/rest/v1/rpc/{name}", token, json=args).json()
