@echo off
rem Se relanza en una ventana que NO se cierra (para ver siempre lo que ha pasado, incluso con errores)
if /i not "%~1"=="__run" (
  cmd /k ""%~f0" __run"
  exit /b
)
setlocal EnableDelayedExpansion
set "APPNAME=NUP Studio"
set "DIST=dist\%APPNAME%"
set "MAKEZIP=1"
rem Genera la carpeta del programa (DIST) con "<APPNAME>.exe" dentro (carpeta portable, arranque rapido).
rem Para llevarlo a otro PC copia la CARPETA entera (no solo el .exe).
rem Usa un Python de Windows (python.org / Microsoft Store) en un entorno propio (.venv): no toca nada
rem del sistema. El python de MSYS2 / Cygwin no sirve (no admite PySide6 ni instalar con pip).
cd /d "%~dp0"

if exist ".venv\Scripts\python.exe" goto :venv_ok

echo Buscando un Python de Windows...
set "BASEPY="

rem 1) el lanzador py: el mas nuevo que tenga instalado
where py >nul 2>nul
if errorlevel 1 goto :no_py
for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)" 2^>nul') do call :try "%%P"
:no_py

rem 2) carpetas habituales de instalacion, de la version mas nueva a la mas antigua
set "PF86=%ProgramFiles(x86)%"
for %%V in (314 313 312 311 310 39) do call :try_ver %%V

rem 3) cualquier python / python3 del PATH: se descartan MSYS2, Cygwin y el atajo vacio de la Store
for /f "delims=" %%P in ('where python 2^>nul') do call :try "%%P"
for /f "delims=" %%P in ('where python3 2^>nul') do call :try "%%P"

if defined BASEPY goto :found
echo.
echo No se ha encontrado ningun Python de Windows valido: 3.9 o mas nuevo.
echo Instala Python 3.13 desde https://www.python.org/downloads/windows/ y vuelve a ejecutar este script.
goto :error
:found
echo Usando: !BASEPY!
"!BASEPY!" -c "import sys; print(sys.version)"
"!BASEPY!" -m venv .venv || goto :error

:venv_ok
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -c "import sys; print('Python del entorno:', sys.version)"
"%VPY%" -m pip install --upgrade pip || goto :error
"%VPY%" -m pip install -r requirements-dev.txt || goto :error

rem El programa no puede estar abierto: Windows bloquea sus archivos y no se pueden reemplazar
tasklist /fi "imagename eq %APPNAME%.exe" 2>nul | find /i "%APPNAME%.exe" >nul
if not errorlevel 1 (
  echo.
  echo "%APPNAME%.exe" esta abierto: cierralo y vuelve a ejecutar este script.
  goto :error
)

"%VPY%" -m pytest -q
if errorlevel 1 echo AVISO: algun test ha fallado. Copia la salida de arriba para revisarla. Se compila igualmente.

rem PyInstaller se compila aparte (build\exe) y despues solo se reemplazan el .exe y _internal en la carpeta del
rem programa: lo tuyo (ajustes, cache, TUNEADOS, SALIDA, JUEGOTEKA...) no se toca nunca.
set "OUT=build\exe"
if exist "%OUT%" rmdir /s /q "%OUT%"

"%VPY%" -m PyInstaller --noconfirm --clean --windowed --onedir ^
  --distpath "%OUT%" --workpath build\work --specpath build ^
  --name "%APPNAME%" ^
  --icon "%CD%\nupstudio\assets\app.ico" ^
  --add-data "%CD%\nupstudio\assets;nupstudio\assets" ^
  --collect-submodules comtypes ^
  --hidden-import qrcode ^
  --exclude-module tkinter ^
  main.py || goto :error
set "NEW=%OUT%\%APPNAME%"

rem Aligerar: de las traducciones de Qt solo quedan las de los 6 idiomas del programa,
rem y fuera el OpenGL por software (la app no usa OpenGL)
set "QTTR=%NEW%\_internal\PySide6\translations"
if exist "%QTTR%" for %%F in ("%QTTR%\*") do call :keep_qm "%%~nxF"
if exist "%NEW%\_internal\PySide6\opengl32sw.dll" del /q "%NEW%\_internal\PySide6\opengl32sw.dll"

rem A la carpeta del programa: fuera el _internal viejo y dentro el nuevo y el .exe (el resto, intacto)
if not exist "%DIST%" mkdir "%DIST%"
if exist "%DIST%\_internal" rmdir /s /q "%DIST%\_internal"
robocopy "%NEW%" "%DIST%" /E /NFL /NDL /NJH /NJS /NP >nul
if errorlevel 8 goto :error

