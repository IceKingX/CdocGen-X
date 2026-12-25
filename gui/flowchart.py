#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# flowchart.py
#
#   把流程图直接画成 PNG 图片: 不依赖 PlantUML, 不需要 Java, 不需要联网
#
#   cdocgen 为每个函数生成的流程图是一段 PlantUML 文本(活动图的新语法), 用到的
#   关键字很有限: start / stop / :动作; / if ... then / elseif / else / endif /
#   while / endwhile / repeat / repeat while / break. 这个模块不调用 PlantUML,
#   而是自己完成三步:
#     1. parse_puml()  把文本解析成结构树(顺序块 / 条件分支 / 循环 / 终止)
#     2. _Layout       自底向上排版, 算出每一块的宽高以及入口、出口的位置
#     3. render()      用 pillow 画出来: 先按 4 倍大小绘制, 再缩小, 边缘没有锯齿
#
#   画法是常规的框图: 圆点表示开始/结束, 矩形表示处理, 菱形表示判断, 箭线表示流向.
#   判断框沿主流程线自上而下排成阶梯: 条件成立向右进入这个支路的内容, 不成立继续向下判断;
#   "否则"的内容在主流程线上; 各支路在底部汇合. 所以图是竖着长的, 从上往下读,
#   switch 里再套 switch 的函数也不会变成一张很宽的图. 循环的回线画在左侧, 出口画在右侧.
#   图片是 8 位灰度的 PNG, 只靠形状和深浅区分各种元素, 不依赖颜色.
#   文本里遇到这里不认识的写法时, 原样画成一个处理框, 保证内容不会丢.
#
#   依赖 pillow(pip install pillow). 字体取系统自带的中文字体(微软雅黑/黑体/宋体),
#   都找不到时退回 pillow 自带的默认字体: 不报错, 但显示不了中文.
# -----------------------------------------------------------------------------

import functools
import io
import os
import re

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:     # 没装 pillow: 仍然可以 import 本模块, 画图时再报错
    Image = ImageDraw = ImageFont = None

SUPERSAMPLE = 4       # 绘制时的放大倍数(图太大时自动降为 2 或 1, 见 WORK_PIXELS)
SCALES = (1, 2)       # 输出图片可以是逻辑尺寸的几倍: 1 倍紧凑, 2 倍清楚(缩放、打印、插入 Word)
OUTPUT_SCALE = 1      # 默认的输出倍数: 与原来 PlantUML 渲染出来的大小相当
MAX_JOIN = 48         # 拼接被折行的语句时最多拼多少行
ACT_MAX_LINES = 60    # 一个处理框最多显示多少行, 超出部分不显示, 末行用省略号提示
COND_MAX_LINES = 8    # 一个判断框最多显示多少行(没有注释的判断条件是原始表达式, 可能很长)
WORK_PIXELS = 160 * 1024 * 1024   # 绘制时的中间图最多多少像素(每个像素占 1 字节内存), 超过就降低放大倍数
MAX_SIDE = 16384      # 输出图片单边最多多少像素: 再大的图片很多看图软件显示不了
MAX_PIXELS = 64 * 1024 * 1024     # 输出图片最多多少像素, 同上

# 颜色都是灰度值(0 黑 ~ 255 白): 图片按 8 位灰度保存, 体积只有彩色的一半, 黑白打印也看得清.
# 所以各种形状只靠形状和深浅来区分, 不用颜色
INK = 0              # 线条和文字
FILL = 242           # 处理框、判断框的底色
TAG_FILL = 214       # "跳出循环"标记的底色: 比处理框深一档
PAPER = 255          # 背景

BREAK_TEXT = '跳出循环'
START_TEXT, STOP_TEXT = '开始', '结束'    # 开始/结束画成圆角框时(terminators)框里的文字


class FlowchartError(Exception):
    """流程图画不出来, 信息可以直接展示给用户"""


# -----------------------------------------------------------------------------
#   结构树
# -----------------------------------------------------------------------------
class Seq:
    """顺序执行的一串元素"""
    def __init__(self, items=None):
        self.items = items or []


class Act:
    """处理框"""
    def __init__(self, text):
        self.text = text


class Start:
    pass


class Stop:
    """结束: 流程到这里终止, 没有出口"""


class Break:
    """跳出循环: 标出"跳出循环"并连线到所在循环之后的下一步"""


class Branch:
    """条件分支的一个支路. is_else 为真的是最后一个支路(否则), 它没有自己的判断框"""
    def __init__(self, cond='', label='', body=None, is_else=False):
        self.cond, self.label, self.is_else = cond, label, is_else
        self.body = body or Seq()


class If:
    """条件分支. 两个以上支路相当于 switch: 各支路的判断框沿主流程线自上而下排成阶梯"""
    def __init__(self):
        self.branches = []


class Loop:
    """循环. kind 为 'while'(先判断) 或 'repeat'(先执行一次)"""
    def __init__(self, kind):
        self.kind = kind
        self.cond, self.entry, self.exit = '', 'Y', 'N'
        self.body = Seq()


# -----------------------------------------------------------------------------
#   第一步: 把 PlantUML 文本解析成结构树
# -----------------------------------------------------------------------------
_RE_IF = re.compile(r'^if\s*\((.*)\)\s*then\s*(?:\((.*)\))?\s*$', re.S)
_RE_ELSEIF = re.compile(r'^elseif\s*\((.*)\)\s*then\s*(?:\((.*)\))?\s*$', re.S)
_RE_ELSE = re.compile(r'^else\s*(?:\((.*)\))?\s*$', re.S)
_RE_WHILE = re.compile(r'^while\s*\((.*)\)\s*(?:then|is)\s*(?:\((.*)\))?\s*$', re.S)
_RE_ENDWHILE = re.compile(r'^endwhile\b\s*(?:\((.*)\))?\s*$', re.S)
_RE_REPEAT_WHILE = re.compile(r'^repeat\s+while\s*\((.*)\)\s*(?:\((.*)\))?\s*$', re.S)
_RE_ALIAS = re.compile(r'^:@\s*(.*?)\s*@;\s*$', re.S)
_RE_KEYWORD = re.compile(r'^(start|stop|end\b|if\b|elseif\b|else\b|endif\b|while\b|endwhile\b'
                         r'|repeat\b|break\b|detach\b|kill\b|title\b|note\b)')
