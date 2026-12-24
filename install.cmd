@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "WinCC.Mcp.exe" (
 echo Extract the binary release ZIP first.
 exit /b 1
)
set "PYTHONHOME="
set "PYTHONPATH="
set "PYTHONUTF8=1"
set "PY=python"
if not "%~1"=="" set "PY=%~1"
"%PY%" -c "import sys;sys.exit(0 if sys.version_info >= (3,11) and sys.maxsize > 2**32 else 1)" || (
 echo Python x64 3.11 or later required. Use install.cmd "C:\path\python.exe"
 exit /b 1
)
WinCC.Mcp.exe --test-router || exit /b 1
"%PY%" -m venv .venv || exit /b 1
set "V=.venv\Scripts\python.exe"
set "SOURCE="
if exist "wheels\" set "SOURCE=--no-index --find-links=wheels"
"%V%" -m pip install --disable-pip-version-check --only-binary=:all: %SOURCE% -r requirements.txt || exit /b 1
"%V%" -m pip check || exit /b 1
"%V%" -c "import sys,pathlib;pathlib.Path('python-path.txt').write_text(sys.executable, encoding='utf-8')" || exit /b 1
"%V%" check_mcp.py || exit /b 1
echo Ready. See INSTALL.md to connect Codex.
exit /b 0
