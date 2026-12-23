@echo off
setlocal
cd /d "%~dp0"
if not exist "boru\cli.py" goto cikar
set "BORU_KLASOR=%CD%"
powershell -NoProfile -Command "$ErrorActionPreference = 'Stop'; $s = (New-Object -ComObject WScript.Shell).CreateShortcut((Join-Path ([Environment]::GetFolderPath('Desktop')) 'Boru Code.lnk')); $s.TargetPath = Join-Path $env:BORU_KLASOR 'BoruCode.bat'; $s.WorkingDirectory = $env:BORU_KLASOR; $s.IconLocation = Join-Path $env:BORU_KLASOR 'gorsel\logo.ico'; $s.WindowStyle = 7; $s.Save()"
if errorlevel 1 goto hata
echo.
echo  Tamam. Masaustundeki "Boru Code" simgesine cift tikla.
echo  Bu klasoru tasirsan ya da silersen simge calismaz.
echo.
pause
exit /b 0

:hata
echo.
echo  Kisayol olusturulamadi. BoruCode.bat dosyasini kullanabilirsin.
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