_RE_DIRECTIVE = re.compile(r'^(skinparam|scale\b|!|hide\b|show\b|footer\b|header\b'
                           r'|caption\b|legend\b|mainframe\b)')


def _statements(text):
    """整理成一条条语句: 去掉围栏、@startuml/@enduml、注释(note)和皮肤设置, 拼接被折行的语句

    cdocgen 生成的文本里有两种语句会跨行:
      - 处理框的文字可以有多行, 以 ':' 开头, 以 ';' 结束
      - switch 的某个 case 带多个标签时, 条件里会换行("标签甲 or 标签乙"),
        "then (Y)" 被挤到了下一行
    """
    raw = []
    for line in text.splitlines():
        s = line.strip()
        if (not s or s.startswith('```') or s.startswith('@start') or s.startswith('@enduml')
                or _RE_DIRECTIVE.match(s)):
            continue
        raw.append(s)

    def complete(s):
        """这条语句本身是否已经完整"""
        if s.startswith(':'):
            return s.endswith(';')
        pat = {'if': _RE_IF, 'elseif': _RE_ELSEIF, 'while': _RE_WHILE,
               'repeat': _RE_REPEAT_WHILE}.get(s.split('(', 1)[0].strip())
        return pat is None or pat.match(s) is not None

    out, i, in_note = [], 0, False
    while i < len(raw):
        s = raw[i]
        i += 1
        if in_note:
            in_note = s != 'end note'
            continue
        if s.startswith('note'):
            in_note = ':' not in s     # 单行的 "note right: 文字" 到此为止, 多行的到 end note 为止
            continue
        if s.startswith(':') or _RE_KEYWORD.match(s):
            # 不完整的语句: 把后面的行拼上来, 直到完整, 或者遇到下一条语句
            for _ in range(MAX_JOIN):
                nxt = raw[i] if i < len(raw) else None
                if complete(s) or nxt is None or _RE_KEYWORD.match(nxt) or nxt.startswith(':'):
                    break
                s += ('\n' if s.startswith(':') else ' ') + nxt
                i += 1
        out.append(s)
    return out


def parse_puml(text):
    """把流程图的 PlantUML 文本解析成结构树, 返回 (标题, 顺序块)

    括号不配对之类的残缺文本也能解析: 打开后没有关闭的分支和循环在结尾自动关闭,
    多出来的 else/endif/endwhile 直接忽略, 所以不会抛异常.
    """
    title, root = None, Seq()
    stack, ctrl = [root], []     # stack: 正在填写的顺序块; ctrl: 打开着的 ('if'|'loop', 节点)
    for s in _statements(text):
        m = _RE_IF.match(s)
        if m:
            node = If()
            node.branches.append(Branch(m.group(1).strip(), m.group(2) or 'Y'))
            stack[-1].items.append(node)
            ctrl.append(('if', node))
            stack.append(node.branches[-1].body)
            continue
        m = _RE_ELSEIF.match(s)
        if m:
            if ctrl and ctrl[-1][0] == 'if' and not ctrl[-1][1].branches[-1].is_else:
                stack.pop()
                node = ctrl[-1][1]
            else:                                   # 前面没有 if: 当成一个新的 if
                node = If()
                stack[-1].items.append(node)
                ctrl.append(('if', node))
            node.branches.append(Branch(m.group(1).strip(), m.group(2) or 'Y'))
            stack.append(node.branches[-1].body)
            continue
        m = _RE_ELSE.match(s)
        if m:
            if ctrl and ctrl[-1][0] == 'if' and not ctrl[-1][1].branches[-1].is_else:
                stack.pop()
                node = ctrl[-1][1]
                node.branches.append(Branch(label=(m.group(1) or 'N').strip(), is_else=True))
                stack.append(node.branches[-1].body)
            continue
        if s == 'endif':
            if ctrl and ctrl[-1][0] == 'if':
                stack.pop()
                ctrl.pop()
            continue
        m = _RE_WHILE.match(s)
        if m:
            node = Loop('while')
            node.cond, node.entry = m.group(1).strip(), m.group(2) or 'Y'
            stack[-1].items.append(node)
            ctrl.append(('loop', node))
            stack.append(node.body)
            continue
        m = _RE_ENDWHILE.match(s)
        if m:
            if ctrl and ctrl[-1][0] == 'loop':
                stack.pop()
                ctrl.pop()[1].exit = m.group(1) or 'N'
            continue
        if s == 'repeat':
            node = Loop('repeat')
            stack[-1].items.append(node)
            ctrl.append(('loop', node))
            stack.append(node.body)
            continue
        m = _RE_REPEAT_WHILE.match(s)
        if m:
            if ctrl and ctrl[-1][0] == 'loop':
                stack.pop()
                node = ctrl.pop()[1]
                node.cond, node.exit = m.group(1).strip(), m.group(2) or 'N'
            continue
        if s == 'start':
            stack[-1].items.append(Start())
            continue
        if s == 'stop' or s == 'detach' or s == 'kill':
            stack[-1].items.append(Stop())
            continue
        if s == 'end':                 # 没有打开的分支/循环时, end 相当于 stop
            if ctrl:
                stack.pop()
                ctrl.pop()
            else:
                stack[-1].items.append(Stop())
            continue
        if s == 'break':
            stack[-1].items.append(Break())
            continue
        if s.startswith('title'):
            title = s[5:].strip()
            continue
        m = _RE_ALIAS.match(s)
        if m:                          # ":@文字@;" 带别名的处理框, 显示的文字是一样的
            stack[-1].items.append(Act(m.group(1)))
            continue
        if s.startswith(':'):
            # 结尾的所有分号去掉; 续行行首常带着注释里的 "*"
            lines = [re.sub(r'^\*[ \t]+', '', ln.strip()) for ln in s.rstrip(';').split('\n')]
            stack[-1].items.append(Act('\n'.join(lines).strip()[1:].strip()))
            continue
        stack[-1].items.append(Act(s))  # 不认识的写法: 原样画出来, 不丢内容
    return title, root


