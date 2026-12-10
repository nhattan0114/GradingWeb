@echo off
setlocal EnableExtensions
chcp 65001 >nul
title CÀI ĐẶT MÔI TRƯỜNG - HỆ THỐNG CHẤM THI TRẮC NGHIỆM QM 2025
cd /d "%~dp0"

:: Dùng:  setup_env.bat          -> cài đặt, dừng lại cuối cùng để xem kết quả
::        setup_env.bat /auto    -> được run_web.bat gọi, không dừng (pause)
set "AUTO=0"
if /i "%~1"=="/auto" set "AUTO=1"

set "PY_VERSION=3.12.10"
set "PY_INSTALLER_URL=https://www.python.org/ftp/python/%PY_VERSION%/python-%PY_VERSION%-amd64.exe"
set "PY_INSTALLER=%TEMP%\python-%PY_VERSION%-installer.exe"
set "VENV_PY=venv\Scripts\python.exe"

echo =====================================================================
echo   THIẾT LẬP MÔI TRƯỜNG CHO HỆ THỐNG CHẤM THI TRẮC NGHIỆM QM 2025
echo =====================================================================
echo.

:: ---------------------------------------------------------------------
:: 1. venv đã có và chạy được thì không cần Python hệ thống, sang bước cài thư viện
::    (venv hỏng, ví dụ thư mục chép từ máy khác, thì xoá và tạo lại)
:: ---------------------------------------------------------------------
echo [1/4] Đang kiểm tra môi trường ảo venv...
if not exist "%VENV_PY%" goto :NEED_PYTHON
"%VENV_PY%" -c "import sys" >nul 2>&1
if not errorlevel 1 (
    echo [OK] Đã có môi trường ảo venv.
    goto :INSTALL_LIBS
)
echo [!] venv hiện tại bị hỏng hoặc được chép từ máy khác, sẽ tạo lại.
rmdir /s /q venv

:NEED_PYTHON
:: ---------------------------------------------------------------------
:: 2. Tìm Python 3.10 - 3.14 (tự cài Python 3.12 nếu máy chưa có)
:: ---------------------------------------------------------------------
echo [2/4] Đang tìm Python 3.10 - 3.14 trên máy...
call :FIND_PYTHON
if defined PY_SYS goto :HAVE_PYTHON

echo [!] Máy chưa có Python phù hợp. Đang tự động cài Python %PY_VERSION%...
echo     Quá trình này cần Internet và mất khoảng 1 - 3 phút.
where winget >nul 2>&1
if errorlevel 1 goto :INSTALL_DIRECT
echo     Cài bằng winget...
winget install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
call :FIND_PYTHON
if defined PY_SYS goto :HAVE_PYTHON

:INSTALL_DIRECT
echo     Đang tải bộ cài Python từ python.org...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -Uri '%PY_INSTALLER_URL%' -OutFile '%PY_INSTALLER%'"
if not exist "%PY_INSTALLER%" goto :ERR_DOWNLOAD
echo     Đang cài đặt Python (chỉ cho tài khoản hiện tại, không cần quyền Admin)...
"%PY_INSTALLER%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0
del /q "%PY_INSTALLER%" >nul 2>&1
call :FIND_PYTHON
if not defined PY_SYS goto :ERR_NO_PYTHON

:HAVE_PYTHON
echo [OK] Tìm thấy Python:
%PY_SYS% --version
echo     Đang tạo môi trường ảo venv...
%PY_SYS% -m venv venv
if not exist "%VENV_PY%" goto :ERR_VENV
echo [OK] Đã tạo môi trường ảo venv.

:INSTALL_LIBS
echo.
:: ---------------------------------------------------------------------
:: 3. Cài thư viện
:: ---------------------------------------------------------------------
echo [3/4] Đang cài đặt thư viện từ requirements.txt (lần đầu mất vài phút)...
"%VENV_PY%" -m pip install --upgrade pip --disable-pip-version-check -q
"%VENV_PY%" -m pip install -r requirements.txt --disable-pip-version-check
if errorlevel 1 goto :ERR_PIP

:: ---------------------------------------------------------------------
:: 4. Kiểm tra lại
:: ---------------------------------------------------------------------
echo.
echo [4/4] Đang kiểm tra thư viện...
"%VENV_PY%" -c "import fastapi, uvicorn, cv2, numpy, openpyxl, pydantic, PIL, qrcode" >nul 2>&1
if errorlevel 1 goto :ERR_PIP

echo.
echo =====================================================================
echo   THIẾT LẬP HOÀN TẤT. Chạy file run_web.bat để mở hệ thống chấm thi.
echo =====================================================================
if "%AUTO%"=="0" pause
exit /b 0

:: =====================================================================
:: Tìm Python 3.10 - 3.14: py launcher, python trên PATH, rồi các thư mục cài mặc định.
:: Kết quả: biến PY_SYS (rỗng nếu không tìm thấy).
:: =====================================================================
:FIND_PYTHON
set "PY_SYS="
set "PY_CHECK=import sys; sys.exit(0 if (3,10) <= sys.version_info[:2] <= (3,14) else 1)"
for %%v in (3.12 3.11 3.13 3.14 3.10) do (
    if not defined PY_SYS (
        py -%%v -c "%PY_CHECK%" >nul 2>&1 && set "PY_SYS=py -%%v"
    )
)
if defined PY_SYS exit /b 0
:: Lưu ý: lệnh "python" giả của Microsoft Store trả lỗi nên tự bị loại ở đây
python -c "%PY_CHECK%" >nul 2>&1 && set "PY_SYS=python"
if defined PY_SYS exit /b 0
for %%d in (Python312 Python311 Python313 Python314 Python310) do (
    if not defined PY_SYS if exist "%LOCALAPPDATA%\Programs\Python\%%d\python.exe" set PY_SYS="%LOCALAPPDATA%\Programs\Python\%%d\python.exe"
    if not defined PY_SYS if exist "%ProgramFiles%\%%d\python.exe" set PY_SYS="%ProgramFiles%\%%d\python.exe"
    if not defined PY_SYS if exist "%SystemDrive%\%%d\python.exe" set PY_SYS="%SystemDrive%\%%d\python.exe"
)
exit /b 0

:ERR_DOWNLOAD
echo.
echo [LỖI] Không tải được bộ cài Python. Hãy kiểm tra kết nối Internet rồi chạy lại.
echo       Hoặc tự cài Python 3.12 tại https://www.python.org/downloads/
echo       và nhớ tích ô "Add python.exe to PATH" khi cài.
goto :FAIL

:ERR_NO_PYTHON
echo.
echo [LỖI] Đã chạy bộ cài nhưng vẫn chưa tìm thấy Python.
echo       Hãy khởi động lại máy rồi chạy lại file này, hoặc tự cài Python 3.12 tại
echo       https://www.python.org/downloads/ và tích ô "Add python.exe to PATH".
goto :FAIL

:ERR_VENV
echo.
echo [LỖI] Không tạo được môi trường ảo venv trong thư mục:
echo       %CD%
echo       Hãy đặt dự án ở thư mục có quyền ghi, ví dụ Documents hoặc ổ D:, rồi chạy lại.
goto :FAIL

:ERR_PIP
echo.
echo [LỖI] Cài đặt thư viện thất bại. Hãy kiểm tra kết nối Internet rồi chạy lại file này.
goto :FAIL

:FAIL
if "%AUTO%"=="0" pause
exit /b 1
