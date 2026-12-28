# 🎯 GradingWeb — Hệ Thống Chấm Thi Trắc Nghiệm Chuẩn QM 2025

[![Python Version](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.100%2B-009688.svg)](https://fastapi.tiangolo.com/)
[![OpenCV](https://img.shields.io/badge/OpenCV-Computer%20Vision-green.svg)](https://opencv.org/)
[![License](https://img.shields.io/badge/License-MIT-lightgrey.svg)](LICENSE)

Hệ thống web tự động chấm điểm bài thi trắc nghiệm theo **mẫu phiếu QM 2025** mới nhất của Bộ Giáo dục & Đào tạo. Ứng dụng dùng thị giác máy tính (**OpenCV**) để tự động căn chỉnh góc chụp, nhận dạng Số báo danh, Mã đề thi và chấm điểm chính xác 3 phần thi.

---

## 🚀 Tính năng nổi bật

- **Hỗ trợ đầy đủ 3 phần thi QM 2025:**
  - **Phần I (Nhiều lựa chọn):** 40 câu trắc nghiệm 4 đáp án (A, B, C, D).
  - **Phần II (Đúng/Sai):** 8 câu hỏi với 4 ý a, b, c, d mỗi câu; tính điểm phi tuyến tính chuẩn Bộ GD&ĐT (đúng 1 ý: 0.1đ; 2 ý: 0.25đ; 3 ý: 0.5đ; 4 ý: 1.0đ).
  - **Phần III (Trả lời ngắn):** 6 câu hỏi điền số, hỗ trợ số nguyên, số thập phân và dấu âm/dương.
- **Tự động căn chỉnh & khử nghiêng:** Khớp toàn bộ lưới **31 ô vuông định vị** của phiếu cùng lúc (không chỉ 4 góc), nên không thể bắt nhầm một ô đơn lẻ và vẫn định vị được khi một góc bị cắt; sau đó nắn phối cảnh và bù cong vênh giấy. Ảnh nắn không đạt kiểm định sẽ bị từ chối thay vì chấm sai.
- **Tự xoay ảnh chụp sai chiều** (90° / 180° / 270°) và **chặn ảnh độ phân giải quá thấp** (ảnh nén nhỏ qua tin nhắn), cảnh báo khi ảnh gần ngưỡng.
- **Chống bóng đổ & bút màu:** làm phẳng độ sáng nền giấy, bỏ qua nét bút đỏ/xanh của giáo viên; nhận biết vết tẩy, tô đúp (0 điểm và gắn cờ).
- **Nhận diện thông tin thí sinh:** Tự động đọc vùng tô **Số báo danh** (6 chữ số) và **Mã đề thi** (3 chữ số).
- **Quản lý đáp án đa năng:**
  - Cấu hình đáp án theo từng khối lớp (Khối 10, Khối 11, Khối 12).
  - Hỗ trợ nhiều mã đề trong cùng một kỳ thi.
  - Gom các bài thi bị tô nhầm mã đề vào mục riêng, cho phép giáo viên sửa mã đề và chấm lại (*Regrade*) tức thì.
- **Giao diện Web trực quan (Single Page App):**
  - Tải lên một hoặc nhiều ảnh cùng lúc (batch processing).
  - Hiển thị ảnh sau chấm với lớp phủ (*overlay*) đánh dấu rõ các câu Đúng (xanh), Sai (đỏ) và câu không làm.
  - Hỗ trợ thiết bị di động truy cập trực tiếp qua cùng mạng WiFi/LAN.
- **Xuất báo cáo điểm:** Xuất toàn bộ kết quả chấm điểm ra file **Excel (.xlsx)** đa sheet chuyên nghiệp.

---

## 🛠️ Công nghệ sử dụng

| Thành phần | Công nghệ / Thư viện |
|------------|-----------------------|
| **Backend** | Python 3.10+, FastAPI, Uvicorn, Pydantic |
| **Computer Vision / AI** | OpenCV, NumPy |
| **Frontend** | HTML5, Modern CSS, Vanilla JavaScript (ES6) |
| **Báo cáo & Dữ liệu** | OpenPyXL, JSON Persistence |

---

## 📁 Cấu trúc thư mục

```text
GradingWeb/
├── app/
│   ├── api/
│   │   ├── main.py                  # API bản chạy trên máy / desktop (mã PIN, lưu file)
│   │   ├── cloud.py                 # API bản web (đăng nhập, lưu Supabase)
│   │   └── supabase_client.py       # Gọi Supabase Auth và Data API
│   ├── core/
│   │   ├── annotator.py             # Vẽ overlay kết quả lên ảnh bài thi
│   │   ├── bubble_analyzer.py       # Phân tích độ đậm vùng tô ô tròn
│   │   ├── grid_locator.py          # Định vị phiếu bằng khớp lưới 31 mốc
│   │   ├── models.py                # Pydantic models & data classes
│   │   ├── pipeline.py              # Luồng xử lý OMR hoàn chỉnh
│   │   ├── preprocessor.py          # Tiền xử lý ảnh & nắn góc phẳng
│   │   ├── records.py               # Phân loại lỗi từng câu để lưu database
│   │   ├── scorer.py                # Logic chấm điểm theo quy chế QM 2025
│   │   └── template_qm2025.py       # Tọa độ hình học chuẩn mẫu QM 2025
│   ├── data/
│   │   ├── config.json              # File cấu hình đáp án
│   │   └── results.json             # Lưu trữ lịch sử kết quả chấm
│   └── static/
│       ├── index.html               # Giao diện người dùng web
│       └── app.js                   # Logic xử lý giao diện phía client
├── supabase/migrations/             # Cấu trúc database
├── vercel.json, pyproject.toml      # Cấu hình deploy bản web
├── samples/                         # Ảnh bài thi mẫu thực tế kiểm thử
├── tools/phone_access.ps1           # Kiểm tra / mở cổng 8000 cho điện thoại (setup_env, run_web gọi)
├── requirements.txt                 # Danh sách thư viện phụ thuộc
├── run_server.py                    # Script chạy FastAPI server
├── run_web.bat                      # Phím tắt chạy nhanh trên Windows
└── README.md                        # Tài liệu hướng dẫn dự án
```

---

## 💻 Hướng dẫn cài đặt & Khởi chạy

### 1. Yêu cầu hệ thống
- Hệ điều hành: Windows, macOS hoặc Linux.
- Python: phiên bản **3.10** đến **3.14**.
- **Trên Windows không cần cài sẵn Python:** `run_web.bat` / `setup_env.bat` tự cài Python 3.12 nếu máy chưa có (cần Internet, không cần quyền Admin).
- Nếu tự cài Python trên Windows, nhớ tích chọn **"Add python.exe to PATH"**.

### 2. Tải mã nguồn về máy
```bash
git clone https://github.com/nhattan0114/GradingWeb.git
cd GradingWeb
```
Máy không có Git: trên trang GitHub của dự án bấm **Code → Download ZIP**, rồi giải nén ra một thư mục (ví dụ `D:\GradingWeb`).

---

### 🌟 Cách 1: Khởi chạy 1-Click tự động hoàn toàn (Khuyên dùng cho Windows)

> **Không cần cài đặt thủ công, không cần gõ lệnh dòng lệnh phức tạp!**

1. Nhấp đúp chuột vào file **`run_web.bat`** trong thư mục dự án.
2. Lần chạy đầu trên máy mới (khoảng 2 - 5 phút, cần Internet), script tự động:
   - ✅ Tìm Python 3.10 - 3.14; **nếu chưa có thì tự cài Python 3.12** (qua `winget`, hoặc tải bộ cài từ python.org nếu máy không có `winget`).
   - ✅ Tạo môi trường ảo `venv`; nếu `venv` bị hỏng (ví dụ chép cả thư mục từ máy khác) thì tự xoá và tạo lại.
   - ✅ Cài đủ thư viện trong `requirements.txt` và kiểm tra lại.
3. Các lần sau chỉ mất vài giây: giải phóng cổng `8000` nếu bản cũ còn chạy, khởi động máy chủ và tự mở trình duyệt tới `http://localhost:8000`.

*(Chỉ muốn cài sẵn môi trường mà chưa chạy máy chủ: nhấp đúp **`setup_env.bat`**. Không muốn tự mở trình duyệt: đặt biến môi trường `NO_BROWSER=1`.)*

> Nếu Python vừa được tự cài mà script vẫn báo không tìm thấy, hãy khởi động lại máy rồi chạy lại `run_web.bat`.

---

### 💻 Cách 2: Cài đặt và khởi chạy thủ công (Dành cho macOS / Linux hoặc Lập trình viên)

#### Bước 1: Khởi tạo và kích hoạt môi trường ảo
```bash
# Tạo môi trường ảo venv
python -m venv venv

# Kích hoạt môi trường ảo:
# Trên Windows (Command Prompt):
venv\Scripts\activate.bat
# Trên Windows (PowerShell):
venv\Scripts\Activate.ps1
# Trên macOS / Linux:
source venv/bin/activate
```

#### Bước 2: Cài đặt các thư viện cần thiết
```bash
pip install -r requirements.txt
```

#### Bước 3: Khởi chạy máy chủ
```bash
python run_server.py
```

#### Kiểm thử
```bash
pip install -r requirements-dev.txt                # thư viện riêng cho test (một lần)
python tests/test_scoring_rules.py                 # quy chế chấm điểm
python tests/test_phone_access.py                  # đăng nhập PIN cho điện thoại
python tests/test_cloud_api.py                     # bản web: đăng nhập, lưu bài (Supabase giả lập)
python tests/regression/run_regression.py          # hồi quy trên bộ ảnh thật (cần thư mục ảnh D:/Ktra_GK)
```

---

### 🌐 Truy cập ứng dụng
- **Trên máy tính:** mở [http://localhost:8000](http://localhost:8000) (`run_web.bat` tự mở). Máy tính chạy hệ thống không cần mã PIN.

### 📱 Dùng trên điện thoại
Máy tính vẫn là nơi chấm bài; điện thoại chỉ cần trình duyệt.
1. Điện thoại kết nối **cùng mạng WiFi** với máy tính. Ở trường không có WiFi tốt: bật **hotspot trên điện thoại** và cho máy tính kết nối vào (không cần Internet).
2. Trên máy tính bấm nút **"Điện thoại"** ở góc trên → quét **mã QR** bằng camera điện thoại.
3. Nhập **mã PIN 6 số** hiển thị cạnh mã QR (cũng in trong cửa sổ đen khi khởi động).
4. Bấm **"Chụp phiếu"** để chụp bằng camera sau, hoặc **"Chọn ảnh có sẵn"**. Chụp ngang hay dọc đều được.

- Mã PIN lưu trong `app/data/access.json` (không đưa lên git). Bấm **"Đổi PIN"** để đăng xuất mọi điện thoại.
- Nhập sai PIN 5 lần sẽ bị khoá tạm (60 giây, tăng dần).
- Không nên chạy trên WiFi chung mà học sinh cũng dùng; hotspot riêng là an toàn nhất.

**Cho phép điện thoại truy cập (mỗi máy tính làm một lần):**
1. **Mở cổng 8000:** khi chạy `setup_env.bat`, chọn **C** ở câu hỏi "Mở cổng 8000 cho điện thoại?" rồi bấm **Có** ở hộp thoại quyền quản trị. Quy tắc chỉ mở cổng 8000 và chỉ cho mạng **Riêng tư**; mạng Công cộng vẫn bị chặn. Muốn bật sau thì chạy lại `setup_env.bat`.
2. **Đặt mạng là Riêng tư (làm tay, một lần cho mỗi mạng):** *Cài đặt → Mạng & Internet → Wi-Fi → (tên mạng) → Loại hồ sơ mạng → Riêng tư.* Script **không tự làm** bước này: chỉ nên đặt Riêng tư cho **hotspot hoặc WiFi riêng** của giáo viên, **không** đặt cho WiFi chung của trường (học sinh cùng mạng sẽ thấy máy tính). Mỗi lần khởi động, `run_web.bat` sẽ nhắc nếu mạng đang là Công cộng.

Lệnh tương đương (PowerShell quyền Admin) nếu muốn làm tay:
```powershell
New-NetFirewallRule -DisplayName "GradingWeb port 8000" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
```

---

## ☁️ Bản web (Vercel + Supabase)

Dùng được ở mọi nơi có mạng, đăng nhập bằng email và mật khẩu. Bản chạy trên máy và bản desktop vẫn hoạt động độc lập như cũ, hai bên không tự đồng bộ dữ liệu.

- **Mỗi giáo viên một bộ dữ liệu riêng** (đáp án, đợt chấm, bài làm). Database tự chặn truy cập chéo bằng Row Level Security.
- **Đóng hết các tab là phải đăng nhập lại.** Mở thêm tab khi còn tab khác đang mở thì không cần.
- **Không lưu ảnh bài làm.** Ảnh đã khoanh chỉ xem được ngay sau khi chấm, đến khi tải lại trang.
- **Xoá bài** ở trang chấm chỉ bỏ khỏi danh sách; muốn xoá hẳn thì vào **Lịch sử**.

**Dữ liệu được lưu:**

| Bảng | Nội dung |
| --- | --- |
| `exam_configs` | Đáp án và thang điểm đang dùng của từng khối |
| `grading_batches` | Đợt chấm: môn, kỳ thi, năm học, tên đợt, ngày chấm, đáp án lúc chấm |
| `graded_sheets` | Mỗi bài: SBD, mã đề (máy đọc và sau khi sửa), điểm từng phần, số câu đúng, sai, bỏ trống |
| `sheet_answers` | Từng câu: bài làm, đáp án, điểm, loại lỗi và mô tả lỗi |
| `v_cau_sai` | View gộp mọi câu sai kèm SBD và đợt chấm, tiện xem trong Supabase |

**Thêm giáo viên:** người dùng bấm **Yêu cầu tài khoản** ở trang đăng nhập, quản trị viên bấm **Duyệt** trong Telegram, hệ thống tự tạo tài khoản và gửi email mời để người dùng tự đặt mật khẩu. Cài đặt một lần theo mục *Duyệt tài khoản qua Telegram* bên dưới. Vẫn có thể thêm tay: Supabase → *Authentication → Users → Add user*. Phải tắt *Allow new users to sign up* trong *Authentication → Sign In / Providers*.

**Deploy lại sau khi sửa code:** `npx vercel deploy --prod`. File `.vercelignore` giữ `app/data` và `samples` (dữ liệu học sinh) không bị đưa lên.

**Biến môi trường trên Vercel:** `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY`, `TURNSTILE_SITE_KEY`. Không thêm khoá quản trị (`service_role` / `sb_secret_...`): khoá này chỉ dùng trong Edge Function của Supabase.

### Duyệt tài khoản qua Telegram (cài một lần)

Các giá trị ghi *(bí mật)* chỉ dán vào đúng ô trong Supabase, không gửi qua chat và không đưa vào mã nguồn.

1. **Bot Telegram:** nhắn `/newbot` cho **@BotFather**, đặt tên, lấy *bot token (bí mật)*. Mở bot vừa tạo và bấm **Start**.
2. **CAPTCHA:** [Cloudflare Dashboard](https://dash.cloudflare.com/) → *Turnstile* → thêm widget cho tên miền `gradingweb.vercel.app`, lấy *site key* (công khai) và *secret key (bí mật)*.
3. **Mật khẩu ứng dụng Gmail:** bật xác minh 2 bước, rồi tạo tại [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) *(bí mật)*.
4. **Supabase → Edge Functions → Secrets:** thêm `TELEGRAM_BOT_TOKEN` và `TURNSTILE_SECRET_KEY`.
5. **Supabase → Authentication → Emails → SMTP Settings:** bật *Custom SMTP*; host `smtp.gmail.com`, port `465`, username và sender email là địa chỉ Gmail, password là mật khẩu ứng dụng.
6. **Supabase → Authentication → Emails → Templates:** dán `supabase/templates/invite.html` vào *Invite user* và `supabase/templates/recovery.html` vào *Reset password* (tên mẫu có thể hơi khác).
7. **Supabase → Authentication → URL Configuration:** *Site URL* là `https://gradingweb.vercel.app` (không có dấu `/` cuối).
8. **Supabase → Authentication → Sign In / Providers → Email:** *Email OTP Expiration* là `86400` (24 giờ).
9. **Đưa lên:** chạy migration `20261228064336_account_requests.sql`, deploy Edge Function `account-requests` (tắt *Verify JWT*), thêm `TURNSTILE_SITE_KEY` vào Vercel rồi deploy web.
10. **Nối bot:** mở `https://ecizrflgiyakbohgxuot.supabase.co/functions/v1/account-requests/setup` (thấy `{"status":"ok"}`), nhắn bất kỳ cho bot để nhận *ID Telegram*, rồi thêm ID đó vào *Edge Functions → Secrets* với tên `TELEGRAM_ADMIN_ID`. Chỉ ID này bấm được nút Duyệt / Từ chối.

Đổi bot token thì mở lại địa chỉ `/setup` một lần. Kiểm thử: `node --test tests/test_account_requests.mjs`.

### Khôi phục khi Supabase bị tạm dừng

Supabase gói miễn phí tự tạm dừng dự án nếu có quá ít hoạt động trong 7 ngày (hay gặp vào dịp nghỉ hè, nghỉ Tết). Chủ tài khoản nhận email cảnh báo khoảng 1 tuần trước khi bị dừng, và một email nữa khi đã dừng.

**Dấu hiệu:** trang web vẫn mở được nhưng không đăng nhập được, báo *"Không kết nối được cơ sở dữ liệu"*.

**Cách khôi phục** (cần tài khoản quản trị Supabase):
1. Mở [Supabase Dashboard](https://supabase.com/dashboard/organizations) và đăng nhập.
2. Chọn tổ chức, rồi chọn dự án **gradingweb** (đang ghi *Paused*).
3. Bấm **Resume project** và xác nhận.
4. Đợi dự án hoạt động lại rồi tải lại trang web. Dữ liệu, tài khoản và cài đặt được giữ nguyên; không cần deploy lại.

**Thời hạn:** chỉ khôi phục được bằng nút này trong vòng **1 năm** kể từ khi bị dừng.

**Để không bị dừng:** khi nhận email cảnh báo, mở dự án trong Supabase Dashboard hoặc dùng trang web như bình thường (thường vài lượt mỗi ngày trong tuần là đủ). Gói trả phí không bị tạm dừng. Chi tiết: [tài liệu của Supabase](https://supabase.com/docs/guides/platform/free-project-pausing).

### Tự động deploy khi push lên GitHub (tuỳ chọn)

Nếu Vercel chưa liên kết với GitHub, mỗi lần sửa code phải tự chạy lệnh deploy ở trên. Để tự động:
1. Trên Vercel, mở dự án **gradingweb** → *Settings → Git* → chọn **GitHub**.
2. Cấp quyền cho ứng dụng Vercel trên tài khoản GitHub chứa repo, chỉ cần chọn repo **GradingWeb**.
3. Bấm **Connect** ở repo **GradingWeb**.

Sau đó mỗi lần push lên `main`, Vercel tự cập nhật trang web; push lên nhánh khác tạo bản xem thử.

---

## 🖥️ Bản Desktop (bấm đúp là dùng, không cần cài Python)

**Cài trên máy vừa clone mã nguồn:** bấm đúp `build_desktop.bat`. Script tự cài Python/venv nếu thiếu (như `setup_env.bat`), cài thư viện, đóng gói vào `dist\ChamThi\` (~200 MB, mất vài phút), rồi mở app lần đầu để tạo shortcut **"Cham Thi Trac Nghiem"** ngoài Desktop. Thư mục `dist\` không nằm trong git nên mỗi máy clone về cần chạy script này một lần (sau mỗi lần cập nhật mã nguồn thì chạy lại).

**Dùng trên máy khác:** chép **cả thư mục** `dist\ChamThi` sang (USB, Drive…), bấm đúp `ChamThi.exe`. Lần đầu chạy, app tự tạo shortcut **"Cham Thi Trac Nghiem"** ngoài Desktop và trong Start Menu; từ đó bấm shortcut là dùng. (Chép thư mục sang chỗ khác thì chạy exe ở chỗ mới một lần để shortcut trỏ đúng.)

- Hệ thống mở trong **cửa sổ riêng** bằng Edge WebView2. Máy chưa cài WebView2 Runtime (hay gặp trên Windows 10 cũ) thì app tự mở bằng **Microsoft Edge chế độ app** (cũng là cửa sổ riêng, không thanh địa chỉ). **Đóng cửa sổ là tắt hệ thống.** Muốn dùng cửa sổ WebView2, cài "Microsoft Edge WebView2 Runtime" từ trang của Microsoft.
- Điện thoại vẫn chụp phiếu qua **mã QR + PIN** như bản web (cổng 8000). Lần đầu mở, Windows hỏi quyền mạng → chọn **Cho phép** (mạng Riêng tư).
- **Dữ liệu** (đáp án, kết quả, ảnh đã chấm) lưu tại `%LOCALAPPDATA%\ChamThi\data`, **không** nằm trong thư mục chương trình → thay bản mới không mất dữ liệu. Nhật ký lỗi: `%LOCALAPPDATA%\ChamThi\chamthi.log`.
- Muốn mang dữ liệu từ bản web sang: tắt app, chép các file trong `app\data\` vào `%LOCALAPPDATA%\ChamThi\data\`.
- Nếu `run_web.bat` đang chạy, mở `ChamThi.exe` sẽ dùng luôn máy chủ đó (không chạy trùng).
- Windows SmartScreen có thể cảnh báo vì file chưa ký số: bấm **More info → Run anyway**.

Chạy bản desktop từ mã nguồn (không đóng gói): `venv\Scripts\python.exe desktop_app.py`

---

## 📄 Bản quyền

Dự án được phân phối dưới giấy phép **MIT License**. Mọi đóng góp và cải tiến đều được hoan nghênh!
