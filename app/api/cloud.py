"""
Máy chủ cho bản web công khai (Vercel + Supabase).

Khác bản chạy trên máy (app/api/main.py):
- Đăng nhập bằng email + mật khẩu (Supabase Auth) thay cho mã PIN; mỗi giáo viên một bộ dữ liệu riêng.
- Không giữ dữ liệu trong bộ nhớ hay ổ đĩa: mọi thứ nằm trong Supabase.
- Không lưu ảnh: ảnh đã khoanh chỉ trả về cho trình duyệt ngay sau khi chấm.
- "Xoá" chỉ bỏ bài khỏi danh sách đang chấm; bài vẫn tra cứu được ở trang Lịch sử,
  và chỉ bị xoá hẳn khi giáo viên xoá tại đó.

Biến môi trường: SUPABASE_URL, SUPABASE_PUBLISHABLE_KEY, TURNSTILE_SITE_KEY (CAPTCHA, khoá công khai).
"""

import os
import time
import uuid
from datetime import date, datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple
from uuid import UUID

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.api.supabase_client import Supabase, SupabaseError, token_claims
from app.core.default_configs import GRADES, default_configs
from app.core.models import ExamConfig, StudentGradedResult
from app.core.pipeline import OMRGradingPipeline
from app.core.records import to_rows
from app.core.regrade import regrade_result

ACCESS_COOKIE, REFRESH_COOKIE, GRADE_COOKIE = "gw_at", "gw_rt", "gw_grade"
WEB_COOKIE = "gw_web"  # không bí mật: báo cho session-guard.js biết đây là phiên của bản web
GRADE_MAX_AGE = 30 * 24 * 3600
LOGIN_PAGE = "/cloud-login.html"
PUBLIC_PATHS = {
    LOGIN_PAGE, "/request-account.html", "/forgot-password.html", "/set-password.html",
    "/cloud.css", "/public-form.js", "/favicon.ico",
    "/api/auth/login", "/api/auth/logout", "/api/auth/public-config",
    "/api/auth/request-account", "/api/auth/forgot-password", "/api/auth/set-password",
}
SETUP_COOKIE, SETUP_PATH = "gw_setup", "/api/auth/set-password"
INVALID_CODES = ("INVALID", "SAI_MA_DE")
HISTORY_PAGE = 50

# Các cột cho danh sách: bỏ toạ độ/đáp án thô cho nhẹ (chi tiết từng câu tải riêng khi mở bài)
LIST_COLUMNS = (
    "id,grade_level,file_name,student_sbd,detected_sbd,exam_code,detected_exam_code,"
    "score_part1,score_part2,score_part3,total_score,max_possible_score,status,"
    "correct_count,wrong_count,blank_count,incorrect_summary,flagged_issues,graded_at,removed_at,"
    "marker_detector:raw_answers->marker_detector,suggested_code:raw_answers->suggested_code"
)
BATCH_COLUMNS = "id,grade_level,subject_name,exam_name,academic_year,school_name,label,graded_on"

app = FastAPI(title="Chấm Thi Trắc Nghiệm THPT (web)", docs_url=None, redoc_url=None, openapi_url=None)
app.state.supabase = Supabase.from_env()

# =============================================================================
# PHIÊN ĐĂNG NHẬP
# =============================================================================
def _set_session(resp, session: Dict[str, Any]) -> None:
    # Không đặt max_age: cookie mất khi đóng trình duyệt. Đóng hết tab thì session-guard.js đăng xuất.
    opts = dict(httponly=True, samesite="lax", secure=bool(os.environ.get("VERCEL")))
    resp.set_cookie(ACCESS_COOKIE, session["access_token"], **opts)
    resp.set_cookie(REFRESH_COOKIE, session["refresh_token"], **opts)
    resp.set_cookie(WEB_COOKIE, "1", **{**opts, "httponly": False})


def _clear_session(resp) -> None:
    resp.delete_cookie(ACCESS_COOKIE)
    resp.delete_cookie(REFRESH_COOKIE)
    resp.delete_cookie(WEB_COOKIE)


def _login_required(request: Request):
    if request.url.path.startswith("/api/"):
        resp = JSONResponse({"detail": "Phiên đăng nhập đã hết hạn"}, 401, headers={"X-Login-Url": LOGIN_PAGE})
    else:
        resp = RedirectResponse(LOGIN_PAGE, 303)
    _clear_session(resp)
    return resp