rem El NRO (NUP Uplink), si esta: en SD\switch\nup-uplink (y en el ZIP), para pegar el contenido de SD en la raiz
rem de la tarjeta. Esta en switch2\nup-uplink o, en la version publica, en ..\NUP-Uplink
set "NROSRC=switch2\nup-uplink\nup-uplink.nro"
if not exist "%NROSRC%" set "NROSRC=..\NUP-Uplink\nup-uplink.nro"
set "NRODIR=%DIST%\SD\switch\nup-uplink"
set "NROZIP=%NEW%\SD\switch\nup-uplink"
if exist "%NROSRC%" (
  if not exist "%NRODIR%" mkdir "%NRODIR%"
  copy /y "%NROSRC%" "%NRODIR%\" >nul
)
if exist "%NROSRC%" if "%MAKEZIP%"=="1" (
  if not exist "%NROZIP%" mkdir "%NROZIP%"
  copy /y "%NROSRC%" "%NROZIP%\" >nul
)
rem MASCARAS: los marcos de fabrica, si no estan (los que hayas cambiado no se tocan); en el ZIP, los de fabrica
if not exist "%DIST%\MASCARAS" mkdir "%DIST%\MASCARAS"
if not exist "%DIST%\MASCARAS\icono_switch1.png" copy /y "nupstudio\assets\marco_s1_icon.png" "%DIST%\MASCARAS\icono_switch1.png" >nul
if "%MAKEZIP%"=="1" (
  if not exist "%NEW%\MASCARAS" mkdir "%NEW%\MASCARAS"
  copy /y "nupstudio\assets\marco_s1_icon.png" "%NEW%\MASCARAS\icono_switch1.png" >nul
)
rem Carpetas de trabajo junto al .exe (el programa tambien las crea al arrancar)
for %%D in (TUNEADOS SALIDA cache KEYS) do if not exist "%DIST%\%%D" mkdir "%DIST%\%%D"
rem ZIP para publicar (p. ej. en GitHub, en «Releases»): solo el programa recien compilado, nada tuyo
if not "%MAKEZIP%"=="1" goto :nozip
"%VPY%" -c "import nupstudio; print(nupstudio.__version__)" > "%TEMP%\nupstudio_ver.txt" || goto :error
set /p VER=<"%TEMP%\nupstudio_ver.txt"
del /q "%TEMP%\nupstudio_ver.txt"
set "ZIPNAME=%APPNAME: =_%_v%VER%_Windows_x64.zip"
if exist "dist\%ZIPNAME%" del /q "dist\%ZIPNAME%"
powershell -NoProfile -Command "Compress-Archive -LiteralPath '%NEW%' -DestinationPath 'dist\%ZIPNAME%'" || goto :error
echo ZIP para publicar: dist\%ZIPNAME%
rem y el del NRO solo: al descomprimirlo sale switch\nup-uplink\nup-uplink.nro, para la raiz de la SD
set "NROSTAGE=build\nrozip"
if exist "%NROSTAGE%" rmdir /s /q "%NROSTAGE%"
set "NROZIPNAME=NUP_Uplink_v%VER%.zip"
if exist "dist\%NROZIPNAME%" del /q "dist\%NROZIPNAME%"
if exist "%NROSRC%" mkdir "%NROSTAGE%\switch\nup-uplink"
if exist "%NROSRC%" copy /y "%NROSRC%" "%NROSTAGE%\switch\nup-uplink\" >nul
if exist "%NROSRC%" powershell -NoProfile -Command "Compress-Archive -Path '%NROSTAGE%\switch' -DestinationPath 'dist\%NROZIPNAME%'" || goto :error
if exist "%NROSRC%" echo ZIP del NRO: dist\%NROZIPNAME%
if exist "%NROSTAGE%" rmdir /s /q "%NROSTAGE%"
:nozip
rmdir /s /q "%OUT%"

echo.
echo Listo: %DIST%\%APPNAME%.exe
if exist "%NRODIR%\nup-uplink.nro" echo NRO: %NRODIR%\nup-uplink.nro
echo Para llevarlo a otro PC copia la carpeta "%DIST%" entera.
exit /b 0

:keep_qm
for %%K in (qtbase_es.qm qtbase_en.qm qtbase_fr.qm qtbase_de.qm qtbase_it.qm qtbase_pt_BR.qm) do if /i "%~1"=="%%K" exit /b 0
del /q "%QTTR%\%~1"
exit /b 0

:try_ver
call :try "%LOCALAPPDATA%\Programs\Python\Python%1\python.exe"
call :try "%ProgramFiles%\Python%1\python.exe"
call :try "%PF86%\Python%1\python.exe"
call :try "C:\Python%1\python.exe"
exit /b 0

:try
rem Acepta el primer candidato que sea un CPython de Windows de verdad, 3.9 o mas nuevo, con venv.
if defined BASEPY exit /b 0
if not exist "%~1" exit /b 0
if /i "%~dp1"=="%LOCALAPPDATA%\Microsoft\WindowsApps\" exit /b 0
"%~1" -c "import sys, sysconfig, venv; ok = sys.platform == 'win32' and sysconfig.get_platform().startswith('win') and 'mingw' not in sys.version.lower() and sys.version_info >= (3, 9); sys.exit(0 if ok else 1)" >nul 2>nul
if not errorlevel 1 set "BASEPY=%~1"
exit /b 0

:error
echo.
echo ERROR al generar el exe. Copia la salida de arriba para revisarla.
exit /b 1
