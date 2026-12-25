# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# build_common.py
#
#   PyInstaller 打包的公共部分, 由 cdocgen.spec(命令行版) 和 cdocgen-gui.spec(桌面版) 调用
#
#   关于 ply 的语法表: ply 第一次建立语法分析器时, 会把 LALR 表缓存到规则所在的
#   目录(clang\c_tab.py, clang\doxy_tab.py), 之后通过 import 跳过重新生成.
#   如果 exe 中不带这两个表, 每次启动都要重新生成语法表(慢, 且输出大量告警),
#   所以打包前先运行一次 cdocgen 把表预热出来, 再作为隐藏模块一起打包.
# -----------------------------------------------------------------------------

import os
import re
import subprocess
import sys
import tempfile

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct,
    VSVersionInfo)

# ply 生成的语法表, 只能通过字符串动态 import, 需要显式声明为隐藏模块
PLY_TABS = ['clang.c_tab', 'clang.doxy_tab']

ICON = 'cdocgen.ico'                   # exe 和窗口的图标
HELP_HTML = 'README.cdocgen-gui.html'  # 桌面版使用说明(仅维护 HTML, 图片已内嵌)


def prewarm_ply_tabs(root):
    """运行一次 cdocgen, 让 ply 生成 clang\\c_tab.py 与 clang\\doxy_tab.py"""
    with tempfile.TemporaryDirectory() as tmpdir:
        src = os.path.join(tmpdir, 'prewarm.c')
        with open(src, 'w', encoding='utf-8') as f:
            f.write('int prewarm(void)\n{\n    return 0;\n}\n')
        r = subprocess.run(
            [sys.executable, os.path.join(root, 'cdocgen.py'),
             '-o', os.path.join(tmpdir, 'prewarm.md'), src],
            cwd=tmpdir, capture_output=True)
        if r.returncode != 0:
            # 正常时不回显子进程输出, 失败时原样透出便于排查
            sys.stdout.buffer.write(r.stdout)
            sys.stderr.buffer.write(r.stderr)
            raise SystemExit('预生成 ply 语法表失败, 请确认当前环境已安装 ply 和 click')


def read_version(root, script, name='__version__'):
    """读取脚本中的版本变量, 如 cdocgen.py 的 __version__"""
    with open(os.path.join(root, script), encoding='utf-8') as f:
        text = f.read()
    m = re.search(r"^%s\s*=\s*['\"]([^'\"]+)" % re.escape(name), text, re.M)
    if m is None:
        raise ValueError(f'无法在 {script} 中读取版本变量 {name}')
    return m.group(1)


def make_version_info(name, version, description):
    """生成 exe 的版本资源(文件属性 -> 详细信息)"""
    # 0.4.1.2023.11.19 -> (0, 4, 1, 2023)
    numbers = tuple(int(n) for n in re.findall(r'\d+', version)[:4])
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers, mask=0x3f, flags=0x0,
                          OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
        kids=[
            StringFileInfo([StringTable('080404b0', [  # 简体中文
                StringStruct('FileDescription', description),
                StringStruct('FileVersion', version),
                StringStruct('InternalName', name),
                StringStruct('OriginalFilename', name + '.exe'),
                StringStruct('ProductName', name),
                StringStruct('ProductVersion', version),
            ])]),
            VarFileInfo([VarStruct('Translation', [2052, 1200])]),
        ])
