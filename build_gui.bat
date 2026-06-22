@echo off
chcp 65001 >nul
echo === GUI EXE 빌드 ===
pip install -r requirements.txt
pyinstaller --noconfirm --onefile --windowed --name ls_autotrader_gui ^
  --hidden-import telegram ^
  --hidden-import apscheduler.triggers.cron ^
  --hidden-import apscheduler.triggers.interval ^
  --hidden-import qasync ^
  --collect-all telegram ^
  --collect-all PyQt6 ^
  main_gui.py
copy /Y config.yaml dist\config.yaml >nul 2>&1
echo === Build 완료: dist\ls_autotrader_gui.exe ===
pause