# -----------------------------------------------------------------------------
#   第二步: 排版
#
#   每个元素排好后用一个 _Block 表示, 坐标以左上角为原点:
#     w, h   宽高
#     ex     主流程线的 x 坐标, 入口在 (ex, 0)
#     out    出口的 y 坐标; None 表示流程到此终止, 没有出口
#     prims  绘图指令, 坐标都是这个块内部的相对坐标
#     brks   块内每个"跳出循环"标签的出口点 ((x, y_bottom), ...), 由所在循环连到循环后的下一步
#   自底向上: 先排好里面的元素, 再根据它们的宽高决定外面的位置.
# -----------------------------------------------------------------------------
class _Block:
    __slots__ = ('w', 'h', 'ex', 'out', 'prims', 'brks')

    def __init__(self, w, h, ex, out, prims, brks=()):
        self.w, self.h, self.ex, self.out, self.prims, self.brks = w, h, ex, out, prims, brks


# 绘图指令. 除 path 外, 前两个参数都是坐标点, 平移时统一处理:
#   ('path', [(x, y), ...], 是否带箭头)
#   ('text', x, y, [行...], 'node'|'label'|'title'|'bold', 锚点)
#   ('rrect', x, y, 宽, 高[, 'start'])   处理框; 第 6 项是 'start' 时表示开始/结束框(terminators 模式)
#   ('diamond', cx, cy, 宽, 高)    ('dot', cx, cy, 半径)      ('ring', cx, cy, 半径)


def _shift(prims, dx, dy):
    out = []
    for p in prims:
        if p[0] == 'path':
            out.append(('path', [(x + dx, y + dy) for x, y in p[1]], p[2]))
        else:
            out.append((p[0], p[1] + dx, p[2] + dy) + p[3:])
    return out


def _break_route(bx, by, blane, join_y, target_x):
    """跳出循环的走线: 从标签底边 (bx, by) 向右进 break 通道 blane(在循环里所有框和出口通道的外侧),
    直下到循环的出口线 join_y, 再向左汇入主流程线上的 (target_x, join_y). 通道在所有框的外面, 途中
    不会穿过任何框; 与旁边的连线(兄弟支路的汇合线、循环的回线)相交在流程图里是正常的.
    """
    return [(bx, by), (blane, by), (blane, join_y), (target_x, join_y)]


def _vertical_blocked(prims, x, y0, y1, pad):
    """竖线 (x, y0)-(x, y1) 是否扫过某个处理框或判断框.

    pad 是线左右的余量. 底边不高于 y0 的框不算(那是自己的出口框).
    判断框按外接矩形算, 偏保守: 只擦到菱形尖角外的矩形时仍视为挡住, 不会穿框.
    """
    lo, hi = (y0, y1) if y0 <= y1 else (y1, y0)
    for p in prims:
        if p[0] == 'rrect':
            left, top, right, bottom = p[1], p[2], p[1] + p[3], p[2] + p[4]
        elif p[0] == 'diamond':
            left = p[1] - p[3] / 2
            top = p[2] - p[4] / 2
            right = p[1] + p[3] / 2
            bottom = p[2] + p[4] / 2
        else:
            continue
        if bottom <= lo or top >= hi:
            continue
        if left - pad < x < right + pad:
            return True
    return False


def _text_w(font, lines):
    return max(font.getlength(line) for line in lines) if lines else 0.0


def _wrap(font, text, max_w):
    """按宽度折行, 返回行列表. 英文在空格处断开, 中文等没有空格的逐字断开"""
    out = []
    for para in text.split('\n'):
        para = para.strip()
        if not para:
            out.append('')
            continue
        if font.getlength(para) <= max_w:
            out.append(para)
            continue
        cur, space = '', -1
        for ch in para:
            if font.getlength(cur + ch) > max_w and cur:
                if space > len(cur) // 2:         # 这一行里靠后的空格处断开, 英文单词不被拆散
                    out.append(cur[:space].rstrip())
                    cur = cur[space + 1:] + ch
                else:
                    out.append(cur)
                    cur = ch
                space = -1
            else:
                cur += ch
            if ch == ' ':
                space = len(cur)
        if cur.strip():
            out.append(cur.rstrip())
    return out


