# -*- coding: utf-8 -*-
import asyncio, signal, yaml
import os
from datetime import datetime
from apscheduler.schedulers.asyncio import AsyncIOScheduler

import state
from logger import setup_logger
from ls_api import LSOpenAPI
from trader import Trader
from telegram_bot import TGBot

logger = setup_logger("logs")


async def main():
    config_path = "config.yaml"
    if not os.path.exists(config_path):
        script_dir = os.path.dirname(os.path.abspath(__file__))
        config_path = os.path.join(script_dir, "config.yaml")

    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    state.init()
    

    api = LSOpenAPI(cfg["ls_api"])
    trader = Trader(api, cfg)
    tg = TGBot(cfg["telegram"]["bot_token"], cfg["telegram"]["chat_id"],
               trader, enabled=cfg["telegram"].get("enabled", True))
    trader.tg = tg

    api.on_real("S3_", trader.on_tick)
    api.on_real("K3_", trader.on_tick)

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

    await api.issue_token()
    await api.ws_connect()
    await tg.start()
    asyncio.create_task(api.ws_run())
    await tg.notify(f"⏰ 봇 가동 {datetime.now():%Y-%m-%d %H:%M:%S}")

    stop = asyncio.Event()
    for s in (signal.SIGINT, signal.SIGTERM):
        try: asyncio.get_running_loop().add_signal_handler(s, stop.set)
        except NotImplementedError: pass
    try: await stop.wait()
    finally:
        await tg.notify("🛑 봇 종료")
        await tg.stop()
        await api.close()


if __name__ == "__main__":
    asyncio.run(main())