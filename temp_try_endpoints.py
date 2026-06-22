import asyncio, yaml
from ls_api import LSOpenAPI

async def main():
    with open('config.yaml','r',encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    api = LSOpenAPI(cfg['ls_api'])
    await api.issue_token()
    body = {"t8418InBlock": {"shcode":"001","ncnt":2,"qrycnt":2,"nday":"0","sdate":" ","stime":"","edate":"99999999","etime":"","cts_date":" ","cts_time":"","comp_yn":"N"}}
    paths = ['/stock/market-data','/stock/market-chart','/stock/chart','/stock/market','/stock/industry-chart','/stock/market-data/chart']
    for p in paths:
        print('TRY', p)
        res = await api.call_tr(p, 't8418', body)
        print(res)
    await api.close()

if __name__ == '__main__':
    asyncio.run(main())