class _Layout:
    """尺寸参数和排版过程. 所有长度都是逻辑像素乘以放大倍数"""

    def __init__(self, s, terminators=False):
        self.s = s
        # terminators: 开始和结束画成写有"开始""结束"的圆角框(给 Visio 用); 否则是小圆点和圆环
        self.terminators = terminators
        self.node, self.label, self.title, self.bold = (
            _font('node', 14 * s), _font('label', 12 * s), _font('title', 15 * s),
            _font('bold', 12 * s))
        self.line_h = int(20 * s)            # 行高
        self.pad = 12 * s                    # 框内左右留白
        self.pad_v = 8 * s                   # 框内上下留白
        self.gap = 26 * s                    # 前后两个元素之间箭线的长度
        self.gap_y = 28 * s                  # 判断框到分支内容、循环体之间的距离(旁边要放 Y/N)
        self.col_gap = 40 * s                # 左右并排的两个元素之间的距离
        self.min_turn = 24 * s               # 箭线拐弯之前最短的横段(要放得下箭头和 Y/N 标注)
        self.lane = 26 * s                   # 循环的回线和出口离循环体的距离
        self.radius = 8 * s                  # 起止圆点的半径
        self.min_w = 70 * s                  # 处理框最小宽度
        self.act_max_w = 300 * s             # 处理框文字的最大宽度, 超出折行
        self.cond_max_w = 200 * s            # 判断框文字的最大宽度, 超出折行
        self.diamond_w, self.diamond_h = 100 * s, 50 * s     # 判断框最小宽高
        self.lw = max(1, round(1.25 * s))    # 线宽
        self.arrow = 10 * s                  # 箭头长度
        self.arrow_half = 4.5 * s            # 箭头半宽
        self.margin = 14 * s                 # 图片四周的留白

    def _vlabel(self, prims, x, y, text):
        """竖直向下的线旁边的标注(Y/N): 写在线段起点(框的底边)的右下方, 离开一点, 不贴着菱形的边"""
        if text:
            prims.append(('text', x + 7 * self.s, y + 3 * self.s, [text], 'label', 'la'))

    def _hlabel(self, prims, x, y, text, anchor='ms'):
        """水平向右的线旁边的标注(Y/N): 写在线段的上方"""
        if text:
            prims.append(('text', x, y - 2 * self.s, [text], 'label', anchor))

    # ---- 各类元素 ----
    def build(self, node):
        return _BUILDERS[type(node)](self, node)

    def build_seq(self, items):
        blocks = [b for b in (self.build(n) for n in items) if b.h > 0]
        if not blocks:
            return _Block(0, 0, 0, 0, [])
        ex = max(b.ex for b in blocks)                       # 主流程线: 离各元素左边缘最远
        w = ex + max(b.w - b.ex for b in blocks)
        prims, brks, y, prev_out = [], [], 0.0, None
        for b in blocks:
            dy = y
            if prev_out is not None and dy > prev_out:       # 上一个元素有出口: 画箭线接到本元素的入口
                prims.append(('path', [(ex, prev_out), (ex, dy)], True))
            prims.extend(_shift(b.prims, ex - b.ex, dy))
            if b.brks:
                brks.extend((bx + ex - b.ex, by + dy) for bx, by in b.brks)
            prev_out = None if b.out is None else dy + b.out
            y = dy + b.h + self.gap
        return _Block(w, y - self.gap, ex, prev_out, prims, brks=tuple(brks))

    def build_act(self, node):
        lines = []
        for para in node.text.split('\n'):
            lines.extend(_wrap(self.node, para, self.act_max_w) or [''])
        if len(lines) > ACT_MAX_LINES:       # 异常长的文字: 不让一个框占满整张图
            lines = lines[:ACT_MAX_LINES] + ['…']
        w = max(self.min_w, _text_w(self.node, lines) + 2 * self.pad)
        h = len(lines) * self.line_h + 2 * self.pad_v
        return _Block(w, h, w / 2, h, [('rrect', 0, 0, w, h),
                                       ('text', w / 2, h / 2, lines, 'node', 'mm')])

    def _terminator(self, text):
        """写有文字的圆角框(开始/结束). 高度固定为一行文字, 宽度随文字"""
        lines = [text]
        w = max(self.min_w, _text_w(self.node, lines) + 2 * self.pad)
        h = self.line_h + 2 * self.pad_v
        return _Block(w, h, w / 2, h, [('rrect', 0, 0, w, h, 'start'),
                                       ('text', w / 2, h / 2, lines, 'node', 'mm')])

    def build_start(self, node):
        if self.terminators:
            return self._terminator(START_TEXT)
        r = self.radius
        return _Block(2 * r, 2 * r, r, 2 * r, [('dot', r, r, r)])

    def build_stop(self, node):
        if self.terminators:
            return self._terminator(STOP_TEXT)
        r = self.radius
        return _Block(2 * r, 2 * r, r, None, [('ring', r, r, r)])

    def build_break(self, node):
        w, h = self.bold.getlength(BREAK_TEXT) + 2 * self.pad, self.line_h
        return _Block(w, h, w / 2, None, [('tag', 0, 0, w, h),
                                          ('text', w / 2, h / 2, [BREAK_TEXT], 'bold', 'mm')],
                      brks=((w / 2, h),))

    def _diamond(self, cond):
        """判断框里的文字(行列表)和菱形的宽高"""
        lines = _wrap(self.node, cond, self.cond_max_w) or ['']
        if len(lines) > COND_MAX_LINES:     # 很长的条件(没有注释时是原始表达式): 菱形不能占半张图
            lines = lines[:COND_MAX_LINES] + ['…']
        cw, ch = _text_w(self.node, lines), len(lines) * self.line_h
        # 文字矩形的四个角要落在菱形里面: 宽/菱宽 + 高/菱高 <= 1
        return lines, max(self.diamond_w, cw * 2 + 8 * self.s), max(self.diamond_h, ch * 2.2)

    def build_if(self, node):
        """条件分支(阶梯式): 各判断框沿主流程线自上而下排列. 条件成立时向右进入这个支路的内容,
        不成立则继续向下判断下一个条件; "否则"的内容在主流程线上; 所有支路在底部汇合.

        图的宽度只取决于嵌套的层数和最宽的那个支路, 高度随着内容增长: 所以图是从上往下读的
        """
        branches = list(node.branches)
        if not any(br.is_else for br in branches):
            branches.append(Branch(label='N', is_else=True))    # 没有 else: 主流程线穿过所有判断框
        blocks = [self.build_seq(br.body.items) for br in branches]
        conds = [None if br.is_else else self._diamond(br.cond) for br in branches]
        last = len(branches) - 1                 # "否则"支路
        eb = blocks[last]
        half = [c[1] / 2 for c in conds if c]

        # 主流程线: 左边放得下最宽的判断框和"否则"的内容
        X = max(half + [eb.ex])
        # 条件成立的各支路内容排在判断框的右下方, 左边缘尽量贴近主流程线(嵌套一层不用往右挪太远),
        # 有两个限制: 不能压到判断框的右下边; 从判断框右顶点引出的横线要放得下箭头和标注.
        # 再往右留一条通道(rail), 各支路从那里汇合回主流程线, 所以通道要在"否则"的内容的右边
        col = X
        for c, b in zip(conds[:last], blocks[:last]):
            w, h = c[1], c[2]
            col = max(col, X + w / 2 * max(0, 1 - self.gap_y / (h / 2)) + self.col_gap / 2,
                      X + w / 2 + self.min_turn - b.ex)
        if last and blocks[last - 1].h > 0:
            # 最后一个判断框下面写的是"否则"的标注(default 或者自己起的文字), 可能比较宽, 旁边的内容要让开
            col = max(col, X + 13 * self.s + self.label.getlength(branches[last].label))
        rail = max([col + max([b.w for b in blocks[:last]] or [0]), X + eb.w - eb.ex]) + self.lane

        prims = [('path', [(X, 0), (X, self.gap)], True)]
        d_top, bottom, joins, brks = self.gap, self.gap, [], []    # d_top: 当前判断框的上顶点; joins: 各支路汇合线的起点
        for i in range(last):
            lines, dw, dh = conds[i]
            b, b_bot, d_bot = blocks[i], d_top + dh, d_top + dh    # b_bot: 这个支路的底; d_bot: 判断框的下顶点
            yc = (d_top + d_bot) / 2
            prims.append(('diamond', X, yc, dw, dh))
            prims.append(('text', X, yc, lines, 'node', 'mm'))
            # 条件不成立: 向下进入下一个判断框, 或者进入"否则"的内容
            self._vlabel(prims, X, d_bot, 'N' if i < last - 1 else branches[last].label)
            b_top = yc + self.gap_y
            if b.h > 0:
                # 条件成立: 向右, 再向下进入这个支路
                bx = col + b.ex
                prims.append(('path', [(X + dw / 2, yc), (bx, yc), (bx, b_top)], True))
                self._hlabel(prims, (X + dw / 2 + bx) / 2, yc, branches[i].label)
                prims.extend(_shift(b.prims, col, b_top))
                if b.brks:
                    brks.extend((x + col, y + b_top) for x, y in b.brks)
                b_bot = b_top + b.h
                if b.out is not None:             # 有出口: 向下离开这个支路, 从右侧通道汇入
                    joins.append([(bx, b_bot), (bx, b_bot + self.gap / 2)])
                    b_bot += self.gap / 2
            else:
                # 空的支路: 条件成立时沿一条横线走到右侧通道(汇合线的起点就是判断框的右顶点)
                self._hlabel(prims, X + dw / 2 + 4 * self.s, yc, branches[i].label, 'ls')
                joins.append([(X + dw / 2, yc)])
            bottom = max(bottom, b_bot)
            if i < last - 1:
                prims.append(('path', [(X, d_bot), (X, bottom + self.gap)], True))
            d_top = bottom + self.gap

        # 条件折成很多行的判断框很高, 下顶点可能比各支路的内容还低: 后面的内容要从下顶点以下开始,
        # 不然"否则"的框会压在菱形的下尖上, 它的入口线方向朝上, 还会和主线重叠
        bottom = max(bottom, d_bot)
        if eb.h > 0:                               # "否则"的内容在主流程线上
            e_top = bottom + self.gap_y
            prims.append(('path', [(X, d_bot), (X, e_top)], True))
            prims.extend(_shift(eb.prims, X - eb.ex, e_top))
            if eb.brks:
                brks.extend((x + X - eb.ex, y + e_top) for x, y in eb.brks)
            e_bot = e_top + eb.h
            if eb.out is not None:
                joins.append([(X, e_bot)])
        else:
            e_bot = bottom                         # 没有"否则"的内容: 主流程线直接向下走到汇合线
            joins.append([(X, d_bot)])
        bottom = max(bottom, e_bot)
        if not joins:                             # 所有支路到此终止, 没有汇合线
            return _Block(rail, bottom, X, None, prims, brks=tuple(brks))

        y_m = bottom + self.gap_y                 # 汇合线
        # then 支路汇合: 出口正下方没有框时直下再左回主线; 会穿过下面的 elseif / 伸过来的
        # else 框时才拐到右侧通道 rail(原先一律拐 rail, 简单 if/else 也会多一道无谓的右折)
        for pts in joins:
            if pts[0][0] != X:
                x_exit, y0 = pts[0][0], pts[-1][1]
                if _vertical_blocked(prims, x_exit, y0, y_m, self.lw):
                    pts = pts + [(rail, y0), (rail, y_m), (X, y_m)]
                else:
                    pts = [pts[0], (x_exit, y_m), (X, y_m)]
                prims.append(('path', pts, False))
            else:
                prims.append(('path', pts + [(X, y_m)], False))
        return _Block(rail, y_m, X, y_m, prims, brks=tuple(brks))

    def build_loop(self, node):
        repeat = node.kind == 'repeat'
        body = self.build_seq(node.body.items)
        lines, dw, dh = self._diamond(node.cond)
        half = max(body.ex, body.w - body.ex, dw / 2)
        # 循环体里有"跳出循环"时右边多留一条通道(blane): break 的线从标签向右, 绕到出口通道的外侧,
        # 到出口线以下再汇入主流程线, 途中不穿过循环体里的框
        X = half + self.lane * (2 if body.brks else 1)     # 左右各留一条通道: 回线、出口(+break 通道)
        blane = X + half + self.lane * 2 if body.brks else 0
        prims = []
        if repeat:
            jy = self.gap / 2                  # 入口与回线的汇合点
            top = self.gap
            prims.append(('path', [(X, 0), (X, top)], body.h > 0))
            prims.append(('dot', X, jy, self.lw * 2))
            prims.extend(_shift(body.prims, X - body.ex, top))
            d_top = top + body.h + self.gap_y
            if body.out is not None:           # 循环体走完: 判断是否再来一次
                prims.append(('path', [(X, top + body.out), (X, d_top)], True))
            yc = d_top + dh / 2
            prims.append(('diamond', X, yc, dw, dh))
            prims.append(('text', X, yc, lines, 'node', 'mm'))
            # 条件成立: 从左侧绕回循环的开头
            lane = X - half - self.lane
            prims.append(('path', [(X - dw / 2, yc), (lane, yc), (lane, jy), (X - self.lw * 2.5, jy)],
                          False))
            if node.entry:
                prims.append(('text', X - dw / 2 - 4 * self.s, yc - 2 * self.s,
                              [node.entry], 'label', 'rs'))
            # 条件不成立: 向下离开循环
            out = d_top + dh + self.gap_y
            prims.append(('path', [(X, d_top + dh), (X, out)], True))
            self._vlabel(prims, X, d_top + dh, node.exit)
            # "跳出循环"的线: 汇到循环的出口线上(和条件不成立的出口合在一起, 再流向循环后的下一步)
            for bx, by in body.brks:
                prims.append(('path', _break_route(bx + X - body.ex, by + top, blane, out, X), False))
            return _Block(2 * X, out, X, out, prims)

        yc = dh / 2
        prims.append(('diamond', X, yc, dw, dh))
        prims.append(('text', X, yc, lines, 'node', 'mm'))
        top = dh + self.gap_y
        prims.append(('path', [(X, dh), (X, top)], body.h > 0))     # 条件成立: 进入循环体
        self._vlabel(prims, X, dh, node.entry)
        prims.extend(_shift(body.prims, X - body.ex, top))
        y_b = top + body.h + self.gap_y           # 回线横线的高度
        if body.out is not None:                  # 循环体走完: 从左侧绕回判断框
            lane = X - half - self.lane
            prims.append(('path', [(X, top + body.out), (X, y_b), (lane, y_b), (lane, yc),
                                   (X - dw / 2, yc)], True))
        # 条件不成立: 从右侧绕出循环
        lane, out = X + half + self.lane, y_b + self.gap
        prims.append(('path', [(X + dw / 2, yc), (lane, yc), (lane, out), (X, out)], False))
        if node.exit:
            prims.append(('text', X + dw / 2 + 4 * self.s, yc - 2 * self.s, [node.exit],
                          'label', 'ls'))
        # "跳出循环"的线: 汇到循环的出口线上(和条件不成立的出口合在一起, 再流向循环后的下一步)
        for bx, by in body.brks:
            prims.append(('path', _break_route(bx + X - body.ex, by + top, blane, out, X), False))
        return _Block(2 * X, out, X, out, prims)


