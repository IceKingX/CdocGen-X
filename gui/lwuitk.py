#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# lwuitk.py
#
#   cdocgen 的桌面窗口界面, 基于 python 自带的 tkinter, 界面本身不引入第三方依赖
#
#   界面不重复实现解析逻辑: 生成时在后台线程中调用 app.cmarkdown.CMarddownDoc,
#   与命令行版 cdocgen.py 走的是同一段代码, 所以输出完全一致.
#   流程图可以选"保存为图片": 由 gui.flowchart 把内核生成的 PlantUML 文本画成 PNG,
#   不需要 Java 和 PlantUML, 也不需要联网(画图用到 pillow).
#
#   入口脚本: cdocgen_gui.py
#
#   实现上的几点约定:
#     1. 解析器内部大量使用 print 输出信息, 而打包成无控制台的 exe 之后
#        sys.stdout/sys.stderr 为 None, 直接 print 会出错. 所以生成期间把
#        sys.stdout/sys.stderr 顶替为 LogWriter, 把输出逐行送进日志框.
#     2. tkinter 不是线程安全的, 后台线程只往队列里放消息,
#        由主线程定时取出消息刷新界面.
#     3. 窗口内拖入文件用 OLE IDropTarget(pywin32, 与资源管理器同一套);
#        列表等子控件也要注册, 否则拖上去没反应; 关闭时 RevokeDragDrop.
# -----------------------------------------------------------------------------

import codecs
import fnmatch
import gc
import glob
import io
import json
import locale
import os
import concurrent.futures
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, ttk

try:
    from . import flowchart
    from . import func_index
    from . import update as app_update
    from . import visio_out, word_out
except ImportError:                      # 不作为包导入时(例如直接运行本文件)
    import flowchart
    import func_index
    import update as app_update
    import visio_out, word_out

GUI_VERSION = "0.2.53.2026.12"  # 桌面界面版本
# 智能模式: 按名单从代码目录提取函数实现到 yy.mm.dd-hh.mm.ss.c, 再衔接常规模式生成
FUNC_SELECT_ENABLED = True

HELP_HTML = 'README.cdocgen-gui.html'  # 使用说明(仅维护 HTML, 图片已内嵌)
DEFAULT_OUTPUT = 'auto_output.md'    # 与命令行版的默认输出文件名保持一致
POLL_MS = 80                          # 主线程读取后台消息队列的间隔(毫秒)
MAX_LOG_LINES = 20000                 # 日志框保留的最大行数, 超出后丢弃最早的
MAX_LISTED_FUNCS = 50                 # 日志中每个文件最多逐个列出的函数个数
YIELD_INTERVAL = 0.04                # 解析时每隔这么多秒主动停顿一下, 让界面保持流畅
YIELD_SECONDS = 0.002                 # 每次停顿的时长
OPEN_FADE_STEPS = 14                  # 启动淡入帧数
OPEN_FADE_MS = 16                     # 启动淡入每帧间隔(毫秒)
SYSTEM_THEME_POLL_MS = 2000           # 跟随系统时轮询系统深浅色的间隔
ENC_LABELS = {'auto': '自动', 'gbk': 'GBK', 'utf-8': 'UTF-8'}  # 源文件编码选项: 内部名 -> 界面文字
# 输出格式: Markdown 文档(命令行版的格式, 流程图的画法另选) / Word 文档(函数说明表 + 流程图)
FORMAT_LABELS = {'md': 'Markdown 文档', 'word': 'Word 文档'}
DEFAULT_FORMAT = 'md'
DEFAULT_WORD = 'auto_output.docx'    # Word 文档的默认输出文件名
# Markdown 的流程图方式 / Word 的流程图方式(Visio 对象或 PNG). FLOW_LABELS 合并两边, 方便按内部名查界面文字
MD_FLOW_LABELS = {'image': '图片文件 (PNG)', 'puml': 'PlantUML 代码', 'online': '在线图片链接 (需联网)'}
WORD_FLOW_LABELS = {'visio': 'Visio 对象', 'image': '图片文件 (PNG)'}
FLOW_LABELS = dict(MD_FLOW_LABELS, **WORD_FLOW_LABELS)
DEFAULT_FLOW = 'image'
DEFAULT_WORD_FLOW = 'visio'           # Word 文档默认用可编辑的 Visio 流程图
SCALE_LABELS = {1: '标准 (100%)', 2: '高清 (200%)'}   # 流程图片的分辨率: 内部名(倍数) -> 界面文字
IMAGE_DIR = 'images'                  # 流程图图片的保存目录(在输出文件旁边), 文档里按相对路径引用
# 外观主题偏好: 跟随系统 / 强制浅色 / 强制深色
THEME_PREF_LABELS = {
    'system': '跟随系统设置',
    'light': '浅色模式',
    'dark': '深色模式',
}
DEFAULT_THEME_PREF = 'system'

# 界面配色偏 iOS / 毛玻璃; 蓝与状态色略降饱和, 正文字略抬灰, 长时间看更省眼
# 通过 apply_palette() 在浅/深色板之间切换(模块级可变)
_PALETTES = {
    'light': {
        'bg': '#F2F2F7', 'bg_top': '#FAFAFC', 'card': '#FFFFFF', 'card_border': '#E5E5EA',
        'text': '#3A3A3C', 'secondary': '#8E8E93', 'separator': '#C6C6C8',
        'blue': '#4A7EB0', 'blue_press': '#3D6C98', 'blue_soft': '#E8EEF4',
        'fill': '#F2F2F7', 'fill_press': '#E5E5EA',
        'btn': '#FFFFFF', 'btn_border': '#D1D1D6', 'btn_disabled': '#F7F7F8',
        'btn_press': '#DCE5EE', 'menu_bg': '#FFFFFF', 'menu_sel': '#F2F2F7',
        'track': '#E5E5EA', 'track_on_disabled': '#A8C0D6',
        'picker_disabled': '#EBEBF0', 'picker_arrow_disabled': '#C7C7CC',
        'disabled_fg': '#AEAEB2', 'accent_disabled': '#A8C0D6',
        'entry_focus': '#FFFFFF', 'knob': '#FFFFFF', 'knob_border': '#F2F2F7',
        'ok': '#3D9B5F', 'warn': '#D08920', 'fail': '#D4524A',
    },
    'dark': {
        'bg': '#121214', 'bg_top': '#1C1C1E', 'card': '#1C1C1E', 'card_border': '#38383A',
        'text': '#D8D8DC', 'secondary': '#8E8E93', 'separator': '#48484A',
        'blue': '#6B9BC4', 'blue_press': '#7AA8CE', 'blue_soft': '#1C2834',
        'fill': '#2C2C2E', 'fill_press': '#3A3A3C',
        'btn': '#2C2C2E', 'btn_border': '#48484A', 'btn_disabled': '#1C1C1E',
        'btn_press': '#243040', 'menu_bg': '#2C2C2E', 'menu_sel': '#3A3A3C',
        'track': '#3A3A3C', 'track_on_disabled': '#3A5570',
        'picker_disabled': '#2C2C2E', 'picker_arrow_disabled': '#636366',
        'disabled_fg': '#636366', 'accent_disabled': '#3A5570',
        'entry_focus': '#3A3A3C', 'knob': '#F2F2F7', 'knob_border': '#D1D1D6',
        'ok': '#5BB87A', 'warn': '#D4A04A', 'fail': '#D4706A',
    },
}

UI_BG = UI_BG_TOP = UI_CARD = UI_CARD_BORDER = UI_TEXT = UI_SECONDARY = UI_SEPARATOR = ''
UI_BLUE = UI_BLUE_PRESS = UI_BLUE_SOFT = UI_FILL = UI_FILL_PRESS = ''
UI_BTN = UI_BTN_BORDER = UI_BTN_DISABLED = UI_BTN_PRESS = ''
UI_MENU_BG = UI_MENU_SEL = UI_TRACK = UI_TRACK_ON_DISABLED = ''
UI_PICKER_DISABLED = UI_PICKER_ARROW_DISABLED = UI_DISABLED_FG = ''
UI_ACCENT_DISABLED = UI_ENTRY_FOCUS = UI_KNOB = UI_KNOB_BORDER = ''
STATUS_COLORS = {'normal': '', 'busy': '', 'ok': '', 'warn': '', 'fail': ''}


def apply_palette(name):
    """把模块级 UI_* / STATUS_COLORS 切到浅色或深色板."""
    global UI_BG, UI_BG_TOP, UI_CARD, UI_CARD_BORDER, UI_TEXT, UI_SECONDARY, UI_SEPARATOR
    global UI_BLUE, UI_BLUE_PRESS, UI_BLUE_SOFT, UI_FILL, UI_FILL_PRESS
    global UI_BTN, UI_BTN_BORDER, UI_BTN_DISABLED, UI_BTN_PRESS, UI_MENU_BG, UI_MENU_SEL
    global UI_TRACK, UI_TRACK_ON_DISABLED, UI_PICKER_DISABLED, UI_PICKER_ARROW_DISABLED
    global UI_DISABLED_FG, UI_ACCENT_DISABLED, UI_ENTRY_FOCUS, UI_KNOB, UI_KNOB_BORDER
    p = _PALETTES['dark' if name == 'dark' else 'light']
    UI_BG, UI_BG_TOP = p['bg'], p['bg_top']
    UI_CARD, UI_CARD_BORDER = p['card'], p['card_border']
    UI_TEXT, UI_SECONDARY, UI_SEPARATOR = p['text'], p['secondary'], p['separator']
    UI_BLUE, UI_BLUE_PRESS, UI_BLUE_SOFT = p['blue'], p['blue_press'], p['blue_soft']
    UI_FILL, UI_FILL_PRESS = p['fill'], p['fill_press']
    UI_BTN, UI_BTN_BORDER, UI_BTN_DISABLED = p['btn'], p['btn_border'], p['btn_disabled']
    UI_BTN_PRESS = p['btn_press']
    UI_MENU_BG, UI_MENU_SEL = p['menu_bg'], p['menu_sel']
    UI_TRACK, UI_TRACK_ON_DISABLED = p['track'], p['track_on_disabled']
    UI_PICKER_DISABLED, UI_PICKER_ARROW_DISABLED = p['picker_disabled'], p['picker_arrow_disabled']
    UI_DISABLED_FG, UI_ACCENT_DISABLED = p['disabled_fg'], p['accent_disabled']
    UI_ENTRY_FOCUS, UI_KNOB, UI_KNOB_BORDER = p['entry_focus'], p['knob'], p['knob_border']
    STATUS_COLORS.update(normal=UI_TEXT, busy=UI_BLUE, ok=p['ok'], warn=p['warn'], fail=p['fail'])


def system_prefers_dark():
    """Windows: 读 AppsUseLightTheme; 其它平台默认浅色."""
    if sys.platform != 'win32':
        return False
    try:
        import winreg
        with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
            val, _ = winreg.QueryValueEx(key, 'AppsUseLightTheme')
            return int(val) == 0
    except OSError:
        return False


def resolve_theme(pref):
    """主题偏好 -> 实际色板名 light/dark."""
    if pref == 'dark':
        return 'dark'
    if pref == 'light':
        return 'light'
    return 'dark' if system_prefers_dark() else 'light'


apply_palette('light')  # 导入时先落到浅色, 主窗口启动时再按设置覆盖

_ANSI_RE = re.compile(r'\x1b\[[0-9;]*[A-Za-z]')
_WILDCARD_RE = re.compile(r'[*?\[]')
_ERR_WORDS = ('syntax error', 'illegal character', 'traceback', 'error:')
_BOMS = ((codecs.BOM_UTF8, 'utf-8-sig', 'utf-8'), (codecs.BOM_UTF32_LE, 'utf-32', 'utf-32'),
         (codecs.BOM_UTF32_BE, 'utf-32', 'utf-32'), (codecs.BOM_UTF16_LE, 'utf-16', 'utf-16'),
         (codecs.BOM_UTF16_BE, 'utf-16', 'utf-16'))   # (BOM 字节, 解码用的编码, 显示的编码名)


class GenerationError(Exception):
    """能直接展示给用户看的生成错误, 不需要打印调用栈"""


class IOSSwitch(tk.Frame):
    """偏 iOS 的滑动开关: 替代 ttk.Checkbutton 的方框打叉.

    绑定 BooleanVar; 支持 config(state=...) 以便生成期间禁用.
    """

    def __init__(self, parent, text='', variable=None, command=None,
                 bg=UI_CARD, scale_fn=None, font=None, **kw):
        super().__init__(parent, bg=bg, highlightthickness=0, **kw)
        self._var = variable if variable is not None else tk.BooleanVar(value=False)
        self._command = command
        self._bg = bg
        self._enabled = True
        self._alive = True
        self._anim = None
        s = scale_fn or (lambda n: n)
        # 注意: 不能用 self._w, 那是 Tk 控件路径名
        self._track_w = max(36, s(40))
        self._track_h = max(20, s(22))
        self._pad = max(2, s(2))
        self._knob = max(16, s(18))
        self._steps = 8

        self._canvas = tk.Canvas(
            self, width=self._track_w, height=self._track_h, bg=bg,
            highlightthickness=0, bd=0, cursor='hand2')
        self._canvas.pack(side='left')
        self._label = tk.Label(
            self, text=text, bg=bg, fg=UI_TEXT, cursor='hand2',
            font=font or ('Segoe UI', max(9, s(10))))
        self._label.pack(side='left', padx=(s(8), 0))

        self._canvas.bind('<Button-1>', self._on_click)
        self._label.bind('<Button-1>', self._on_click)
        self._var_trace = self._var.trace_add('write', lambda *_: self._draw(animate=True))
        self._progress = 1.0 if self._var.get() else 0.0
        self._draw(animate=False)

    def destroy(self):
        self._alive = False
        if self._anim is not None:
            try:
                self.after_cancel(self._anim)
            except (tk.TclError, ValueError):
                pass
            self._anim = None
        if getattr(self, '_var_trace', None) is not None:
            try:
                self._var.trace_remove('write', self._var_trace)
            except (tk.TclError, AttributeError, TypeError):
                pass
            self._var_trace = None
        try:
            super().destroy()
        except tk.TclError:
            pass

    def config(self, **kw):
        """兼容 set_busy: config(state='disabled'|'normal')."""
        if 'state' in kw:
            state = str(kw.pop('state')).lower()
            self._enabled = state not in ('disabled', '0')
            if getattr(self, '_alive', True) and self.winfo_exists():
                self._canvas.configure(cursor='hand2' if self._enabled else 'arrow')
                self._label.configure(cursor='hand2' if self._enabled else 'arrow',
                                      fg=UI_TEXT if self._enabled else UI_SECONDARY)
                self._draw(animate=False)
        if kw:
            super().config(**kw)

    configure = config

    def set_chrome_bg(self, bg):
        """主题切换时刷新底色与绘制色."""
        self._bg = bg
        try:
            self.configure(bg=bg)
            self._canvas.configure(bg=bg)
            self._label.configure(bg=bg, fg=UI_TEXT if self._enabled else UI_SECONDARY)
        except tk.TclError:
            return
        self._draw(animate=False)

    def refresh_caption(self):
        """窗口刚显示时, 开关文字偶发只铺了底色没有画出字. 重设文字并让标签立刻重画."""
        try:
            if not getattr(self, '_alive', True) or not self._label.winfo_exists():
                return
            self._label.configure(text=self._label.cget('text'))
            if sys.platform == 'win32' and self._label.winfo_ismapped():
                import ctypes
                hwnd = int(self._label.winfo_id())
                ctypes.windll.user32.InvalidateRect(hwnd, None, True)
                ctypes.windll.user32.UpdateWindow(hwnd)
        except (tk.TclError, ValueError, OSError):
            pass

    def _on_click(self, _event=None):
        if not self._enabled or not getattr(self, '_alive', True):
            return
        self._var.set(not bool(self._var.get()))
        if self._command:
            self._command()

    def _draw(self, animate=False):
        if not getattr(self, '_alive', True):
            return
        on = bool(self._var.get())
        target = 1.0 if on else 0.0
        if self._anim is not None:
            try:
                self.after_cancel(self._anim)
            except (tk.TclError, ValueError):
                pass
            self._anim = None
        if not animate or abs(self._progress - target) < 0.01:
            self._progress = target
            self._paint()
            return

        start = self._progress
        steps = self._steps

        def tick(i=0):
            if not getattr(self, '_alive', True):
                self._anim = None
                return
            t = (i + 1) / steps
            # ease-out
            t = 1 - (1 - t) * (1 - t)
            self._progress = start + (target - start) * t
            self._paint()
            if i + 1 < steps:
                self._anim = self.after(16, lambda: tick(i + 1))
            else:
                self._progress = target
                self._anim = None
                self._paint()

        tick(0)

    def _paint(self):
        if not getattr(self, '_alive', True):
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        c = self._canvas
        try:
            c.delete('all')
        except tk.TclError:
            return
        w, h, pad, knob = self._track_w, self._track_h, self._pad, self._knob
        p = self._progress
        # 轨道色: 关灰 -> 开蓝
        if self._enabled:
            track = _blend_hex(UI_TRACK, UI_BLUE, p)
        else:
            track = _blend_hex(UI_TRACK, UI_TRACK_ON_DISABLED, p)
        # 圆角胶囊: 左右圆 + 中间矩形
        r = h / 2
        c.create_oval(0, 0, h, h, fill=track, outline=track)
        c.create_oval(w - h, 0, w, h, fill=track, outline=track)
        c.create_rectangle(r, 0, w - r, h, fill=track, outline=track)
        # 滑块
        x0 = pad + (w - knob - 2 * pad) * p
        y0 = (h - knob) / 2
        c.create_oval(x0, y0, x0 + knob, y0 + knob,
                      fill=UI_KNOB, outline=UI_KNOB_BORDER)


class HoverTip:
    """简易悬停提示: 鼠标移入后短暂延迟弹出 tips."""

    def __init__(self, widget, text, delay_ms=350):
        self.widget = widget
        self.text = text
        self.delay_ms = delay_ms
        self._after = None
        self._tip = None
        self._bind_tree(widget)

    def _bind_tree(self, w):
        w.bind('<Enter>', self._schedule, add='+')
        w.bind('<Leave>', self._hide, add='+')
        try:
            children = w.winfo_children()
        except tk.TclError:
            return
        for child in children:
            self._bind_tree(child)

    def _schedule(self, _event=None):
        self._cancel()
        try:
            self._after = self.widget.after(self.delay_ms, self._show)
        except tk.TclError:
            self._after = None

    def _cancel(self):
        if self._after is not None:
            try:
                self.widget.after_cancel(self._after)
            except (tk.TclError, ValueError):
                pass
            self._after = None

    def _hide(self, _event=None):
        self._cancel()
        if self._tip is not None:
            try:
                self._tip.destroy()
            except tk.TclError:
                pass
            self._tip = None

    def _show(self):
        self._after = None
        if self._tip is not None:
            return
        try:
            if not self.widget.winfo_exists():
                return
            x = self.widget.winfo_rootx() + 8
            y = self.widget.winfo_rooty() + self.widget.winfo_height() + 4
        except tk.TclError:
            return
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        tip.wm_attributes('-topmost', True)
        tip.wm_geometry(f'+{x}+{y}')
        lbl = tk.Label(
            tip, text=self.text, justify='left',
            background='#333333', foreground='#FFFFFF',
            relief='solid', borderwidth=0,
            font=('Segoe UI', 9), padx=8, pady=4)
        lbl.pack()
        self._tip = tip


