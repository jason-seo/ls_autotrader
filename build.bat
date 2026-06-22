@echo off
chcp 65001 >nul
echo === 헤드리스 EXE 빌드 ===
pip install -r requirements.txt
pyinstaller --noconfirm --onefile --name ls_autotrader ^
  --hidden-import telegram ^
  --hidden-import apscheduler.triggers.cron ^
  --hidden-import apscheduler.triggers.interval ^
  --collect-all telegram ^
  main.py
copy /Y config.yaml dist\config.yaml >nul 2>&1
echo === Build 완료: dist\ls_autotrader.exe ===
pause