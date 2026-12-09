@echo off
setlocal
cd /d "%~dp0"
if not defined RESEARCH_PYTHON if exist ".local\python-path.txt" set /p RESEARCH_PYTHON=<".local\python-path.txt"
if defined RESEARCH_PYTHON if exist "%RESEARCH_PYTHON%" goto local_runtime
where py >nul 2>&1
if not errorlevel 1 goto py_launcher
where python >nul 2>&1
if not errorlevel 1 goto python_command
echo Python 3.10 or newer with Tkinter is required.
pause
exit /b 1
:local_runtime
if exist ".local\tcl\tcl8.6\init.tcl" set "TCL_LIBRARY=%CD%\.local\tcl\tcl8.6"
if exist ".local\tcl\tk8.6\tk.tcl" set "TK_LIBRARY=%CD%\.local\tcl\tk8.6"
"%RESEARCH_PYTHON%" app.py %*
exit /b %errorlevel%
:py_launcher
py -3 app.py %*
exit /b %errorlevel%
:python_command
python app.py %*
exit /b %errorlevel%
