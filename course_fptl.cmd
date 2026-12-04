@echo off
setlocal
set "PY=python"
where python >nul 2>&1 || set "PY=py -3"
%PY% "%~dp0course_fptl.py" %*
exit /b %errorlevel%
