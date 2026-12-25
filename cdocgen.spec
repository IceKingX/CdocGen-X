# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# cdocgen.spec
#
#   命令行版的 PyInstaller 打包脚本, 把 python3 版 cdocgen 打包为独立的单文件可执行程序
#   (替代 python2 时代基于 py2exe 的 setup.py)
#
#   用法:  build_exe.bat                         一键构建(自动创建 build\venv)
#          pyinstaller --noconfirm cdocgen.spec  在已装好依赖的环境中直接构建
#
#   产物:  dist\cdocgen.exe    从 doxygen 注释生成详细设计文件
#          dist\cdoctool.exe   日志扫描工具
#
#   桌面窗口版见 cdocgen-gui.spec, 两者的公共部分在 build_common.py
# -----------------------------------------------------------------------------

import os
import sys

sys.path.insert(0, SPECPATH)   # 让 spec 能引用打包的公共部分
import build_common as bc  # noqa: E402

ROOT = SPECPATH  # 由 PyInstaller 注入: spec 文件所在目录

# 入口脚本 -> 文件属性中的描述
ENTRY_SCRIPTS = {
    'cdocgen.py': '从C语言doxygen注释生成详细设计文件',
    'cdoctool.py': '扫描源代码文件, 辅助完成语法分析和相关工作',
}

print('>>> 预生成 ply 语法表: %s' % ', '.join(bc.PLY_TABS), flush=True)
bc.prewarm_ply_tabs(ROOT)

a = Analysis(
    list(ENTRY_SCRIPTS),
    pathex=[ROOT],
    binaries=[],
    datas=[],
    hiddenimports=bc.PLY_TABS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

# a.scripts = 运行时 hook + 各入口脚本, 这里按脚本名挑出入口, 其余(运行时 hook)原样保留
runthooks = [s for s in a.scripts if not s[2].startswith('PYSOURCE')]

for script, description in ENTRY_SCRIPTS.items():
    name = os.path.splitext(script)[0]
    EXE(
        pyz,
        runthooks + [s for s in a.scripts
                     if s[2].startswith('PYSOURCE') and os.path.basename(s[1]) == script],
        a.binaries,
        a.datas,
        [],
        name=name,
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=False,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=True,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=bc.ICON,
        version=bc.make_version_info(name, bc.read_version(ROOT, script), description),
    )