_BUILDERS = {Seq: lambda l, n: l.build_seq(n.items), Act: _Layout.build_act, Start: _Layout.build_start,
             Stop: _Layout.build_stop, Break: _Layout.build_break, If: _Layout.build_if,
             Loop: _Layout.build_loop}


# -----------------------------------------------------------------------------
#   第三步: 画图
# -----------------------------------------------------------------------------
_FONT_FILES = ('msyh.ttc', 'msyh.ttf', 'msyhbd.ttc', 'msyhbd.ttf',     # 微软雅黑
               'simhei.ttf', 'simsun.ttc', 'Deng.ttf', 'msjh.ttc')      # 黑体 宋体 等线 正黑
_BOLD_FILES = ('msyhbd.ttc', 'msyhbd.ttf', 'simhei.ttf')
_OTHER_FONTS = ('/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc',
                '/usr/share/fonts/truetype/wqy/wqy-microhei.ttc',
                '/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc',
                '/System/Library/Fonts/PingFang.ttc', '/System/Library/Fonts/STHeiti Medium.ttc')


def require_pillow():
    if Image is None:
        raise FlowchartError('当前环境没有安装绘图库 pillow, 无法把流程图画成图片.\n'
                             '请执行  pip install pillow  之后重试.')


@functools.lru_cache(maxsize=None)
def _find_fonts():
    """系统里的中文字体: 返回 (常规, 粗体), 找不到的为 None"""
    dirs = [os.path.join(os.environ.get('WINDIR') or r'C:\Windows', 'Fonts'),
            os.path.expanduser(r'~\Appdata\Local\Microsoft\Windows\Fonts'),
            os.path.expanduser('~/.local/share/fonts'), os.path.expanduser('~/.fonts')]
    regular = bold = None
    for d in dirs:
        for name in _FONT_FILES:
            path = os.path.join(d, name)
            if regular is None and os.path.isfile(path):
                regular = path
            if bold is None and name in _BOLD_FILES and os.path.isfile(path):
                bold = path
    for path in _OTHER_FONTS:                   # 非 Windows 系统上的常见中文字体
        if regular is None and os.path.isfile(path):
            regular = path
    return regular, bold


