@echo off
chcp 65001 >nul
rem 雙擊開啟 Studio；也可以把 .md 檔拖到這個圖示上
set "PYTHONPATH=%~dp0"
python -c "import sys; sys.exit(sys.version_info < (3, 9))" 2>nul
if errorlevel 1 (
  echo 需要 Python 3.9 以上，請先到 https://www.python.org/downloads/ 安裝，
  echo 安裝時記得勾選 Add python.exe to PATH。
  pause
  exit /b 1
)
start "" pythonw -X utf8 -m briefgen %*
