@echo off
setlocal
set "RUTA=%~dp0RegistroVentas.exe"
if not exist "%RUTA%" (
  echo No se encontro RegistroVentas.exe en esta carpeta.
  pause
  exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Registro de Ventas.lnk'); $s.TargetPath='%RUTA%'; $s.WorkingDirectory='%~dp0'; $s.IconLocation='%RUTA%,0'; $s.Save()"
if errorlevel 1 (
  echo No se pudo crear el acceso directo.
) else (
  echo Acceso directo creado en el escritorio.
)
pause