@app.exception_handler(SupabaseError)
async def supabase_error(request: Request, exc: SupabaseError):
    if exc.status == 401:
        return _login_required(request)
    if exc.code == "P0002":
        return JSONResponse({"detail": "Không tìm thấy bài thi"}, 404)
    return JSONResponse({"detail": exc.detail}, 503 if exc.status == 503 else 502)


@app.middleware("http")
async def require_login(request: Request, call_next):
    """
    Chặn người chưa đăng nhập và tự gia hạn phiên. Chữ ký của token do Supabase kiểm tra ở mỗi truy vấn,
    nên mọi API đọc/ghi hay chấm bài đều phải gọi Supabase trước khi làm việc.
    """
    if app.state.supabase is None:
        return JSONResponse({"detail": "Máy chủ chưa cấu hình SUPABASE_URL / SUPABASE_PUBLISHABLE_KEY"}, 503)
    path, new_session = request.url.path, None
    if path not in PUBLIC_PATHS and not path.startswith("/vendor/"):
        token = request.cookies.get(ACCESS_COOKIE)
        if token_claims(token).get("exp", 0) < time.time() + 60:
            refresh_token = request.cookies.get(REFRESH_COOKIE)
            if not refresh_token:
                return _login_required(request)
            try:
                new_session = await run_in_threadpool(app.state.supabase.refresh, refresh_token)
            except SupabaseError as e:
                if e.status in (400, 401, 403):
                    return _login_required(request)
                return JSONResponse({"detail": e.detail}, 503)
            token = new_session["access_token"]
        request.state.token = token
    response = await call_next(request)
    already_set = any(c.startswith(ACCESS_COOKIE + "=") for c in response.headers.getlist("set-cookie"))
    if new_session and not already_set:  # đăng nhập lại / đăng xuất đã tự đặt cookie thì giữ nguyên
        _set_session(response, new_session)
    if not path.startswith("/vendor/"):
        response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    return response


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=200)


class ChangePassword(BaseModel):
    current_password: str = Field(max_length=200)
    new_password: str = Field(min_length=8, max_length=72)


@app.post("/api/auth/login")
def login(body: Login):
    try:
        session = app.state.supabase.sign_in(body.email.strip(), body.password)
    except SupabaseError as e:
        if e.status == 429:
            return JSONResponse({"detail": "Thử quá nhiều lần. Vui lòng đợi vài phút."}, 429)
        if e.status >= 500:  # Supabase đang tạm dừng hoặc gặp sự cố, không phải sai mật khẩu
            raise SupabaseError(503, "Không kết nối được cơ sở dữ liệu. Nếu lỗi kéo dài, hãy báo người quản trị.")
        return JSONResponse({"detail": "Email hoặc mật khẩu không đúng."}, 401)
    resp = JSONResponse({"status": "success"})
    _set_session(resp, session)
    return resp


@app.post("/api/auth/logout")
def logout(request: Request):
    token = request.cookies.get(ACCESS_COOKIE)
    if token:
        try:
            app.state.supabase.sign_out(token)
        except SupabaseError:
            pass  # phiên đã hết hạn: chỉ cần xoá cookie
    resp = JSONResponse({"status": "success"})
    _clear_session(resp)
    return resp


@app.post("/api/auth/change-password")
def change_password(body: ChangePassword, request: Request):
    email = token_claims(request.state.token).get("email", "")
    try:
        session = app.state.supabase.sign_in(email, body.current_password)
    except SupabaseError as e:
        if e.status in (429, 503):
            raise HTTPException(e.status, "Chưa đổi được mật khẩu, vui lòng thử lại sau vài phút.")
        raise HTTPException(400, "Mật khẩu hiện tại không đúng.")
    try:
        app.state.supabase.set_password(session["access_token"], body.new_password)
    except SupabaseError as e:
        if e.code in ("weak_password", "same_password"):
            raise HTTPException(400, "Mật khẩu mới quá yếu hoặc trùng mật khẩu cũ.")
        raise
    resp = JSONResponse({"status": "success"})
    _set_session(resp, session)
    return resp


# =============================================================================
# YÊU CẦU TÀI KHOẢN, QUÊN MẬT KHẨU, ĐẶT MẬT KHẨU TỪ LINK TRONG EMAIL
# =============================================================================
class AccountRequest(BaseModel):
    full_name: str = Field(min_length=1, max_length=100)
    school: str = Field(min_length=1, max_length=150)
    email: str = Field(min_length=3, max_length=254)
    phone: str = Field(default="", max_length=30)
    message: str = Field(default="", max_length=500)
    captcha: str = Field(max_length=2048)