@functools.lru_cache(maxsize=32)
def _font(style, size):
    regular, bold = _find_fonts()
    path = (bold or regular) if style in ('title', 'bold') else regular
    if path:
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    try:
        return ImageFont.load_default(size=size)   # pillow 自带的字体: 没有中文
    except TypeError:
        return ImageFont.load_default()


def _draw_path(draw, pts, arrow, m):
    draw.line(pts, fill=INK, width=m.lw, joint='curve')
    if not arrow:
        return
    (x0, y0), (x1, y1) = pts[-2], pts[-1]
    dx, dy = x1 - x0, y1 - y0
    dist = (dx * dx + dy * dy) ** 0.5 or 1.0
    length = min(m.arrow, dist)                 # 很短的线段: 箭头跟着变短
    ux, uy = dx / dist, dy / dist
    bx, by = x1 - ux * length, y1 - uy * length
    px, py = -uy * m.arrow_half, ux * m.arrow_half
    draw.polygon([(x1, y1), (bx + px, by + py), (bx - px, by - py)], fill=INK)


def _draw_text(draw, x, y, lines, style, anchor, m):
    font = getattr(m, style)
    if len(lines) == 1:
        draw.text((x, y), lines[0], font=font, fill=INK, anchor=anchor)
        return
    total = len(lines) * m.line_h
    for i, line in enumerate(lines):
        draw.text((x, y - total / 2 + m.line_h * (i + 0.5)), line, font=font, fill=INK,
                  anchor=anchor[0] + 'm')


