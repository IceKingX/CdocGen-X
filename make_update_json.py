#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# 根据 dist\cdocgen-gui.exe 生成 update.json, 供 GitHub Release 发布.
#
#   build\venv\Scripts\python.exe make_update_json.py --notes "本次更新说明"
#

import argparse
import hashlib
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
GITHUB_REPO = 'IceKingX/CdocGen-X'


def gui_version():
    text = open(os.path.join(ROOT, 'gui', 'lwuitk.py'), encoding='utf-8').read()
    m = re.search(r'^GUI_VERSION\s*=\s*"([^"]+)"', text, re.M)
    if not m:
        raise SystemExit('gui/lwuitk.py 里没有 GUI_VERSION')
    return m.group(1)


def default_exe_url(version):
    return 'https://github.com/%s/releases/download/v%s/cdocgen-gui.exe' % (
        GITHUB_REPO, version)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description='生成桌面版更新清单 update.json')
    parser.add_argument('--exe', default=os.path.join(ROOT, 'dist', 'cdocgen-gui.exe'))
    parser.add_argument('--url', default='',
                        help='用户下载新 exe 的 http/https 地址; 默认使用本仓库对应版本的 Release 地址')
    parser.add_argument('--notes', default='', help='本次更新说明')
    parser.add_argument('--out', default=os.path.join(ROOT, 'dist', 'update.json'))
    args = parser.parse_args()
    if not os.path.isfile(args.exe):
        raise SystemExit('找不到 ' + args.exe)
    version = gui_version()
    url = args.url or default_exe_url(version)
    if not (url.startswith('http://') or url.startswith('https://')):
        raise SystemExit('下载地址必须是 http 或 https')
    data = {
        'version': version,
        'url': url,
        'sha256': sha256_file(args.exe),
        'size': os.path.getsize(args.exe),
        'notes': args.notes,
    }
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write('\n')
    print(args.out)
    print('version', data['version'])
    print('sha256', data['sha256'])
    print('size', data['size'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
