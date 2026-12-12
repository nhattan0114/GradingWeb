@echo off
setlocal EnableExtensions
chcp 65001 >nul
title ĐÓNG GÓI BẢN DESKTOP - CHẤM THI TRẮC NGHIỆM QM 2025
cd /d "%~dp0"

set "VENV_PY=venv\Scripts\python.exe"
if not exist "%VENV_PY%" (
    echo [!] Chưa có venv. Đang chạy setup_env.bat...
    call "%~dp0setup_env.bat" /auto || goto :FAIL
    cd /d "%~dp0"
)

echo [1/3] Cài thư viện của hệ thống và công cụ đóng gói (pywebview, pyinstaller)...
"%VENV_PY%" -m pip install -q --disable-pip-version-check -r requirements.txt pywebview pyinstaller || goto :FAIL

echo [2/3] Đang đóng gói (mất vài phút)...
"%VENV_PY%" -m PyInstaller --noconfirm --clean ChamThi.spec || goto :FAIL
:: Xoá thư mục tạm của PyInstaller cho gọn dự án
if exist build rmdir /s /q build

echo.
echo =====================================================================
echo   XONG. Chương trình nằm ở:  dist\ChamThi\ChamThi.exe
echo   Chép cả thư mục dist\ChamThi sang máy khác, bấm đúp ChamThi.exe là dùng.
echo   Dữ liệu được lưu tại:      %%LOCALAPPDATA%%\ChamThi\data
echo =====================================================================
if /i "%~1"=="/auto" exit /b 0

:: [3/3] Mở app lần đầu: app tự tạo shortcut "Cham Thi Trac Nghiem" ngoài Desktop và Start Menu
echo [3/3] Đang mở ChamThi lần đầu (tạo shortcut ngoài Desktop và Start Menu)...
start "" "%~dp0dist\ChamThi\ChamThi.exe"
echo     Từ giờ bấm shortcut "Cham Thi Trac Nghiem" ngoài Desktop là dùng.
pause
exit /b 0

:FAIL
echo.
echo [LỖI] Đóng gói thất bại, xem thông báo ở trên.
if /i not "%~1"=="/auto" pause
exit /b 1
