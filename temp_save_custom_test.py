import yaml
from ls_api import LSOpenAPI
import os

with open('config.yaml', 'r', encoding='utf-8') as f:
    cfg = yaml.safe_load(f)
api = LSOpenAPI(cfg['ls_api'])
item = api.save_custom_condition('테스트조건', 't1471', {'gubun1': '0'})
print('saved', item)
path = api._custom_conditions_path()
print('path', path, 'exists', os.path.exists(path))
with open(path, 'r', encoding='utf-8') as f:
    print('file contents', f.read())
