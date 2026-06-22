import asyncio, yaml, json
from ls_api import LSOpenAPI

async def main():
    with open("config.yaml","r",encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    api = LSOpenAPI(cfg["ls_api"])
    await api.issue_token()
    print("token_ok", bool(api.token))
    res = await api.list_server_conditions()
    print("list_server_conditions type", type(res), "len", len(res))
    raw = getattr(api, 'last_server_conditions_raw', None)
    print("raw keys:", list(raw.keys()) if isinstance(raw, dict) else raw)
    try:
        s = open('sample_sfile.txt','r',encoding='utf-8').read()
        items = await api.file_saved_condition_search(s)
        print('t1856 items', len(items))
    except FileNotFoundError:
        print('no sample_sfile.txt, skipping t1856')
    await api.close()

if __name__ == '__main__':
    asyncio.run(main())