class IOSProgressBar(tk.Frame):
    """偏 iOS 的不确定进度条: 圆角细轨 + 蓝色滑块平滑来回滑动.

    兼容 ttk.Progressbar 的常用用法: start() / stop() / pack() / pack_forget().
    """

    def __init__(self, parent, length=180, bg=UI_BG, scale_fn=None, **kw):
        super().__init__(parent, bg=bg, highlightthickness=0, **kw)
        s = scale_fn or (lambda n: n)
        self._bg = bg
        self._alive = True
        self._running = False
        self._anim = None
        self._phase = 0.0
        # 注意: 不能用 self._w / self._h, 那是 Tk 控件路径名与高度内部属性
        self._track_w = max(96, int(length))
        self._track_h = max(4, s(5))
        self._knob_ratio = 0.36
        self._cv = tk.Canvas(
            self, width=self._track_w, height=self._track_h, bg=bg,
            highlightthickness=0, bd=0)
        # 上下留白, 与状态文字行高大致对齐, 避免贴顶显得发飘
        pad_y = max(0, (s(18) - self._track_h) // 2)
        self._cv.pack(pady=pad_y)
        self._paint(0.0)

    def destroy(self):
        self._alive = False
        self.stop()
        try:
            super().destroy()
        except tk.TclError:
            pass

    def set_chrome_bg(self, bg):
        """主题切换时刷新底色与轨道色."""
        self._bg = bg
        try:
            self.configure(bg=bg)
            self._cv.configure(bg=bg)
        except tk.TclError:
            return
        if self._running:
            ping = self._phase * 2.0
            u = ping if ping <= 1.0 else (2.0 - ping)
            u = u * u * (3.0 - 2.0 * u)
            self._paint(u)
        else:
            self._paint(0.0)

    def start(self, _interval=None):
        """开始不确定进度动画. _interval 仅为兼容 ttk API, 实际按约 60fps 刷新."""
        if self._running:
            return
        self._running = True
        self._phase = 0.0
        self._tick()

    def stop(self):
        self._running = False
        if self._anim is not None:
            try:
                self.after_cancel(self._anim)
            except (tk.TclError, ValueError):
                pass
            self._anim = None
        if getattr(self, '_alive', True):
            self._paint(0.0)

    def _tick(self):
        if not self._running or not getattr(self, '_alive', True):
            return
        # 一个来回约 1.4 秒
        self._phase = (self._phase + 0.012) % 1.0
        # 0→1→0 的往返, 再用 smoothstep 让两端减速更自然
        ping = self._phase * 2.0
        u = ping if ping <= 1.0 else (2.0 - ping)
        u = u * u * (3.0 - 2.0 * u)
        self._paint(u)
        try:
            self._anim = self.after(16, self._tick)
        except tk.TclError:
            self._anim = None

    def _rounded_capsule(self, x0, y0, x1, y1, fill):
        """画水平圆角胶囊(左右半圆 + 中间矩形)."""
        c = self._cv
        h = y1 - y0
        r = h / 2.0
        if x1 - x0 <= h:
            # 太短时退化成圆
            cx = (x0 + x1) / 2.0
            c.create_oval(cx - r, y0, cx + r, y1, fill=fill, outline=fill)
            return
        c.create_oval(x0, y0, x0 + h, y1, fill=fill, outline=fill)
        c.create_oval(x1 - h, y0, x1, y1, fill=fill, outline=fill)
        c.create_rectangle(x0 + r, y0, x1 - r, y1, fill=fill, outline=fill)

    def _paint(self, u):
        if not getattr(self, '_alive', True):
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        c = self._cv
        try:
            c.delete('all')
        except tk.TclError:
            return
        w, h = self._track_w, self._track_h
        # 轨道
        self._rounded_capsule(0, 0, w, h, UI_TRACK)
        if not self._running and u <= 0.001:
            return
        knob = max(h * 1.6, w * self._knob_ratio)
        travel = max(0.0, w - knob)
        x0 = travel * u
        self._rounded_capsule(x0, 0, x0 + knob, h, UI_BLUE)


def _blend_hex(c0, c1, t):
    """两色按 t∈[0,1] 插值, 返回 #RRGGBB."""
    t = 0.0 if t < 0 else 1.0 if t > 1 else t
    a = c0.lstrip('#')
    b = c1.lstrip('#')
    rgb = tuple(int(int(a[i:i + 2], 16) * (1 - t) + int(b[i:i + 2], 16) * t)
                for i in (0, 2, 4))
    return '#%02x%02x%02x' % rgb


class IOSPicker(tk.Frame):
    """偏 iOS 的胶囊选择器, 替代难看的 ttk.Combobox.

    兼容常用 Combobox API: config(values/state), cget, instate, bind(<<ComboboxSelected>>).
    """

    def __init__(self, parent, textvariable=None, values=(), width=12,
                 state='readonly', command=None, bg=UI_CARD, scale_fn=None,
                 font=None, **kw):
        super().__init__(parent, bg=bg, highlightthickness=0, **kw)
        self._var = textvariable if textvariable is not None else tk.StringVar()
        self._values = list(values)
        self._command = command
        self._bindings = []
        self._enabled = str(state).lower() not in ('disabled', '0')
        self._alive = True
        self._popup = None
        self._shield = None
        self._char_w = max(4, int(width))
        s = scale_fn or (lambda n: n)
        self._scale_fn = s
        self._font = font or ('Segoe UI', max(9, s(10)))
        self._pad_x = s(10)
        self._pad_y = s(5)
        self._radius = s(8)
        self._min_h = s(28)

        # 用 Canvas 画圆角胶囊 + 文字 + 箭头
        approx = max(s(72), int(self._char_w * s(8)) + s(36))
        self._cv = tk.Canvas(
            self, width=approx, height=self._min_h, bg=bg,
            highlightthickness=0, bd=0, cursor='hand2')
        self._cv.pack()
        self._cv.bind('<Button-1>', self._on_click)
        self._var_trace = self._var.trace_add('write', lambda *_: self._redraw())
        self._redraw()

    def destroy(self):
        self._alive = False
        self._close_popup()
        if getattr(self, '_var_trace', None) is not None:
            try:
                self._var.trace_remove('write', self._var_trace)
            except (tk.TclError, AttributeError, TypeError):
                pass
            self._var_trace = None
        try:
            super().destroy()
        except tk.TclError:
            pass

    def set_chrome_bg(self, bg):
        """主题切换时刷新底色与胶囊绘制."""
        try:
            self.configure(bg=bg)
            self._cv.configure(bg=bg)
        except tk.TclError:
            return
        self._redraw()

    def config(self, **kw):
        if 'values' in kw:
            self._values = list(kw.pop('values') or ())
        if 'state' in kw:
            state = str(kw.pop('state')).lower()
            self._enabled = state not in ('disabled', '0')
            try:
                self._cv.configure(cursor='hand2' if self._enabled else 'arrow')
            except tk.TclError:
                pass
            self._redraw()
        if 'textvariable' in kw:
            # 一般不会换, 忽略
            kw.pop('textvariable')
        if kw:
            super().config(**kw)
        return self

    configure = config

    def cget(self, key):
        key = str(key)
        if key == 'values':
            return tuple(self._values)
        if key == 'state':
            return 'readonly' if self._enabled else 'disabled'
        if key == 'textvariable':
            return self._var
        return super().cget(key)

    def instate(self, statespec):
        """兼容 ttk: instate(['disabled']) -> True/False."""
        wanted = {str(x) for x in statespec}
        cur = set()
        if not self._enabled:
            cur.add('disabled')
        else:
            cur.add('readonly')
            cur.add('!disabled')
        # ttk: 全部匹配才为 True
        return wanted <= cur or (wanted == {'disabled'} and not self._enabled)

    def bind(self, sequence=None, func=None, add=None):
        if sequence == '<<ComboboxSelected>>' and func is not None:
            self._bindings.append(func)
            return None
        return super().bind(sequence, func, add)

    def _on_click(self, _event=None):
        if not self._enabled or not self._alive:
            return
        if self._popup is not None:
            self._close_popup()
            return
        self._open_popup()

    def _redraw(self):
        if not getattr(self, '_alive', True):
            return
        try:
            if not self.winfo_exists():
                return
        except tk.TclError:
            return
        cv = self._cv
        text = self._var.get() or ''
        # 按文字测算宽度
        try:
            tw = tkfont.Font(font=self._font).measure(text)
        except tk.TclError:
            tw = len(text) * 8
        need = max(self._scale_fn(72), tw + self._scale_fn(36))
        h = self._min_h
        cv.configure(width=need, height=h)
        cv.delete('all')
        fill = UI_FILL if self._enabled else UI_PICKER_DISABLED
        fg = UI_TEXT if self._enabled else UI_SECONDARY
        arrow = UI_SECONDARY if self._enabled else UI_PICKER_ARROW_DISABLED
        self._round_rect(cv, 0, 0, need - 1, h - 1, self._radius, fill=fill, outline=fill)
        cv.create_text(self._pad_x, h // 2, anchor='w', text=text, fill=fg, font=self._font)
        # 小三角箭头
        ax = need - self._scale_fn(14)
        ay = h // 2
        cv.create_polygon(
            ax - self._scale_fn(4), ay - self._scale_fn(2),
            ax + self._scale_fn(4), ay - self._scale_fn(2),
            ax, ay + self._scale_fn(3),
            fill=arrow, outline=arrow)

    @staticmethod
    def _round_rect(cv, x1, y1, x2, y2, r, **kw):
        r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
        pts = [
            x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
            x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
            x1, y2, x1, y2 - r, x1, y1 + r, x1, y1,
        ]
        return cv.create_polygon(pts, smooth=True, **kw)

    def _open_popup(self):
        self._close_popup()
        if not self._values:
            return
        s = self._scale_fn
        try:
            self.update_idletasks()
            x = self.winfo_rootx()
            y = self.winfo_rooty() + self.winfo_height() + s(4)
            top = self.winfo_toplevel()
            top.update_idletasks()
            tx, ty = top.winfo_rootx(), top.winfo_rooty()
            tw, th = max(1, top.winfo_width()), max(1, top.winfo_height())
        except tk.TclError:
            return

        # 透明遮罩盖住主窗口: 点菜单外即关闭, 且不用 grab_set(会锁死其它按钮)
        shield = tk.Toplevel(top)
        shield.withdraw()
        shield.overrideredirect(True)
        try:
            shield.attributes('-alpha', 0.01)
        except tk.TclError:
            pass
        shield.geometry(f'{tw}x{th}+{tx}+{ty}')
        shield.bind('<Button-1>', lambda e: self._close_popup())
        shield.bind('<Button-3>', lambda e: self._close_popup())
        shield.bind('<Escape>', lambda e: self._close_popup())
        self._shield = shield

        pop = tk.Toplevel(top)
        pop.withdraw()
        pop.overrideredirect(True)
        try:
            pop.attributes('-topmost', True)
        except tk.TclError:
            pass
        try:
            pop.configure(bg=UI_CARD_BORDER)
        except tk.TclError:
            pass
        self._popup = pop

        wrap = tk.Frame(pop, bg=UI_MENU_BG, highlightthickness=0,
                        padx=s(1), pady=s(1))
        wrap.pack(fill='both', expand=True, padx=1, pady=1)

        max_tw = 0
        font = self._font
        measure = tkfont.Font(font=font)
        for v in self._values:
            max_tw = max(max_tw, measure.measure(v))
        menu_w = max(self.winfo_width(), max_tw + s(48))

        current = self._var.get()
        for v in self._values:
            row = tk.Frame(wrap, bg=UI_MENU_BG, cursor='hand2')
            row.pack(fill='x')
            lbl = tk.Label(row, text=v, bg=UI_MENU_BG, fg=UI_TEXT, font=font,
                           anchor='w', padx=s(12), pady=s(7))
            lbl.pack(side='left', fill='x', expand=True)
            mark = tk.Label(row, text='✓' if v == current else '', bg=UI_MENU_BG,
                            fg=UI_BLUE, font=font, padx=s(10))
            mark.pack(side='right')

            def _enter(e, r=row, a=lbl, b=mark):
                r.configure(bg=UI_MENU_SEL)
                a.configure(bg=UI_MENU_SEL)
                b.configure(bg=UI_MENU_SEL)

            def _leave(e, r=row, a=lbl, b=mark):
                r.configure(bg=UI_MENU_BG)
                a.configure(bg=UI_MENU_BG)
                b.configure(bg=UI_MENU_BG)

            def _pick(e, value=v):
                self._choose(value)

            for w in (row, lbl, mark):
                w.bind('<Enter>', _enter)
                w.bind('<Leave>', _leave)
                w.bind('<Button-1>', _pick)

        pop.update_idletasks()
        h = wrap.winfo_reqheight() + 2
        pop.geometry(f'{menu_w}x{h}+{x}+{y}')
        pop.bind('<Escape>', lambda e: self._close_popup())
        shield.deiconify()
        pop.deiconify()
        try:
            pop.lift(shield)
            pop.focus_force()
        except tk.TclError:
            pass

    def _choose(self, value):
        self._var.set(value)
        self._close_popup()
        self._redraw()
        if self._command:
            self._command()
        for fn in list(self._bindings):
            try:
                fn(None)
            except TypeError:
                fn()

    def _close_popup(self):
        pop = self._popup
        shield = self._shield
        self._popup = None
        self._shield = None
        for win in (pop, shield):
            if win is None:
                continue
            try:
                win.grab_release()
            except tk.TclError:
                pass
            try:
                win.destroy()
            except tk.TclError:
                pass


# -----------------------------------------------------------------------------
#   工具函数
# -----------------------------------------------------------------------------
def core_version():
    """cdocgen 内核版本, 即命令行版 cdocgen.py 中的 __version__"""
    from cdocgen import __version__
    return __version__


def is_frozen():
    """是否运行在 PyInstaller 打包后的 exe 中"""
    return getattr(sys, 'frozen', False)


def resource_dir():
    """资源文件所在目录: 打包后是解压临时目录, 源码运行时是项目根目录"""
    if is_frozen():
        return sys._MEIPASS
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def to_abs(path):
    """转成绝对路径. 打包后相对路径以 exe 所在目录为基准, 避免落在不可写的系统目录"""
    if os.path.isabs(path):
        return os.path.normpath(path)
    base = os.path.dirname(sys.executable) if is_frozen() else os.getcwd()
    return os.path.normpath(os.path.join(base, path))


def enable_dpi_awareness():
    """开启高DPI感知, 避免在缩放比例大于100%的屏幕上界面模糊"""
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # Win8.1及以上
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def enable_modern_chrome(root, dark=False):
    """Windows 11: 圆角窗口 + 亚克力/毛玻璃标题栏; 旧系统静默跳过."""
    if sys.platform != 'win32':
        return
    try:
        import ctypes
    except Exception:
        return
    try:
        root.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = int(root.winfo_id())
        # Tk 子句柄向上找到顶层 HWND, 再交给 DWM
        GA_ROOT = 2
        top = user32.GetAncestor(hwnd, GA_ROOT)
        if top:
            hwnd = int(top)
        dwmapi = ctypes.windll.dwmapi
        # DWMWA_WINDOW_CORNER_PREFERENCE=33, DWMWCP_ROUND=2
        corner = ctypes.c_int(2)
        dwmapi.DwmSetWindowAttribute(hwnd, 33, ctypes.byref(corner), ctypes.sizeof(corner))
        # DWMWA_SYSTEMBACKDROP_TYPE=38: 2=Mica, 3=Acrylic, 4=Tabbed
        backdrop = ctypes.c_int(3)
        dwmapi.DwmSetWindowAttribute(hwnd, 38, ctypes.byref(backdrop), ctypes.sizeof(backdrop))
        # 标题栏深浅 (DWMWA_USE_IMMERSIVE_DARK_MODE=20)
        dark_flag = ctypes.c_int(1 if dark else 0)
        dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_flag), ctypes.sizeof(dark_flag))
    except Exception:
        pass


def paths_from_hdrop(hdrop):
    """从 HDROP 句柄取出路径列表(宽字符, 支持中文)."""
    import ctypes
    shell32 = ctypes.windll.shell32
    count = shell32.DragQueryFileW(hdrop, 0xFFFFFFFF, None, 0)
    paths = []
    for i in range(count):
        n = shell32.DragQueryFileW(hdrop, i, None, 0)
        buf = ctypes.create_unicode_buffer(n + 1)
        shell32.DragQueryFileW(hdrop, i, buf, n + 1)
        if buf.value:
            paths.append(buf.value)
    return paths


def paths_from_dropfiles_blob(data):
    """解析 DROPFILES 内存块(GetData(CF_HDROP) 常见返回)为路径列表."""
    import struct
    if not data or len(data) < 20:
        return []
    p_files, _x, _y, _nc, f_wide = struct.unpack_from('<IiiII', data, 0)
    if p_files < 0 or p_files >= len(data):
        return []
    blob = data[p_files:]
    text = blob.decode('utf-16-le' if f_wide else 'mbcs', 'ignore')
    return [p for p in text.split('\0') if p]


def _drop_point(point, rest=()):
    """OLE Drop 的屏幕坐标. pywin32 传入的是 (x, y)."""
    try:
        if isinstance(point, (tuple, list)) and len(point) >= 2:
            return int(point[0]), int(point[1])
        if rest:
            return int(point), int(rest[0])
    except (TypeError, ValueError):
        pass
    return None


def _drop_has_files(dataobj):
    """拖入的数据里是否有文件路径. QueryGetData 要传 FORMATETC 元组."""
    import pythoncom
    import win32con
    formats = (
        (win32con.CF_HDROP, None, pythoncom.DVASPECT_CONTENT, -1, pythoncom.TYMED_HGLOBAL),
        win32con.CF_HDROP,
    )
    for fmt in formats:
        try:
            dataobj.QueryGetData(fmt)
            return True
        except Exception:
            continue
    return False


def extract_drop_paths(dataobj):
    """从 OLE IDataObject 取出拖入的文件/目录路径.

    pywin32 的 GetData(CF_HDROP) 通常返回带 .data 的 STGMEDIUM, .data 是 DROPFILES
    二进制或 HDROP 句柄, 不是现成的路径列表; 以前按 list/str 解析会得到空列表,
    表现就是允许拖入但松手后列表不变.
    """
    import pythoncom
    import win32con
    formats = (
        (win32con.CF_HDROP, None, pythoncom.DVASPECT_CONTENT, -1, pythoncom.TYMED_HGLOBAL),
        win32con.CF_HDROP,
    )
    data = None
    for fmt in formats:
        try:
            data = dataobj.GetData(fmt)
            break
        except Exception:
            continue
    if data is None:
        return []
    raw = data.data if hasattr(data, 'data') else data
    if isinstance(raw, (list, tuple)):
        out = []
        for p in raw:
            if isinstance(p, bytes):
                out.append(p.decode('mbcs', 'ignore'))
            elif p:
                out.append(str(p))
        return out
    if isinstance(raw, int):
        try:
            return paths_from_hdrop(raw)
        except Exception:
            return []
    if isinstance(raw, (bytes, bytearray, memoryview)):
        return paths_from_dropfiles_blob(bytes(raw))
    if isinstance(raw, str):
        return [p for p in raw.split('\0') if p]
    return []


def split_patterns(text):
    """把"文件类型"框的内容拆成模式列表, 支持 ; , 或空格分隔"""
    pats = [p.strip() for p in re.split(r'[;,\s]+', text or '') if p.strip()]
    return pats or ['*.c']


def collect_files(paths, patterns, recursive):
    """把文件/目录/通配符展开为绝对路径列表, 去重并保持输入的先后顺序"""
    ret = []
    seen = set()

    def add(path):
        if os.path.isfile(path):
            ap = os.path.normpath(os.path.abspath(path))
            if ap not in seen:
                seen.add(ap)
                ret.append(ap)

    def wanted(name):
        return any(fnmatch.fnmatch(name, pat) for pat in patterns)

    for p in paths:
        if os.path.isdir(p):
            if recursive:
                for root, dirs, names in os.walk(p):
                    dirs[:] = sorted(d for d in dirs if not d.startswith('.'))
                    for name in sorted(names):
                        if wanted(name):
                            add(os.path.join(root, name))
            else:
                for name in sorted(os.listdir(p)):
                    if wanted(name):
                        add(os.path.join(p, name))
        elif _WILDCARD_RE.search(p):
            for f in sorted(glob.glob(p)):
                add(f)
        else:
            add(p)
    return ret


def _to_text(text):
    """换行统一成 \\n, 与命令行版按文本方式读文件的效果一致"""
    return text.replace('\r\n', '\n').replace('\r', '\n')


def decode_source(raw, hint='auto'):
    """把源文件的内容解码成文本, 返回 (文本, 实际使用的编码). 解不开时抛 UnicodeDecodeError.

    cdocgen 内部是"先按 GBK 读, 读不通再按 UTF-8 读". UTF-8 文件里的中文只要字节恰好能拼成
    合法的 GBK, 就会被当成 GBK 读成乱码(例如"干活"变成"骞叉椿"), 而且是否乱码取决于具体
    是哪几个汉字, 所以这里自己判断:
      1. 带 BOM: 按 BOM 对应的编码读
      2. 能按 UTF-8 严格解开, 就按 UTF-8 读. 例外: 解出来的字符全在 U+00FF 以内(清一色的
         欧洲字母)时, 更像是一个 GBK 文件被错当成了 UTF-8(GBK 的"路"是 C2 B7, 恰好是
         UTF-8 的"·"), 改按 GBK 读
      3. 其余按 GBK 读, 与命令行版一致
      4. 若 UTF-8 与 GBK 严格都失败(常见于同一文件混用两种中文编码), 在替换字符占比不高时
         按替换更少的一侧容错解码, 编码名带 '+' 后缀(如 gbk+); 替换过多或含空字符仍报错
    不带 BOM 的 UTF-16 文件, 字节往往恰好能被当成 UTF-8 或 GBK "解开", 得到夹着空字符的乱码,
    所以解出来的内容里只要有空字符就按无法识别处理.
    hint 为 'gbk' 或 'utf-8' 时不做判断, 直接按指定的编码读.
    """

    def finish(text, enc):
        if '\x00' in text:
            raise UnicodeDecodeError(enc, raw, 0, 1, '内容里含有空字符(0x00), 不是普通的文本文件')
        return _to_text(text), enc

    def soft_decode():
        """混编码/局部坏字节: 选替换更少的一侧; 替换超过约 2% 仍视为无法识别."""
        cands = []
        for enc, label in (('gbk', 'gbk'), ('utf-8', 'utf-8')):
            text = raw.decode(enc, errors='replace')
            cands.append((text.count('\ufffd'), label, text))
        cands.sort(key=lambda x: x[0])
        bad, label, text = cands[0]
        # 纯乱码(如 \xff\xff)替换比例极高仍拒绝; 局部混编码(替换不多)则容错
        if not raw or bad == len(text) or (bad * 10 > len(raw) and bad >= 8):
            raise UnicodeDecodeError(
                label, raw, 0, 1, '既不是合法的 UTF-8 也不是合法的 GBK')
        return finish(text, label + '+')

    if hint == 'utf-8':
        return finish(raw.decode('utf-8-sig'), 'utf-8')
    if hint == 'gbk':
        return finish(raw.decode('gbk'), 'gbk')
    for bom, enc, label in _BOMS:
        if raw.startswith(bom):
            return _to_text(raw.decode(enc)), label
    if raw.isascii():
        return finish(raw.decode('ascii'), 'ascii')
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        try:
            return finish(raw.decode('gbk'), 'gbk')
        except UnicodeDecodeError:
            return soft_decode()
    if all(ord(c) <= 0xFF for c in text):
        try:
            return finish(raw.decode('gbk'), 'gbk')
        except UnicodeDecodeError:
            pass
    return finish(text, 'utf-8')


