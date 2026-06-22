# -*- coding: utf-8 -*-
import json, time, asyncio, os
import httpx, websockets
from loguru import logger


class LSOpenAPI:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.rest = cfg["rest_url"]
        self.ws_url = cfg["ws_url"]
        self.appkey = cfg["appkey"]
        self.appsecret = cfg["appsecretkey"]
        self.token = None
        self.token_exp = 0
        self.account_no = cfg["account_no"]
        self.account_pw = cfg["account_pw"]
        self.user_id = cfg.get("user_id", "")  # HTS user ID for t1866
        self._client = httpx.AsyncClient(timeout=10.0)
        self.ws = None
        self._real_handlers = {}
        self.connected = False
        self.last_server_conditions_raw = None
        self.last_t1856_raw = None
        self.unsupported_trs = set()

    async def issue_token(self):
        url = f"{self.rest}/oauth2/token"
        data = {"grant_type": "client_credentials",
                "appkey": self.appkey, "appsecretkey": self.appsecret,
                "scope": "oob"}
        headers = {"Content-Type": "application/x-www-form-urlencoded"}
        r = await self._client.post(url, data=data, headers=headers)
        r.raise_for_status()
        j = r.json()
        self.token = j["access_token"]
        self.token_exp = time.time() + int(j.get("expires_in", 86400)) - 3600
        logger.info("LS OAuth 토큰 발급 완료")
        return self.token

    async def ensure_token(self):
        if not self.token or time.time() > self.token_exp:
            await self.issue_token()

    def _headers(self, tr_cd, tr_cont="N", tr_cont_key=""):
        return {"content-type": "application/json; charset=utf-8",
                "authorization": f"Bearer {self.token}",
                "tr_cd": tr_cd, "tr_cont": tr_cont, "tr_cont_key": tr_cont_key}

    async def call_tr(self, path, tr_cd, body):
        await self.ensure_token()
        url = f"{self.rest}{path}"
        r = await self._client.post(url, headers=self._headers(tr_cd),
                                    content=json.dumps(body))
        if r.status_code != 200:
            try:
                result = r.json()
            except Exception:
                result = {"error": r.text}
            # detect unsupported TR code responses from gateway
            if isinstance(result, dict) and result.get("rsp_cd") == "IGW00215":
                self.unsupported_trs.add(tr_cd)
                logger.warning(f"TR {tr_cd} 미지원 감지: {result}")
            else:
                logger.error(f"TR {tr_cd} HTTP 오류: {r.status_code} {r.text}")
            return result
        result = r.json()
        logger.debug(f"[TR {tr_cd}] 응답 키: {list(result.keys())}")
        return result

    async def get_balance(self):
        body = {"t0424InBlock": {"prcgb": "1", "chegb": "0", "dangb": "0",
                                 "charge": "1", "cts_expcode": ""}}
        if self.account_no:
            body["t0424InBlock"]["accno"] = self.account_no
        if self.account_pw:
            body["t0424InBlock"]["passwd"] = self.account_pw
        return await self.call_tr("/stock/accno", "t0424", body)

    async def get_account_info(self):
        res = await self.get_balance()
        # handle various error/response shapes
        # if top-level rsp_cd present and not success, return as error
        if isinstance(res, dict) and res.get("rsp_cd") and res.get("rsp_cd") != "00000":
            return {"error": True, "msg": res.get("rsp_msg", str(res)), "raw": res}
        summary = res.get("t0424OutBlock", {})
        positions = res.get("t0424OutBlock1") or res.get("t0424OutBlock2") or res.get("t0424OutBlock3") or []
        if isinstance(positions, dict):
            positions = [positions]
        return {"summary": summary, "positions": positions, "raw": res}

    async def get_price(self, code):
        body = {"t1102InBlock": {"shcode": code}}
        return await self.call_tr("/stock/market-data", "t1102", body)

    async def list_conditions(self):
        """LS증권은 HTS 사용자 조건식 REST 미지원 → 사전 스크리너 목록 반환"""
        logger.info("[조건식] LS OpenAPI 스크리너 목록 반환 (HTS 조건식 REST 미지원)")
        base = [{"query_index": "1", "query_name": "거래량 급증 (t1471)"},
                {"query_index": "2", "query_name": "상승률 상위 (t1410)"},
                {"query_index": "3", "query_name": "신고가 (t1404)"},
                {"query_index": "4", "query_name": "상한가/하한가 (t1463)"},
                {"query_index": "5", "query_name": "상위종목 (t1441)"},]
        # append custom conditions from local storage
        custom = self._load_custom_conditions()
        for c in custom:
            base.append({"query_index": f"C{c['id']}", "query_name": f"{c['name']} (사용자)"})
        return {"t1857OutBlock1": base}

    async def list_server_conditions(self):
        """서버저장조건 리스트조회 (t1866)
        필수: config.yaml의 user_id 필드에 HTS 사용자 ID를 입력해야 함
        """
        body = {"t1866InBlock": {"user_id": self.user_id, "gb": "0", "cont": "", "cont_key": ""}}
        res = await self.call_tr("/stock/item-search", "t1866", body)
        self.last_server_conditions_raw = res
        out = res.get("t1866OutBlock1", []) or []
        logger.info(f"[t1866] 서버저장조건 목록 {len(out)}건 조회 (user_id={self.user_id})")
        return out

    async def search_server_condition(self, query_index):
        body = {"t1859InBlock": {"sSysUserFlag": "U", "query_index": query_index}}
        res = await self.call_tr("/stock/item-search", "t1859", body)
        out = res.get("t1859OutBlock1", []) or []
        logger.info(f"[t1859] 서버저장조건 검색 {len(out)}건 조회 ({query_index})")
        return out

    async def register_server_condition_realtime(self, query_index, flag="E", alert_num=""):
        body = {"t1860InBlock": {"sSysUserFlag": "U", "sFlag": flag, "sAlertNum": alert_num, "query_index": query_index}}
        res = await self.call_tr("/stock/item-search", "t1860", body)
        info = res.get("t1860OutBlock") or res
        logger.info(f"[t1860] 서버저장조건 실시간등록 결과: {info}")
        return info

    async def file_saved_condition_search(self, sFileData: str):
        """파일저장조건종목검색 t1856
        sFileData: HTS에서 추출한 파일데이터(문자열 형식으로 API에 전달)
        """
        body = {"t1856InBlock": {"sFileData": sFileData}}
        res = await self.call_tr("/stock/item-search", "t1856", body)
        self.last_t1856_raw = res
        out = res.get("t1856OutBlock1", []) or []
        logger.info(f"[t1856] 파일저장조건 종목검색 {len(out)}건 조회")
        return out

    async def get_intraday_chart(self, shcode: str, ncnt: int = 2, qrycnt: int = 200, nday: str = "0",
                                 sdate: str = " ", edate: str = "99999999", comp_yn: str = "N"):
        """종목차트 조회: 여러 TR 자동 시도 (t8452, t8451, t8454, t8455, t8418)
        반환: dict with 'outblock', 'rows', 'tr_used', 'raw'
        """
        # LS API 차트 TR 순서 (가용성 시도 순)
        chart_trs = [
            ("t8452", "t8452InBlock", "t8452OutBlock", "t8452OutBlock1"),
            ("t8451", "t8451InBlock", "t8451OutBlock", "t8451OutBlock1"),
            ("t8454", "t8454InBlock", "t8454OutBlock", "t8454OutBlock1"),
            ("t8455", "t8455InBlock", "t8455OutBlock", "t8455OutBlock1"),
            ("t8418", "t8418InBlock", "t8418OutBlock", "t8418OutBlock1"),
        ]
        
        for tr_code, in_blk, out_blk, row_blk in chart_trs:
            body = {in_blk: {
                "shcode": shcode,
                "ncnt": ncnt,
                "qrycnt": qrycnt,
                "nday": nday,
                "sdate": sdate,
                "stime": "",
                "edate": edate,
                "etime": "",
                "cts_date": " ",
                "cts_time": "",
                "comp_yn": comp_yn
            }}
            res = await self.call_tr("/stock/market-data", tr_code, body)
            # 성공 체크: rsp_cd 00000 이고 데이터 있음
            rsp_cd = res.get("rsp_cd", "")
            if rsp_cd == "00000":
                outblk = res.get(out_blk, {}) or {}
                rows = res.get(row_blk, []) or []
                if rows:
                    logger.info(f"[{tr_code}] {shcode} {ncnt}분봉 {len(rows)}행 조회 성공")
                    return {"outblock": outblk, "rows": rows, "tr_used": tr_code, "raw": res}
            # 실패 로그
            logger.debug(f"[{tr_code}] {shcode} 시도 → rsp_cd={rsp_cd}")
        
        # 모든 TR 실패
        logger.warning(f"차트 조회 실패: {shcode} (모든 TR 미지원)")
        return {"outblock": {}, "rows": [], "tr_used": None, "raw": {}}

    # --- custom condition persistence ---
    def _custom_conditions_path(self):
        return os.path.join(os.path.dirname(__file__), "custom_conditions.json")

    def _load_custom_conditions(self):
        p = self._custom_conditions_path()
        if not os.path.exists(p):
            return []
        try:
            with open(p, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return []

    def save_custom_condition(self, name, cond_type, params=None):
        p = self._custom_conditions_path()
        items = self._load_custom_conditions()
        nid = max([it.get("id", 0) for it in items], default=0) + 1
        item = {"id": nid, "name": name, "type": cond_type, "params": params or {}}
        items.append(item)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
        logger.info(f"사용자 조건 저장: {name} (id={nid})")
        return item

    def delete_custom_condition(self, cid):
        p = self._custom_conditions_path()
        items = self._load_custom_conditions()
        items = [it for it in items if it.get("id") != cid]
        with open(p, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
        logger.info(f"사용자 조건 삭제: {cid}")

    async def run_condition(self, query_index):
        """선택된 스크리너 실행 후 종목코드 리스트 반환"""
        # support both numeric indices and custom ids like 'C1'
        idx = None
        custom_id = None
        try:
            if isinstance(query_index, str) and query_index.startswith("C"):
                custom_id = int(query_index[1:])
            else:
                idx = int(query_index)
        except (TypeError, ValueError):
            idx = 0

        out = []
        # custom condition handling
        if custom_id is not None:
            custom = next((c for c in self._load_custom_conditions() if c.get("id") == custom_id), None)
            if not custom:
                logger.warning(f"알 수 없는 사용자 조건: C{custom_id}")
                return []
            ctype = custom.get("type")
            params = custom.get("params", {})
            # dispatch to same TRs used by built-in types
            if ctype == "t1471":
                body = {"t1471InBlock": params or {"gubun1": "0", "jrjmok": "0", "sigm": "1", "tonjrj": "0", "jc_num": "0"}}
                res = await self.call_tr("/stock/market-data", "t1471", body)
                out = res.get("t1471OutBlock1", []) or []
            elif ctype == "t1410":
                body = {"t1410InBlock": params or {"upcode": "001", "gubun1": "0", "gubun2": "0", "gubun3": "0", "jc_num": "0"}}
                res = await self.call_tr("/stock/market-data", "t1410", body)
                out = res.get("t1410OutBlock1", []) or []
            elif ctype == "t1403" or ctype == "t1404":
                body = {"t1403InBlock": params or {"upcode": "001", "gubun1": "1", "gubun2": "1", "jc_num": "0"}}
                res = await self.call_tr("/stock/market-data", "t1403", body)
                out = res.get("t1403OutBlock1", []) or []
            elif ctype == "t1463":
                body = {"t1463InBlock": params or {"upcode": "001", "gubun": "0", "jc_num": "0"}}
                res = await self.call_tr("/stock/market-data", "t1463", body)
                out = res.get("t1463OutBlock1", []) or []
            elif ctype == "t1441":
                body = {"t1441InBlock": params or {"gubun1": "1", "gubun2": "1", "gubun3": "1", "jc_num": 0,
                                                     "sprice": 0, "eprice": 0, "volume": 0, "idx": 0,
                                                     "jc_num2": 0, "exchgubun": "K"}}
                res = await self.call_tr("/stock/high-item", "t1441", body)
                out = res.get("t1441OutBlock1", []) or []
            elif ctype == "t1859":
                body = {"t1859InBlock": params or {"sSysUserFlag": "U", "query_index": ""}}
                res = await self.call_tr("/stock/item-search", "t1859", body)
                out = res.get("t1859OutBlock1", []) or []
            elif ctype == "t1860":
                body = {"t1860InBlock": params or {"sSysUserFlag": "U", "sFlag": "E", "sAlertNum": "", "query_index": ""}}
                res = await self.call_tr("/stock/item-search", "t1860", body)
                info = res.get("t1860OutBlock") or res
                logger.info(f"[t1860] 서버저장조건 실시간등록 결과: {info}")
                return []
            else:
                logger.warning(f"지원하지 않는 사용자 조건 타입: {ctype}")
                return []
            codes = []
            for row in out:
                code = row.get("shcode") or row.get("expcode") or row.get("code")
                if code:
                    codes.append(code)
            logger.info(f"사용자스크리너[C{custom_id}] 종목 {len(codes)}건 추출")
            return codes
        if idx == 1:
            body = {"t1471InBlock": {"gubun1": "0", "jrjmok": "0", "sigm": "1",
                                     "tonjrj": "0", "jc_num": "0"}}
            res = await self.call_tr("/stock/market-data", "t1471", body)
            logger.info(f"[t1471] 응답 미리보기: {json.dumps(res, ensure_ascii=False)[:500]}")
            out = res.get("t1471OutBlock1", [])
        elif idx == 2:
            body = {"t1410InBlock": {"upcode": "001", "gubun1": "0", "gubun2": "0",
                                     "gubun3": "0", "jc_num": "0"}}
            res = await self.call_tr("/stock/market-data", "t1410", body)
            logger.info(f"[t1410] 응답 미리보기: {json.dumps(res, ensure_ascii=False)[:500]}")
            out = res.get("t1410OutBlock1", [])
        elif idx == 3:
            body = {"t1403InBlock": {"upcode": "001", "gubun1": "1",
                                     "gubun2": "1", "jc_num": "0"}}
            res = await self.call_tr("/stock/market-data", "t1403", body)
            logger.info(f"[t1403] 응답 미리보기: {json.dumps(res, ensure_ascii=False)[:500]}")
            out = res.get("t1403OutBlock1", [])
        elif idx == 4:
            body = {"t1463InBlock": {"upcode": "001", "gubun": "0", "jc_num": "0"}}
            res = await self.call_tr("/stock/market-data", "t1463", body)
            logger.info(f"[t1463] 응답 미리보기: {json.dumps(res, ensure_ascii=False)[:500]}")
            out = res.get("t1463OutBlock1", [])
        elif idx == 5:
            body = {"t1441InBlock": {"gubun1": "1", "gubun2": "1", "gubun3": "1", "jc_num": 0,
                                      "sprice": 0, "eprice": 0, "volume": 0, "idx": 0,
                                      "jc_num2": 0, "exchgubun": "K"}}
            res = await self.call_tr("/stock/high-item", "t1441", body)
            logger.info(f"[t1441] 응답 미리보기: {json.dumps(res, ensure_ascii=False)[:500]}")
            out = res.get("t1441OutBlock1", [])
        elif idx == 1866:
            out = await self.list_server_conditions()
        elif idx == 1859:
            logger.warning("서버저장조건 조건검색은 query_index가 필요합니다. 직접 query_index를 사용하세요.")
            return []
        elif idx == 1860:
            logger.warning("서버저장조건 실시간검색은 query_index 및 실시간 등록 흐름이 필요합니다.")
            return []
        else:
            if idx <= 0:
                logger.info(f"조건식 index가 0 이하이므로 스킵합니다: {idx}")
                return []
            logger.warning(f"알 수 없는 스크리너 index: {idx}")
            return []

        codes = []
        for row in out:
            code = row.get("shcode") or row.get("expcode") or row.get("code")
            if code:
                codes.append(code)
        logger.info(f"스크리너[{idx}] 종목 {len(codes)}건 추출")
        return codes

    async def order_stock(self, code, qty, price, bns, ordprice_type="00"):
        body = {"CSPAT00601InBlock1": {
            "IsuNo": code, "OrdQty": qty, "OrdPrc": price,
            "BnsTpCode": bns, "OrdprcPtnCode": ordprice_type,
            "MgntrnCode": "000", "LoanDt": "", "OrdCndiTpCode": "0"}}
        return await self.call_tr("/stock/order", "CSPAT00601", body)

    async def buy(self, code, qty, price=0):
        return await self.order_stock(code, qty, price, "2",
                                       "03" if price == 0 else "00")

    async def sell(self, code, qty, price=0):
        return await self.order_stock(code, qty, price, "1",
                                       "03" if price == 0 else "00")

    async def ws_connect(self):
        await self.ensure_token()
        self.ws = await websockets.connect(self.ws_url, ping_interval=30)
        self.connected = True
        logger.info("WebSocket 연결 완료")

    async def ws_subscribe(self, tr_cd, tr_key, on=True):
        if self.ws is None:
            logger.warning(f"[WS] 미연결 상태 - {tr_cd} {tr_key} 구독 스킵")
            return
        try:
            msg = {
                "header": {"token": self.token, "tr_type": "3" if on else "4"},
                "body": {"tr_cd": tr_cd, "tr_key": tr_key}
            }
            await self.ws.send(json.dumps(msg))
            logger.info(f"[WS] {tr_cd} {tr_key} 구독 {'ON' if on else 'OFF'}")
        except Exception as e:
            logger.warning(f"[WS] 구독 실패 {tr_cd} {tr_key}: {e}")

    def on_real(self, tr_cd, callback):
        self._real_handlers[tr_cd] = callback

    async def ws_run(self):
        if self.ws is None:
            logger.warning("[WS] 미연결 - ws_run 종료")
            return
        try:
            while True:
                raw = await self.ws.recv()
                try:
                    data = json.loads(raw)
                except Exception:
                    continue
                header = data.get("header", {})
                body = data.get("body", {})
                tr_cd = header.get("tr_cd", "")
                if tr_cd in self._real_handlers:
                    try:
                        self._real_handlers[tr_cd](body)
                    except Exception as e:
                        logger.warning(f"[WS] 핸들러 오류 {tr_cd}: {e}")
        except Exception as e:
            logger.warning(f"[WS] ws_run 종료: {e}")

    async def close(self):
        self.connected = False
        if self.ws:
            await self.ws.close()
        await self._client.aclose()
