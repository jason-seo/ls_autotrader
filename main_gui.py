# -*- coding: utf-8 -*-
"""
GUI 모드 진입점
- qasync 로 PyQt6 이벤트루프와 asyncio 통합
- 봇 코어 + GUI 동시 실행
"""
import sys
import asyncio
import yaml
from datetime import datetime

from PyQt6.QtWidgets import QApplication
import qasync
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import state
from logger import setup_logger
from ls_api import LSOpenAPI
from trader import Trader
from telegram_bot import TGBot
from gui.log_handler import QtLogBridge
from gui.main_window import MainWindow


async def run_bot(api, trader, tg, cfg):
    """봇 백그라운드 태스크"""
    sch = AsyncIOScheduler(timezone="Asia/Seoul")
    for key, fn, args in [
        ("login_time", api.issue_token, None),
        ("trade_start", lambda: setattr(trader, "entry_enabled", True), None),
        ("trade_end", lambda: setattr(trader, "entry_enabled", False), None),
        ("force_liquidate", trader.liquidate_all, ["장마감"]),
    ]:
        h, m = map(int, cfg["schedule"][key].split(":"))
        if args: sch.add_job(fn, "cron", hour=h, minute=m, args=args)
        else: sch.add_job(fn, "cron", hour=h, minute=m)
    sch.add_job(state.clear_blacklist, "cron", hour=8, minute=30)
    sch.add_job(trader.scan_and_enter, "interval", seconds=30)
    sch.start()

    try:
        await api.issue_token()
    except Exception as e:
        from loguru import logger
        logger.error(f"토큰 발급 실패(설정 확인): {e}")

    try:
        await api.ws_connect()
        asyncio.create_task(api.ws_run())
    except Exception as e:
        from loguru import logger
        logger.error(f"WS 연결 실패: {e}")

    await tg.start()
    await tg.notify(f"⏰ GUI 가동 {datetime.now():%Y-%m-%d %H:%M:%S}")


async def shutdown(api, tg):
    try: await tg.notify("🛑 GUI 종료")
    except Exception: pass
    try: await tg.stop()
    except Exception: pass
    try: await api.close()
    except Exception: pass


import os

def main():
    config_path = "config.yaml"
    if not os.path.exists(config_path):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        config_path = os.path.join(script_dir, "config.yaml")

    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    state.init()

    # Qt 앱 + qasync 루프
    app = QApplication(sys.argv)
    loop = qasync.QEventLoop(app)
    asyncio.set_event_loop(loop)

    # 로그 브릿지
    bridge = QtLogBridge()
    setup_logger("logs", gui_sink=bridge)

    # 코어 객체
    api = LSOpenAPI(cfg["ls_api"])
    trader = Trader(api, cfg)
    tg = TGBot(cfg["telegram"]["bot_token"], cfg["telegram"]["chat_id"],
               trader, enabled=cfg["telegram"].get("enabled", True))
    trader.tg = tg
    api.on_real("S3_", trader.on_tick)
    api.on_real("K3_", trader.on_tick)

    # 메인 윈도우
    win = MainWindow(api, trader, tg, cfg, bridge)
    win.show()

    # 봇 백그라운드 시작
    loop.create_task(run_bot(api, trader, tg, cfg))
    loop.call_soon(win.start_background_tasks)

    # 종료 시 정리
    app.aboutToQuit.connect(lambda: loop.create_task(shutdown(api, tg)))

    with loop:
        loop.run_forever()

".venv/Scripts/python.exe" "ls_autotrader/main_gui.py"
#if __name__ == "__main__":
#    main()

# main_gui.py 예시
if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n[안내] 사용자에 의해 프로그램이 강제 종료되었습니다.")      