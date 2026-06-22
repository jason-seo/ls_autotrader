# -*- coding: utf-8 -*-
from loguru import logger
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes


class TGBot:
    def __init__(self, token, chat_id, trader_ref, enabled=True):
        self.token = token
        self.chat_id = int(chat_id) if chat_id else 0
        self.trader = trader_ref
        self.enabled = enabled and bool(token) and bool(chat_id)
        self.app = None

    async def start(self):
        if not self.enabled:
            logger.warning("텔레그램 비활성화 상태")
            return
        self.app = Application.builder().token(self.token).build()
        for cmd, fn in [("status", self.cmd_status), ("pos", self.cmd_positions),
                        ("buy", self.cmd_buy), ("sell", self.cmd_sell),
                        ("stop", self.cmd_stop), ("resume", self.cmd_resume),
                        ("liquidate", self.cmd_liquidate), ("help", self.cmd_help)]:
            self.app.add_handler(CommandHandler(cmd, fn))
        await self.app.initialize()
        await self.app.start()
        await self.app.updater.start_polling()
        await self.notify("🤖 자동매매 봇 시작\n/help 도움말")

    async def stop(self):
        if not self.enabled or not self.app: return
        await self.app.updater.stop()
        await self.app.stop()
        await self.app.shutdown()

    async def notify(self, text):
        if not self.enabled or not self.app: return
        try:
            await self.app.bot.send_message(self.chat_id, text)
        except Exception as e:
            logger.error(f"TG 전송 실패: {e}")

    def _auth(self, u): return u.effective_chat.id == self.chat_id

    async def cmd_help(self, u, c):
        if not self._auth(u): return
        await u.message.reply_text(
            "/status /pos /buy <code> <qty> /sell <code> <qty> "
            "/stop /resume /liquidate")

    async def cmd_status(self, u, c):
        if not self._auth(u): return
        await u.message.reply_text(self.trader.status_text())

    async def cmd_positions(self, u, c):
        if not self._auth(u): return
        await u.message.reply_text(self.trader.positions_text())

    async def cmd_buy(self, u, c):
        if not self._auth(u): return
        try:
            code, qty = c.args[0], int(c.args[1])
            await self.trader.manual_buy(code, qty)
            await u.message.reply_text(f"매수: {code} {qty}주")
        except Exception as e:
            await u.message.reply_text(f"오류: {e}")

    async def cmd_sell(self, u, c):
        if not self._auth(u): return
        try:
            code, qty = c.args[0], int(c.args[1])
            await self.trader.manual_sell(code, qty)
            await u.message.reply_text(f"매도: {code} {qty}주")
        except Exception as e:
            await u.message.reply_text(f"오류: {e}")

    async def cmd_stop(self, u, c):
        if not self._auth(u): return
        self.trader.entry_enabled = False
        await u.message.reply_text("⛔ 진입 중지")

    async def cmd_resume(self, u, c):
        if not self._auth(u): return
        self.trader.entry_enabled = True
        await u.message.reply_text("✅ 진입 재개")

    async def cmd_liquidate(self, u, c):
        if not self._auth(u): return
        await self.trader.liquidate_all("텔레그램 수동청산")
        await u.message.reply_text("🧹 청산 완료")