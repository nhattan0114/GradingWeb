@echo off
setlocal EnableExtensions
chcp 65001 >nul
title HỆ THỐNG CHẤM THI TRẮC NGHIỆM THPT - QM 2025
cd /d "%~dp0"

set "VENV_PY=venv\Scripts\python.exe"
set "PORT=8000"

echo =====================================================================
echo   KHỞI ĐỘNG HỆ THỐNG CHẤM THI TRẮC NGHIỆM THPT - CHUẨN QM 2025
echo =====================================================================
echo.

:: 1. Môi trường đã sẵn sàng chưa? Nếu chưa (máy mới, thiếu thư viện) -> tự chạy setup_env.bat
echo [1/3] Đang kiểm tra môi trường...
if not exist "%VENV_PY%" goto :RUN_SETUP
"%VENV_PY%" -c "import fastapi, uvicorn, cv2, numpy, openpyxl, pydantic, PIL, qrcode" >nul 2>&1
if not errorlevel 1 goto :READY

:RUN_SETUP
echo [!] Môi trường chưa sẵn sàng. Đang tự động cài đặt lần đầu...
echo.
call "%~dp0setup_env.bat" /auto
if errorlevel 1 goto :SETUP_FAILED
cd /d "%~dp0"

:READY
echo [OK] Môi trường đã sẵn sàng.

:: Kiểm tra truy cập từ điện thoại: chỉ NHẮC (tường lửa, loại mạng), không thay đổi gì trên máy
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\phone_access.ps1" -Status

:: 2. Giải phóng cổng 8000 nếu bản cũ của hệ thống vẫn đang chạy
echo [2/3] Đang kiểm tra cổng %PORT%...
for /f "tokens=5" %%a in ('netstat -aon ^| findstr /r /c:":%PORT% .*LISTENING"') do (
    echo     Cổng %PORT% đang bị chiếm bởi tiến trình %%a, đang dừng tiến trình đó...
    taskkill /F /PID %%a >nul 2>&1
)

:: 3. Mở trình duyệt sau khi máy chủ kịp khởi động, rồi chạy máy chủ
echo [3/3] Đang khởi động máy chủ...
:: (đặt biến môi trường NO_BROWSER=1 nếu không muốn tự mở trình duyệt)
if not defined NO_BROWSER start "" /b powershell -NoProfile -WindowStyle Hidden -Command "Start-Sleep -Seconds 4; Start-Process 'http://localhost:%PORT%'"
echo.
echo =====================================================================
echo   ĐANG CHẠY. Đóng cửa sổ này hoặc bấm Ctrl+C để dừng hệ thống.
echo =====================================================================
"%VENV_PY%" run_server.py
echo.
echo Máy chủ đã dừng.
pause
exit /b 0

:SETUP_FAILED
echo.
echo =====================================================================
echo [LỖI] Không cài đặt được môi trường. Xem thông báo lỗi ở trên,
echo       khắc phục rồi chạy lại run_web.bat (hoặc setup_env.bat).
echo =====================================================================
pause
exit /b 1
