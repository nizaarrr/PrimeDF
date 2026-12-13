@echo off
setlocal
rem git pull bisa mengganti berkas ini saat sedang berjalan. Karena itu salinannya dijalankan
rem dari folder TEMP, dengan folder PrimeDF sebagai argumen.
if "%~1"=="" (
    copy /y "%~f0" "%TEMP%\primedf_perbarui.bat" >nul
    "%TEMP%\primedf_perbarui.bat" "%~dp0."
)
cd /d "%~1"
title PrimeDF - Memperbarui dari GitHub

where git >nul 2>nul
if errorlevel 1 (
    echo Git belum terpasang di komputer ini. Unduh dari https://git-scm.com/download/win
    pause
    exit /b 1
)

set "OLD="
for /f %%h in ('git hash-object requirements.txt') do set "OLD=%%h"

echo Mengambil versi terbaru dari GitHub ...
git pull --ff-only
if errorlevel 1 goto :gagal

set "NEW="
for /f %%h in ('git hash-object requirements.txt') do set "NEW=%%h"
if not "%OLD%"=="%NEW%" (
    echo.
    echo Daftar pustaka berubah. Menjalankan setup.bat ...
    call setup.bat
)

echo.
echo PrimeDF sudah versi terbaru.
echo Bila Anda memakai file .exe buatan sendiri, jalankan juga buat_exe.bat.
pause
exit /b 0

:gagal
echo.
echo Pembaruan gagal. Bila pesannya menyebut "local changes" atau "would be overwritten",
echo ada berkas kode yang berubah di komputer ini. Untuk menyamakan dengan GitHub
echo (perubahan lokal pada berkas kode akan hilang), jalankan:
echo     git fetch origin
echo     git reset --hard origin/main
echo.
pause
exit /b 1