def _plan(w, h, scale):
    """图(逻辑尺寸 w x h)怎么画: 返回 (输出倍数, 绘制放大倍数)

    - 输出图片太大时(单边超过 MAX_SIDE 或总像素超过 MAX_PIXELS)不放大: 几百上千行的大函数,
      2 倍的图片有几亿像素, 很多看图软件显示不了.
    - 绘制时的中间图是逻辑尺寸乘以放大倍数, 太大时降低放大倍数, 免得占用几百 MB 以上的内存.
      放大倍数降到 1 时线条没有经过平滑, 略有锯齿.
    - 逻辑尺寸本身已超限时, 仍按 1 倍绘制, 最后由 _fit_output 再缩小到上限内.
    """
    while scale > 1 and (w * scale > MAX_SIDE or h * scale > MAX_SIDE
                         or w * h * scale * scale > MAX_PIXELS):
        scale //= 2
    ss = SUPERSAMPLE
    while ss > 1 and w * h * ss * ss > WORK_PIXELS:
        ss //= 2
    return scale, ss


def _fit_output(img):
    """把输出图压进 MAX_SIDE / MAX_PIXELS. 超大函数在 1 倍下仍可能超限, 必须再缩小."""
    w, h = img.width, img.height
    if w <= 0 or h <= 0:
        return img
    factor = 1.0
    if w > MAX_SIDE:
        factor = min(factor, MAX_SIDE / float(w))
    if h > MAX_SIDE:
        factor = min(factor, MAX_SIDE / float(h))
    pixels = float(w) * float(h)
    if pixels * factor * factor > MAX_PIXELS:
        factor = min(factor, (MAX_PIXELS / pixels) ** 0.5)
    if factor >= 0.999:
        return img
    nw = max(1, int(w * factor))
    nh = max(1, int(h * factor))
    return img.resize((nw, nh), Image.Resampling.LANCZOS)


def _seam_ends(prims):
    """找出"末端不画箭头"的线在 prims 里的编号, 返回一个集合.

    排版器把有些连线画成首尾相接的两段: 上一段带着箭头结束在下一个模块的顶上, 模块自己再从顶上画一条
    带箭头的线到它的第一个框(例如"如果"模块从顶上到判断框的入口线). 接缝处没有框, 两段又在同一条
    直线上, 看起来就是一条线上有两个箭头(2026-12-14 用户反馈过). 这种接缝处前一段的箭头不画,
    箭头只留在线真正的终点上. 汇合点(实心点、圆环)上的箭头不在此列.
    """
    paths = [(i, p) for i, p in enumerate(prims) if p[0] == 'path']
    starts = {}                      # 线的起点 -> 从这里出发、带箭头的线的折线
    for _i, p in paths:
        if p[2]:
            starts.setdefault(p[1][0], []).append(p[1])
    marks = {(p[1], p[2]) for p in prims if p[0] in ('dot', 'ring')}
    skip = set()
    for i, p in paths:
        if not p[2] or p[1][-1] in marks:
            continue
        (ax, ay), (bx, by) = p[1][-2], p[1][-1]
        for q in starts.get((bx, by), ()):
            if q is p[1]:
                continue
            (cx, cy), (dx, dy) = q[0], q[1]
            same_line = abs((bx - ax) * (dy - cy) - (by - ay) * (dx - cx)) < 1e-6
            if same_line and (bx - ax) * (dx - cx) + (by - ay) * (dy - cy) > 0:     # 共线且同向
                skip.add(i)
                break
    return skip


