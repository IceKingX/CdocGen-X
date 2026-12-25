# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# cdocgen-gui.spec
#
#   桌面窗口版的 PyInstaller 打包脚本, 生成单文件的无控制台程序
#
#   用法:  build_exe.bat                               一键构建
#          pyinstaller --noconfirm cdocgen-gui.spec    单独构建桌面版
#
#   产物:  dist\cdocgen-gui.exe   双击运行; 使用说明 HTML(图片已内嵌)随 exe 打包
#
#   命令行版见 cdocgen.spec, 两者的公共部分在 build_common.py
# -----------------------------------------------------------------------------

import os
import sys

sys.path.insert(0, SPECPATH)   # 让 spec 能引用打包的公共部分
import build_common as bc  # noqa: E402

ROOT = SPECPATH  # 由 PyInstaller 注入: spec 文件所在目录

# 随 exe 打包的资源: 图标、使用说明 HTML(图片已内嵌, 不再打包 Markdown / doc\images)
datas = [(os.path.join(ROOT, bc.ICON), '.')]
help_file = os.path.join(ROOT, bc.HELP_HTML)
if os.path.isfile(help_file):
    datas.append((help_file, '.'))
# Word 输出用的模板: Visio 图纸底稿和 Word 文档模板
tpl_dir = os.path.join(ROOT, 'gui', 'templates')
if os.path.isdir(tpl_dir):
    datas += [(os.path.join(tpl_dir, f), 'gui/templates')
              for f in sorted(os.listdir(tpl_dir)) if f.lower().endswith(('.vdx', '.docx'))]

print('>>> 预生成 ply 语法表: %s' % ', '.join(bc.PLY_TABS), flush=True)
bc.prewarm_ply_tabs(ROOT)

# 流程图只画成 PNG. pillow 自带的其它图片格式用不到, 排除掉免得 exe 白白变大
# (仅 AVIF 一个组件就接近 8 MB). pillow 读写图片时按需导入这些插件, 导入不成会自动跳过.
PIL_UNUSED = ['PIL.AvifImagePlugin', 'PIL._avif', 'PIL.WebPImagePlugin', 'PIL._webp',
              'PIL.Jpeg2KImagePlugin', 'PIL.ImageCms', 'PIL._imagingcms']

a = Analysis(
    ['cdocgen_gui.py'],
    pathex=[ROOT],
    binaries=[],
    datas=datas,
    hiddenimports=bc.PLY_TABS,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=PIL_UNUSED,
    noarchive=False,
)
pyz = PYZ(a.pure)

EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name='cdocgen-gui',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=bc.ICON,
    version=bc.make_version_info(
        'cdocgen-gui', bc.read_version(ROOT, os.path.join('gui', 'lwuitk.py'), 'GUI_VERSION'),
        'cdocgen文档生成工具(桌面版)'),
)
