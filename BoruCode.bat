@echo off
setlocal
cd /d "%~dp0"
if not exist "boru\cli.py" goto cikar

set "PY=python"
python -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 goto ac
set "PY=py -3"
py -3 -c "import sys; sys.exit(sys.version_info < (3, 9))" >nul 2>&1
if not errorlevel 1 goto ac

echo.
echo  Python 3.9 ya da ustu bulunamadi.
echo  Acilacak sayfadan Python'u kur. Kurarken
echo  "Add python.exe to PATH" kutusunu isaretle.
echo  Sonra bu dosyaya tekrar cift tikla.
echo.
pause
start "" "https://www.python.org/downloads/"
exit /b 1

:ac
%PY% -c "import boru.sunucu"
if errorlevel 1 goto hata
start "Boru Code" /min %PY% -m boru --pencere
exit /b 0

:hata
echo.
echo  Boru Code acilamadi. Yukaridaki hatayi Issues bolumunden bildirebilirsin.
echo.
pause
exit /b 1

:cikar
echo.
echo  Once zip dosyasini cikar: zip'e sag tikla, "Tumunu ayikla" sec.
echo  Sonra cikan klasordeki dosyaya cift tikla.
echo.
pause
exit /b 1