def render(puml, scale=OUTPUT_SCALE, info=None):
    """把一段流程图的 PlantUML 文本画成图片, 返回 pillow 的 Image 对象(8 位灰度).

    scale 为输出图片是逻辑尺寸的几倍: 1 倍紧凑, 2 倍清楚. 图片太大时实际不放大(见 _plan),
    传入 info(一个字典)时, 实际使用的倍数记在 info['scale'] 里.
    """
    require_pillow()
    scale = scale if scale in SCALES else OUTPUT_SCALE
    title, root = parse_puml(puml)
    if not root.items:
        root.items.append(Start())
    m = _Layout(SUPERSAMPLE)
    block = m.build_seq(root.items)
    # 排版出来的尺寸都是"逻辑像素 x 放大倍数", 除以放大倍数就是逻辑尺寸
    title_h = 26 * m.s if title else 0
    scale, ss = _plan((block.w + 2 * m.margin) / m.s, (block.h + title_h + 2 * m.margin) / m.s, scale)
    if ss != m.s:
        m = _Layout(ss)
        block = m.build_seq(root.items)
    title_h = int(title_h / SUPERSAMPLE * m.s)

    def whole(n):
        """取整到绘制倍数的整数倍: 这样 1 倍和 2 倍的图片尺寸正好相差一倍"""
        return max(1, -(-n // ss) * ss)

    w = whole(int(block.w + 2 * m.margin))
    h = whole(int(block.h + title_h + 2 * m.margin))
    img = Image.new('L', (max(w, 1), max(h, 1)), PAPER)
    draw = ImageDraw.Draw(img)
    prims = list(_shift(block.prims, m.margin, m.margin + title_h))
    no_arrow = _seam_ends(prims)
    for i, p in enumerate(prims):
        kind = p[0]
        if kind == 'path':
            _draw_path(draw, p[1], p[2] and i not in no_arrow, m)
        elif kind == 'text':
            _draw_text(draw, p[1], p[2], p[3], p[4], p[5], m)
        elif kind == 'diamond':
            cx, cy, hw, hh = p[1], p[2], p[3] / 2, p[4] / 2
            pts = [(cx, cy - hh), (cx + hw, cy), (cx, cy + hh), (cx - hw, cy)]
            draw.polygon(pts, fill=FILL)
            draw.line(pts + [pts[0]], fill=INK, width=m.lw, joint='curve')
        elif kind == 'rrect':
            draw.rounded_rectangle((p[1], p[2], p[1] + p[3], p[2] + p[4]), radius=m.radius * 0.8,
                                   fill=FILL, outline=INK, width=m.lw)
        elif kind == 'tag':
            draw.rounded_rectangle((p[1], p[2], p[1] + p[3], p[2] + p[4]), radius=p[4] / 2,
                                   fill=TAG_FILL, outline=INK, width=m.lw)
        elif kind == 'dot':
            r = p[3]
            draw.ellipse((p[1] - r, p[2] - r, p[1] + r, p[2] + r), fill=INK)
        elif kind == 'ring':
            cx, cy, r = p[1], p[2], p[3]
            draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=INK)
            g = max(m.lw, r * 0.3)
            draw.ellipse((cx - r + g, cy - r + g, cx + r - g, cy + r - g), fill=PAPER)
            r2 = r * 0.45
            draw.ellipse((cx - r2, cy - r2, cx + r2, cy + r2), fill=INK)
    if title:
        draw.text((w / 2, m.margin + title_h / 2), title, font=m.title, fill=INK, anchor='mm')
    if scale != ss:
        img = img.resize((img.width * scale // ss, img.height * scale // ss),
                         Image.Resampling.LANCZOS)
    before = (img.width, img.height)
    img = _fit_output(img)
    if info is not None:
        info['scale'] = scale
        info['fitted'] = (img.width, img.height) != before
    return img


def open_png(path):
    """打开自家生成的流程图 PNG. 超大图会触发 pillow 的解压炸弹限制, 此处放宽."""
    require_pillow()
    prev = Image.MAX_IMAGE_PIXELS
    try:
        Image.MAX_IMAGE_PIXELS = None
        return Image.open(path)
    finally:
        Image.MAX_IMAGE_PIXELS = prev


PNG_COMPRESS_LEVEL = 3  # 无损 PNG 压缩等级(默认 6): 编码快约 1.7 倍, 体积仅略增, 像素完全一致


def save_png(puml, path, scale=OUTPUT_SCALE, info=None):
    """把流程图画成 PNG 并保存到 path, 返回实际使用的倍数(图片太大时会比 scale 小, 见 _plan).

    图片里记下分辨率(96 x 倍数 dpi): Word 等按分辨率决定显示大小的软件里, 2 倍的图片
    显示出来和 1 倍一样大, 但更清楚.
    """
    local = info if info is not None else {}
    img = render(puml, scale, local)
    local['size'] = (img.width, img.height)
    img.save(path, format='PNG', dpi=(96 * local['scale'], 96 * local['scale']),
             compress_level=PNG_COMPRESS_LEVEL)
    return local['scale']


def save_png_bytes(puml, scale=OUTPUT_SCALE, info=None):
    """把流程图画成内存 PNG 字节流, 返回 (BytesIO, 宽_mm, 高_mm, 实际倍数), 避免临时文件 I/O."""
    local = info if info is not None else {}
    img = render(puml, scale, local)
    used = local['scale']
    w, h = img.width, img.height
    local['size'] = (w, h)
    dpi = 96.0 * used
    buf = io.BytesIO()
    img.save(buf, format='PNG', dpi=(dpi, dpi), compress_level=PNG_COMPRESS_LEVEL)
    buf.seek(0)
    return buf, w * 25.4 / dpi, h * 25.4 / dpi, used


# -----------------------------------------------------------------------------
#   接入文档生成: 代替 mddoc.draw_puml, 把流程图写成图片并在文档中引用
# -----------------------------------------------------------------------------
_RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)),
             *(f'LPT{i}' for i in range(1, 10))}


def image_name(name):
    """函数名对应的图片文件名(不含扩展名): 只保留字母数字下划线, 避开 Windows 的保留名"""
    base = re.sub(r'[^0-9A-Za-z_]+', '_', str(name or '')).strip('_')[:64] or 'func'
    if base[0].isdigit():
        base = '_' + base
    if base.upper() in _RESERVED:
        base += '_'
    return base


class ImageSink:
    """流程图 -> PNG 图片. draw_puml() 的签名与 mddoc.draw_puml 相同, 直接替换上去即可.

    图片保存在 image_dir 下, 文件名是函数名; 同名的函数(不同文件里的 static 函数等)
    依次编号为 name_2、name_3. 某个函数画不出来时不抛异常, 返回 None,
    由调用方保留原来的 PlantUML 代码.
    """

    def __init__(self, image_dir, scale=OUTPUT_SCALE):
        os.makedirs(image_dir, exist_ok=True)     # 建不了目录(没有权限等)在这里就报错
        self.image_dir = image_dir
        self.scale = scale
        self.used = set()         # 已经占用的文件名(不区分大小写: Windows 的文件名不区分大小写)
        self.failed = []          # 没画成的函数 [(函数名, 原因)]
        self.downscaled = []      # 因为图片太大而没有按设定倍数输出的函数 [(函数名, 宽x高)]
        self.count = 0            # 已保存的图片数

    def next_name(self, name):
        base, n = image_name(name), 1
        while base.lower() in self.used:
            n += 1
            base = f'{image_name(name)}_{n}'
        self.used.add(base.lower())
        return base

    def draw_puml(self, name, puml):
        """画一个函数的流程图, 返回要写进文档的 Markdown 文字; 画不出来时返回 None"""
        fname = f'{self.next_name(name)}.png'
        path = os.path.join(self.image_dir, fname)
        info = {}
        try:
            used = save_png(puml, path, self.scale, info=info)
        except FlowchartError:
            raise
        except Exception as e:                 # 单个函数画不出来: 不影响其它函数
            self.failed.append((name, f'{type(e).__name__}: {e}'))
            self.used.discard(fname[:-4].lower())
            return None
        self.count += 1
        if used != self.scale:                 # 图片太大, 没有放大
            w, h = info['size']
            self.downscaled.append((name, f'{w}x{h}'))
        # 行尾只留一个换行, 与 PlantUML 代码块后面的空行一致: 两种方式的文档只差流程图这一行
        return f'![图 函数{name}流程图](images/{fname})\n'