class ForgotPassword(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    captcha: str = Field(max_length=2048)


class SetPassword(BaseModel):
    type: Literal["invite", "recovery"]
    token_hash: str = Field(min_length=10, max_length=200, pattern=r"^[A-Za-z0-9_-]+$")
    new_password: str = Field(min_length=8, max_length=72)


PUBLIC_FORM_ERRORS = {
    "invalid_input": (400, "Thông tin chưa hợp lệ. Vui lòng kiểm tra lại, nhất là email."),
    "captcha_failed": (400, "Chưa xác minh được bạn không phải robot. Vui lòng thử lại."),
    "too_many": (429, "Đang có quá nhiều yêu cầu. Vui lòng thử lại sau một giờ."),
}


def _public_form(action: str, body: BaseModel):
    try:
        app.state.supabase.account_request(action, body.model_dump())
    except SupabaseError as e:
        status, detail = PUBLIC_FORM_ERRORS.get(e.code, (503, "Chưa gửi được yêu cầu. Vui lòng thử lại sau."))
        raise HTTPException(status, detail)
    return {"status": "success"}


@app.get("/api/auth/public-config")
def public_config():
    return {"turnstile_site_key": os.environ.get("TURNSTILE_SITE_KEY", "")}


@app.post("/api/auth/request-account")
def request_account(body: AccountRequest):
    return _public_form("request", body)


@app.post("/api/auth/forgot-password")
def forgot_password(body: ForgotPassword):
    return _public_form("forgot", body)


@app.post(SETUP_PATH)
def set_password_from_link(body: SetPassword, request: Request):
    """
    Link trong email chỉ đổi được một lần. Nếu đổi xong mà mật khẩu bị từ chối (quá yếu), giữ phiên vừa nhận
    trong cookie ngắn hạn gắn với đúng link đó, để người dùng nhập lại mà không phải xin link mới.
    """
    link, _, saved = request.cookies.get(SETUP_COOKIE, "").partition("|")
    if saved and link == body.token_hash:
        access, _, refresh_token = saved.partition("|")
        session = {"access_token": access, "refresh_token": refresh_token}
    else:
        try:
            session = app.state.supabase.verify_link(body.type, body.token_hash)
        except SupabaseError as e:
            if e.status == 429 or e.status >= 500:
                raise HTTPException(503, "Chưa kết nối được máy chủ. Vui lòng thử lại sau vài phút.")
            raise HTTPException(400, "Liên kết đã hết hạn hoặc đã được dùng. Hãy bấm “Quên mật khẩu” để nhận liên kết mới.")
    try:
        app.state.supabase.set_password(session["access_token"], body.new_password)
    except SupabaseError as e:
        if e.code == "weak_password":
            status, detail = 400, "Mật khẩu quá yếu. Vui lòng chọn mật khẩu khác."
        elif e.code == "same_password":
            status, detail = 400, "Mật khẩu mới trùng mật khẩu cũ. Vui lòng chọn mật khẩu khác."
        else:
            status, detail = 503, "Chưa đặt được mật khẩu. Vui lòng thử lại."
        resp = JSONResponse({"detail": detail}, status)
        resp.set_cookie(SETUP_COOKIE, f"{body.token_hash}|{session['access_token']}|{session['refresh_token']}",
                        max_age=600, path=SETUP_PATH, httponly=True, samesite="strict",
                        secure=bool(os.environ.get("VERCEL")))
        return resp
    resp = JSONResponse({"status": "success"})
    resp.delete_cookie(SETUP_COOKIE, path=SETUP_PATH)
    _set_session(resp, session)
    return resp


# =============================================================================
# TIỆN ÍCH
# =============================================================================
def _grade(value: Optional[str], request: Optional[Request] = None) -> str:
    g = (value or "").strip()
    if not g and request is not None:
        index = request.cookies.get(GRADE_COOKIE, "")
        g = index if index in ("10", "11", "12") else "10"
    if g in ("10", "11", "12"):
        g = f"Khối {g}"
    if g not in GRADES:
        raise HTTPException(400, f"Khối không hợp lệ: {g}")
    return g


def _in_list(values) -> str:
    """Danh sách cho toán tử in.(...) của Supabase, có thoát ký tự đặc biệt."""
    quoted = (str(v).replace("\\", "\\\\").replace('"', '\\"') for v in values)
    return "(" + ",".join(f'"{v}"' for v in quoted) + ")"


def _load_config(token: str, grade: str) -> ExamConfig:
    rows = app.state.supabase.select(
        token, "exam_configs", [("select", "config"), ("grade_level", f"eq.{grade}"), ("order", "grade_level")])
    return ExamConfig(**rows[0]["config"]) if rows else default_configs()[grade]


def _save_config(token: str, grade: str, config: ExamConfig) -> None:
    app.state.supabase.upsert(token, "exam_configs", "owner_id,grade_level", {
        "grade_level": grade, "config": config.model_dump(),
        "updated_at": datetime.now(timezone.utc).isoformat(),
    })


def _list_item(row: Dict[str, Any]) -> Dict[str, Any]:
    """Dòng database -> dạng giao diện đang dùng."""
    item = dict(row)
    item["raw_answers"] = {
        "marker_detector": item.pop("marker_detector", None),
        "suggested_code": item.pop("suggested_code", None),
    }
    return item


def _load_detail(token: str, sheet_id: UUID) -> Dict[str, Any]:
    rows = app.state.supabase.select(token, "graded_sheets", [
        ("select", f"*,sheet_answers(*),grading_batches({BATCH_COLUMNS})"),
        ("id", f"eq.{sheet_id}"), ("order", "id"),
        ("sheet_answers.order", "part,question_num"),
    ])
    if not rows:
        raise HTTPException(404, "Không tìm thấy bài thi")
    row = rows[0]
    row["detailed_results"] = [
        {**a, "question_num": str(a["question_num"])} for a in row.pop("sheet_answers")
    ]
    row["batch"] = row.pop("grading_batches")
    return row


def _save_result(token: str, r: StudentGradedResult, batch: Optional[Dict[str, Any]] = None) -> None:
    sheet, answers = to_rows(r)
    app.state.supabase.rpc(token, "save_graded_sheet",
                           {"p_sheet": sheet, "p_answers": answers, "p_batch": batch})


# =============================================================================
# CẤU HÌNH ĐỀ THI
# =============================================================================
@app.get("/api/grades")
def get_grades(request: Request):
    return {
        "grades": GRADES, "current_grade": _grade(None, request),
        "cloud": True, "email": token_claims(request.state.token).get("email", ""),
    }


@app.post("/api/grades/select")
def select_grade(request: Request, grade: str = Form(...)):
    g = _grade(grade)
    resp_body = {"status": "success", "current_grade": g,
                 "config": _load_config(request.state.token, g).model_dump()}
    resp = JSONResponse(resp_body)
    resp.set_cookie(GRADE_COOKIE, g.split()[-1], max_age=GRADE_MAX_AGE, samesite="lax", httponly=True)
    return resp


@app.get("/api/config")
def get_config(request: Request, grade: Optional[str] = Query(None)):
    return _load_config(request.state.token, _grade(grade, request))


@app.post("/api/config")
def update_config(request: Request, config: ExamConfig, grade: Optional[str] = Query(None)):
    g = _grade(grade or config.grade_level)
    config.grade_level = g
    _save_config(request.state.token, g, config)
    return {"status": "success", "message": f"Đã cập nhật cấu hình đề thi cho {g}", "grade": g}


@app.post("/api/config/rename-code")
def rename_exam_code(request: Request, old_code: str = Form(...), new_code: str = Form(...),
                     grade: Optional[str] = Form(None)):
    g = _grade(grade, request)
    old_c, new_c = old_code.strip(), new_code.strip()
    if not old_c or not new_c:
        raise HTTPException(400, "Mã đề không được để trống")
    cfg = _load_config(request.state.token, g)
    if old_c not in cfg.keys:
        raise HTTPException(404, f"Không tìm thấy Mã đề {old_c} trong {g}")
    if new_c in cfg.keys and new_c != old_c:
        raise HTTPException(400, f"Mã đề {new_c} đã tồn tại trong {g}")
    key = cfg.keys.pop(old_c)
    key.exam_code = new_c
    cfg.keys[new_c] = key
    count = app.state.supabase.rpc(request.state.token, "rename_exam_code", {
        "p_grade": g, "p_old": old_c, "p_new": new_c, "p_config": cfg.model_dump()})
    return {"status": "success", "message": f"Đã đổi Mã đề {old_c} thành {new_c} thành công",
            "old_code": old_c, "new_code": new_c, "updated_records": count, "config": cfg}


@app.delete("/api/config/keys/{exam_code}")
def delete_exam_code(request: Request, exam_code: str, grade: Optional[str] = Query(None)):
    g, code = _grade(grade, request), exam_code.strip()
    cfg = _load_config(request.state.token, g)
    if code not in cfg.keys:
        raise HTTPException(404, f"Không tìm thấy Mã đề {code} trong {g}")
    if len(cfg.keys) <= 1:
        raise HTTPException(400, "Mỗi khối phải giữ lại ít nhất 1 mã đề đáp án")
    del cfg.keys[code]
    _save_config(request.state.token, g, cfg)
    return {"status": "success", "message": f"Đã xóa Mã đề {code} khỏi {g}", "deleted_code": code, "config": cfg}


# =============================================================================
# CHẤM BÀI
# =============================================================================
@app.post("/api/grade/upload")
def upload_and_grade(request: Request, files: List[UploadFile] = File(...),
                     force_exam_code: Optional[str] = Form(None), grade: Optional[str] = Form(None),
                     batch_label: str = Form("", max_length=120)):
    token = request.state.token
    cfg = _load_config(token, _grade(grade, request))  # gọi Supabase trước: token giả bị chặn tại đây
    batch = {
        "grade_level": cfg.grade_level, "subject_name": cfg.subject_name, "exam_name": cfg.exam_name,
        "academic_year": cfg.academic_year, "school_name": cfg.school_name,
        "label": batch_label.strip(), "config_snapshot": cfg.model_dump(),
    }
    # Bộ đọc phiếu giữ mức hiệu chuẩn của ảnh đang chấm: không dùng chung giữa các lượt chấm song song
    pipeline = OMRGradingPipeline()
    results = []
    for f in files:
        sheet_id = str(uuid.uuid4())
        name = (f.filename or "anh.jpg")[:255]
        try:
            res, _ = pipeline.process_image_bytes(f.file.read(), name, cfg, sheet_id, force_exam_code)
            res.grade_level = cfg.grade_level
        except Exception as e:
            print(f"[CHẤM BÀI] Lỗi xử lý ảnh: {type(e).__name__}: {e}")
            res = StudentGradedResult(id=sheet_id, file_name=name, grade_level=cfg.grade_level,
                                      flagged_issues=["Lỗi xử lý ảnh: không đọc được ảnh này"])
        _save_result(token, res, batch)
        res.name_thumb = res.class_thumb = res.sbd_thumb = None
        results.append(res)
    return {"status": "success", "processed_count": len(results), "results": results}


@app.get("/api/results")
def get_results(request: Request, exam_code: Optional[str] = None, grade: Optional[str] = None):
    g = _grade(grade, request)
    params = [("select", LIST_COLUMNS), ("grade_level", f"eq.{g}"), ("removed_at", "is.null"),
              ("order", "graded_at,id")]
    params += _code_filter(request.state.token, g, exam_code)
    return [_list_item(r) for r in app.state.supabase.select(request.state.token, "graded_sheets", params)]


def _code_filter(token: str, grade: str, exam_code: Optional[str]) -> List[Tuple[str, str]]:
    code = (exam_code or "").strip()
    if not code or code == "ALL":
        return []
    if code in INVALID_CODES:
        return [("exam_code", f"not.in.{_in_list(_load_config(token, grade).keys)}")]
    return [("exam_code", f"eq.{code}")]


@app.get("/api/results/{result_id}")
def get_result(request: Request, result_id: UUID):
    return _load_detail(request.state.token, result_id)


class UpdateStudentInfo(BaseModel):
    student_sbd: Optional[str] = Field(None, max_length=50)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _update_sheet(token: str, sheet_id: UUID, values: Dict[str, Any]) -> None:
    if not app.state.supabase.update(token, "graded_sheets", [("id", f"eq.{sheet_id}")],
                                     {**values, "updated_at": _now()}):
        raise HTTPException(404, "Không tìm thấy bài thi")


@app.put("/api/results/{result_id}")
def update_student_info(request: Request, result_id: UUID, info: UpdateStudentInfo):
    if info.student_sbd is not None:
        _update_sheet(request.state.token, result_id, {"student_sbd": info.student_sbd.strip()})
    return {"status": "success"}


@app.delete("/api/results/{result_id}")
def remove_result(request: Request, result_id: UUID):
    _update_sheet(request.state.token, result_id, {"removed_at": _now()})
    return {"status": "success", "message": "Đã bỏ bài thi khỏi danh sách"}


@app.post("/api/results/{result_id}/regrade")
def regrade(request: Request, result_id: UUID, new_exam_code: str = Form(...), grade: Optional[str] = Form(None)):
    token, code = request.state.token, new_exam_code.strip()
    current = StudentGradedResult(**_load_detail(token, result_id))
    g = _grade(grade or current.grade_level)
    cfg = _load_config(token, g)
    if code not in cfg.keys:
        raise HTTPException(400, f"Mã đề {code} chưa được cấu hình đáp án trong {g}.")
    if "invalid" not in current.raw_answers:  # chỉ có khi phiếu đã được đọc thành công
        raise HTTPException(400, "Bài này chưa đọc được phiếu, vui lòng chụp lại ảnh.")
    regraded = regrade_result(current, code, cfg, g)
    _save_result(token, regraded)
    return {"status": "success", "result": regraded}


@app.post("/api/grade/clear")
def clear_results(request: Request, grade: Optional[str] = Query(None), exam_code: Optional[str] = Query(None)):
    params = [("removed_at", "is.null")]
    if grade:
        params.append(("grade_level", f"eq.{_grade(grade)}"))
    params += _code_filter(request.state.token, _grade(grade, request), exam_code)
    count = app.state.supabase.update(request.state.token, "graded_sheets", params, {"removed_at": _now()})
    return {"status": "success", "deleted_count": count,
            "message": f"Đã bỏ {count} bài thi khỏi danh sách. Vẫn xem lại được ở Lịch sử."}


# =============================================================================
# LỊCH SỬ / TRA CỨU
# =============================================================================
@app.get("/api/history/batches")
def history_batches(request: Request):
    rows = app.state.supabase.select(request.state.token, "grading_batches", [
        ("select", f"{BATCH_COLUMNS},graded_sheets(count)"), ("order", "graded_on.desc,created_at.desc,id")])
    for r in rows:
        counts = r.pop("graded_sheets")
        r["sheet_count"] = counts[0]["count"] if counts else 0
    return rows


@app.get("/api/history/sheets")
def history_sheets(request: Request, sbd: str = Query("", max_length=50), batch_id: Optional[UUID] = None,
                   exam_code: str = Query("", max_length=20), date_from: Optional[date] = None,
                   date_to: Optional[date] = None, offset: int = Query(0, ge=0)):
    params = [("select", f"{LIST_COLUMNS},grading_batches!inner({BATCH_COLUMNS})"), ("order", "graded_at.desc,id")]
    digits = "".join(c for c in sbd if c.isalnum())
    if digits:
        params.append(("student_sbd", f"ilike.*{digits}*"))
    if batch_id:
        params.append(("batch_id", f"eq.{batch_id}"))
    if exam_code.strip():
        params.append(("exam_code", f"eq.{exam_code.strip()}"))
    if date_from:
        params.append(("grading_batches.graded_on", f"gte.{date_from}"))
    if date_to:
        params.append(("grading_batches.graded_on", f"lte.{date_to}"))
    rows, total = app.state.supabase.select_page(request.state.token, "graded_sheets", params, HISTORY_PAGE, offset)
    items = []
    for r in rows:
        batch = r.pop("grading_batches")
        items.append({**_list_item(r), "batch": batch})
    return {"items": items, "total": total, "page_size": HISTORY_PAGE}


@app.post("/api/history/sheets/{sheet_id}/restore")
def restore_sheet(request: Request, sheet_id: UUID):
    _update_sheet(request.state.token, sheet_id, {"removed_at": None})
    return {"status": "success"}


@app.delete("/api/history/sheets/{sheet_id}")
def delete_sheet_forever(request: Request, sheet_id: UUID):
    if not app.state.supabase.delete(request.state.token, "graded_sheets", [("id", f"eq.{sheet_id}")]):
        raise HTTPException(404, "Không tìm thấy bài thi")
    return {"status": "success"}


@app.delete("/api/history/batches/{batch_id}")
def delete_batch_forever(request: Request, batch_id: UUID):
    if not app.state.supabase.delete(request.state.token, "grading_batches", [("id", f"eq.{batch_id}")]):
        raise HTTPException(404, "Không tìm thấy đợt chấm")
    return {"status": "success"}


STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
