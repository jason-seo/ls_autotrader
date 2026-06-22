import asyncio, yaml
from ls_api import LSOpenAPI

with open('config.yaml', 'r', encoding='utf-8') as f:
    cfg = yaml.safe_load(f)

api = LSOpenAPI(cfg['ls_api'])

async def main():
    await api.issue_token()
    print('token fetched', bool(api.token))
    res = await api.list_server_conditions()
    print('list_server_conditions type', type(res), 'len', len(res) if hasattr(res, '__len__') else None)
    print(res)
    info = await api.get_account_info()
    print('get_account_info', info)
    await api.close()

asyncio.run(main())
