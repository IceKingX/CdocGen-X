#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# cdocgen 桌面版入口: 双击 exe 或执行 python cdocgen_gui.py 启动窗口界面
#
# 支持把 .c 文件或目录拖到 exe 图标上(或作为参数传入), 启动后自动填入源文件列表:
#
#   cdocgen-gui.exe D:\proj\src\main.c D:\proj\src\comm -o D:\proj\doc\详细设计.md
#
# 再加上 --run, 打开窗口后直接开始生成, 适合做成快捷方式:
#
#   cdocgen-gui.exe D:\proj\src\*.c -o D:\proj\doc\详细设计.md --run
#

from gui.lwuitk import main

if __name__ == "__main__":
    main()
