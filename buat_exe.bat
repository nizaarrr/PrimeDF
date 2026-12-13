@echo off
setlocal
cd /d "%~dp0"
title PrimeDF - Membuat file .exe

if not exist ".venv\Scripts\python.exe" (
    echo Lingkungan Python belum ada. Menjalankan setup.bat dulu ...
    call setup.bat
    if not exist ".venv\Scripts\python.exe" exit /b 1
)

echo.
echo [1/2] Memasang PyInstaller (butuh internet, hanya sekali ini) ...
".venv\Scripts\python.exe" -m pip install "pyinstaller>=6.0"
if errorlevel 1 goto :gagal

rem Ikon bersifat opsional: taruh icon.ico (dan icon.png untuk jendela) di folder ini bila ingin memakainya.
set "ICON_ARGS="
if exist "icon.ico" set "ICON_ARGS=--icon icon.ico"
if exist "icon.png" set "ICON_ARGS=%ICON_ARGS% --add-data icon.png;."

echo.
echo [2/2] Membuat aplikasi. Proses ini bisa memakan waktu beberapa menit ...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --onedir ^
    --name "PrimeDF" %ICON_ARGS% ^
    --add-data "tessdata;tessdata" ^
    --add-data "icons;icons" ^
    --collect-all pymupdf ^
    --collect-data docx ^
    --collect-submodules pdf2docx ^
    --hidden-import openpyxl ^
    --collect-submodules comtypes ^
    --collect-all pyhanko ^
    --collect-all pyhanko_certvalidator ^
    --collect-submodules oscrypto ^
    --collect-submodules asn1crypto ^
    app.py
if errorlevel 1 goto :gagal

echo.
echo Selesai.
echo Aplikasi ada di folder:  dist\PrimeDF
echo File yang dijalankan:    PrimeDF.exe
echo.
echo Salin seluruh folder "PrimeDF" ke Documents, Desktop, atau flashdisk.
echo Folder itu bisa dipakai di komputer lain tanpa instalasi dan tanpa internet.
echo.
explorer "dist\PrimeDF"
pause
exit /b 0

:gagal
echo.
echo Pembuatan .exe gagal. Lihat pesan di atas untuk rinciannya.
pause
exit /b 1
