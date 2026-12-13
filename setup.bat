@echo off
setlocal
cd /d "%~dp0"
title PrimeDF - Pemasangan

set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY (
    python --version >nul 2>nul && set "PY=python"
)
if not defined PY goto :nopython

%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if errorlevel 1 goto :oldpython

echo.
echo [1/3] Membuat lingkungan Python di folder .venv ...
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv
    if errorlevel 1 goto :gagal
)

echo [2/3] Memperbarui pip ...
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul

echo [3/3] Mengunduh pustaka PyMuPDF dan Pillow (butuh internet, hanya sekali ini) ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto :gagal

echo.
echo Pemasangan selesai.
echo Jalankan aplikasi dengan klik dua kali "jalankan.bat",
echo atau buat file .exe dengan klik dua kali "buat_exe.bat".
echo.
pause
exit /b 0

:nopython
echo.
echo Python belum terpasang di komputer ini.
echo.
echo 1. Buka https://www.python.org/downloads/windows/ dan unduh "Windows installer (64-bit)".
echo 2. Saat memasang, centang "Add python.exe to PATH".
echo 3. Pilih "Install Now". Cara ini memasang untuk akun Anda saja dan tidak butuh hak admin.
echo    Bila muncul pilihan "Use admin privileges when installing py.exe", hilangkan centangnya.
echo 4. Setelah selesai, jalankan setup.bat ini sekali lagi.
echo.
pause
exit /b 1

:oldpython
echo.
echo Versi Python terlalu lama. Dibutuhkan Python 3.10 atau lebih baru.
echo Unduh versi terbaru dari https://www.python.org/downloads/windows/
echo.
pause
exit /b 1

:gagal
echo.
echo Pemasangan gagal. Baca pesan ERROR berwarna merah di atas untuk mengetahui penyebabnya.
echo.
echo Bila pesannya menyebut koneksi, timeout, atau proxy: coba di jaringan lain,
echo atau buat file .exe di komputer lain lalu salin foldernya ke komputer ini.
echo Bila pesannya "No matching distribution" atau "Requires-Python": versi Python
echo terlalu baru untuk salah satu pustaka. Kirimkan pesan itu kepada pembuat aplikasi.
echo.
pause
exit /b 1