def has_code(text):
    """去掉注释、预处理指令和空白后, 文件里是否还有内容.

    空文件或只有注释的文件会让解析器直接崩溃, 所以要先挑出来.
    """
    t = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    t = re.sub(r'//[^\n]*', '', t)
    t = re.sub(r'(?m)^[ \t]*#[^\n]*', '', t)
    return bool(t.strip())


def prepare_keyword_file(path):
    """把关键字文件转存为系统编码的临时文件, 返回(实际使用的路径, 临时文件或None).

    cdocgen 内部按系统编码读取关键字文件, 一旦解码失败就整体忽略该文件而不报错,
    所以含 UTF-8 中文注释或带 BOM 的文件都会让关键字设置悄悄失效, 这里先转好编码.
    """
    with open(path, 'rb') as f:
        raw = f.read()
    enc_sys = locale.getpreferredencoding(False)
    if raw.startswith(b'\xef\xbb\xbf'):  # 带BOM的UTF-8
        try:
            text = raw.decode('utf-8-sig')
        except UnicodeDecodeError:
            return path, None
    else:
        try:
            raw.decode(enc_sys)
            return path, None  # 本来就能读, 原样使用
        except UnicodeDecodeError:
            text = None
            for enc in ('utf-8', 'gbk'):
                try:
                    text = raw.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            if text is None:
                return path, None
    try:
        fd, tmp = tempfile.mkstemp(prefix='cdocgen_key_', suffix='.ini')
        with os.fdopen(fd, 'w', encoding=enc_sys) as f:
            f.write(text)
    except (UnicodeEncodeError, OSError):
        return path, None
    return tmp, tmp


