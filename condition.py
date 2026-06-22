# -*- coding: utf-8 -*-
from loguru import logger
from ls_api import LSOpenAPI


class ConditionSearch:
    def __init__(self, api: LSOpenAPI):
        self.api = api

    async def list_all(self):
        try:
            res = await self.api.list_conditions()
            # t1857 응답에서 조건식 리스트 추출 (여러 키 가능성 대비)
            items = (res.get("t1857OutBlock1")
                     or res.get("t1857OutBlock")
                     or [])
            logger.info(f"조건식 {len(items)}개 발견")
            return items
        except Exception as e:
            logger.exception(f"조건식 목록 조회 실패: {e}")
            return []

    async def list_server_conditions(self):
        try:
            items = await self.api.list_server_conditions()
            logger.info(f"서버저장조건 {len(items)}개 발견")
            return items
        except Exception as e:
            logger.exception(f"서버저장조건 목록 조회 실패: {e}")
            return []

    async def search_server_condition(self, query_index: str):
        try:
            codes = await self.api.search_server_condition(query_index)
            logger.info(f"서버저장조건 검색[{query_index}] 결과 {len(codes)}건")
            return codes
        except Exception as e:
            logger.exception(f"서버저장조건 검색 실패: {e}")
            return []

    async def register_server_condition_realtime(self, query_index: str, flag="E", alert_num=""):
        try:
            info = await self.api.register_server_condition_realtime(query_index, flag, alert_num)
            logger.info(f"서버저장조건 실시간등록[{query_index}] 결과: {info}")
            return info
        except Exception as e:
            logger.exception(f"서버저장조건 실시간등록 실패: {e}")
            return {}

    async def get_codes(self, index: int):
        try:
            codes = await self.api.run_condition(index)
            logger.info(f"조건검색[{index}] 결과 {len(codes)}건")
            return codes
        except Exception as e:
            logger.exception(f"조건검색 실행 실패: {e}")
            return []
