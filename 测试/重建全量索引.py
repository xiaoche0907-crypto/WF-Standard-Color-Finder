# -*- coding: utf-8 -*-
import json, time, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / '源码'))
import dd

def main():
    t0 = time.time()
    cookies = dd.read_cookies()
    version = dd.fetch_version(cookies)
    print('version', version)
    all_items = []
    for name, sid in dd.ALL_SHEETS:
        rows = dd.fetch_sheet_rows(cookies, sid, version)
        items = dd.sheet_items(name, sid, rows)
        all_items.extend(items)
        print(f'{name}: rows={len(rows)} items={len(items)}', flush=True)
    dd.save_index(all_items)
    print('TOTAL', len(all_items), 'sec', round(time.time() - t0, 1))

if __name__ == '__main__':
    main()
