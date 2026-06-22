# -*- coding: utf-8 -*-
import asyncio
from loguru import logger
import state
from ls_api import LSOpenAPI


class Trader:
    def __init__(self, api: LSOpenAPI, cfg: dict, tg=None):
        self.api = api
        self.cfg = cfg["strategy"]
        self.tg = tg
        self.entry_enabled = True
        self.subscribed = set()

    async def notify(self, msg):
        logger.info(msg)
        if self.tg:
            try: await self.tg.notify(msg)
            except Exception: pass

    async def scan_and_enter(self):
        if not self.entry_enabled: return
        idx = self.cfg.get("condition_index", 0)
        # accept either numeric index or custom id like 'C1'
        qidx = None
        if isinstance(idx, str) and idx.startswith("C"):
            qidx = idx
        elif isinstance(idx, int) and idx > 0:
            qidx = idx
        elif isinstance(idx, str) and idx.isdigit():
            qidx = int(idx)
        else:
            logger.warning(f"유효하지 않은 조건식 index: {idx} - 조건검색을 건너뜁니다.")
            return
        try:
            codes = await self.api.run_condition(qidx)
        except Exception as e:
            logger.exception(f"조건검색 실패: {e}"); return

        positions = state.get_positions()
        for code in codes:
            if len(positions) >= self.cfg["max_positions"]: break
            if code in positions or state.is_blacklisted(code): continue
            await self.enter(code)
            positions = state.get_positions()

    async def enter(self, code: str):
        # ── 장중 시간 가드 (평일 09:00 ~ 15:30) ──
        from datetime import datetime
        now = datetime.now()
        if now.weekday() >= 5:  # 토/일
            logger.info(f"[가드] 주말 - {code} 매수 스킵")
            return
        hm = now.hour * 100 + now.minute
        if hm < 900 or hm > 1530:
            logger.info(f"[가드] 장 외 시간({now.strftime('%H:%M')}) - {code} 매수 스킵")
            return
        try:
            logger.info(f"진입 시 전략 파라미터: per_stock_amount={self.cfg.get('per_stock_amount')}, max_positions={self.cfg.get('max_positions')}")
            p = await self.api.get_price(code)
            price = int(p["t1102OutBlock"]["price"])
            if price <= 0: return
            qty = self.cfg["per_stock_amount"] // price
            if qty < 1: return

            await self.api.buy(code, qty)
            state.upsert_position(code, qty, price, price, price)
            state.log_trade(code, "BUY", qty, price, "조건검색진입")
            await self.notify(f"🟢 매수 {code} {qty}주 @ {price:,}")

            await self.api.ws_subscribe("S3_", code, on=True)
            self.subscribed.add(code)
        except Exception as e:
            logger.exception(f"진입 실패 {code}: {e}")

    async def on_tick(self, body):
        try:
            code = body.get("shcode")
            price = int(body.get("price", 0))
            if not code or price <= 0: return
            pos = state.get_positions().get(code)
            if not pos: return

            avg = pos["avg"]; high = max(pos["high"], price)
            pnl = (price - avg) / avg * 100

            reason = None
            if pnl >= self.cfg["take_profit_pct"]:
                reason = f"익절 {pnl:.2f}%"
            elif pnl <= self.cfg["stop_loss_pct"]:
                reason = f"손절 {pnl:.2f}%"
            elif (high - price) / high * 100 >= self.cfg["trail_stop_pct"] and price > avg:
                reason = f"트레일링 청산 (고가 {high}, 현재 {price})"

            if reason:
                await self.exit(code, pos["qty"], reason)
            else:
                state.upsert_position(code, pos["qty"], avg, high, price)
        except Exception as e:
            logger.exception(f"on_tick 오류: {e}")

    async def exit(self, code, qty, reason):
        try:
            await self.api.sell(code, qty)
            state.log_trade(code, "SELL", qty, 0, reason)
            state.delete_position(code)
            state.add_blacklist(code)
            await self.api.ws_subscribe("S3_", code, on=False)
            self.subscribed.discard(code)
            await self.notify(f"🔴 매도 {code} {qty}주 - {reason}")
        except Exception as e:
            logger.exception(f"청산 실패 {code}: {e}")

    async def liquidate_all(self, reason="강제청산"):
        for code, pos in state.get_positions().items():
            await self.exit(code, pos["qty"], reason)

    async def manual_buy(self, code, qty):
        await self.api.buy(code, qty)
        await self.notify(f"📥 수동 매수 주문 {code} {qty}주")

    async def manual_sell(self, code, qty):
        await self.api.sell(code, qty)
        await self.notify(f"📤 수동 매도 주문 {code} {qty}주")

    def status_text(self):
        pos = state.get_positions()
        return (f"진입활성: {self.entry_enabled}\n"
                f"보유종목수: {len(pos)}\n"
                f"구독종목수: {len(self.subscribed)}")

    def positions_text(self):
        pos = state.get_positions()
        if not pos: return "보유 종목 없음"
        return "\n".join([f"{c}: {p['qty']}주 @ {p['avg']:.0f}"
                          for c, p in pos.items()])