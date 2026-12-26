@echo off
setlocal
set "HERE=%~dp0"
set "PY="
if exist "%HERE%.venv\Scripts\python.exe" set "PY=%HERE%.venv\Scripts\python.exe"
if not defined PY if exist "%HERE%..\.venv\Scripts\python.exe" set "PY=%HERE%..\.venv\Scripts\python.exe"
if not defined PY (
    for %%P in (python.exe) do if not "%%~$PATH:P"=="" set "PY=%%~$PATH:P"
)
if not defined PY (
    echo [AdbAppManage] Python was not found.
    echo                 Install Python 3.10+ and run: pip install -r requirements-build.txt
    pause
    exit /b 1
)
echo [AdbAppManage] Using Python: %PY%
"%PY%" "%HERE%build.py" %*
set "RC=%errorlevel%"
if not "%RC%"=="0" (
    echo.
    echo [AdbAppManage] Build failed with exit code %RC%.
    pause
)
exit /b %RC%