def parse_args(argv):
    """解析启动参数, 用于支持把文件/目录拖到 exe 图标上, 以及制作一键生成的快捷方式.

    文件、目录、通配符都会加入源文件列表, 可识别的选项:
        -o/--output 文件   输出文件
        --encoding 编码    源文件编码: auto(默认)/gbk/utf-8
        --flow 方式        流程图方式: image(PNG)/visio(Word 用 Visio 对象)/puml/online(后两项仅 Markdown)
        -e/--embedded      相当于 --flow online
        --format 格式      输出格式: md(Markdown 文档, 默认)/word(Word 文档)
        --scale 倍数       流程图图片的分辨率: 1(标准)/2(高清)
        -v/--verbose       详细输出
        --run              打开窗口后自动开始生成
    其余选项忽略. 返回 (路径列表, 输出文件, 是否自动生成, 其他选项字典).
    """
    paths, out, autorun, opts = [], '', False, {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ('-o', '--output'):
            i += 1
            if i < len(argv):
                out = argv[i]
        elif a.startswith('--output='):
            out = a.split('=', 1)[1]
        elif a.startswith('-o') and len(a) > 2:
            out = a[2:]
        elif a == '--run':
            autorun = True
        elif a in ('-e', '--embedded'):
            opts['flow'] = 'online'
        elif a in ('-v', '--verbose'):
            opts['verbose'] = True
        elif a in _ARG_KEYS:                       # --encoding 编码 / --flow 方式 / --scale 倍数
            i += 1
            if i < len(argv):
                opts[_ARG_KEYS[a]] = argv[i]
        elif a.startswith('--') and '=' in a and a.split('=', 1)[0] in _ARG_KEYS:
            key, value = a.split('=', 1)
            opts[_ARG_KEYS[key]] = value
        elif a.startswith('-') and len(a) > 1:
            pass
        else:
            paths.append(a)
        i += 1
    enc = str(opts.get('encoding', '')).strip().lower().replace('_', '-')
    opts['encoding'] = enc if enc in ('gbk', 'utf-8') else 'auto'
    # 没有给出(或者写错了)的 flow / scale / format 不出现在返回值里, 界面沿用上次的设置
    flow = _FLOW_ARGS.get(str(opts.pop('flow', '')).strip().lower())
    scale = {'1': 1, '100': 1, '2': 2, '200': 2}.get(str(opts.pop('scale', '')).strip().rstrip('%'))
    if flow:
        opts['flow'] = flow
    if scale:
        opts['scale'] = scale
    fmt = str(opts.pop('format', '')).strip().lower()
    if fmt in FORMAT_LABELS:
        opts['format'] = fmt
    return paths, out, autorun, opts


_ARG_KEYS = {'--encoding': 'encoding', '--enc': 'encoding', '--flow': 'flow', '--scale': 'scale',
             '--format': 'format'}
_FLOW_ARGS = {'image': 'image', 'png': 'image', 'img': 'image',          # --flow 的几种写法
              'visio': 'visio', 'vsd': 'visio', 'ole': 'visio',
              'puml': 'puml', 'plantuml': 'puml', 'code': 'puml',
              'online': 'online', 'url': 'online', 'link': 'online'}


def _label_key(labels, label, default):
    """下拉框显示的文字 -> 内部名. 直接传内部名(启动参数、旧设置)也可以"""
    for key, text in labels.items():
        if label in (text, key, str(key)):
            return key
    return default


class LogWriter(io.TextIOBase):
    """顶替 sys.stdout / sys.stderr, 把程序的打印逐行送进日志队列.

    行为与标准文本流保持一致: write 只接受 str. click 等库会先尝试写入 bytes
    来判断是不是二进制流, 如果不报错就会被当成二进制流, 之后写入的就是 bytes.
    """

    encoding = 'utf-8'
    errors = 'replace'

    def __init__(self, q, err_counter=None):
        self.q = q
        self.err_counter = err_counter   # 解析器报错的行数记在这里([个数]), 用于按文件汇总
        self._buf = ''

    def write(self, text):
        if not isinstance(text, str):
            raise TypeError(f'write() argument must be str, not {type(text).__name__}')
        if not text:
            return
        self._buf += _ANSI_RE.sub('', text)
        while '\n' in self._buf:
            line, self._buf = self._buf.split('\n', 1)
            self._put(line.rstrip('\r'))

    def drain(self):
        """把最后一段没有换行符的内容也送出去"""
        line, self._buf = self._buf, ''
        if line.strip():
            self._put(line)

    def _put(self, line):
        if self.err_counter is not None and _line_tag(line) == 'err':
            self.err_counter[0] += 1
        self.q.put(('log', line))

    @property
    def name(self):
        return '<cdocgen log>'


def _line_tag(line):
    """日志行的着色: 解析器的报错为红色, 完成提示为绿色"""
    low = line.lower()
    if any(w in low for w in _ERR_WORDS):
        return 'err'
    if line.startswith('完成:'):
        return 'ok'
    return ''


# -----------------------------------------------------------------------------
#   主窗口
# -----------------------------------------------------------------------------
class CDocGenGUI:

    def __init__(self, root, args=(), settings_path=None, show_on_start=False):
        self.root = root
        self._show_on_start = show_on_start
        self.q = queue.Queue()        # 后台线程 -> 主线程 的消息队列
        self.worker = None            # 正在运行的生成线程
        self.busy = False
        self.last_result = None       # 最近一次生成的结果: None/'done'/'fail'
        self.result = ''              # 最近一次成功生成的输出文件
        self.last_funcs = []          # 最近一次生成识别出的函数名
        self.last_failed = []         # 最近一次生成中解析失败的文件 [(文件名, 原因)]
        self.last_warned = []         # 最近一次生成中出现解析报错的文件 [(文件名, 条数)]
        self.last_flow_failed = []    # 最近一次生成中流程图没能画成图片的函数 [(函数名, 原因)]
        self.last_image_dir = ''      # 最近一次生成的流程图图片目录(没有保存图片时为空)
        self.settings = {}
        self._settings_path = settings_path or self._default_settings_path()
        self._busy_widgets = []
        self._theme_controls = []     # IOSSwitch / IOSPicker / 进度条等需随主题重绘
        self._auto_yes = False        # --run 自动生成的那一次不弹确认框
        self._scan_result = None
        self._scanning = False
        self._scan_cancel = False
        self._closing = False
        self._smart_auto_gen = False
        self._last_extract_report = None
        self._theme_poll_id = None
        self._theme_updating = False
        self._update_busy = False       # 正在检查或下载更新
        self._update_silent = False     # 启动时的静默检查, 失败不弹窗

        # 先读设置里的主题偏好, 建界面前就落到对应色板, 避免先闪浅色再切
        self.settings = self._read_settings_dict()
        pref = self.settings.get('theme', DEFAULT_THEME_PREF)
        if pref not in THEME_PREF_LABELS:
            pref = DEFAULT_THEME_PREF
        self._theme_pref = pref
        self._effective_theme = resolve_theme(pref)
        apply_palette(self._effective_theme)

        self._build_ui()
        self._load_settings()

        # 启动参数: 支持把文件/目录拖到 exe 图标上, --run 时打开窗口后自动生成
        paths, out, autorun, opts = parse_args(args)
        if opts.get('format'):
            self.var_format.set(FORMAT_LABELS[opts['format']])
            self._on_format_change()
        if opts.get('encoding', 'auto') != 'auto':
            self.var_encoding.set(ENC_LABELS[opts['encoding']])
        if opts.get('flow'):
            self.var_flow.set(FLOW_LABELS[opts['flow']])
        if opts.get('scale'):
            self.var_scale.set(SCALE_LABELS[opts['scale']])
        if opts.get('verbose'):
            self.var_verbose.set(True)
        # 启动参数可能写出 Word+online 这类组合, 按当前格式裁掉不合法的流程图选项
        self._refresh_flow_choices()
        self._update_scale_state()
        if out:
            self.var_out.set(to_abs(out))
        if paths:
            self.append_log(f'从启动参数载入: {len(paths)} 项')
            self._apply_dropped_paths(paths, source='启动参数')

        self.append_log(f'cdocgen 文档生成工具  内核 v{core_version()}  桌面版 v{GUI_VERSION}')
        self.append_log('添加源文件, 设置输出文件, 然后点击「生成文档」')
        if FUNC_SELECT_ENABLED:
            self.append_log('常规模式可拖入文件或文件夹; 智能模式拖入的文件或文件夹会填入代码目录')
        else:
            self.append_log('也可以把文件或文件夹拖进窗口')
        self.root.protocol('WM_DELETE_WINDOW', self.on_close)
        self.root.report_callback_exception = self._tk_exception
        self._handlers = {'log': self.append_log,
                          'logtag': lambda payload: self.append_log(*payload),
                          'status': lambda payload: self.set_status(*payload),
                          'done': self.on_done, 'fail': self.on_fail,
                          'scan_prog': self._on_scan_prog,
                          'scan_done': self._on_scan_done,
                          'update_prog': self._on_update_prog,
                          'update_manifest': self._on_update_manifest,
                          'update_fail': self._on_update_fail,
                          'update_ready': self._on_update_ready}
        self._drop_targets = []          # 已 RegisterDragDrop 的 hwnd, 关闭时 Revoke
        self._drop_pending = []          # OLE 回调里只往这里塞 (路径列表, 屏幕坐标), 主线程轮询处理
        self._drop_poll_id = None
        self._drop_ole = None            # 拖放目标对象, 保持引用防止回收
        if self._show_on_start:
            self.root.after_idle(self._reveal_window)
        else:
            def _restore_hidden_alpha():
                try:
                    self.root.attributes('-alpha', 1.0)
                except tk.TclError:
                    pass
            self.root.after_idle(_restore_hidden_alpha)
            self.root.after_idle(self._enable_file_drop)
            self.root.after_idle(self._fit_window)
            self.root.after_idle(
                lambda: enable_modern_chrome(self.root, dark=(self._effective_theme == 'dark')))
            self._schedule_switch_caption_refresh()
        self._theme_poll_id = self.root.after(SYSTEM_THEME_POLL_MS, self._poll_system_theme)
        self.root.bind('<Destroy>', self._on_root_destroy, add='+')
        self.root.after(POLL_MS, self.poll)
        if autorun:
            if self.func_mode():
                code_dir = self.var_code_dir.get().strip()
                func_names = self._smart_func_names()
                if code_dir and func_names:
                    self.append_log('启动参数带有 --run: 自动开始智能模式提取并生成')
                    self._auto_yes = True
                    self.root.after(400, lambda: self.on_smart_extract(auto_generate=True))
                else:
                    self.append_log('启动参数带有 --run: 智能模式缺少代码目录或函数列表, 未自动开始', 'warn')
            elif self.lb_files.size() and self.var_out.get().strip():
                # 等窗口显示出来之后再开始, 否则看不到生成过程
                self.append_log('启动参数带有 --run: 自动开始生成')
                self._auto_yes = True
                self.root.after(400, self.on_generate)
            else:
                self.append_log('启动参数带有 --run: 缺少源文件或输出文件, 未自动开始', 'warn')
        elif self._show_on_start:
            # 启动参数自动生成时不检查更新, 避免快捷方式被更新询问打断
            self.root.after(1200, self._startup_update_check)

    # ------------------------------------------------------------------
    #   界面
    # ------------------------------------------------------------------
    def _build_ui(self):
        s = self._scale
        self._apply_theme()
        self.root.configure(bg=UI_BG)
        try:
            self.root.attributes('-alpha', 0.0)
        except tk.TclError:
            pass

        # 顶栏: 轻量标题条, 拉开与内容的层次
        self._header = tk.Frame(self.root, bg=UI_BG_TOP, highlightthickness=0)
        self._header.pack(fill='x')
        self._header_brand = tk.Label(
            self._header, text='cdocgen', bg=UI_BG_TOP, fg=UI_BLUE, font=self._fonts['hero'])
        self._header_brand.pack(side='left', padx=(s(20), s(8)), pady=s(12))
        self._header_title = tk.Label(
            self._header, text='文档生成工具', bg=UI_BG_TOP, fg=UI_TEXT, font=self._fonts['title'])
        self._header_title.pack(side='left', pady=s(12))
        self._header_ver = tk.Label(
            self._header, text=f'v{GUI_VERSION}', bg=UI_BG_TOP, fg=UI_SECONDARY,
            font=self._fonts['ui'])
        self._header_ver.pack(side='right', padx=(0, s(20)), pady=s(12))
        # 外观放在顶栏最显眼处(版本左侧)
        self.var_theme = tk.StringVar(value=THEME_PREF_LABELS[self._theme_pref])
        self.cb_theme = self._picker(
            self._header, self.var_theme, list(THEME_PREF_LABELS.values()), width=12,
            command=self._on_theme_change, bg=UI_BG_TOP)
        self.cb_theme._theme_bg = 'top'
        self.cb_theme.pack(side='right', padx=(0, s(12)), pady=s(8))
        self._header_theme_lbl = tk.Label(
            self._header, text='外观', bg=UI_BG_TOP, fg=UI_SECONDARY, font=self._fonts['ui'])
        self._header_theme_lbl.pack(side='right', pady=s(12))
        self._header_sep = tk.Frame(self.root, bg=UI_CARD_BORDER, height=1, highlightthickness=0)
        self._header_sep.pack(fill='x')

        main = ttk.Frame(self.root, padding=s(18), style='App.TFrame')
        main.pack(fill='both', expand=True)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(0, weight=3)
        main.rowconfigure(4, weight=5)
        self._main = main

        # ---- 源文件: 常规模式 / 智能模式 ----
        lf = ttk.LabelFrame(main, text=' 常规模式 ', padding=s(14), style='Card.TLabelframe')
        lf.grid(row=0, column=0, sticky='nsew', pady=(0, s(12)))
        lf.columnconfigure(0, weight=1)
        lf.rowconfigure(1, weight=1)
        self._src_frame = lf

        mode_row = ttk.Frame(lf, style='Card.TFrame')
        mode_row.grid(row=0, column=0, columnspan=3, sticky='ew', pady=(0, s(8)))
        self.var_func_mode = tk.BooleanVar(value=False)
        self.btn_mode_files = self._button(mode_row, '常规模式', self._select_file_mode)
        self.btn_mode_files.pack(side='left')
        func_label = '智能模式' if FUNC_SELECT_ENABLED else '智能模式（开发中）'
        self.btn_mode_funcs = self._button(mode_row, func_label, self._select_func_mode)
        self.btn_mode_funcs.pack(side='left', padx=(s(8), 0))
        if FUNC_SELECT_ENABLED:
            self._busy_widgets += [self.btn_mode_files, self.btn_mode_funcs]
        else:
            # 不进 _busy_widgets, 避免生成结束后被 set_busy 重新启用
            self.btn_mode_funcs.config(state='disabled')
            HoverTip(self.btn_mode_funcs, '该功能正在开发中')
            self._busy_widgets.append(self.btn_mode_files)
        self._sync_mode_buttons()

        # -- 常规模式(现有) --
        self.frm_files = ttk.Frame(lf, style='Card.TFrame')
        self.frm_files.columnconfigure(0, weight=1)
        self.frm_files.rowconfigure(0, weight=1)

        self.lb_files = tk.Listbox(
            self.frm_files, selectmode='extended', activestyle='none', height=5,
            bg=UI_FILL, fg=UI_TEXT, selectbackground=UI_BLUE, selectforeground='#FFFFFF',
            borderwidth=0, highlightthickness=0, font=self._fonts['ui'], relief='flat')
        sb = ttk.Scrollbar(self.frm_files, orient='vertical', command=self.lb_files.yview)
        self.lb_files.configure(yscrollcommand=sb.set)
        self.lb_files.grid(row=0, column=0, sticky='nsew')
        sb.grid(row=0, column=1, sticky='ns')
        self.lb_files.bind('<Delete>', lambda e: self.on_remove())
        self._busy_widgets.append(self.lb_files)

        btns = ttk.Frame(self.frm_files, padding=(s(10), 0, 0, 0), style='Card.TFrame')
        btns.grid(row=0, column=2, sticky='n')
        self.btn_add_file = self._button(btns, '添加文件…', self.on_add_files)
        self.btn_add_dir = self._button(btns, '添加目录…', self.on_add_dir)
        self.btn_remove = self._button(btns, '移除选中', self.on_remove)
        self.btn_clear = self._button(btns, '清空', self.on_clear)
        for btn in (self.btn_add_file, self.btn_add_dir, self.btn_remove, self.btn_clear):
            btn.pack(fill='x', pady=s(3))
        self._busy_widgets += [self.btn_add_file, self.btn_add_dir,
                               self.btn_remove, self.btn_clear]

        # -- 智能模式 --
        self.frm_funcs = ttk.Frame(lf, style='Card.TFrame')
        self.frm_funcs.columnconfigure(0, weight=1)
        self.frm_funcs.rowconfigure(2, weight=1)

        dir_row = ttk.Frame(self.frm_funcs, style='Card.TFrame')
        dir_row.grid(row=0, column=0, columnspan=3, sticky='ew', pady=(0, s(6)))
        dir_row.columnconfigure(1, weight=1)
        ttk.Label(dir_row, text='代码目录', style='Secondary.TLabel').grid(
            row=0, column=0, sticky='w', padx=(0, s(8)))
        self.var_code_dir = tk.StringVar()
        self.ent_code_dir = ttk.Entry(dir_row, textvariable=self.var_code_dir, style='IOS.TEntry')
        self.ent_code_dir.grid(row=0, column=1, sticky='ew')
        self.btn_browse_dir = self._button(dir_row, '浏览…', self.on_browse_code_dir)
        self.btn_browse_dir.grid(row=0, column=2, padx=(s(8), 0))
        self._busy_widgets += [self.ent_code_dir, self.btn_browse_dir]

        out_row = ttk.Frame(self.frm_funcs, style='Card.TFrame')
        out_row.grid(row=1, column=0, columnspan=3, sticky='ew', pady=(0, s(8)))
        out_row.columnconfigure(1, weight=1)
        ttk.Label(out_row, text='输出目录', style='Secondary.TLabel').grid(
            row=0, column=0, sticky='w', padx=(0, s(8)))
        self.var_smart_out_dir = tk.StringVar()
        self.ent_smart_out_dir = ttk.Entry(
            out_row, textvariable=self.var_smart_out_dir, style='IOS.TEntry')
        self.ent_smart_out_dir.grid(row=0, column=1, sticky='ew')
        self.btn_browse_smart_out = self._button(
            out_row, '浏览…', self.on_browse_smart_out_dir)
        self.btn_browse_smart_out.grid(row=0, column=2, padx=(s(8), 0))
        self._busy_widgets += [self.ent_smart_out_dir, self.btn_browse_smart_out]

        names_box = ttk.Frame(self.frm_funcs, style='Card.TFrame')
        names_box.grid(row=2, column=0, columnspan=3, sticky='nsew')
        names_box.columnconfigure(0, weight=1)
        names_box.rowconfigure(1, weight=1)
        ttk.Label(names_box, text='函数列表（每行一个，# 开头为注释，可粘贴或导入）',
                  style='Secondary.TLabel').grid(row=0, column=0, columnspan=2, sticky='w',
                                                 pady=(0, s(4)))
        self.txt_func_names = tk.Text(
            names_box, height=5, wrap='none',
            bg=UI_FILL, fg=UI_TEXT, insertbackground=UI_TEXT,
            selectbackground=UI_BLUE, selectforeground='#FFFFFF',
            borderwidth=0, highlightthickness=0, font=self._fonts['log'], relief='flat',
            padx=s(8), pady=s(6))
        sb2 = ttk.Scrollbar(names_box, orient='vertical', command=self.txt_func_names.yview)
        self.txt_func_names.configure(yscrollcommand=sb2.set)
        self.txt_func_names.grid(row=1, column=0, sticky='nsew')
        sb2.grid(row=1, column=1, sticky='ns')
        self.txt_func_names.bind('<KeyRelease>', lambda _e: self._update_func_names_stat())
        self.txt_func_names.bind('<<Paste>>',
                                 lambda _e: self.root.after_idle(self._update_func_names_stat))
        self._busy_widgets.append(self.txt_func_names)

        names_side = ttk.Frame(names_box, padding=(s(10), 0, 0, 0), style='Card.TFrame')
        names_side.grid(row=1, column=2, sticky='n')
        self.btn_func_import = self._button(names_side, '导入名单…', self.on_func_import_list)
        self.btn_func_clear = self._button(names_side, '清空名单', self.on_func_clear_names)
        for b in (self.btn_func_import, self.btn_func_clear):
            b.pack(fill='x', pady=s(3))
            self._busy_widgets.append(b)
        self._names_box = names_box
        self._names_side = names_side

        act_row = ttk.Frame(self.frm_funcs, style='Card.TFrame')
        act_row.grid(row=3, column=0, columnspan=3, sticky='ew', pady=(s(8), 0))
        self.var_ignore_case = tk.BooleanVar(value=False)
        sw_case = self._switch(act_row, '忽略大小写', self.var_ignore_case)
        sw_case.pack(side='left')
        self._busy_widgets.append(sw_case)
        self.lbl_func_stat = ttk.Label(act_row, text='未输入函数名', style='Secondary.TLabel')
        self.lbl_func_stat.pack(side='left', padx=(s(14), 0))
        self.btn_smart_run = self._button(
            act_row, '提取并生成', lambda: self.on_smart_extract(auto_generate=True), accent=True)
        self.btn_smart_run.pack(side='right')
        self.btn_smart_extract = self._button(
            act_row, '仅提取 .c', lambda: self.on_smart_extract(auto_generate=False))
        self.btn_smart_extract.pack(side='right', padx=(0, s(8)))
        self._busy_widgets += [self.btn_smart_extract, self.btn_smart_run]

        # 共用: 子目录 / 文件类型 / 编码
        opt = ttk.Frame(lf, style='Card.TFrame')
        opt.grid(row=2, column=0, columnspan=3, sticky='ew', pady=(s(10), 0))
        self.var_subdirs = tk.BooleanVar(value=True)
        # 常规模式「添加目录」与智能模式「扫描目录」共用; 工程根下源码多在子目录里
        sw = self._switch(opt, '包含子目录', self.var_subdirs)
        sw.pack(side='left')
        self._busy_widgets.append(sw)
        ttk.Label(opt, text='文件类型', style='Secondary.TLabel').pack(side='left', padx=(s(16), 0))
        self.var_pattern = tk.StringVar(value='*.c')
        self._busy_widgets.append(
            ttk.Entry(opt, textvariable=self.var_pattern, width=12, style='IOS.TEntry'))
        self._busy_widgets[-1].pack(side='left', padx=s(6))
        ttk.Label(opt, text='源文件编码', style='Secondary.TLabel').pack(side='left', padx=(s(8), 0))
        self.var_encoding = tk.StringVar(value=ENC_LABELS['auto'])
        enc = self._picker(opt, self.var_encoding, list(ENC_LABELS.values()), width=7)
        enc.pack(side='left', padx=s(6))
        self._busy_widgets.append(enc)

        self.frm_files.grid(row=1, column=0, columnspan=3, sticky='nsew')
        # frm_funcs 先不 grid, 切模式时再显示

        # ---- 输出设置 ----
        lf = ttk.LabelFrame(main, text=' 输出设置 ', padding=s(14), style='Card.TLabelframe')
        lf.grid(row=1, column=0, sticky='ew', pady=(0, s(12)))
        lf.columnconfigure(1, weight=1)

        ttk.Label(lf, text='输出文件', style='Secondary.TLabel').grid(
            row=0, column=0, sticky='w', padx=(0, s(8)), pady=s(4))
        self.var_out = tk.StringVar()
        self._busy_widgets.append(ttk.Entry(lf, textvariable=self.var_out, style='IOS.TEntry'))
        self._busy_widgets[-1].grid(row=0, column=1, sticky='ew')
        self._busy_widgets.append(self._button(lf, '浏览…', self.on_browse_out))
        self._busy_widgets[-1].grid(row=0, column=2, padx=(s(8), 0), pady=s(4))

        ttk.Label(lf, text='关键字文件', style='Secondary.TLabel').grid(
            row=1, column=0, sticky='w', padx=(0, s(8)), pady=s(4))
        self.var_keyword = tk.StringVar()
        self._busy_widgets.append(ttk.Entry(lf, textvariable=self.var_keyword, style='IOS.TEntry'))
        self._busy_widgets[-1].grid(row=1, column=1, sticky='ew')
        self._busy_widgets.append(self._button(lf, '浏览…', self.on_browse_key))
        self._busy_widgets[-1].grid(row=1, column=2, padx=(s(8), 0), pady=s(4))

        # 选项拆成两行, 避免窄屏/高DPI 下右侧勾选被裁切
        opts = ttk.Frame(lf, style='Card.TFrame')
        opts.grid(row=2, column=0, columnspan=3, sticky='ew', pady=(s(8), 0))
        ttk.Label(opts, text='输出格式', style='Secondary.TLabel').pack(side='left')
        self.var_format = tk.StringVar(value=FORMAT_LABELS[DEFAULT_FORMAT])
        self.cb_format = self._picker(
            opts, self.var_format, list(FORMAT_LABELS.values()), width=12,
            command=self._on_format_change)
        self.cb_format.pack(side='left', padx=(s(6), s(16)))
        self._busy_widgets.append(self.cb_format)
        ttk.Label(opts, text='流程图', style='Secondary.TLabel').pack(side='left')
        self.var_flow = tk.StringVar(value=FLOW_LABELS[DEFAULT_FLOW])
        self.cb_flow = self._picker(
            opts, self.var_flow, list(MD_FLOW_LABELS.values()), width=22,
            command=self._update_scale_state)
        self.cb_flow.pack(side='left', padx=(s(6), s(16)))
        self._busy_widgets.append(self.cb_flow)
        ttk.Label(opts, text='图片分辨率', style='Secondary.TLabel').pack(side='left')
        self.var_scale = tk.StringVar(value=SCALE_LABELS[flowchart.OUTPUT_SCALE])
        self.cb_scale = self._picker(
            opts, self.var_scale, list(SCALE_LABELS.values()), width=12)
        self.cb_scale.pack(side='left', padx=(s(6), 0))
        self._busy_widgets.append(self.cb_scale)

        opts2 = ttk.Frame(lf, style='Card.TFrame')
        opts2.grid(row=3, column=0, columnspan=3, sticky='w', pady=(s(6), 0))
        self.var_verbose = tk.BooleanVar(value=False)
        self.var_auto_open = tk.BooleanVar(value=True)
        for text, var in (('详细输出', self.var_verbose),
                          ('生成后自动打开', self.var_auto_open)):
            sw = self._switch(opts2, text, var)
            sw.pack(side='left', padx=(0, s(18)))
            self._busy_widgets.append(sw)

        # ---- 操作按钮 ----
        bar = ttk.Frame(main, style='App.TFrame')
        bar.grid(row=2, column=0, sticky='ew', pady=(0, s(8)))
        self.btn_gen = self._button(bar, '生成文档', self.on_generate, accent=True, width=14)
        self.btn_gen.pack(side='left')
        self.btn_open = self._button(bar, '打开结果', self.open_result, state='disabled')
        self.btn_open.pack(side='left', padx=(s(10), 0))
        self.btn_folder = self._button(bar, '打开所在文件夹', self.open_folder,
                                       state='disabled')
        self.btn_folder.pack(side='left', padx=(s(10), 0))
        self._busy_widgets.append(self.btn_gen)

        # ---- 状态栏 ----
        st = ttk.Frame(main, style='App.TFrame')
        st.grid(row=3, column=0, sticky='ew', pady=(0, s(8)))
        self.status = tk.Label(st, text='就绪', anchor='w', bg=UI_BG, fg=UI_TEXT,
                               font=self._fonts['ui'])
        self.status.pack(side='left', fill='x', expand=True)
        self._status_kind = 'normal'
        self._status_anim = None
        # 进度条只在生成期间显示(自绘圆角细条, 与界面风格一致)
        self.progress = IOSProgressBar(
            st, length=s(180), bg=UI_BG, scale_fn=self._scale)
        self._theme_controls.append(self.progress)

        # ---- 运行日志 ----
        lf = ttk.LabelFrame(main, text=' 运行日志 ', padding=s(14), style='Card.TLabelframe')
        lf.grid(row=4, column=0, sticky='nsew')
        lf.columnconfigure(0, weight=1)
        lf.rowconfigure(0, weight=1)
        self.log = tk.Text(
            lf, height=7, wrap='word', state='disabled',
            bg=UI_FILL, fg=UI_TEXT, insertbackground=UI_TEXT,
            borderwidth=0, highlightthickness=0, font=self._fonts['log'], relief='flat',
            padx=s(8), pady=s(6))
        self.log.tag_configure('err', foreground=STATUS_COLORS['fail'])
        self.log.tag_configure('warn', foreground=STATUS_COLORS['warn'])
        self.log.tag_configure('ok', foreground=STATUS_COLORS['ok'])
        sb = ttk.Scrollbar(lf, orient='vertical', command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.grid(row=0, column=0, sticky='nsew')
        sb.grid(row=0, column=1, sticky='ns')

        side = ttk.Frame(lf, padding=(s(10), 0, 0, 0), style='Card.TFrame')
        side.grid(row=0, column=2, sticky='ne')
        self._button(side, '清空日志', self.clear_log).pack(fill='x', pady=s(3))
        self._button(side, '复制日志', self.copy_log).pack(fill='x', pady=s(3))
        self._button(side, '使用说明', self.open_help).pack(fill='x', pady=s(3))
        self._button(side, '检查更新', self.on_check_update).pack(fill='x', pady=s(3))
        self._button(side, '关于', self.show_about).pack(fill='x', pady=s(3))

    @property
    def _scale(self):
        """按屏幕缩放比例换算尺寸: 以96DPI为基准"""
        if not hasattr(self, '_scale_fn'):
            try:
                scale = float(self.root.tk.call('tk', 'scaling')) / (96 / 72)
            except tk.TclError:
                scale = 1.0
            scale = max(1.0, min(scale, 3.0))
            self._scale_fn = lambda n: int(round(n * scale))
        return self._scale_fn

    def _sync_smart_min_height(self):
        """保证智能模式「导入名单 / 清空名单」所在行不低于右侧按钮组需求高度."""
        if not hasattr(self, '_names_box') or not hasattr(self, '_names_side'):
            return
        s = self._scale
        try:
            self._names_side.update_idletasks()
            side_h = self._names_side.winfo_reqheight()
        except tk.TclError:
            return
        self._names_box.rowconfigure(1, weight=1, minsize=max(side_h + s(4), s(88)))

    def _fit_window(self):
        """按控件需求尺寸设定初始窗口与最小值, 打开时按钮不被裁切."""
        s = self._scale
        self._sync_smart_min_height()
        try:
            self.root.update_idletasks()
        except tk.TclError:
            return
        req_w = self.root.winfo_reqwidth()
        req_h = self.root.winfo_reqheight()
        # 左右/上下再留一点呼吸空间
        need_w = max(req_w + s(24), s(980))
        need_h = max(req_h + s(16), s(740))
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        max_w, max_h = max(640, sw - 40), max(480, sh - 80)
        width, height = min(need_w, max_w), min(need_h, max_h)
        min_w = min(max(req_w, s(900)), max_w)
        min_h = min(max(req_h - s(40), s(680)), max_h)
        self.root.minsize(min_w, min_h)
        left, top, right, bottom = self._monitor_work_area()
        x = left + max(0, (right - left - width) // 2)
        y = top + max(0, (bottom - top - height) // 2)
        self.root.geometry(f'{width}x{height}+{x}+{y}')

    def _monitor_work_area(self):
        """当前显示器的工作区, 不含任务栏. 优先鼠标所在的那块屏幕."""
        if sys.platform == 'win32':
            try:
                import ctypes
                from ctypes import wintypes

                class POINT(ctypes.Structure):
                    _fields_ = [('x', wintypes.LONG), ('y', wintypes.LONG)]

                class RECT(ctypes.Structure):
                    _fields_ = [('left', wintypes.LONG), ('top', wintypes.LONG),
                                ('right', wintypes.LONG), ('bottom', wintypes.LONG)]

                class MONITORINFO(ctypes.Structure):
                    _fields_ = [('cbSize', wintypes.DWORD), ('rcMonitor', RECT),
                                ('rcWork', RECT), ('dwFlags', wintypes.DWORD)]

                user32 = ctypes.windll.user32
                pt = POINT()
                if user32.GetCursorPos(ctypes.byref(pt)):
                    mon = user32.MonitorFromPoint(pt, 2)  # MONITOR_DEFAULTTONEAREST
                    info = MONITORINFO()
                    info.cbSize = ctypes.sizeof(MONITORINFO)
                    if mon and user32.GetMonitorInfoW(mon, ctypes.byref(info)):
                        work = info.rcWork
                        return work.left, work.top, work.right, work.bottom
            except Exception:
                pass
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        return 0, 0, sw, sh

    def _window_outer_size(self, width=None, height=None):
        """窗口外框尺寸, 含标题栏和边框. 还没显示时退回给定的客户区尺寸."""
        viewable = False
        try:
            viewable = bool(self.root.winfo_viewable())
        except tk.TclError:
            viewable = False
        if sys.platform == 'win32' and viewable:
            try:
                import ctypes
                from ctypes import wintypes

                class RECT(ctypes.Structure):
                    _fields_ = [('left', wintypes.LONG), ('top', wintypes.LONG),
                                ('right', wintypes.LONG), ('bottom', wintypes.LONG)]

                user32 = ctypes.windll.user32
                user32.GetAncestor.restype = wintypes.HWND
                user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
                user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(RECT)]
                hwnd = user32.GetAncestor(self.root.winfo_id(), 2)
                rect = RECT()
                if hwnd and user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    outer_w = rect.right - rect.left
                    outer_h = rect.bottom - rect.top
                    if outer_w > 1 and outer_h > 1:
                        return outer_w, outer_h
            except Exception:
                pass
        if width and height:
            return width, height
        try:
            return max(self.root.winfo_width(), 1), max(self.root.winfo_height(), 1)
        except tk.TclError:
            return width or 1, height or 1

    def _center_window_when_ready(self, tries=0):
        """窗口真正显示并有尺寸后再按外框居中, 避免启动瞬间尺寸还是 1x1."""
        try:
            ready = self.root.winfo_viewable() and self.root.winfo_width() > 1
        except tk.TclError:
            return
        if not ready and tries < 20:
            self.root.after(30, lambda: self._center_window_when_ready(tries + 1))
            return
        self._center_window()

    def _center_window(self, width=None, height=None):
        """启动时把主窗口放到当前显示器工作区中央."""
        try:
            self.root.update_idletasks()
        except tk.TclError:
            return
        outer_w, outer_h = self._window_outer_size(width, height)
        left, top, right, bottom = self._monitor_work_area()
        work_w = max(1, right - left)
        work_h = max(1, bottom - top)
        x = left + max(0, (work_w - outer_w) // 2)
        y = top + max(0, (work_h - outer_h) // 2)
        if sys.platform == 'win32':
            try:
                import ctypes
                from ctypes import wintypes
                user32 = ctypes.windll.user32
                user32.GetAncestor.restype = wintypes.HWND
                user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
                user32.SetWindowPos.argtypes = [
                    wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
                    ctypes.c_int, ctypes.c_int, wintypes.UINT]
                hwnd = user32.GetAncestor(self.root.winfo_id(), 2)
                # SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE
                if hwnd and user32.SetWindowPos(hwnd, 0, int(x), int(y), 0, 0, 0x0001 | 0x0004 | 0x0010):
                    return
            except Exception:
                pass
        try:
            cur = self.root.geometry()
            size = cur.split('+', 1)[0].split('-', 1)[0]
            self.root.geometry(f'{size}+{x}+{y}')
        except tk.TclError:
            pass

    def _ensure_window_fits(self):
        """切到内容更高的模式时按需撑大窗口(不缩小), 避免右侧按钮或底部被挤压."""
        s = self._scale
        self._sync_smart_min_height()
        try:
            self.root.update_idletasks()
            cur_w, cur_h = self.root.winfo_width(), self.root.winfo_height()
            cur_x, cur_y = self.root.winfo_x(), self.root.winfo_y()
            req_w, req_h = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
            sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        except tk.TclError:
            return
        if cur_w <= 1 or cur_h <= 1:
            return
        max_w, max_h = max(640, sw - 40), max(480, sh - 80)
        new_w = min(max(cur_w, req_w + s(24)), max_w)
        new_h = min(max(cur_h, req_h + s(16)), max_h)
        if new_w != cur_w or new_h != cur_h:
            new_x = max(0, min(cur_x, sw - new_w))
            new_y = max(0, min(cur_y, sh - new_h - 40))
            self.root.geometry(f'{new_w}x{new_h}+{new_x}+{new_y}')

    def _reveal_window(self):
        """界面构建与尺寸测算完成后再显示并淡入, 避免启动时闪出空白小框."""
        self._fit_window()
        enable_modern_chrome(self.root, dark=(self._effective_theme == 'dark'))
        try:
            self.root.attributes('-alpha', 0.0)
        except tk.TclError:
            pass
        try:
            self.root.deiconify()
            self.root.update_idletasks()
        except tk.TclError:
            return
        self.root.after(0, self._center_window_when_ready)
        enable_modern_chrome(self.root, dark=(self._effective_theme == 'dark'))
        self._enable_file_drop()
        self._play_open_animation()
        self._schedule_switch_caption_refresh()

    def _play_open_animation(self):
        """启动淡入."""
        steps = OPEN_FADE_STEPS

        def tick(i=0):
            try:
                self.root.attributes('-alpha', min(1.0, (i + 1) / steps))
            except tk.TclError:
                try:
                    self.root.attributes('-alpha', 1.0)
                except tk.TclError:
                    pass
                return
            if i + 1 < steps:
                self.root.after(OPEN_FADE_MS, lambda: tick(i + 1))
            else:
                # 淡入结束时再画一次. 首次显示时开关文字可能还没落到窗口上
                self._refresh_switch_captions()

        tick(0)

    def _refresh_switch_captions(self):
        """补画滑动开关旁边的文字, 保证刚打开时「详细输出」就能看见."""
        for ctrl in list(getattr(self, '_theme_controls', [])):
            if isinstance(ctrl, IOSSwitch):
                ctrl.refresh_caption()

    def _schedule_switch_caption_refresh(self):
        """布局稳定后再补画一次开关文字."""
        try:
            self.root.after_idle(self._refresh_switch_captions)
            self.root.after(80, self._refresh_switch_captions)
        except tk.TclError:
            pass

    def _apply_theme(self):
        """初始化字体并套用当前色板的 ttk 样式. clam 可改背景色, vista/xpnative 几乎改不动."""
        s = self._scale
        families = set(tkfont.families(self.root))
        family = next((n for n in ('Segoe UI', 'Microsoft YaHei UI', '微软雅黑', 'Arial')
                       if n in families), 'TkDefaultFont')
        log_family = 'Consolas' if 'Consolas' in families else family
        self._fonts = {
            'ui': (family, max(9, s(10))),
            'title': (family, max(10, s(11)), 'bold'),
            'hero': (family, max(13, s(16)), 'bold'),
            'log': (log_family, max(8, s(9))),
        }
        self._setup_styles()

    def _button(self, parent, text, command, accent=False, **kw):
        """创建按钮. accent=True 时用系统蓝主按钮; 不指定宽度时按文字自适应."""
        style = 'Accent.TButton' if accent else 'TButton'
        return ttk.Button(parent, text=text, command=command, style=style, **kw)

    def _switch(self, parent, text, variable):
        """创建 iOS 风格滑动开关(替代方框打叉的 Checkbutton)."""
        w = IOSSwitch(
            parent, text=text, variable=variable, bg=UI_CARD,
            scale_fn=self._scale, font=self._fonts['ui'])
        self._theme_controls.append(w)
        return w

    def _picker(self, parent, variable, values, width=12, command=None, bg=None):
        """创建 iOS 胶囊选择器(替代 ttk.Combobox)."""
        chrome = UI_CARD if bg is None else bg
        w = IOSPicker(
            parent, textvariable=variable, values=values, width=width,
            state='readonly', command=command, bg=chrome,
            scale_fn=self._scale, font=self._fonts['ui'])
        self._theme_controls.append(w)
        return w

    def theme_key(self):
        """外观偏好内部名: system/light/dark."""
        label = self.var_theme.get() if hasattr(self, 'var_theme') else ''
        for key, text in THEME_PREF_LABELS.items():
            if label in (key, text):
                return key
        return self._theme_pref if getattr(self, '_theme_pref', None) in THEME_PREF_LABELS \
            else DEFAULT_THEME_PREF

    def _on_theme_change(self):
        """用户改了外观选项."""
        if self._theme_updating:
            return
        pref = self.theme_key()
        self._theme_pref = pref
        self._apply_color_scheme(resolve_theme(pref), save=True)

    def _apply_color_scheme(self, scheme, save=False):
        """切到 light/dark 色板并刷新已建控件."""
        scheme = 'dark' if scheme == 'dark' else 'light'
        changed = scheme != getattr(self, '_effective_theme', None)
        if changed:
            self._effective_theme = scheme
            apply_palette(scheme)
            self._setup_styles()
            self._refresh_widget_colors()
            enable_modern_chrome(self.root, dark=(scheme == 'dark'))
        if save:
            self._save_settings()

    def _setup_styles(self):
        """仅按当前色板重配 ttk 样式(字体已在 _apply_theme 建好)."""
        if not getattr(self, '_fonts', None):
            self._apply_theme()
            return
        s = self._scale
        style = ttk.Style(self.root)
        try:
            style.theme_use('clam')
        except tk.TclError:
            pass
        style.configure('.', font=self._fonts['ui'], foreground=UI_TEXT)
        style.configure('App.TFrame', background=UI_BG)
        style.configure('Card.TFrame', background=UI_CARD)
        style.configure('TFrame', background=UI_BG)
        style.configure('TLabel', background=UI_BG, foreground=UI_TEXT, font=self._fonts['ui'])
        style.configure('Secondary.TLabel', background=UI_CARD, foreground=UI_SECONDARY,
                        font=self._fonts['ui'])
        style.configure('Card.TLabelframe', background=UI_CARD, foreground=UI_TEXT,
                        bordercolor=UI_CARD_BORDER, relief='solid', borderwidth=1)
        style.configure('Card.TLabelframe.Label', background=UI_CARD, foreground=UI_SECONDARY,
                        font=self._fonts['title'])
        style.configure('TLabelframe', background=UI_CARD, foreground=UI_TEXT,
                        bordercolor=UI_CARD_BORDER)
        style.configure('TLabelframe.Label', background=UI_CARD, foreground=UI_SECONDARY,
                        font=self._fonts['title'])
        style.configure('TEntry', fieldbackground=UI_FILL, foreground=UI_TEXT,
                        bordercolor=UI_FILL, lightcolor=UI_FILL, darkcolor=UI_FILL,
                        insertcolor=UI_TEXT, padding=s(6))
        style.configure('IOS.TEntry', fieldbackground=UI_FILL, foreground=UI_TEXT,
                        bordercolor=UI_FILL, lightcolor=UI_BLUE_SOFT, darkcolor=UI_FILL,
                        insertcolor=UI_TEXT, padding=s(7))
        style.map('IOS.TEntry',
                  fieldbackground=[('focus', UI_ENTRY_FOCUS)],
                  bordercolor=[('focus', UI_BLUE)])
        style.configure('TCheckbutton', background=UI_CARD, foreground=UI_TEXT,
                        font=self._fonts['ui'])
        style.map('TCheckbutton',
                  background=[('active', UI_CARD)],
                  foreground=[('active', UI_BLUE)])
        style.configure('TButton', background=UI_BTN, foreground=UI_BLUE,
                        bordercolor=UI_BTN_BORDER, lightcolor=UI_BTN, darkcolor=UI_BTN_BORDER,
                        focuscolor=UI_BLUE_SOFT, font=self._fonts['ui'],
                        padding=(s(12), s(7)), relief='solid', borderwidth=1)
        style.map('TButton',
                  background=[('active', UI_BLUE_SOFT), ('pressed', UI_BTN_PRESS),
                              ('disabled', UI_BTN_DISABLED)],
                  foreground=[('disabled', UI_DISABLED_FG), ('active', UI_BLUE)],
                  bordercolor=[('active', UI_BLUE), ('disabled', UI_CARD_BORDER),
                               ('pressed', UI_BLUE_PRESS)])
        style.configure('Accent.TButton', background=UI_BLUE, foreground='#FFFFFF',
                        bordercolor=UI_BLUE, lightcolor=UI_BLUE, darkcolor=UI_BLUE,
                        focuscolor=UI_BLUE_PRESS, font=self._fonts['title'],
                        padding=(s(18), s(9)), relief='solid', borderwidth=1)
        style.map('Accent.TButton',
                  background=[('active', UI_BLUE_PRESS), ('pressed', UI_BLUE_PRESS),
                              ('disabled', UI_ACCENT_DISABLED)],
                  foreground=[('disabled', '#F5F5F7')],
                  bordercolor=[('active', UI_BLUE_PRESS), ('disabled', UI_ACCENT_DISABLED),
                               ('pressed', UI_BLUE_PRESS)])
        style.configure('TScrollbar', background=UI_FILL, troughcolor=UI_CARD,
                        bordercolor=UI_CARD, arrowcolor=UI_SECONDARY, relief='flat')

    def _refresh_widget_colors(self):
        """把已创建的 tk 控件刷到当前色板."""
        try:
            self.root.configure(bg=UI_BG)
        except tk.TclError:
            return
        for w, kw in (
            (getattr(self, '_header', None), {'bg': UI_BG_TOP}),
            (getattr(self, '_header_brand', None), {'bg': UI_BG_TOP, 'fg': UI_BLUE}),
            (getattr(self, '_header_title', None), {'bg': UI_BG_TOP, 'fg': UI_TEXT}),
            (getattr(self, '_header_ver', None), {'bg': UI_BG_TOP, 'fg': UI_SECONDARY}),
            (getattr(self, '_header_theme_lbl', None), {'bg': UI_BG_TOP, 'fg': UI_SECONDARY}),
            (getattr(self, '_header_sep', None), {'bg': UI_CARD_BORDER}),
            (getattr(self, 'status', None), {
                'bg': UI_BG, 'fg': STATUS_COLORS.get(
                    getattr(self, '_status_kind', 'normal'), UI_TEXT)}),
            (getattr(self, 'lb_files', None), {
                'bg': UI_FILL, 'fg': UI_TEXT, 'selectbackground': UI_BLUE}),
            (getattr(self, 'txt_func_names', None), {
                'bg': UI_FILL, 'fg': UI_TEXT, 'insertbackground': UI_TEXT,
                'selectbackground': UI_BLUE}),
            (getattr(self, 'log', None), {
                'bg': UI_FILL, 'fg': UI_TEXT, 'insertbackground': UI_TEXT}),
        ):
            if w is None:
                continue
            try:
                w.configure(**kw)
            except tk.TclError:
                pass
        if getattr(self, 'log', None) is not None:
            try:
                self.log.tag_configure('err', foreground=STATUS_COLORS['fail'])
                self.log.tag_configure('warn', foreground=STATUS_COLORS['warn'])
                self.log.tag_configure('ok', foreground=STATUS_COLORS['ok'])
            except tk.TclError:
                pass
        role_bg = {'card': UI_CARD, 'bg': UI_BG, 'top': UI_BG_TOP}
        for ctrl in list(getattr(self, '_theme_controls', [])):
            try:
                if not ctrl.winfo_exists():
                    continue
                # 进度条贴状态栏; 顶栏选择器用 top; 其余在卡片上
                if isinstance(ctrl, IOSProgressBar):
                    bg = UI_BG
                else:
                    bg = role_bg.get(getattr(ctrl, '_theme_bg', 'card'), UI_CARD)
                ctrl.set_chrome_bg(bg)
            except tk.TclError:
                pass

    def _poll_system_theme(self):
        """跟随系统时定期同步深浅色."""
        self._theme_poll_id = None
        try:
            if not self.root.winfo_exists():
                return
        except tk.TclError:
            return
        if self.theme_key() == 'system':
            self._apply_color_scheme(resolve_theme('system'), save=False)
        try:
            self._theme_poll_id = self.root.after(
                SYSTEM_THEME_POLL_MS, self._poll_system_theme)
        except tk.TclError:
            self._theme_poll_id = None

    # ------------------------------------------------------------------
    #   智能模式
    # ------------------------------------------------------------------
    def func_mode(self):
        return bool(self.var_func_mode.get())

    def _select_file_mode(self):
        """点「常规模式」."""
        if self.busy:
            return
        self.var_func_mode.set(False)
        self._on_mode_change()

    def _select_func_mode(self):
        """点「智能模式」."""
        if self.busy or not FUNC_SELECT_ENABLED:
            return
        self.var_func_mode.set(True)
        self._on_mode_change()

    def _sync_mode_buttons(self):
        """两个模式按钮并排: 当前模式用 Accent 高亮."""
        if not hasattr(self, 'btn_mode_files'):
            return
        func = self.func_mode()
        self.btn_mode_files.configure(style='Accent.TButton' if not func else 'TButton')
        if FUNC_SELECT_ENABLED:
            self.btn_mode_funcs.configure(style='Accent.TButton' if func else 'TButton')
        else:
            self.btn_mode_funcs.configure(style='TButton', state='disabled')

    def _on_mode_change(self):
        """切换「常规模式」/「智能模式」面板."""
        if self.func_mode():
            self.frm_files.grid_remove()
            self.frm_funcs.grid(row=1, column=0, columnspan=3, sticky='nsew')
            self._src_frame.configure(text=' 智能模式 ')
            self._ensure_window_fits()
        else:
            self.frm_funcs.grid_remove()
            self.frm_files.grid(row=1, column=0, columnspan=3, sticky='nsew')
            self._src_frame.configure(text=' 常规模式 ')
        self._sync_mode_buttons()
        # 切模式后控件会重新显示, 补登记拖放, 否则后显示的面板收不到拖入
        try:
            self.root.after_idle(self._bind_drop_targets)
        except tk.TclError:
            pass
        self._schedule_switch_caption_refresh()

    def on_browse_code_dir(self):
        path = filedialog.askdirectory(title='选择代码目录',
                                       initialdir=self._initial_dir(), parent=self.root)
        if path:
            self.var_code_dir.set(path)
            self._remember_dir(path)

    def on_browse_smart_out_dir(self):
        path = filedialog.askdirectory(title='选择输出目录',
                                       initialdir=self._initial_dir(), parent=self.root)
        if path:
            self.var_smart_out_dir.set(path)
            self._remember_dir(path)

    def _smart_func_names(self):
        text = self.txt_func_names.get('1.0', 'end-1c')
        return func_index.parse_name_list(text)

    def _update_func_names_stat(self):
        if not hasattr(self, 'lbl_func_stat') or not hasattr(self, 'txt_func_names'):
            return
        names = self._smart_func_names()
        if names:
            self.lbl_func_stat.config(text=f'已识别 {len(names)} 个函数名')
        else:
            self.lbl_func_stat.config(text='未输入函数名')

    def on_func_import_list(self):
        path = filedialog.askopenfilename(
            title='导入函数名单',
            filetypes=[('文本文件', '*.txt'), ('所有文件', '*.*')],
            initialdir=self._initial_dir(), parent=self.root)
        if not path:
            return
        try:
            with open(path, 'rb') as f:
                raw = f.read()
            text, _enc = decode_source(raw, 'auto')
        except (OSError, UnicodeError) as e:
            messagebox.showerror('无法读取名单', str(e), parent=self.root)
            return
        self._remember_dir(os.path.dirname(path))
        cur = self.txt_func_names.get('1.0', 'end-1c').strip()
        if cur:
            self.txt_func_names.insert('end', '\n' + text.strip() + '\n')
        else:
            self.txt_func_names.delete('1.0', 'end')
            self.txt_func_names.insert('1.0', text.strip() + '\n')
        self._update_func_names_stat()

    def on_func_clear_names(self):
        self.txt_func_names.delete('1.0', 'end')
        self._update_func_names_stat()

    def _smart_output_c_path(self, out_dir):
        return os.path.join(out_dir, time.strftime('%y.%m.%d-%H.%M.%S.c'))

    def _smart_set_scanning(self, scanning):
        self._scanning = scanning
        state = 'disabled' if scanning else 'normal'
        for w in (getattr(self, 'btn_gen', None),
                  getattr(self, 'btn_smart_extract', None),
                  getattr(self, 'btn_smart_run', None),
                  getattr(self, 'btn_browse_dir', None),
                  getattr(self, 'btn_browse_smart_out', None),
                  getattr(self, 'btn_func_import', None),
                  getattr(self, 'btn_func_clear', None),
                  getattr(self, 'txt_func_names', None),
                  getattr(self, 'ent_code_dir', None),
                  getattr(self, 'ent_smart_out_dir', None),
                  getattr(self, 'btn_mode_files', None),
                  getattr(self, 'btn_mode_funcs', None)):
            if w is None:
                continue
            try:
                w.config(state=state)
            except tk.TclError:
                pass
        if scanning:
            self.progress.pack(side='right', padx=(self._scale(8), 0))
            self.progress.start(30)
        else:
            self.progress.stop()
            self.progress.pack_forget()

    def on_smart_extract(self, auto_generate=False):
        if self.busy or self._scanning or self._update_busy:
            return
        root = self.var_code_dir.get().strip().strip('"')
        if not root:
            messagebox.showwarning('还没有代码目录', '请先选择代码或工程目录.', parent=self.root)
            return
        root = to_abs(root)
        if not os.path.isdir(root):
            messagebox.showwarning('找不到目录', f'代码目录不存在:\n{root}', parent=self.root)
            return
        out_dir = self.var_smart_out_dir.get().strip().strip('"')
        if not out_dir:
            messagebox.showwarning('还没有输出目录', '请先选择最终结果的输出目录.', parent=self.root)
            return
        out_dir = to_abs(out_dir)
        names = self._smart_func_names()
        if not names:
            messagebox.showwarning(
                '还没有函数列表',
                '请在「函数列表」中输入或导入需要生成详细设计的函数名(每行一个).',
                parent=self.root)
            return
        keyword = self.var_keyword.get().strip().strip('"')
        if keyword:
            keyword = to_abs(keyword)
            if not os.path.isfile(keyword):
                messagebox.showwarning('找不到关键字文件',
                                       f'关键字文件不存在:\n{keyword}', parent=self.root)
                return
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError as e:
            messagebox.showerror('无法创建目录', f'无法创建输出目录:\n{e}', parent=self.root)
            return

        c_path = self._smart_output_c_path(out_dir)
        auto = self._auto_yes
        if os.path.exists(c_path) and not auto:
            if not messagebox.askyesno(
                    '覆盖确认',
                    f'当天的提取文件已存在:\n{c_path}\n\n'
                    '重新提取会覆盖该文件, 是否继续?',
                    parent=self.root):
                return

        self._smart_auto_gen = bool(auto_generate)
        self._smart_pending_ctx = {
            'root': root,
            'out_dir': out_dir,
            'c_path': c_path,
            'names': names,
            'encoding': self.encoding_key(),
            'ignore_case': self.var_ignore_case.get(),
            'recursive': self.var_subdirs.get(),
            'auto': auto,
        }
        self._auto_yes = False
        self._scan_cancel = False
        self._smart_set_scanning(True)
        self.set_status('正在扫描源文件并匹配函数…', 'busy')
        self.append_log(
            f'智能模式扫描: 目录={root}, 目标函数={len(names)} 个, 提取文件={c_path}')
        pats = split_patterns(self.var_pattern.get())
        encoding = self.encoding_key()
        recursive = self.var_subdirs.get()
        ignore_case = self.var_ignore_case.get()
        q = self.q

        def work():
            try:
                def progress(done, total, name):
                    q.put(('scan_prog', (done, total, name)))

                result = func_index.scan_directory(
                    root, pats, recursive, encoding=encoding, keyword=keyword or None,
                    progress=progress, should_cancel=lambda: self._scan_cancel,
                    target_names=names, ignore_case=ignore_case)
                q.put(('scan_done', (root, result, None, recursive)))
            except Exception as e:
                q.put(('scan_done', (root, None, e, recursive)))

        threading.Thread(target=work, daemon=True).start()

    def _on_scan_prog(self, payload):
        if getattr(self, '_closing', False):
            return
        done, total, name = payload
        if name:
            self.set_status(f'正在扫描 ({done + 1}/{total}): {name}', 'busy')
        else:
            self.set_status(f'扫描完成 ({total} 个文件)', 'busy')

    def _on_scan_done(self, payload):
        if getattr(self, '_closing', False):
            return
        if len(payload) == 4:
            root, result, err, recursive = payload
        else:
            root, result, err = payload
            recursive = bool(self.var_subdirs.get())
        self._smart_set_scanning(False)
        if err is not None:
            self.set_status(f'扫描失败: {err}', 'fail')
            self.append_log(f'扫描失败: {type(err).__name__}: {err}', 'err')
            return
        self._scan_result = result
        ctx = getattr(self, '_smart_pending_ctx', None) or {}
        if result.errors:
            self.append_log(f'扫描中 {len(result.errors)} 个文件读取/解析失败:', 'err')
            for name, why in result.errors[:20]:
                self.append_log(f'    {name}    ({why})', 'err')
            if len(result.errors) > 20:
                self.append_log(f'    ... 另外 {len(result.errors) - 20} 个', 'err')

        if result.file_count == 0 and not recursive:
            self.append_log('提示: 未勾选「包含子目录」, 且顶层没有匹配的源文件', 'err')
            if messagebox.askyesno(
                    '没有匹配的源文件',
                    '当前目录顶层没有匹配「文件类型」的源文件,\n'
                    '且未勾选「包含子目录」。\n\n'
                    '工程源码通常在子目录中。是否勾选「包含子目录」并重新扫描?',
                    parent=self.root):
                self.var_subdirs.set(True)
                self._auto_yes = ctx.get('auto', False)
                self.root.after(0, lambda: self.on_smart_extract(self._smart_auto_gen))
                return
            self.set_status('未找到匹配的源文件', 'warn')
            return

        if result.file_count == 0:
            self.set_status('未找到匹配的源文件', 'warn')
            messagebox.showinfo(
                '没有匹配的源文件',
                '没有找到匹配「文件类型」的源文件.\n\n'
                '请确认代码目录、文件类型(如 *.c)、以及已勾选「包含子目录」。',
                parent=self.root)
            return

        names = ctx.get('names') or self._smart_func_names()
        ignore_case = ctx.get('ignore_case', self.var_ignore_case.get())
        encoding = ctx.get('encoding', self.encoding_key())
        out_dir = ctx.get('out_dir') or to_abs(self.var_smart_out_dir.get().strip().strip('"'))
        c_path = ctx.get('c_path') or self._smart_output_c_path(out_dir)

        single, dup_groups, missing = func_index.group_matches_by_name(
            result.entries, names, ignore_case=ignore_case)

        chosen_dups = []
        skipped_dups = []
        if dup_groups:
            pick = self._pick_duplicate_funcs_dialog(dup_groups, root, encoding)
            if pick is None:
                self.set_status('已取消提取(存在重名函数)', 'normal')
                self.append_log('已取消提取')
                return
            chosen_dups, skipped_dups = pick

        # 按用户输入名单顺序合并唯一命中项和重名勾选项
        by_req = {}
        for e in single:
            k = e.name.lower() if ignore_case else e.name
            by_req.setdefault(k, []).append(e)
        for e in chosen_dups:
            k = e.name.lower() if ignore_case else e.name
            by_req.setdefault(k, []).append(e)
        final_entries = []
        seen_keys = set()
        for nm in names:
            k = nm.lower() if ignore_case else nm
            for e in by_req.get(k, ()):
                if e.key not in seen_keys:
                    seen_keys.add(e.key)
                    final_entries.append(e)

        report = func_index.write_extracted_c(
            c_path, final_entries, root_dir=root, encoding=encoding,
            missing_names=missing, scan_errors=result.errors,
            skipped_dups=skipped_dups)
        self._last_extract_report = report

        self._log_and_notify_extract_report(report)
        if not report.written:
            self.set_status(
                f'未提取到函数(未找到 {len(report.missing)} 个)', 'warn')
            return

        # 衔接常规模式: 把生成的 yy.mm.dd-hh.mm.ss.c 填入常规模式列表
        self.lb_files.delete(0, 'end')
        self.lb_files.insert('end', c_path)
        self.var_func_mode.set(False)
        self._on_mode_change()
        self.set_status(f'已提取 {len(report.written)} 个函数 -> {c_path}', 'ok')

        # 仅提取也要补上默认输出文件, 否则切回常规模式后「输出文件」仍是空的
        word = self.format_key() == 'word'
        default_doc = DEFAULT_WORD if word else DEFAULT_OUTPUT
        cur_out = self.var_out.get().strip().strip('"')
        if not cur_out:
            self.var_out.set(os.path.join(out_dir, default_doc))
        elif self._smart_auto_gen and os.path.normcase(os.path.dirname(to_abs(cur_out))) != os.path.normcase(out_dir):
            # 提取并生成时, 输出文件若不在本次输出目录下, 改到该目录, 避免写到上一次的位置
            self.var_out.set(os.path.join(out_dir, default_doc))

        if self._smart_auto_gen:
            self._auto_yes = ctx.get('auto', False)
            self.root.after(0, self.on_generate)

    def _log_and_notify_extract_report(self, report):
        n_ok = len(report.written)
        if n_ok:
            self.append_log(f'提取完成: 共 {n_ok} 个函数 -> {report.out_path}', 'ok')
        else:
            self.append_log('未提取到任何函数, 未生成 .c 文件', 'err')

        if report.missing:
            self.append_log(f'未找到的函数 ({len(report.missing)} 个):', 'err')
            for nm in report.missing[:50]:
                self.append_log(f'    {nm}', 'err')
            if len(report.missing) > 50:
                self.append_log(f'    ... 另外 {len(report.missing) - 50} 个', 'err')
            scan_res = getattr(self, '_scan_result', None)
            syn_errs = getattr(scan_res, 'syntax_errors', None) or []
            if syn_errs:
                self.append_log(
                    f'提示: 扫描时有 {len(syn_errs)} 个文件出现语法错误(常见原因是关键字文件缺少自定义类型名):',
                    'warn')
                for rel_fn, cnt, samples in syn_errs[:5]:
                    ex = '; '.join(s.replace('c syntax error at ', '') for s in samples[:3])
                    self.append_log(f'    {rel_fn} ({cnt} 处): {ex}', 'warn')
                if len(syn_errs) > 5:
                    self.append_log(f'    ... 另外 {len(syn_errs) - 5} 个文件', 'warn')

        if report.fixed_doxygen:
            self.append_log(
                f'已自动补充默认 Doxygen 注释头 ({len(report.fixed_doxygen)} 个):', 'err')
            for nm, loc, note in report.fixed_doxygen[:50]:
                self.append_log(f'    {nm}    ({loc})  {note}', 'err')
            if len(report.fixed_doxygen) > 50:
                self.append_log(f'    ... 另外 {len(report.fixed_doxygen) - 50} 个', 'err')

        if report.skipped_dups:
            self.append_log(f'重名未勾选已跳过 ({len(report.skipped_dups)} 个): '
                            + ', '.join(report.skipped_dups[:20]))

        need_alert = bool(report.missing or report.fixed_doxygen or report.errors
                          or report.skipped_dups or not n_ok)
        if not need_alert:
            return

        lines = []
        if n_ok:
            lines.append(f'已提取 {n_ok} 个函数到:\n{report.out_path}')
        else:
            lines.append('未提取到任何函数, 未生成 .c 文件。')
        if report.missing:
            preview = ', '.join(report.missing[:10])
            more = f' 等共 {len(report.missing)} 个' if len(report.missing) > 10 else ''
            lines.append(f'\n未找到的函数: {preview}{more}')
        if report.fixed_doxygen:
            preview = ', '.join(nm for nm, _, _ in report.fixed_doxygen[:10])
            more = f' 等共 {len(report.fixed_doxygen)} 个' if len(report.fixed_doxygen) > 10 else ''
            lines.append(
                f'\nDoxygen 注释缺失或不合法(已补默认注释头): {preview}{more}')
        if report.skipped_dups:
            lines.append(
                f'\n重名未勾选已跳过: {", ".join(report.skipped_dups[:10])}')
        if report.errors:
            lines.append(f'\n另有 {len(report.errors)} 个文件读取/解析失败(详见日志)。')
        lines.append('\n详情已写入「运行日志」。')
        messagebox.showwarning('智能提取提示', '\n'.join(lines), parent=self.root)

    def _pick_duplicate_funcs_dialog(self, dup_groups, root_dir, encoding):
        """重名函数选择弹窗. 返回 (selected_entries, skipped_names) 或 None(取消)."""
        win = tk.Toplevel(self.root)
        win.title('发现重名函数 — 请选择保留的实现')
        win.transient(self.root)
        win.configure(bg=UI_BG)
        s = self._scale
        win.geometry(f'{s(760)}x{s(460)}')
        win.minsize(s(560), s(320))

        ttk.Label(
            win,
            text='以下函数名在多个源文件中有实现, 请勾选要拷贝到 yy.mm.dd-hh.mm.ss.c 的版本(不勾选则跳过):',
            style='TLabel').pack(anchor='w', padx=s(14), pady=(s(12), s(6)))

        wrap = ttk.Frame(win, style='Card.TFrame', padding=s(8))
        wrap.pack(fill='both', expand=True, padx=s(14), pady=(0, s(8)))
        canvas = tk.Canvas(wrap, bg=UI_CARD, highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(wrap, orient='vertical', command=canvas.yview)
        inner = ttk.Frame(canvas, style='Card.TFrame')
        inner.bind('<Configure>', lambda _e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas_win = canvas.create_window((0, 0), window=inner, anchor='nw')
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(canvas_win, width=e.width))
        canvas.configure(yscrollcommand=sb.set)
        canvas.pack(side='left', fill='both', expand=True)
        sb.pack(side='right', fill='y')

        def _on_wheel(ev):
            delta = int(-ev.delta / 120) if ev.delta else 0
            if delta:
                canvas.yview_scroll(delta, 'units')

        win.bind('<MouseWheel>', _on_wheel)

        file_cache = {}
        vars_by_group = []
        for req_name, entries in dup_groups:
            grp = ttk.LabelFrame(
                inner, text=f' {req_name} ({len(entries)} 处) ',
                padding=s(8), style='Card.TLabelframe')
            grp.pack(fill='x', pady=(0, s(8)))
            group_items = []
            for e in entries:
                rel = e.file
                if root_dir:
                    try:
                        rel = os.path.relpath(e.file, root_dir)
                    except ValueError:
                        rel = e.file
                rel = rel.replace('\\', '/')
                sig = func_index.read_signature_preview(
                    e.file, e, encoding=encoding, file_texts=file_cache)
                var = tk.BooleanVar(value=False)
                cb = ttk.Checkbutton(
                    grp, text=f'{rel}:{e.line}    {sig}',
                    variable=var, style='TCheckbutton')
                cb.pack(anchor='w', pady=s(2))
                group_items.append((var, e))
            vars_by_group.append((req_name, group_items))

        bar = ttk.Frame(win, style='App.TFrame')
        bar.pack(fill='x', padx=s(14), pady=(0, s(12)))

        result = {'value': None}

        def set_all(flag):
            for _, items in vars_by_group:
                for var, _ in items:
                    var.set(flag)

        def on_ok():
            chosen = []
            skipped = []
            multi_groups = []
            for req_name, items in vars_by_group:
                picked = [e for var, e in items if var.get()]
                if picked:
                    if len(picked) > 1:
                        multi_groups.append(f'{req_name} ({len(picked)} 个)')
                    chosen.extend(picked)
                else:
                    skipped.append(req_name)
            if multi_groups:
                detail = '\n'.join(multi_groups[:10])
                if len(multi_groups) > 10:
                    detail += f'\n... 另外 {len(multi_groups) - 10} 组'
                if not messagebox.askyesno(
                        '存在重复定义风险',
                        '以下重名函数组同时勾选了多个定义, 提取到同一 .c 文件中可能产生重复定义:\n\n'
                        f'{detail}\n\n是否仍继续提取?',
                        parent=win):
                    return
            result['value'] = (chosen, skipped)
            win.destroy()

        def on_cancel():
            result['value'] = None
            win.destroy()

        self._button(bar, '全选', lambda: set_all(True)).pack(side='left')
        self._button(bar, '全不选', lambda: set_all(False)).pack(side='left', padx=(s(8), 0))
        self._button(bar, '取消', on_cancel).pack(side='right')
        self._button(bar, '确定', on_ok, accent=True).pack(side='right', padx=(0, s(8)))
        win.protocol('WM_DELETE_WINDOW', on_cancel)
        win.grab_set()
        self.root.wait_window(win)
        return result['value']

    # ------------------------------------------------------------------
    #   设置的保存与读取
    # ------------------------------------------------------------------
    @staticmethod
    def _default_settings_path():
        base = os.environ.get('LOCALAPPDATA') or os.path.expanduser('~')
        return os.path.join(base, 'cdocgen', 'gui_settings.json')

    def _read_settings_dict(self):
        try:
            with open(self._settings_path, encoding='utf-8') as f:
                s = json.load(f)
        except (OSError, ValueError):
            return {}
        return s if isinstance(s, dict) else {}

    def _load_settings(self):
        g = self._read_settings_dict()
        self.settings = g
        self.var_keyword.set(g.get('keyword', ''))
        flow = g.get('flow')
        if flow not in FLOW_LABELS:
            # 旧版本的设置里是一个"嵌入为在线图片链接"的开关
            flow = 'online' if g.get('embedded') else DEFAULT_FLOW
        self.var_flow.set(FLOW_LABELS[flow])
        scale = g.get('scale')
        if isinstance(scale, str):
            try:
                scale = int(scale.strip())
            except ValueError:
                scale = None
        self.var_scale.set(SCALE_LABELS[scale if scale in SCALE_LABELS else flowchart.OUTPUT_SCALE])
        self.var_verbose.set(bool(g.get('verbose', False)))
        self.var_auto_open.set(bool(g.get('auto_open', True)))
        self.var_subdirs.set(bool(g.get('subdirs', True)))
        self.var_pattern.set(g.get('pattern') or '*.c')
        self.var_encoding.set(ENC_LABELS.get(g.get('encoding', 'auto'), ENC_LABELS['auto']))
        self.var_format.set(FORMAT_LABELS[g.get('format')] if g.get('format') in FORMAT_LABELS
                            else FORMAT_LABELS[DEFAULT_FORMAT])
        self.var_code_dir.set(g.get('code_dir', ''))
        self.var_smart_out_dir.set(g.get('smart_out_dir', ''))
        self.var_ignore_case.set(bool(g.get('ignore_case', False)))
        # 功能未开放时强制常规模式, 忽略历史设置里的 func_mode
        self.var_func_mode.set(bool(g.get('func_mode', False)) if FUNC_SELECT_ENABLED else False)
        pref = g.get('theme', DEFAULT_THEME_PREF)
        if pref not in THEME_PREF_LABELS:
            pref = DEFAULT_THEME_PREF
        self._theme_pref = pref
        self._theme_updating = True
        try:
            self.var_theme.set(THEME_PREF_LABELS[pref])
        finally:
            self._theme_updating = False
        # 启动时色板已按设置预涂; 这里再对齐一次(含系统主题可能已变)
        self._apply_color_scheme(resolve_theme(pref), save=False)
        # 先落到已保存的 flow 文字, 再按当前输出格式裁剪可选项(Word 只有 Visio/PNG)
        self._refresh_flow_choices()
        self._update_scale_state()
        self._on_mode_change()

    def _save_settings(self):
        g = self.settings
        g.update(keyword=self.var_keyword.get().strip(),
                 format=self.format_key(),
                 flow=self.flow_key(),
                 scale=self.scale_key(),
                 verbose=self.var_verbose.get(),
                 auto_open=self.var_auto_open.get(),
                 subdirs=self.var_subdirs.get(),
                 pattern=self.var_pattern.get().strip(),
                 encoding=self.encoding_key(),
                 code_dir=self.var_code_dir.get().strip(),
                 smart_out_dir=self.var_smart_out_dir.get().strip(),
                 ignore_case=self.var_ignore_case.get(),
                 func_mode=self.var_func_mode.get(),
                 theme=self.theme_key(),
                 update_check_date=self.settings.get('update_check_date', ''))
        g.pop('embedded', None)   # 已经改成"流程图"下拉框, 不再保存旧开关
        try:
            os.makedirs(os.path.dirname(self._settings_path), exist_ok=True)
            with open(self._settings_path, 'w', encoding='utf-8') as f:
                json.dump(g, f, ensure_ascii=False, indent=2)
        except OSError:
            pass   # 设置存不下不影响使用

    def _initial_dir(self):
        """文件对话框的起始目录: 依次取上次用过的目录、输出文件所在目录、当前目录"""
        for cand in (self.settings.get('last_dir'),
                     os.path.dirname(self.var_out.get().strip().strip('"'))):
            if cand and os.path.isdir(cand):
                return cand
        return os.getcwd()

    def _remember_dir(self, path):
        self.settings['last_dir'] = path

    def encoding_key(self):
        """源文件编码选项的内部名: auto/gbk/utf-8"""
        label = self.var_encoding.get()
        for key, text in ENC_LABELS.items():
            if label in (key, text):
                return key
        return 'auto'

    def flow_key(self):
        """流程图输出方式的内部名: Markdown 为 image/puml/online, Word 为 visio/image"""
        labels = WORD_FLOW_LABELS if self.format_key() == 'word' else MD_FLOW_LABELS
        default = DEFAULT_WORD_FLOW if self.format_key() == 'word' else DEFAULT_FLOW
        return _label_key(labels, self.var_flow.get(), default)

    def format_key(self):
        """输出格式的内部名: md/word"""
        return _label_key(FORMAT_LABELS, self.var_format.get(), DEFAULT_FORMAT)

    def _on_format_change(self):
        """切换输出格式: 输出文件换成对应的后缀, 并刷新与格式有关的控件状态.

        只在后缀与格式对不上时改写输出文件(包括没有后缀的情况), 用户指定的文件名保持原样.
        Word / Markdown 的"流程图"选项不同, 切换时换下拉框内容并落到合法默认值.
        """
        word = self.format_key() == 'word'
        out = self.var_out.get().strip().strip('"')
        root, ext = os.path.splitext(out)
        if out and ext.lower() not in (('.docx',) if word else ('.md',)):
            self.var_out.set(root + ('.docx' if word else '.md'))
        # 切到 Word 时默认 Visio(与改之前 Word 固定 Visio 一致); 读设置时不走这里
        self._refresh_flow_choices(entering_word=word)
        self._update_scale_state()

    def _refresh_flow_choices(self, entering_word=False):
        """按当前输出格式刷新"流程图"下拉框的可选项.

        entering_word 为 True 时(用户刚把输出格式改成 Word)默认选 Visio 对象;
        读设置/启动参数时只裁掉不合法项, 保留已保存的 Visio 或 PNG."""
        word = self.format_key() == 'word'
        labels = WORD_FLOW_LABELS if word else MD_FLOW_LABELS
        default = DEFAULT_WORD_FLOW if word else DEFAULT_FLOW
        self.cb_flow.config(values=list(labels.values()))
        if entering_word:
            self.var_flow.set(labels[DEFAULT_WORD_FLOW])
        elif self.var_flow.get() not in labels.values():
            self.var_flow.set(labels[default])

    def scale_key(self):
        """流程图图片的分辨率(输出倍数): 1 或 2"""
        return _label_key(SCALE_LABELS, self.var_scale.get(), flowchart.OUTPUT_SCALE)

    def _update_scale_state(self):
        """"流程图"在 Markdown / Word 下都可选; "图片分辨率"只在流程图为 PNG 时有用"""
        self.cb_flow.config(state='disabled' if self.busy else 'readonly')
        state = 'disabled' if self.busy or self.flow_key() != 'image' else 'readonly'
        self.cb_scale.config(state=state)

    # ------------------------------------------------------------------
    #   源文件列表
    # ------------------------------------------------------------------
    def add_paths(self, paths):
        """把文件/目录/通配符加入源文件列表, 返回新加入的文件数"""
        pats = split_patterns(self.var_pattern.get())
        files = collect_files(paths, pats, self.var_subdirs.get())
        if not files:
            messagebox.showinfo(
                '没有找到文件',
                '在指定的位置没有找到匹配 %s 的文件.\n\n'
                '可以修改"文件类型"后重新添加.' % ', '.join(pats),
                parent=self.root)
            return 0
        existing = {os.path.normcase(os.path.abspath(p)) for p in self.lb_files.get(0, 'end')}
        new = []
        for f in files:
            key = os.path.normcase(os.path.abspath(f))
            if key not in existing:
                existing.add(key)
                new.append(f)
        if new:
            self.lb_files.insert('end', *new)
            if not self.var_out.get().strip():
                default = DEFAULT_WORD if self.format_key() == 'word' else DEFAULT_OUTPUT
                self.var_out.set(os.path.join(os.path.dirname(new[0]), default))
        self._remember_dir(os.path.dirname(files[0]))
        return len(new)

    def on_add_files(self):
        names = filedialog.askopenfilenames(
            parent=self.root, title='选择源文件', initialdir=self._initial_dir(),
            filetypes=[('C 源文件', '*.c'), ('C 头文件', '*.h'), ('所有文件', '*.*')])
        if names:
            self.add_paths(names)

    def on_add_dir(self):
        d = filedialog.askdirectory(parent=self.root, title='选择源码目录',
                                    mustexist=True, initialdir=self._initial_dir())
        if d:
            self.add_paths([d])

    def on_remove(self):
        for index in reversed(self.lb_files.curselection()):
            self.lb_files.delete(index)

    def on_clear(self):
        self.lb_files.delete(0, 'end')

    def _code_dir_from_paths(self, paths):
        """把拖入的文件/文件夹收成一个代码目录. 多个不同目录时用第一项, 并返回是否不唯一."""
        dirs = []
        for p in paths:
            if os.path.isdir(p):
                d = p
            elif os.path.isfile(p):
                d = os.path.dirname(p)
            else:
                continue
            d = os.path.normpath(os.path.abspath(d))
            if d not in dirs:
                dirs.append(d)
        if not dirs:
            return '', False
        return dirs[0], len(dirs) > 1

    def _drop_on_widget(self, widget, x, y):
        if widget is None or x is None or y is None:
            return False
        try:
            if not widget.winfo_ismapped():
                return False
            wx, wy = widget.winfo_rootx(), widget.winfo_rooty()
            return wx <= x < wx + widget.winfo_width() and wy <= y < wy + widget.winfo_height()
        except tk.TclError:
            return False

    def _apply_dropped_paths(self, paths, source='拖入', xy=None):
        """按当前模式接收拖放: 常规模式加入列表, 智能模式只改对应目录."""
        paths = [os.path.normpath(p.strip().strip('"')) for p in paths if p and str(p).strip()]
        if not paths:
            return
        if self.func_mode():
            code_dir, multi = self._code_dir_from_paths(paths)
            if not code_dir:
                self.append_log(f'{source}的路径不存在, 代码目录未改变')
                return
            x = y = None
            if isinstance(xy, (tuple, list)) and len(xy) >= 2:
                x, y = xy[0], xy[1]
            out_row = getattr(self, 'ent_smart_out_dir', None)
            if out_row is not None and self._drop_on_widget(out_row.master, x, y):
                self.var_smart_out_dir.set(code_dir)
                self._remember_dir(code_dir)
                self.append_log(f'智能模式输出目录: {code_dir}')
                return
            self.var_code_dir.set(code_dir)
            self._remember_dir(code_dir)
            if multi:
                self.append_log(f'智能模式一次只使用一个代码目录, 已填入: {code_dir}')
            else:
                self.append_log(f'智能模式代码目录: {code_dir}')
            return
        n = self.add_paths(paths)
        if n and source == '拖入':
            self.append_log(f'拖入 {n} 个文件')

    def on_drop_files(self, paths, xy=None):
        """窗口内拖入: 常规模式加入文件列表, 智能模式填入代码目录或输出目录."""
        if self.busy:
            self.append_log('正在生成文档, 已忽略本次拖入', 'warn')
            return
        if self._scanning:
            self.append_log('正在扫描代码目录, 已忽略本次拖入', 'warn')
            return
        self._apply_dropped_paths(paths, source='拖入', xy=xy)

    def _poll_file_drop(self):
        """主线程: 泵送 COM 消息, 并取走 OLE 回调里积下的路径."""
        try:
            if self._drop_ole is not None:
                try:
                    import pythoncom
                    pythoncom.PumpWaitingMessages()
                except Exception:
                    pass
            if self._drop_pending:
                # 必须原地清空. OLE 回调握着的是同一个列表;
                # 若换成新列表, 第一次拖放之后再拖就进不了界面.
                batch = self._drop_pending[:]
                del self._drop_pending[:]
                for item in batch:
                    if isinstance(item, tuple) and len(item) == 2 and isinstance(item[0], (list, tuple)):
                        self.on_drop_files(list(item[0]), xy=item[1])
                    else:
                        self.on_drop_files([item], xy=None)
        finally:
            if self._drop_ole is not None:
                try:
                    self._drop_poll_id = self.root.after(100, self._poll_file_drop)
                except tk.TclError:
                    self._drop_poll_id = None
            else:
                self._drop_poll_id = None

    def _enable_file_drop(self):
        """允许把文件/目录拖进窗口.

        资源管理器走 OLE IDropTarget, 不是旧的 WM_DROPFILES; 而且命中的是鼠标下的
        那个子控件(列表框等), 只挂在顶层窗口上拖到列表里会没反应. 所以给整棵控件树
        都 RegisterDragDrop. 回调里只往 _drop_pending 塞路径, 不调 Tk.
        """
        if sys.platform != 'win32' or self._drop_ole is not None:
            return
        try:
            import pythoncom
            import win32con
            from win32com.server.util import wrap
            from win32com.shell import shellcon
        except Exception:
            return
        try:
            pythoncom.OleInitialize()
        except Exception:
            pass
        try:
            self.root.update_idletasks()
            pending = self._drop_pending
            # DROPEFFECT_* 在 shellcon 里, 不在 win32con; 写错会在 DragEnter 里抛错 → 禁止图标
            effect_copy = shellcon.DROPEFFECT_COPY
            effect_none = shellcon.DROPEFFECT_NONE

            class _FileDropTarget:
                _public_methods_ = ['DragEnter', 'DragOver', 'DragLeave', 'Drop']
                _com_interfaces_ = [pythoncom.IID_IDropTarget]

                def DragEnter(self, dataobj, key_state, point, effect=0):
                    # pywin32 传入的是 (dataobj, key_state, (x, y), effect)
                    if _drop_has_files(dataobj):
                        return effect_copy
                    return effect_none

                def DragOver(self, key_state, point=None, effect=0):
                    return effect_copy

                def DragLeave(self):
                    pass

                def Drop(self, dataobj, key_state, point, effect=0):
                    try:
                        paths = extract_drop_paths(dataobj)
                    except Exception:
                        return effect_none
                    if paths:
                        pending.append((list(paths), _drop_point(point)))
                    return effect_copy

            target = _FileDropTarget()
            wrapped = wrap(target)
            self._drop_ole = (target, wrapped)   # 保持引用
            self._bind_drop_targets()
            if not self._drop_targets:
                self._drop_ole = None
                return
            if self._drop_poll_id is None:
                self._drop_poll_id = self.root.after(100, self._poll_file_drop)
        except Exception:
            self._disable_file_drop()

    def _bind_drop_targets(self):
        """给当前控件树补登记 OLE 拖放. 切模式后新显示的控件也要登记."""
        if sys.platform != 'win32' or self._drop_ole is None:
            return
        try:
            import pythoncom
        except Exception:
            return
        wrapped = self._drop_ole[1]
        try:
            self.root.update_idletasks()
        except tk.TclError:
            return
        hwnds = []

        def collect(widget):
            try:
                hwnds.append(int(widget.winfo_id()))
            except Exception:
                pass
            for child in widget.winfo_children():
                collect(child)

        collect(self.root)
        known = set(self._drop_targets)
        seen = set()
        for hwnd in hwnds:
            if not hwnd or hwnd in seen:
                continue
            seen.add(hwnd)
            if hwnd in known:
                continue
            try:
                pythoncom.RevokeDragDrop(hwnd)
            except Exception:
                pass
            try:
                pythoncom.RegisterDragDrop(hwnd, wrapped)
                self._drop_targets.append(hwnd)
                known.add(hwnd)
            except Exception:
                pass

    def _disable_file_drop(self):
        """撤销所有子窗口上的 OLE 拖放注册."""
        if self._drop_poll_id is not None:
            try:
                self.root.after_cancel(self._drop_poll_id)
            except Exception:
                pass
            self._drop_poll_id = None
        if sys.platform == 'win32' and self._drop_targets:
            try:
                import pythoncom
                for hwnd in self._drop_targets:
                    try:
                        pythoncom.RevokeDragDrop(hwnd)
                    except Exception:
                        pass
            except Exception:
                pass
        self._drop_targets = []
        self._drop_ole = None

    def _on_root_destroy(self, event):
        if event.widget is self.root:
            self._disable_file_drop()

    # ------------------------------------------------------------------
    #   输出设置
    # ------------------------------------------------------------------
    def on_browse_out(self):
        word = self.format_key() == 'word'
        fname = filedialog.asksaveasfilename(
            parent=self.root, title='输出文件保存为', defaultextension='.docx' if word else '.md',
            initialdir=self._initial_dir(),
            initialfile=os.path.basename(self.var_out.get()) or (DEFAULT_WORD if word else DEFAULT_OUTPUT),
            filetypes=[('Word 文档', '*.docx'), ('所有文件', '*.*')] if word
            else [('Markdown 文件', '*.md'), ('所有文件', '*.*')])
        if fname:
            self.var_out.set(to_abs(fname))
            self._remember_dir(os.path.dirname(fname))

    def on_browse_key(self):
        fname = filedialog.askopenfilename(
            parent=self.root, title='选择关键字文件', initialdir=self._initial_dir(),
            filetypes=[('关键字文件', '*.ini *.txt *.key'), ('所有文件', '*.*')])
        if fname:
            self.var_keyword.set(to_abs(fname))
            self._remember_dir(os.path.dirname(fname))

    # ------------------------------------------------------------------
    #   生成
    # ------------------------------------------------------------------
    def on_generate(self):
        if self.busy or self._scanning or self._update_busy:
            return
        if self.func_mode():
            self.on_smart_extract(auto_generate=True)
            return
        auto = self._auto_yes       # 自动生成的那一次: 输出文件已存在直接覆盖, 不存在的文件直接跳过
        self._auto_yes = False
        selected_funcs = []
        files = list(self.lb_files.get(0, 'end'))
        if not files:
            messagebox.showwarning('还没有源文件', '请先添加源文件.', parent=self.root)
            return
        out_text = self.var_out.get().strip().strip('"')
        if not out_text:
            messagebox.showwarning('还没有输出文件', '请设置输出文件.', parent=self.root)
            return
        out = to_abs(out_text)
        keyword = self.var_keyword.get().strip().strip('"')
        if keyword:
            keyword = to_abs(keyword)
            if not os.path.isfile(keyword):
                messagebox.showwarning('找不到关键字文件',
                                       f'关键字文件不存在:\n{keyword}', parent=self.root)
                return

        missing = [f for f in files if not os.path.isfile(f)]
        if missing:
            if not auto and not messagebox.askyesno(
                    '文件不存在',
                    f'有 {len(missing)} 个源文件已经不存在, 例如:\n{missing[0]}\n\n'
                    '是否跳过这些文件继续生成?', parent=self.root):
                return
            keep = set(missing)
            if not self.func_mode():
                for index in reversed(range(len(files))):
                    if files[index] in keep:
                        self.lb_files.delete(index)
            files = [f for f in files if f not in keep]
            if self.func_mode():
                selected_funcs = [e for e in selected_funcs
                                  if os.path.normpath(e.file) not in keep]
            if not files or (self.func_mode() and not selected_funcs):
                if not auto:
                    messagebox.showinfo('没有可生成的文件', '跳过缺失文件后没有剩余可生成的源文件.',
                                        parent=self.root)
                else:
                    self.append_log('跳过缺失文件后没有剩余可生成的源文件', 'warn')
                return

        word = self.format_key() == 'word'
        if word and os.path.splitext(out)[1].lower() != '.docx':
            out = os.path.splitext(out)[0] + '.docx'   # Word 文档要用 .docx 结尾, 否则双击打不开
            self.var_out.set(out)
        try:
            os.makedirs(os.path.dirname(out), exist_ok=True)
        except OSError as e:
            messagebox.showerror('无法创建目录', f'无法创建输出目录:\n{e}', parent=self.root)
            return
        if os.path.exists(out) and not auto:
            if not messagebox.askyesno(
                    '覆盖确认',
                    f'输出文件已经存在:\n{out}\n\n'
                    '生成将覆盖这个文件, 其中的修改会丢失.\n是否继续?',
                    parent=self.root):
                return

        if word:
            try:
                word_out.require_docx()
            except word_out.WordError as e:
                messagebox.showerror('无法生成 Word 文档', str(e), parent=self.root)
                return

        info = dict(files=files, out=out, keyword=keyword, flow=self.flow_key(),
                    scale=self.scale_key(), verbose=self.var_verbose.get(),
                    encoding=self.encoding_key(), word=word,
                    func_mode=self.func_mode(), selected_funcs=selected_funcs)
        self.set_busy(True)
        self.last_result = None
        self.set_status('正在准备…', 'busy')
        self.worker = threading.Thread(target=self._worker, args=(info,), daemon=True)
        self.worker.start()

    def _worker(self, info):
        """后台线程: 真正执行生成. 只往队列里放消息, 不碰界面

        与命令行版"逐个文件解析, 任何一个文件出问题就整体失败"不同, 这里逐个文件处理:
        读不了的、让解析器崩溃的文件单独记下来, 其余文件照常生成, 最后统一提示.
        """
        q = self.q
        files, out = info['files'], info['out']
        keyword, key_tmp = info['keyword'], None
        errors = [0]            # 当前文件的解析报错行数, 由 LogWriter 累加
        out_log, err_log = LogWriter(q, errors), LogWriter(q, errors)
        saved = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = out_log, err_log
        sink = None
        img_pool = None
        try:
            from app.cmarkdown import CMarddownDoc
            if keyword:
                keyword, key_tmp = prepare_keyword_file(keyword)
                if key_tmp:
                    print('关键字文件含非系统编码的字符, 已转存后使用')
            func_mode = bool(info.get('func_mode'))
            selected_funcs = list(info.get('selected_funcs') or [])
            pending = list(selected_funcs)   # 生成时逐个匹配后弹出
            if func_mode:
                print(f'按函数生成: 勾选 {len(selected_funcs)} 个, '
                      f'涉及 {len(files)} 个源文件, 输出: {out}')
            else:
                print(f'共 {len(files)} 个源文件, 输出: {out}')
            begin = time.time()
            flow = info['flow']
            doc = CMarddownDoc({'verbose': info['verbose'], 'debug': False},
                               keyword_file=keyword, output_fname=out,
                               embedded=flow == 'online')
            funcs = []
            word_funcs = []     # 输出 Word 时: [(函数名, 说明信息的字典, 流程图的 PlantUML 文本)]
            # 按函数模式: 先缓存再按勾选顺序写出
            captured = {}       # entry.key -> (name, header, puml_text|None, depth)
            failed, warned, skipped = [], [], 0   # 解析失败 / 有解析报错 / 没有内容 的文件

            # 流程图保存为图片: 接管内核写流程图的地方, 并行画成 PNG 存到输出文件旁边, 文档里引用图片
            # (Word 文档的流程图直接画在文档里, 不经过这里)
            img_pool = None
            img_futures = []      # [(texts_idx, name, puml_text, fname, info, future)]
            if flow == 'image' and not info['word']:
                flowchart.require_pillow()
                flowchart._find_fonts()
                sink = flowchart.ImageSink(os.path.join(os.path.dirname(out), IMAGE_DIR),
                                           info['scale'])
                img_workers = max(2, min(4, os.cpu_count() or 2))
                img_pool = concurrent.futures.ThreadPoolExecutor(max_workers=img_workers)

                def _save_one(puml_text, path, scale, pinfo):
                    fn_save = flowchart.save_png
                    try:
                        return fn_save(puml_text, path, scale, info=pinfo)
                    except TypeError as e:
                        if 'info' not in str(e):
                            raise
                        # 兼容仅接受 (puml, path, scale) 的外部替换函数
                        used = fn_save(puml_text, path, scale)
                        if used != scale and 'size' not in pinfo and os.path.isfile(path):
                            with flowchart.open_png(path) as im:
                                pinfo['size'] = (im.width, im.height)
                        return used

                def draw_puml(name, puml_text):
                    fname = f'{sink.next_name(name)}.png'
                    path = os.path.join(sink.image_dir, fname)
                    pinfo = {}
                    idx = len(doc.output.texts)
                    doc.output.texts.append(f'![图 函数{name}流程图](images/{fname})\n')
                    fut = img_pool.submit(_save_one, puml_text, path, sink.scale, pinfo)
                    img_futures.append((idx, name, puml_text, fname, pinfo, fut))

                doc.output.draw_puml = draw_puml

            def flush_images():
                if not img_futures:
                    return
                for idx, name, puml_text, fname, pinfo, fut in img_futures:
                    try:
                        used = fut.result()
                    except flowchart.FlowchartError:
                        raise
                    except Exception as e:
                        sink.failed.append((name, f'{type(e).__name__}: {e}'))
                        sink.used.discard(fname[:-4].lower())
                        q.put(('logtag', (f'    函数 {name} 的流程图没能画成图片, 已保留 PlantUML 代码: '
                                          f'{sink.failed[-1][1]}', 'err')))
                        doc.output.texts[idx] = puml_text
                        continue
                    sink.count += 1
                    if used != sink.scale:
                        w, h = pinfo['size']
                        sink.downscaled.append((name, f'{w}x{h}'))
                img_futures.clear()

            # 在解析器的回调上加一层, 把识别出的函数打印出来
            orig_extend_printer = doc.extend_printer
            listed = [0]      # 当前文件已经逐个列出的函数数
            last_pause = [time.perf_counter()]   # 上一次主动停顿的时刻
            current_file = ['']

            def extend_printer(name, header, exp, depth):
                from common.cglobal import TK_START
                entry = None
                if func_mode:
                    try:
                        line = int(exp[TK_START])
                    except (TypeError, ValueError, IndexError):
                        line = 0
                    entry = func_index.match_pending(pending, current_file[0], name, line)
                    if entry is None:
                        return
                funcs.append(name)
                if not info['verbose']:  # 详细模式下解析器自己会打印
                    listed[0] += 1
                    if listed[0] <= MAX_LISTED_FUNCS:
                        print(f'    -> 函数 {name}')
                    elif listed[0] == MAX_LISTED_FUNCS + 1:
                        print(f'    -> 其余函数不再逐个列出')
                # 定期停顿一小会儿, 让界面线程拿到解释器锁去处理消息.
                # 界面线程被唤醒时, 锁往往又被本线程抢先拿回去, 只靠缩短切换间隔是不够的
                now = time.perf_counter()
                if now - last_pause[0] >= YIELD_INTERVAL:
                    time.sleep(YIELD_SECONDS)
                    last_pause[0] = time.perf_counter()
                if func_mode:
                    puml_text = doc.puml.draw_fun(name, exp, 0, 0, depth)
                    captured[entry.key] = (name, dict(header), puml_text, depth)
                    return
                if info['word']:
                    # Word 文档不走内核的 Markdown 输出: 自己画流程图, 说明信息填进模板里的表格
                    word_funcs.append((name, dict(header), doc.puml.draw_fun(name, exp, 0, 0, depth)))
                    return
                return orig_extend_printer(name, header, exp, depth)

            doc.extend_printer = extend_printer

            for index, fn in enumerate(files, 1):
                name = os.path.basename(fn)
                q.put(('status', (f'正在解析 ({index}/{len(files)}): {name}', 'busy')))
                print(f'+++ 解析: {fn}')
                listed[0] = errors[0] = 0
                before = len(funcs)
                current_file[0] = fn
                try:
                    with open(fn, 'rb') as f:
                        text, enc = decode_source(f.read(), info['encoding'])
                except (OSError, UnicodeError) as e:
                    if isinstance(e, UnicodeDecodeError) and info['encoding'] != 'auto':
                        why = f"按 {ENC_LABELS[info['encoding']]} 读取失败"
                    elif isinstance(e, UnicodeDecodeError):
                        why = '文件编码无法识别(既不是 UTF-8 也不是 GBK)'
                    else:
                        why = f'无法读取: {e}'
                    q.put(('logtag', (f'    {name} {why}, 已跳过', 'err')))
                    failed.append((name, why))
                    continue
                if not has_code(text):
                    print(f'    {name} 没有可解析的内容(空文件, 或只有注释和预处理指令), 已跳过')
                    skipped += 1
                    continue
                try:
                    doc.parser.parse(text, debug=False)
                except Exception as e:
                    # 内容不完整的文件(括号或注释没有闭合)会让解析器直接崩溃
                    q.put(('logtag', (f'    {name} 解析时崩溃, 已跳过: '
                                      f'{type(e).__name__}: {e}', 'err')))
                    for line in traceback.format_exc().rstrip().splitlines()[1:]:
                        q.put(('log', line))
                    failed.append((name, f'解析器崩溃 {type(e).__name__}'))
                    doc.reset()
                    continue
                doc.reset()
                count = len(funcs) - before
                note = '' if enc in ('ascii', 'gbk') else f'  [{enc.upper()}]'
                print(f'    {name} 完成, 共 {count} 个函数{note}')
                if errors[0]:
                    warned.append((name, errors[0]))

            out_log.drain()
            err_log.drain()

            missing_selected = []
            if func_mode:
                # 按勾选顺序写出; 扫描后源码变动导致未匹配的记入 missing
                missing_selected = list(pending)
                ordered_names = []
                if info['word']:
                    word_funcs = []
                    for e in selected_funcs:
                        item = captured.get(e.key)
                        if not item:
                            continue
                        n, header, puml_text, _depth = item
                        word_funcs.append((n, header, puml_text))
                        ordered_names.append(n)
                    funcs = ordered_names
                else:
                    # 清空内核可能写出的内容, 按勾选顺序插入
                    doc.output.reset()
                    for e in selected_funcs:
                        item = captured.get(e.key)
                        if not item:
                            continue
                        n, header, puml_text, depth = item
                        ordered_names.append(n)
                        doc.output.insert_fun(n, header, nopic=True)
                        doc.output.draw_puml(n, puml_text)
                    funcs = ordered_names
                if missing_selected:
                    q.put(('logtag', (
                        f'勾选但未生成 {len(missing_selected)} 个(可能只有声明、解析失败或源码已变):',
                        'err')))
                    for e in missing_selected[:30]:
                        q.put(('logtag', (f'    {e.name}    ({os.path.basename(e.file)}:{e.line})',
                                          'err')))
                    if len(missing_selected) > 30:
                        q.put(('logtag', (f'    ... 另外 {len(missing_selected) - 30} 个', 'err')))
                print(f'按函数生成摘要: 选中 {len(selected_funcs)}, 成功 {len(funcs)}, '
                      f'未产出 {len(missing_selected)}')

            parsed = len(files) - len(failed) - skipped
            if files and parsed == 0:
                raise GenerationError(
                    '所有源文件都没有可生成的内容' if not failed
                    else '所有源文件都解析失败, 没有生成文档')
            if func_mode and not funcs:
                raise GenerationError(
                    '勾选的函数都没有生成成功(未找到函数体或解析失败)')
            flow_failed = []      # 流程图没能按选定方式输出的函数 [(函数名, 原因)]
            if info['word']:
                # 生成 Word 文档: 流程图可选 Visio 对象或 PNG, 和函数说明表一起填进模板
                use_visio = flow == 'visio'
                kind = 'Visio 对象' if use_visio else 'PNG 图片'
                print(f'开始生成 Word 文档: 共 {len(word_funcs)} 个函数, 流程图={kind}')
                begin = time.time()      # 耗时从解析结束算起: 解析很快, 时间主要花在画流程图上
                session = None
                if use_visio and visio_out.visio_available() is not None:
                    try:
                        session = visio_out.VisioSession()
                    except visio_out.VisioError as e:
                        print(f'没能常驻调用 Visio, 改为逐次调用: {e}')
                        session = None

                def progress(done, total, name):
                    if name:
                        q.put(('status', (f'正在生成流程图 ({done}/{total}): {name}', 'busy')))

                png_scale = info['scale']
                rendered_pngs = None

                try:
                    if use_visio:
                        used_names = set()
                        base_draw = session.make_flow if session is not None else visio_out.make_flow

                        def draw(name, puml, d):
                            return base_draw(name, puml, d, used_names=used_names)
                    else:
                        flowchart.require_pillow()
                        flowchart._find_fonts()
                        total_w = len(word_funcs)
                        if total_w > 1:
                            # PNG 模式直接内存并行渲染, 避免临时文件反复读写与磁盘扫描开销
                            w_workers = max(2, min(4, os.cpu_count() or 2))
                            rendered_pngs = [None] * total_w
                            with concurrent.futures.ThreadPoolExecutor(max_workers=w_workers) as pool:
                                futs = [pool.submit(flowchart.save_png_bytes, wf[2], png_scale)
                                        for wf in word_funcs]
                                for idx, fut in enumerate(futs):
                                    q.put(('status', (f'正在生成流程图 ({idx + 1}/{total_w}): {word_funcs[idx][0]}', 'busy')))
                                    rendered_pngs[idx] = fut.result()
                            draw_idx = [0]

                            def draw_png_mem(_name, _puml, _d):
                                buf, w_mm, h_mm, _used = rendered_pngs[draw_idx[0]]
                                draw_idx[0] += 1
                                return buf, None, w_mm, h_mm, ''

                            draw = draw_png_mem
                        else:
                            def draw_png_single(_name, puml, _d):
                                buf, w_mm, h_mm, _used = flowchart.save_png_bytes(puml, png_scale)
                                return buf, None, w_mm, h_mm, ''

                            draw = draw_png_single
                    _count, fallback = word_out.build(word_funcs, out, draw=draw, progress=progress)
                finally:
                    if session is not None:
                        session.close()
                flow_failed = list(fallback)
                for name, why in fallback:
                    print(f'    函数 {name} 的流程图没能做成 Visio 对象, 已改用普通图片: {why}')
            else:
                try:
                    flush_images()
                finally:
                    if img_pool is not None:
                        img_pool.shutdown(wait=True)
                        img_pool = None
                doc.save(out)
            seconds = time.time() - begin
            if sink:
                flow_failed = sink.failed
            clean = not failed and not warned and not flow_failed and not missing_selected
            q.put(('logtag', (f'完成: 共 {len(funcs)} 个函数, 耗时 {seconds:.1f} 秒',
                              'ok' if clean else '')))
            if sink is not None and sink.count:
                print(f'流程图图片 {sink.count} 张, 保存在: {sink.image_dir}')
                for name, size in sink.downscaled:
                    print(f'    函数 {name} 的流程图很大 ({size}), 没有按高清分辨率保存')
            if failed:
                # 两种"解析失败"对文档的影响不同, 要如实说明: 读不了的文件完全没被处理;
                # 解析到一半崩溃的文件, 崩溃之前已经识别出的函数是进了文档的, 之后的没有
                crashed = [f for f in failed if f[1].startswith('解析器崩溃')]
                unreadable = [f for f in failed if not f[1].startswith('解析器崩溃')]
                q.put(('logtag', (f'以下 {len(failed)} 个文件解析失败:', 'err')))
                for name, why in unreadable:
                    q.put(('logtag', (f'    {name}    ({why})', 'err')))
                if unreadable:
                    q.put(('logtag', ('    以上文件没有被处理, 其中的函数没有进入文档.', 'err')))
                for name, why in crashed:
                    q.put(('logtag', (f'    {name}    ({why})', 'err')))
                if crashed:
                    q.put(('logtag', ('    以上文件解析到一半时中断: 中断之前识别出的函数已经进入文档, '
                                      '之后的没有进入. 请对照日志里的函数列表核对.', 'err')))
            if warned:
                q.put(('logtag', ('以下 %d 个文件出现解析报错, 其中的函数可能没有完整生成, '
                                  '请检查上面红色的行:' % len(warned), 'err')))
                for name, count in warned:
                    q.put(('logtag', (f'    {name}    ({count} 条)', 'err')))
            if flow_failed:
                if info['word']:
                    q.put(('logtag', ('以下 %d 个函数的流程图没能做成可编辑的 Visio 对象, '
                                      '文档中放的是普通图片:' % len(flow_failed), 'err')))
                else:
                    q.put(('logtag', ('以下 %d 个函数的流程图没能画成图片, '
                                      '文档中保留的是 PlantUML 代码:' % len(flow_failed), 'err')))
                for name, why in flow_failed:
                    q.put(('logtag', (f'    {name}    ({why})', 'err')))
            q.put(('done', dict(out=out, funcs=funcs, seconds=seconds, failed=failed,
                                warned=warned, flow_failed=flow_failed, word=info['word'],
                                image_dir=sink.image_dir if sink else '')))
        except BaseException as e:
            if not isinstance(e, GenerationError):
                traceback.print_exc()
            if sink is not None:
                # 整个生成失败了: 这次新建的图片目录要是还空着, 就撤掉它
                try:
                    if os.path.isdir(sink.image_dir) and not os.listdir(sink.image_dir):
                        os.rmdir(sink.image_dir)
                except OSError:
                    pass
            q.put(('fail', e))
        finally:
            if img_pool is not None:
                img_pool.shutdown(wait=False)
                img_pool = None
            out_log.drain()
            err_log.drain()
            sys.stdout, sys.stderr = saved
            if key_tmp:
                try:
                    os.remove(key_tmp)
                except OSError:
                    pass

    def poll(self):
        """主线程定时取出后台消息, 刷新界面.

        处理消息时即使出错, 轮询也必须继续下去, 否则界面会一直停在"正在生成".
        """
        again = True
        try:
            logs = []   # 连续的日志行攒起来一次写入
            while True:
                try:
                    kind, payload = self.q.get_nowait()
                except queue.Empty:
                    break
                if kind == 'log':
                    logs.append(payload)
                    continue
                if logs:
                    self.append_log('\n'.join(logs))
                    logs = []
                self._handlers[kind](payload)
            if logs:
                self.append_log('\n'.join(logs))
        except tk.TclError:
            again = False   # 窗口已经关闭
        except Exception:
            try:
                worker = getattr(self, 'worker', None)
                if worker is None or not worker.is_alive():
                    self.set_busy(False)
                    self.last_result = 'fail'
                self._tk_exception(*sys.exc_info())
            except tk.TclError:
                again = False
        if again:
            try:
                self.root.after(POLL_MS, self.poll)
            except tk.TclError:
                pass

    def on_done(self, info):
        self.set_busy(False)
        self.last_result = 'done'
        self.result = info['out']
        self.last_funcs = info['funcs']
        self.last_failed, self.last_warned = info['failed'], info['warned']
        self.last_flow_failed = info.get('flow_failed') or []
        self.last_image_dir = info.get('image_dir') or ''
        self.btn_open.config(state='normal')
        self.btn_folder.config(state='normal')
        failed, warned, flow_failed = info['failed'], info['warned'], self.last_flow_failed
        word = info.get('word', False)
        base = f'共 {len(info["funcs"])} 个函数, 耗时 {info["seconds"]:.1f} 秒'
        problems = []
        if warned:
            problems.append(f'{len(warned)} 个文件出现解析报错')
        if flow_failed:
            problems.append(f'{len(flow_failed)} 张流程图未能'
                            + ('做成 Visio 对象' if word else '画成图片'))
        if failed:
            self.set_status(f'完成, 但有 {len(failed)} 个文件解析失败 ({base})  ->  {info["out"]}',
                            'fail')
        elif problems:
            self.set_status(f'完成, 有 {"、".join(problems)} ({base})  ->  {info["out"]}', 'warn')
        else:
            self.set_status(f'完成: {base}  ->  {info["out"]}', 'ok')
        self._save_settings()
        if failed or warned or flow_failed:
            # 弹窗提醒: 这些文件里的函数可能没有完整进入文档, 只在状态栏提示的话容易被忽略
            parts = []
            if failed or warned:
                lines = [f'{name}    ({why})' for name, why in failed[:8]]
                if len(failed) > 8:
                    lines.append(f'... 另外 {len(failed) - 8} 个文件')
                lines += [f'{name}    ({count} 条报错)' for name, count in warned[:8]]
                if len(warned) > 8:
                    lines.append(f'... 另外 {len(warned) - 8} 个文件')
                parts.append('以下文件存在问题, 它们里面的函数可能没有完整进入文档:\n\n    '
                             + '\n    '.join(lines)
                             + '\n\n常见原因: 用了自定义类型(如 U8、BOOL)却没有提供关键字文件; '
                               '用了解析器不支持的关键字; 文件内容不完整.\n'
                               '运行日志中红色的行是解析器给出的出错位置.')
            if flow_failed:
                lines = [f'{name}    ({why})' for name, why in flow_failed[:8]]
                if len(flow_failed) > 8:
                    lines.append(f'... 另外 {len(flow_failed) - 8} 个函数')
                if word:
                    parts.append('以下函数的流程图没能做成可编辑的 Visio 对象, '
                                 '文档中放的是普通图片(不能双击编辑):\n\n    ' + '\n    '.join(lines)
                                 + '\n\n常见原因: 本机没有安装 Visio, 或者调用 Visio 超时.')
                else:
                    parts.append('以下函数的流程图没能画成图片, '
                                 '文档中保留的是 PlantUML 代码:\n\n    ' + '\n    '.join(lines)
                                 + '\n\n常见原因: 磁盘已满、没有写入权限, 或者系统里找不到可用的字体.')
            messagebox.showwarning('文档已生成, 但有文件存在问题', '\n\n'.join(parts), parent=self.root)
        if self.var_auto_open.get():
            self.open_result()

    def on_fail(self, error):
        self.set_busy(False)
        self.last_result = 'fail'
        hint = ''
        if isinstance(error, PermissionError):
            hint = '\n\n输出文件可能正被其他程序打开, 请关闭后重试.'
        self.set_status(f'生成失败: {error}', 'fail')
        messagebox.showerror('生成失败', f'{error}{hint}\n\n详细信息见运行日志.',
                             parent=self.root)

    def set_busy(self, busy):
        if busy == self.busy:
            return
        self.busy = busy
        for w in self._busy_widgets:
            normal = ('readonly' if isinstance(w, (ttk.Combobox, IOSPicker))
                      else 'normal')
            w.config(state='disabled' if busy else normal)
        self._update_scale_state()
        self.btn_gen.config(text='正在生成…' if busy else '生成文档')
        if busy:
            self.btn_open.config(state='disabled')
            self.btn_folder.config(state='disabled')
            self.progress.pack(side='right', padx=(self._scale(8), 0))
            self.progress.start(30)
            # 生成期间暂停垃圾回收: tkinter 对象的循环引用如果恰好被后台线程回收,
            # 会触发 "Tcl_AsyncDelete: async handler deleted by the wrong thread" 而崩溃
            gc.disable()
        else:
            self.progress.stop()
            self.progress.pack_forget()
            gc.enable()
            gc.collect()   # 回到主线程统一回收

    def set_status(self, text, kind='normal'):
        target = STATUS_COLORS.get(kind, STATUS_COLORS['normal'])
        self.status.config(text=text, bg=UI_BG)
        if self._status_anim is not None:
            try:
                self.root.after_cancel(self._status_anim)
            except (tk.TclError, ValueError):
                pass
            self._status_anim = None
        start = STATUS_COLORS.get(self._status_kind, STATUS_COLORS['normal'])
        self._status_kind = kind
        if start == target:
            self.status.config(fg=target)
            return

        def _hex_rgb(c):
            c = c.lstrip('#')
            return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))

        r0, g0, b0 = _hex_rgb(start)
        r1, g1, b1 = _hex_rgb(target)
        steps = 8

        def tick(i=0):
            t = (i + 1) / steps
            rgb = (int(r0 + (r1 - r0) * t), int(g0 + (g1 - g0) * t), int(b0 + (b1 - b0) * t))
            try:
                self.status.config(fg='#%02x%02x%02x' % rgb)
            except tk.TclError:
                return
            if i + 1 < steps:
                self._status_anim = self.root.after(18, lambda: tick(i + 1))
            else:
                self._status_anim = None
                self.status.config(fg=target)

        tick(0)

    # ------------------------------------------------------------------
    #   日志
    # ------------------------------------------------------------------
    def append_log(self, text, tag=''):
        """追加日志(可以含多行). 一次性写入并只在最后滚动一次:

        解析大文件时一个函数一行日志, 逐行写入再逐行滚动的话, 上万行要花十几秒.
        tag 为 'err'/'ok' 时整段都按这个颜色显示; 不指定时按行内容判断.
        """
        lines = text.rstrip('\n').split('\n')
        self.log.config(state='normal')
        row = int(self.log.index('end-1c').split('.')[0]) + 1   # 新内容从第几行开始
        self.log.insert('end', '\n'.join(lines) + '\n')
        for offset, line in enumerate(lines):
            mark = tag or _line_tag(line)
            if mark:
                self.log.tag_add(mark, f'{row + offset}.0', f'{row + offset}.end')
        # 日志过长时丢弃最早的一半, 避免越来越卡
        total = int(self.log.index('end-1c').split('.')[0])
        if total > MAX_LOG_LINES:
            self.log.delete('1.0', f'{total - MAX_LOG_LINES // 2}.0')
        self.log.config(state='disabled')
        self.log.see('end')

    def get_log_text(self):
        return self.log.get('1.0', 'end-1c')

    def clear_log(self):
        self.log.config(state='normal')
        self.log.delete('1.0', 'end')
        self.log.config(state='disabled')

    def copy_log(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.get_log_text())
        self.set_status('日志已复制到剪贴板')

    def _tk_exception(self, exc_type, exc_value, exc_tb):
        """界面回调中的未处理异常: 显示到日志, 避免无控制台时错误信息丢失"""
        text = ''.join(traceback.format_exception(exc_type, exc_value, exc_tb))
        self.append_log(text.rstrip())
        messagebox.showerror('程序出错', f'界面处理时发生错误:\n\n{exc_value}',
                             parent=self.root)

    # ------------------------------------------------------------------
    #   生成之后 / 帮助
    # ------------------------------------------------------------------
    def open_result(self):
        if self.result and os.path.isfile(self.result):
            try:
                os.startfile(self.result)
            except OSError as e:
                ext = os.path.splitext(self.result)[1].lower() or '.md'
                messagebox.showwarning(
                    '无法打开', f'{self.result}\n\n{e}\n\n'
                    f'请确认已经为 {ext} 文件设置了默认打开程序', parent=self.root)

    def open_folder(self):
        if self.result and os.path.isfile(self.result):
            subprocess.Popen(['explorer', '/select,', self.result])

    def open_help(self):
        res = resource_dir()
        # 释放到临时目录再打开: 打包后资源在解压临时目录里, 每次启动的位置都不同
        dst_dir = os.path.join(tempfile.gettempdir(), 'cdocgen-gui-help')
        try:
            html = os.path.join(res, HELP_HTML)
            if not os.path.isfile(html):
                messagebox.showinfo(
                    '使用说明',
                    f'没有找到使用说明文件 {HELP_HTML}', parent=self.root)
                return
            dst = os.path.join(dst_dir, HELP_HTML)
            os.makedirs(dst_dir, exist_ok=True)
            shutil.copy2(html, dst)
            os.startfile(dst)
        except OSError as e:
            messagebox.showwarning('无法打开', f'无法打开使用说明:\n\n{e}', parent=self.root)

    def show_about(self):
        win = tk.Toplevel(self.root)
        win.title('关于')
        win.transient(self.root)
        win.configure(bg=UI_BG)
        win.resizable(False, False)
        s = self._scale
        text = (
            'cdocgen 文档生成工具 (桌面版)\n\n'
            f'内核版本: cdocgen v{core_version()}\n'
            f'界面版本: v{GUI_VERSION}\n\n'
            '与命令行版 cdocgen 使用同一套解析代码,\n'
            '并对源文件编码和有问题的文件做了额外处理.\n'
            '流程图可以直接保存成 PNG 图片(不需要 Java, 不需要联网);\n'
            '也可以输出 Word 文档, 流程图是可编辑的 Visio 对象(需要安装 Visio).'
        )
        ttk.Label(win, text=text, justify='left', style='TLabel').pack(
            anchor='w', padx=s(18), pady=(s(16), s(8)))
        bar = ttk.Frame(win, style='App.TFrame')
        bar.pack(fill='x', padx=s(18), pady=(0, s(14)))

        def do_check():
            win.destroy()
            self.on_check_update()

        self._button(bar, '检查更新', do_check).pack(side='left')
        self._button(bar, '关闭', win.destroy, accent=True).pack(side='right')
        win.grab_set()
        win.focus_set()

    def _startup_update_check(self):
        if getattr(self, '_closing', False) or self._update_busy:
            return
        if not app_update.manifest_url():
            return
        today = time.strftime('%Y-%m-%d')
        if self.settings.get('update_check_date') == today:
            return
        self._begin_update_check(silent=True)

    def on_check_update(self):
        if self._update_busy:
            return
        if self.busy or self._scanning:
            messagebox.showinfo('请稍候', '正在生成或扫描, 请等当前任务结束后再检查更新.', parent=self.root)
            return
        if not app_update.manifest_url():
            messagebox.showinfo('尚未配置更新地址',
                                '还没有配置更新地址, 暂时不能检查更新.',
                                parent=self.root)
            return
        self._begin_update_check(silent=False)

    def _begin_update_check(self, silent):
        self._update_busy = True
        self._update_silent = silent
        if not silent:
            self.set_status('正在检查更新…', 'busy')
        q = self.q

        def work():
            try:
                manifest = app_update.fetch_manifest()
                q.put(('update_manifest', (manifest, silent)))
            except app_update.UpdateError as e:
                q.put(('update_fail', (str(e), silent)))
            except Exception as e:
                q.put(('update_fail', ('检查更新失败: %s' % e, silent)))

        threading.Thread(target=work, daemon=True).start()

    def _mark_update_checked(self):
        self.settings['update_check_date'] = time.strftime('%Y-%m-%d')
        self._save_settings()

    def _on_update_fail(self, payload):
        reason, silent = payload
        self._update_busy = False
        if silent:
            self.append_log('启动时检查更新未完成: %s' % reason, 'warn')
            return
        self.set_status('检查更新失败', 'warn')
        self.append_log('检查更新失败: %s' % reason, 'err')
        messagebox.showwarning('检查更新失败', reason, parent=self.root)

    def _on_update_manifest(self, payload):
        manifest, silent = payload
        self._update_busy = False
        self._mark_update_checked()
        try:
            newer = app_update.is_newer(manifest['version'], GUI_VERSION)
        except app_update.UpdateError as e:
            self._on_update_fail((str(e), silent))
            return
        if not newer:
            if not silent:
                self.set_status('已是最新版本', 'ok')
                messagebox.showinfo('检查更新',
                                    '当前已是最新版本 v%s。' % GUI_VERSION,
                                    parent=self.root)
            return
        notes = manifest.get('notes') or '没有提供更新说明'
        if not messagebox.askyesno(
                '发现新版本',
                '发现新版本 v%s（当前 v%s）。\n\n%s\n\n是否现在下载并更新？'
                % (manifest['version'], GUI_VERSION, notes),
                parent=self.root):
            self.append_log('已取消更新到 v%s' % manifest['version'])
            if not silent:
                self.set_status('已取消更新', 'normal')
            return
        if self.busy or self._scanning:
            messagebox.showinfo('请稍候', '正在生成或扫描, 请等当前任务结束后再更新.', parent=self.root)
            return
        self._start_update_download(manifest)

    def _start_update_download(self, manifest):
        if not is_frozen():
            messagebox.showinfo(
                '源码运行不能自动替换',
                '当前是从源码运行, 不能自动替换程序。\n请使用打包后的 cdocgen-gui.exe 更新。',
                parent=self.root)
            return
        exe_path = sys.executable
        if not app_update.dir_writable(os.path.dirname(exe_path)):
            messagebox.showwarning(
                '无法更新',
                '程序所在目录不能写入。\n请把 cdocgen-gui.exe 放到有写权限的目录后再更新。',
                parent=self.root)
            return
        self._update_busy = True
        self.set_status('正在下载新版本…', 'busy')
        dest = app_update.downloaded_exe_path()
        q = self.q

        def progress(got, total):
            q.put(('update_prog', (got, total)))

        def work():
            try:
                app_update.download_update(manifest, dest, progress=progress)
                q.put(('update_ready', (manifest, dest, exe_path)))
            except app_update.UpdateError as e:
                q.put(('update_fail', (str(e), False)))
            except Exception as e:
                q.put(('update_fail', ('下载更新失败: %s' % e, False)))

        threading.Thread(target=work, daemon=True).start()

    def _on_update_prog(self, payload):
        got, total = payload
        if total:
            self.set_status('正在下载新版本 (%d%%)' % int(got * 100 / total), 'busy')

    def _on_update_ready(self, payload):
        manifest, dest, exe_path = payload
        self._update_busy = False
        if self.busy or self._scanning:
            messagebox.showinfo('请稍候', '正在生成或扫描, 请等当前任务结束后再更新.', parent=self.root)
            return
        try:
            app_update.launch_replace(os.getpid(), exe_path, dest)
        except app_update.UpdateError as e:
            self._on_update_fail((str(e), False))
            return
        self.append_log('已下载 v%s, 即将退出并替换程序' % manifest['version'])
        self._closing = True
        self._scan_cancel = True
        self._save_settings()
        self._disable_file_drop()
        self.root.destroy()

    def on_close(self):
        if self.busy:
            if not messagebox.askyesno(
                    '正在生成', '文档正在生成中, 现在退出会中断生成.\n\n确定要退出吗?',
                    parent=self.root):
                return
        elif self._scanning:
            if not messagebox.askyesno(
                    '正在扫描', '正在扫描代码目录, 现在退出会中断扫描.\n\n确定要退出吗?',
                    parent=self.root):
                return
        self._closing = True
        self._scan_cancel = True
        if self._theme_poll_id is not None:
            try:
                self.root.after_cancel(self._theme_poll_id)
            except (tk.TclError, ValueError):
                pass
            self._theme_poll_id = None
        self._save_settings()
        self._disable_file_drop()
        self.root.destroy()


def main(argv=None):
    app_update.cleanup_old_exe()
    enable_dpi_awareness()
    root = tk.Tk()
    # 先隐藏窗口再建界面与测算尺寸, 避免启动瞬间闪出空白小框
    root.withdraw()
    try:
        root.attributes('-alpha', 0.0)
    except tk.TclError:
        pass
    root.title(f'cdocgen 文档生成工具 v{core_version()}')

    try:
        root.iconbitmap(os.path.join(resource_dir(), 'cdocgen.ico'))
    except tk.TclError:
        pass

    CDocGenGUI(root, sys.argv[1:] if argv is None else argv, show_on_start=True)
    root.mainloop()


if __name__ == "__main__":
    main()
