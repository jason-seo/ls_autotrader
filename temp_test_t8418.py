import asyncio, yaml
from ls_api import LSOpenAPI

async def main():
    with open('config.yaml','r',encoding='utf-8') as f:
        cfg = yaml.safe_load(f)
    api = LSOpenAPI(cfg['ls_api'])
    await api.issue_token()
    res = await api.get_intraday_chart('001', ncnt=2, qrycnt=5, edate='99999999')
    print('rows', len(res.get('rows', [])))
    print(res.get('outblock'))
    await api.close()

if __name__ == '__main__':
    asyncio.run(main())
