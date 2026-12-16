@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PY=
where py >nul 2>nul && set PY=py
if not defined PY (where python >nul 2>nul && set PY=python)
if not defined PY (
  echo 파이썬이 설치되어 있지 않아요.
  echo 열리는 페이지에서 Python을 설치하세요. 설치 첫 화면에서 "Add python.exe to PATH"를 꼭 체크하세요.
  start https://www.python.org/downloads/
  pause
  exit /b
)
echo 필요한 부품을 확인하는 중... (처음 한 번은 1~2분 걸려요)
%PY% -m pip install --disable-pip-version-check -q -r requirements.txt
if errorlevel 1 (
  echo 부품 설치에 실패했어요. 인터넷 연결을 확인하고 다시 실행하세요.
  pause
  exit /b
)
rem 검은 창 없이 실행
set PYW=pythonw
if "%PY%"=="py" set PYW=pyw
start "" %PYW% helper.py
exit
