# -*- coding: utf-8 -*-
# -----------------------------------------------------------------------------
# visio_out.py
#
#   把流程图画成 Visio 图纸, 每个函数一页.
#
#   版式沿用 flowchart.py 的阶梯式排版(那边排完得到一串带坐标的绘图指令), 这里把指令翻译成 Visio
#   的形状: 处理框、判断框、开始/结束框和连线. 连线是"框到框"的: 两端静态粘在框自带的连接点上,
#   中间的走向照着排版画(和 PNG 流程图一样, 不会从别的框后面穿过). 不让 Visio 自己布线——实测它
#   布线时不避障, 多分支的图里会有连线从别的框后面穿过(2026-12-15 用户反馈). 连线不带主控形状:
#   带了"动态连接线"主控形状的话, Visio 打开文件时会按自己的规则把写好的路径整个替换掉.
#   输出两种格式:
#     .vdx   Visio 2003~2013 的 XML 格式, 直接写文件, 不需要安装 Visio
#     .vsd   Visio 的原生格式, 要调用本机的 Visio 转存(见 to_vsd), 顺便能得到一张预览图
#
#   图纸的底稿(带有 流程/判定/开始结束/动态连接线 四个主控形状)在 templates/flowchart.vdx,
#   是用 Visio 2010 的"基本流程图"模板生成的.
# -----------------------------------------------------------------------------

import copy
import os
import queue
import re
import subprocess
import sys
import threading
import time
import xml.etree.ElementTree as ET

from . import flowchart


def template_path(name):
    """gui/templates 下某个模板文件的路径. 打包成 exe 后, 模板被解压到临时目录里"""
    base = getattr(sys, '_MEIPASS', None) or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, 'gui', 'templates', name)


V = '{http://schemas.microsoft.com/visio/2003/core}'
VX = '{http://schemas.microsoft.com/visio/2006/extension}'
V14 = '{http://schemas.microsoft.com/office/visio/2010/extension}'
_TEMPLATE = template_path('flowchart.vdx')
MASTER = {'end': 2, 'process': 4, 'decision': 5, 'connector': 6}    # 底稿里主控形状的编号
# 框自带的连接点(从主控形状继承, 每个框 4 个)在 Visio 公式里的行号(从 1 起), 因主控形状而异:
#   end(开始/结束)的连接点依次是 下、上、左、右; process(处理框)是 左、右、下、上; decision(判断框,
#   对应菱形的四个顶点)是 左、右、上、下
CONN_ROW = {'end': {'bottom': 1, 'top': 2, 'left': 3, 'right': 4},
            'process': {'left': 1, 'right': 2, 'bottom': 3, 'top': 4},
            'decision': {'left': 1, 'right': 2, 'top': 3, 'bottom': 4}}
PX = 1 / 96                         # 排版用的逻辑像素换成英寸: 96 像素 = 1 英寸
TOL = 0.51                          # 判断"点在框边上"的容差(像素)
LABEL_REACH = 20                     # 连线标注离它所在线的距离多远以内(像素), 超过的不算这条线的标注
# 连线的样式(粘接的连线也要自己写这些, 不能从主控形状继承)
LINE_STYLE = 1                       # 线型: 底稿里的"无样式"
LINE_COLOR = '#000000'
LINE_WEIGHT = 0.0075                 # 线宽(英寸); 大图再按 stroke_scale 略加粗, 避免 Word 缩页后看不见
ARROW_HEAD = 4                       # 箭头的样式: 实心三角
ARROW_SIZE = 1
BOX_FONT_SIZE = 10                   # 框内文字字号(磅); 底稿主控形状默认约 8 磅, 略放大与细线更协调
LABEL_SIZE = 9                       # 连线标注(是/否等)的字号(磅)
LINE_LABEL = {'Y': '是', 'N': '否'}  # 连线标注: PlantUML 里写的是 Y/N, 图上显示中文


def stroke_scale(page_w, page_h):
    """按页面大小算笔画加粗系数. Word 里整张图会缩到一页, 超大图需要略加粗才看得见;
    用平方根而不是按边长正比放大, 避免大图线框显得过粗(v0.2.8 正比放大后用户反馈太粗)."""
    dim = max(page_w, page_h)
    if dim <= 10.0:
        return 1.0
    return min(2.5, (dim / 10.0) ** 0.5)

ET.register_namespace('', V[1:-1])
ET.register_namespace('vx', VX[1:-1])
ET.register_namespace('v14', V14[1:-1])


class VisioError(Exception):
    """Visio 图纸没能生成, 或者没能调用本机的 Visio"""


def _sub(parent, tag, text=None, **attrs):
    e = ET.SubElement(parent, V + tag, {k: str(v) for k, v in attrs.items()})
    if text is not None:
        e.text = str(text)
    return e


def _num(v):
    """浮点数写成 Visio 的样子: 最多 6 位小数, 去掉末尾的 0"""
    s = f'{v:.6f}'.rstrip('0').rstrip('.')
    return '0' if s in ('', '-0') else s


def _line_dist(pt, pts):
    """点到折线 pts 的最短距离(像素). 只有一个点的折线返回无穷大"""
    best = float('inf')
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        dx, dy = x2 - x1, y2 - y1
        if dx == dy == 0:
            continue
        t = max(0.0, min(1.0, ((pt[0] - x1) * dx + (pt[1] - y1) * dy) / (dx * dx + dy * dy)))
        best = min(best, ((pt[0] - (x1 + t * dx)) ** 2 + (pt[1] - (y1 + t * dy)) ** 2) ** 0.5)
    return best


class Box:
    """图上的一个框: 种类、范围(排版的像素坐标, y 向下)、文字"""
    __slots__ = ('kind', 'x', 'y', 'w', 'h', 'lines', 'name')

    def __init__(self, kind, x, y, w, h):
        self.kind, self.x, self.y, self.w, self.h = kind, x, y, w, h
        self.lines, self.name = [], None

    @property
    def cx(self):
        return self.x + self.w / 2

    @property
    def cy(self):
        return self.y + self.h / 2

    def touches(self, px, py):
        """(px, py) 是否在框的边上或框里"""
        return (self.x - TOL <= px <= self.x + self.w + TOL
                and self.y - TOL <= py <= self.y + self.h + TOL)


def collect(prims):
    """把一页的绘图指令整理成 (框的列表, 连线的列表).

    连线是 {'pts': 折线, 'arrow': 是否带箭头, 'label': 标注文字, 'from': 起点所在的框, 'to': 终点所在的框}.
    """
    boxes = []
    for p in prims:
        kind = p[0]
        if kind == 'rrect':
            boxes.append(Box('end' if len(p) > 5 and p[5] == 'start' else 'process', p[1], p[2], p[3], p[4]))
        elif kind == 'diamond':
            boxes.append(Box('decision', p[1] - p[3] / 2, p[2] - p[4] / 2, p[3], p[4]))
        elif kind == 'tag':
            boxes.append(Box('break', p[1], p[2], p[3], p[4]))
        # dot / ring: 排版器在 terminators 模式下不画它们; 小实心点(repeat 的汇合点)也不进 Visio

    def box_at(pt):
        return next((b for b in boxes if b.touches(*pt)), None)

    def edge_gap(b, pt):
        """点到框四条边的最小距离(框按外接矩形算; 判断框的四个连接点就是矩形四条边的中点, 即菱形的顶点)"""
        return min(abs(pt[0] - b.x), abs(pt[0] - (b.x + b.w)), abs(pt[1] - b.y), abs(pt[1] - (b.y + b.h)))

    def end_box(pt):
        """线的端点落在哪个框上: 框的边经过这个点才算. 不能用 box_at(它按外接矩形判断):
        很高的判断框, 外接矩形的下半部分会罩住别的框的端点, 那些端点会被错当成判断框自己的.
        2026-12-14 用户反馈过: 条件有 5 行文字的判断框, "否则"分支的入口点就落在了它的外接矩形里"""
        return next((b for b in boxes if b.touches(*pt) and edge_gap(b, pt) <= TOL), None)

    links, labels = [], []
    for p in prims:
        if p[0] == 'path':
            links.append({'pts': p[1], 'arrow': p[2], 'label': [], 'from': None, 'to': None})
        elif p[0] == 'text':
            if p[5] == 'mm':                      # 居中的文字: 框里的内容
                hit = box_at((p[1], p[2]))
                if hit is not None:
                    hit.lines = list(p[3])
            elif p[4] == 'label':                 # 线旁边的标注(是/否等)
                labels.append(p)

    # 排版器有时把两个框之间的连线画成首尾相接的两段, 接缝处没有框. 在 Visio 里要让线直接连到框上,
    # 所以把这样的两段接成一条. 条件: 接缝处恰好有一条线结束、一条线开始(多条线汇到同一点的
    # 是支路的汇合处, 不能接), 并且接缝不在任何框上.
    starts, ends = {}, {}
    for c in links:
        starts[c['pts'][0]] = starts.get(c['pts'][0], 0) + 1
        ends[c['pts'][-1]] = ends.get(c['pts'][-1], 0) + 1
    merged = []
    for c in links:
        seam = c['pts'][0]
        if (merged and merged[-1]['pts'][-1] == seam and ends.get(seam) == 1
                and starts.get(seam) == 1 and end_box(seam) is None):
            prev = merged[-1]
            prev['pts'] = prev['pts'] + c['pts'][1:]
            prev['arrow'] = c['arrow']
        else:
            merged.append(c)
    links = merged

    # 标注归给离它最近的那条线: 排版器把标注写在线的旁边(横线的上方、竖线的右侧), 所以按"标注到这条线的
    # 距离"来找. 不能只看线的端点——"是"的标注写在横线的中间, 支路的内容很宽时这条横线很长, 标注离线的
    # 端点有几十到几百像素, 按"离端点 40 像素以内"去找就把这些"是"丢了(2026-12-14 用户反馈过).
    # 也不能按"写在哪条线后面"来分, 因为竖线旁的标注是紧跟在判断框后面写出来的.
    for p in labels:
        best, best_d = None, None
        for c in links:
            d = _line_dist((p[1], p[2]), c['pts'])
            if best_d is None or d < best_d:
                best, best_d = c, d
        if best is not None and best_d <= LABEL_REACH:
            text = ' '.join(p[3]).strip()
            best['label'].append({'text': text, 'x': p[1], 'y': p[2], 'anchor': p[5]})

    for c in links:
        for lab in c['label']:                   # Y/N 写成中文
            text = lab['text']
            lab['text'] = ''.join(LINE_LABEL.get(word, word)
                                  for word in re.findall(r'[A-Za-z]+|[^A-Za-z]+', text))
        c['from'] = end_box(c['pts'][0])
        c['to'] = end_box(c['pts'][-1])

    # 汇合线的收尾段: 起点是汇合点(不在任何框上)的那几段线, 从汇合处带着箭头流向下一个框.
    # 它们的坐标要接到汇入的支路后面, 自己不再单独输出——不然它们悬空的起点会在下面"悬空端接回框"
    # 的循环里粘到随便某条支路的框上, 和真正的支路变成同一对框之间的重复连线.
    # 要在悬空端接回框之前记下它们: 那个循环会把悬空的 from 填上, 之后就认不出来了.
    tails = [c for c in links if c['from'] is None]
    tail_ids = {id(c) for c in tails}

    # 要粘到框上的线, 两端都得有框. 分支汇合、循环回边的终点只是别的线经过的一个汇合点, 不在框上,
    # 粘不到框上. 顺着这一点找到载着它的那条线, 把悬空的端归到那条线流向的框上(汇合、回边在图上
    # 的含义本来就是"流向那个框").
    JOIN_TOL = 4       # 汇合处的线头是"停在汇合线旁边"的, 实测偏 2.5 像素左右; 线与线的间距有几十像素

    def on_line(pt, c2):
        return _line_dist(pt, c2['pts']) <= JOIN_TOL

    for _ in range(len(links) + 1):              # 一条线的悬空端可能要顺着好几条线才能到框, 多轮到不再变化
        changed = False
        for c in links:
            for end, pt, wanted in (('to', c['pts'][-1], 'to'), ('from', c['pts'][0], 'from')):
                if c[end] is not None:
                    continue
                host = next((c2 for c2 in links if c2 is not c and on_line(pt, c2)
                             and c2[wanted] is not None), None)
                if host is not None:
                    c[end] = host[wanted]
                    if end == 'to':
                        # 悬空的终点落在载线末段上时(跳出循环的线汇到主线上的情形), 把载线的终点
                        # 接过来, 这一端就能和载线一起粘到框上. 只在两点同竖线或同横线、且终点
                        # 在汇入方向的前方时才接, 不然会接出斜线
                        hp = host['pts'][-1]
                        if ((abs(pt[0] - hp[0]) <= 0.5 and pt[1] < hp[1])
                                or (abs(pt[1] - hp[1]) <= 0.5 and pt[0] < hp[0])):
                            c['pts'] = c['pts'] + [hp]
                    changed = True
        if not changed:
            break

    # 把收尾段的坐标接到汇入它的线后面, 让每条支路的路径和 PNG 流程图完全一样
    # (支路 → 汇合线 → 收尾段 → 进入下一个框). 多层嵌套的汇合要顺着好几段才能到框, 多轮到不再变化.
    for _ in range(len(tails) + 1):
        changed = False
        for c in links:
            if id(c) in tail_ids or end_box(c['pts'][-1]) is not None:
                continue
            nxt = next((t for t in tails if t['pts'][0] == c['pts'][-1]), None)
            if nxt is not None:
                c['pts'] = c['pts'] + nxt['pts'][1:]
                changed = True
        if not changed:
            break
    links = [c for c in links if id(c) not in tail_ids]

    # 兜底: 还有线的末点不在框上(repeat、while 的回边停在入口线旁边, 附近没有收尾段可接),
    # 把折线横平竖直地延长到目标框上离末点最近的连接点: 先按末段的方向补一个拐点
    # (竖线补到连接点的高度, 水平线补到连接点的横向位置), 最后一个点就是连接点.
    for c in links:
        if c['to'] is None or end_box(c['pts'][-1]) is not None:
            continue
        b = c['to']
        conn = {'top': (b.cx, b.y), 'bottom': (b.cx, b.y + b.h),
                'left': (b.x, b.cy), 'right': (b.x + b.w, b.cy)}
        kx, ky = min(conn.values(), key=lambda p: (p[0] - c['pts'][-1][0]) ** 2
                     + (p[1] - c['pts'][-1][1]) ** 2)
        if c['pts'][-1] == (kx, ky) or len(c['pts']) < 2:
            continue
        (px1, py1), (px2, py2) = c['pts'][-2], c['pts'][-1]
        if px1 == px2:                            # 末段是竖线: 延长到连接点的高度
            c['pts'].append((px2, ky))
        elif py1 == py2:                          # 末段是水平线: 延长到连接点的横向位置
            c['pts'].append((kx, py2))
        c['pts'].append((kx, ky))

    # 接成"框到框"的线整条带箭头: 汇合的支路原来不带箭头(箭头只在收尾段上), 接完之后补上
    for c in links:
        if c['to'] is not None:
            c['arrow'] = True

    # 记下每一端粘在框的哪一侧(画 Visio 线时要用): 排版器把端点都放在框的四个连接点上,
    # 看端点落在框的哪条边上. 判断不出来的(端点不在框的边上)这一端就不粘接, 线照画——
    # 不能因为一条线的端点落得不好就让整份文档生成不了.
    def side_of(b, pt):
        d = {'left': abs(pt[0] - b.x), 'right': abs(pt[0] - (b.x + b.w)),
             'top': abs(pt[1] - b.y), 'bottom': abs(pt[1] - (b.y + b.h))}
        side = min(d, key=d.get)
        return side if d[side] <= TOL else None

    for c in links:
        for key, box, pt in (('from_side', c['from'], c['pts'][0]), ('to_side', c['to'], c['pts'][-1])):
            c[key] = side_of(box, pt) if box is not None else None
    return boxes, links


_TEMPLATE_ROOT = None       # 底稿解析一次存起来, 之后每个函数复制一份, 不用反复解析 155 KB 的 XML


class VdxDoc:
    """一个 Visio 文档. 用 XML 解析器读写底稿, 不靠字符串拼接"""

    def __init__(self, template=_TEMPLATE):
        global _TEMPLATE_ROOT
        if template == _TEMPLATE:
            if _TEMPLATE_ROOT is None:
                try:
                    _TEMPLATE_ROOT = ET.parse(template).getroot()
                except (OSError, ET.ParseError) as e:
                    raise VisioError(f'读不了 Visio 图纸底稿 {template}: {e}')
            self.root = copy.deepcopy(_TEMPLATE_ROOT)
        else:
            try:
                self.root = ET.parse(template).getroot()
            except (OSError, ET.ParseError) as e:
                raise VisioError(f'读不了 Visio 图纸底稿 {template}: {e}')
        self.pages = self.root.find(V + 'Pages')
        for p in list(self.pages):
            self.pages.remove(p)
        self.root.find(V + 'DocumentSettings').set('TopPage', '0')    # 打开时显示第一页
        for w in self.root.findall(V + 'Windows'):                     # 窗口设置引用的是底稿里的页
            self.root.remove(w)
        props = self.root.find(V + 'DocumentProperties')
        for e in props.findall(V + 'PreviewPicture'):
            props.remove(e)
        self.next_id = 0
        self.page_count = 0

    def _xform(self, shape, cx, cy, w, h):
        xf = _sub(shape, 'XForm')
        for name, val in (('PinX', cx), ('PinY', cy), ('Width', w), ('Height', h),
                          ('LocPinX', w / 2), ('LocPinY', h / 2)):
            _sub(xf, name, _num(val))
        for name in ('Angle', 'FlipX', 'FlipY', 'ResizeMode'):
            _sub(xf, name, 0)

    def _text(self, shape, text):
        """形状的文字. 形状的大小固定, 文字在形状里居中"""
        el = shape.find(V + 'Text')
        if el is None:
            el = _sub(shape, 'Text')
        el.text = text

    def add_page(self, name):
        """新建一页, 形状之后用 add_box / add_link 加进来"""
        self.page_count += 1
        self.page = _sub(self.pages, 'Page', ID=self.page_count - 1, NameU=f'Page-{self.page_count}',
                         Name=_safe_name(name), ViewScale='-1', ViewCenterX=0, ViewCenterY=0)
        self.sheet = _sub(self.page, 'PageSheet', LineStyle=0, FillStyle=0, TextStyle=0)
        self.shapes = _sub(self.page, 'Shapes')
        self.boxes = []
        self.link_shapes = []      # 连线的形状元素, links_to_front 用

    def add_box(self, kind, cx, cy, w, h, text='', scale=1.0):
        """加一个框(坐标和大小是英寸). 返回形状名, 连线用它来指定粘在哪个框上.

        scale 是这一页的笔画缩放系数(见 stroke_scale): 大页面的框边略加粗, 不然缩到 Word
        一页里框边细得看不见. 字号用 BOX_FONT_SIZE, 比底稿主控形状默认的 8 磅略大."""
        self.next_id += 1
        name = f's{self.next_id}'
        shape = _sub(self.shapes, 'Shape', ID=self.next_id, NameU=name, Type='Shape', Master=MASTER[kind])
        self._xform(shape, cx, cy, w, h)
        if text:
            self._text(shape, text)
            char = _sub(shape, 'Char', IX=0)
            _sub(char, 'Size', _num(BOX_FONT_SIZE / 72), Unit='PT')
        line = _sub(shape, 'Line')
        _sub(line, 'LineWeight', LINE_WEIGHT * scale, Unit='IN')
        self.boxes.append((cx - w / 2, cy - h / 2, w, h))
        return name

    def links_to_front(self):
        """把连线挪到框的前面(后画的形状盖住先画的).

        双击进 Visio 时如果框盖住连线, 箭头尖和线端落在框边的那一段会被框的填充/边框挡住,
        看起来线头离框还有一截空隙(Word 里的预览图是导出的 PNG, 缩放后往往看不出来;
        2026-12-16 用户反馈). 排版走线本身不穿框, 连线画在上面只会盖住连接点附近的边框,
        不会压住框里的文字."""
        for shape in self.link_shapes:
            self.shapes.remove(shape)
            self.shapes.append(shape)

    def add_link(self, a, b, pts, labels=(), glue=False, arrow=True, to_visio=None,
                 a_side=None, b_side=None, scale=1.0):
        """加一条连线.

        pts 是连线的折线(英寸, Visio 坐标), 原样写进路径(Geom); glue 为 True(生成 Word 文档都用它)时
        两端静态粘到框自带的连接点上(pts 的第一个点和最后一个点要用对应的连接点坐标), 中间的走向照着
        排版画. a / b 是它两端所在的框的名字. labels 是它旁边的标注, to_visio(排版的 x, y) 把标注的
        排版坐标换成 Visio 坐标(英寸). scale 是这一页的笔画缩放系数(见 _draw_page), 线宽和标注的
        字号按它放大, 缩到 Word 的一页里仍然看得见.

        a_side / b_side 是 (方位, 连接点行号), 方位 'top'/'bottom'/'left'/'right', 行号是该框的连接点
        在 Visio 公式里的编号(按框的种类查 CONN_ROW 表). 粘接后拖动框时线端跟着走, 中间的走向不变.
        某一端不粘接传 None.
        """
        self.next_id += 1
        (x1, y1), (x2, y2) = pts[0], pts[-1]
        # 框到框的连线: 两端静态粘到框自带的连接点上(XForm1D 用引用公式), 中间的路径按排版写进 Geom.
        # 不带主控形状: "动态连接线"主控形状的 GlueType=2 会让 Visio 每次打开都重算走向, 自己写的
        # 路径会被整个替换掉(实测); 也不写自己的布线规则, Visio 打开时原样渲染这里的路径
        shape = _sub(self.shapes, 'Shape', ID=self.next_id, NameU=f'c{self.next_id}', Type='Shape',
                     LineStyle=LINE_STYLE)
        # XForm 用 GUARD 公式跟着 Begin/End 走: 粘接公式重算后若连接点有细微差别,
        # 静态宽高会和端点对不上; 竖直/水平线写成 Width=0 时 Visio 交互视图也可能怪
        xf = _sub(shape, 'XForm')
        for name, val, formula in (
                ('PinX', (x1 + x2) / 2, 'GUARD((BeginX+EndX)/2)'),
                ('PinY', (y1 + y2) / 2, 'GUARD((BeginY+EndY)/2)'),
                ('Width', x2 - x1, 'GUARD(EndX-BeginX)'),
                ('Height', y2 - y1, 'GUARD(EndY-BeginY)'),
                ('LocPinX', (x2 - x1) / 2, 'GUARD(Width/2)'),
                ('LocPinY', (y2 - y1) / 2, 'GUARD(Height/2)'),
                ('Angle', 0, None)):
            attrs = {'F': formula} if formula else {}
            _sub(xf, name, _num(val), **attrs)
        # 静态粘接: XForm1D 的四个单元格写成对框连接点的引用公式(Visio 存回文件时就是这样写的),
        # 单元格的数值是连接点的页面坐标. BeginX 和 BeginY 用同一个公式, EndX 和 EndY 也是.
        # 粘接后拖动框时线端跟着走
        x1d = _sub(shape, 'XForm1D')
        begin_f = (f'PAR(PNT({a}!Connections.X{a_side[1]},{a}!Connections.Y{a_side[1]}))'
                   if a and a_side else None)
        end_f = (f'PAR(PNT({b}!Connections.X{b_side[1]},{b}!Connections.Y{b_side[1]}))'
                 if b and b_side else None)
        for name, val, formula in (('BeginX', x1, begin_f), ('BeginY', y1, begin_f),
                                   ('EndX', x2, end_f), ('EndY', y2, end_f)):
            _sub(x1d, name, _num(val), **({'F': formula} if formula else {}))
        misc = _sub(shape, 'Misc')
        if a and a_side:
            _sub(misc, 'BegTrigger', 2, F=f'_XFTRIGGER({a}!EventXFMod)')
        if b and b_side:
            _sub(misc, 'EndTrigger', 2, F=f'_XFTRIGGER({b}!EventXFMod)')
        # 线的粗细和箭头自己写明, 不随样式变. 线宽按页面的笔画缩放系数加粗(见 _draw_page)
        line = _sub(shape, 'Line')
        _sub(line, 'LineColor', LINE_COLOR)
        _sub(line, 'LinePattern', 1)
        _sub(line, 'LineWeight', LINE_WEIGHT * scale, Unit='IN')
        _sub(line, 'BeginArrow', 0)
        _sub(line, 'EndArrow', ARROW_HEAD if arrow else 0)
        _sub(line, 'EndArrowSize', ARROW_SIZE)
        # 折线几何(包括两点直线: 无几何段的粘接线 Visio 2010 不渲染), 坐标是相对连线起点的偏移
        # (方向与页面一致, y 向上). 末顶点用 Width/Height 公式, 与 GUARD 后的 End 对齐
        geom = _sub(shape, 'Geom', IX=0)
        _sub(geom, 'NoFill', 1)
        _sub(geom, 'NoLine', 0)
        _sub(geom, 'NoShow', 0)
        _sub(geom, 'NoSnap', 0)
        move = _sub(geom, 'MoveTo', IX=1)
        _sub(move, 'X', 0)
        _sub(move, 'Y', 0)
        n_pts = len(pts)
        for i, (px, py) in enumerate(pts[1:], start=2):
            seg = _sub(geom, 'LineTo', IX=i)
            if i == n_pts:          # 最后一个顶点 = End = (Width, Height)
                _sub(seg, 'X', _num(px - x1), F='Width')
                _sub(seg, 'Y', _num(py - y1), F='Height')
            else:
                _sub(seg, 'X', _num(px - x1))
                _sub(seg, 'Y', _num(py - y1))
        placed = False
        for lab in labels:
            if not placed:
                if self._place_label(shape, lab, x1, y1, to_visio, scale) is not None:
                    placed = True
            else:
                self._place_extra_label(lab, to_visio, scale)
        self.link_shapes.append(shape)
        return shape

    def _place_extra_label(self, lab, to_visio, scale=1.0):
        """同一条连线出现第 2 个及以上标注时, 单独建无框文字形状, 避免重复添加 <Text>."""
        text = lab['text']
        if not text:
            return
        w = max(len(text), 1) * LABEL_SIZE / 72
        h = LABEL_SIZE / 72 * 1.4
        px, py = to_visio(lab['x'], lab['y'])
        horz, vert = lab['anchor'][0], lab['anchor'][1]
        shift = LINE_WEIGHT * scale / 2
        if vert == 's':
            py += shift
        elif lab['anchor'] == 'la':
            px += shift
        cx = px + {'l': w / 2, 'm': 0, 'r': -w / 2}[horz]
        cy = py + {'a': -h / 2, 'm': 0, 's': h / 2}[vert]
        sid = self._next_id()
        lbl_shape = _sub(self.shapes, 'Shape', ID=sid, Type='Shape', NameU=f'Label.{sid}')
        self._xform(lbl_shape, cx, cy, w, h)
        line = _sub(lbl_shape, 'Line')
        _sub(line, 'LinePattern', 0)
        fill = _sub(lbl_shape, 'Fill')
        _sub(fill, 'FillPattern', 0)
        block = _sub(lbl_shape, 'TextBlock')
        for margin in ('LeftMargin', 'RightMargin', 'TopMargin', 'BottomMargin'):
            _sub(block, margin, 0)
        _sub(block, 'VerticalAlign', {'a': 0, 'm': 1, 's': 2}[vert])
        para = _sub(lbl_shape, 'Para', IX=0)
        _sub(para, 'HorzAlign', {'l': 0, 'm': 1, 'r': 2}[horz])
        char = _sub(lbl_shape, 'Char', IX=0)
        _sub(char, 'Size', _num(LABEL_SIZE / 72))
        self._text(lbl_shape, text)
        self.link_shapes.append(lbl_shape)

    def _place_label(self, shape, lab, x1, y1, to_visio, scale=1.0):
        """把连线的一个标注写进形状, 返回标注离连线起点的偏移 (横向, 纵向), 单位英寸; 没有文字返回 None.

        文字块用的是以连线起点为原点的本地坐标(与连线路径相同). 排版器用锚点说明标注相对它的坐标点
        怎么对齐(左/中/右, 上/中/下), 这里换算成文字块的定位点. 连线不带主控形状时, 这里写的位置
        Visio 打开时原样保留. 标注的字号保持不变(大页面缩到 Word 一页里会小, 与 PNG 流程图的表现
        一致), 但线加粗后(见 _draw_page 的 scale)文字块要再让开线的半宽, 不然压在粗线上.
        """
        text = lab['text']
        if not text:
            return None
        self._text(shape, text)
        w = max(len(text), 1) * LABEL_SIZE / 72          # 文字块的宽高(英寸): 每个字按一个方块估算
        h = LABEL_SIZE / 72 * 1.4
        px, py = to_visio(lab['x'], lab['y'])             # 标注的坐标点(英寸, Visio 坐标)
        horz, vert = lab['anchor'][0], lab['anchor'][1]
        shift = LINE_WEIGHT * scale / 2                   # 加粗后的线的半宽: 文字块再让开这么多
        if vert == 's':                                   # 写在线上方的("是"): 向上让开
            py += shift
        elif lab['anchor'] == 'la':                       # 写在竖线右侧的("否"): 向右让开
            px += shift
        loc_x = {'l': 0, 'm': w / 2, 'r': w}[horz]        # 文字块的哪个点对齐到坐标点上
        loc_y = {'a': h, 'm': h / 2, 's': 0}[vert]

        def term(cell, value):
            """写成 Visio 公式: 常量用"单元格*0+常量"的形式, 负数要加括号"""
            return f'{cell}*0+{_num(value)}' if value >= 0 else f'{cell}*0+({_num(value)})'

        tx = _sub(shape, 'TextXForm')
        for tag, cell, val in (('TxtPinX', 'Width', px - x1), ('TxtPinY', 'Height', py - y1),
                               ('TxtWidth', 'Width', w), ('TxtHeight', 'Height', h)):
            _sub(tx, tag, _num(val), F=term(cell, val))
        _sub(tx, 'TxtLocPinX', _num(loc_x), F='TxtWidth*' + _num(loc_x / w))
        _sub(tx, 'TxtLocPinY', _num(loc_y), F='TxtHeight*' + _num(loc_y / h))
        _sub(tx, 'TxtAngle', 0)
        # 文字块不留内边距, 文字在块里按锚点对齐. 连线主控形状的文字块四周各有 4 磅的内边距, 而块的宽度
        # 是按字数估的: 不去掉的话多字的标注放不下, 被折成两行(实测"条件满足"折成"条件满"和"足"),
        # 单字的"是/否"也会比排版指定的位置偏右半个字
        block = _sub(shape, 'TextBlock')
        for margin in ('LeftMargin', 'RightMargin', 'TopMargin', 'BottomMargin'):
            _sub(block, margin, 0)
        _sub(block, 'VerticalAlign', {'a': 0, 'm': 1, 's': 2}[vert])       # 0 上 1 中 2 下
        para = _sub(shape, 'Para', IX=0)
        _sub(para, 'HorzAlign', {'l': 0, 'm': 1, 'r': 2}[horz])             # 0 左 1 中 2 右
        # 标注的字号. 文字块的宽高是按这个字号估算的
        char = _sub(shape, 'Char', IX=0)
        _sub(char, 'Size', _num(LABEL_SIZE / 72))
        return px - x1, py - y1

    def finish_page(self, w, h):
        """形状都加完后设置页面大小(英寸), 页面刚好容纳全部形状"""
        xf = _sub(self.sheet, 'XForm')
        for name, val in (('PinX', w / 2), ('PinY', h / 2), ('Width', w), ('Height', h),
                          ('LocPinX', w / 2), ('LocPinY', h / 2)):
            _sub(xf, name, _num(val))
        for name in ('Angle', 'FlipX', 'FlipY', 'ResizeMode'):
            _sub(xf, name, 0)
        # 连线交叉处不画跨线弧(LineJumpCode 0 = 从不): Visio 默认在交叉处给后画的线加一个小弧,
        # 多条线汇到同一个连接点时看起来像一串小弯钩, 和 PNG 流程图的样子也不一致
        layout = _sub(self.sheet, 'PageLayout')
        _sub(layout, 'LineJumpCode', 0)
        self.page.set('ViewCenterX', _num(w / 2))
        self.page.set('ViewCenterY', _num(h / 2))

    def check(self):
        """写文件之前自查一遍, 有问题在这里报出来, 不留给 Visio 弹框"""
        masters = {m.get('ID') for m in self.root.find(V + 'Masters')}
        ids = [s.get('ID') for s in self.pages.iter(V + 'Shape')]
        if len(set(ids)) != len(ids):
            raise VisioError('形状编号重复')
        for page in self.pages:
            shapes = list(page.iter(V + 'Shape'))
            names = {s.get('NameU') for s in shapes}
            for s in shapes:
                if s.get('Master') and s.get('Master') not in masters:
                    raise VisioError(f'形状 {s.get("ID")} 用到的形状样式不在底稿里')
                for trig in s.findall(V + 'Misc/' + V + 'BegTrigger') + s.findall(V + 'Misc/' + V + 'EndTrigger'):
                    ref = trig.get('F', '').split('!')[0].replace('_XFTRIGGER(', '')
                    if ref and ref not in names:
                        raise VisioError(f'连线 {s.get("ID")} 粘不到形状 {ref}')

    def save(self, path):
        self.check()
        ET.ElementTree(self.root).write(path, encoding='utf-8', xml_declaration=True)
        return path


def _safe_name(name):
    """页名里不能有的字符换成下划线, 长度限制在 60 以内"""
    bad = '\\/:*?"|<>'
    out = ''.join('_' if c in bad or ord(c) < 32 else c for c in name)
    return (out[:60] or 'Page') + ('' if len(out) <= 60 else '…')


def build(funcs, path, template=_TEMPLATE):
    """把多个函数的流程图写进一个 Visio 文档.

    funcs: [(函数名, PlantUML 文本)] -> path(.vdx)
    返回 [(函数名, 页宽英寸, 页高英寸)]
    """
    doc = VdxDoc(template)
    sizes = []
    for name, puml in funcs:
        sizes.append((name,) + _draw_page(doc, name, puml))
    doc.save(path)
    return sizes


def _draw_page(doc, name, puml):
    """把一个函数的流程图画成文档里新的一页. 返回 (页宽, 页高), 单位英寸"""
    layout = flowchart._Layout(1, terminators=True)
    _title, root = flowchart.parse_puml(puml)
    block = layout.build(root)
    boxes, links = collect(block.prims)
    # 页面的大小: 转换时还会按所有形状的范围重新定(见 _fit_page).
    # 页面太小的话留到 1 英寸, 否则 Visio 里不好点选
    w = max(block.w * PX + 2 * PAGE_MARGIN, 1.0)
    h = max(block.h * PX + 2 * PAGE_MARGIN, 1.0)
    # 笔画缩放: Word 里整张图缩到一页, 超大图要略加粗才看得见; 系数见 stroke_scale
    # (平方根封顶, 避免大图线框过粗). 框内文字和"是/否"标注的字号固定, 不随页面放大
    scale = stroke_scale(w, h)
    doc.add_page(name)
    # 排版坐标: 原点在左上角, y 向下; Visio: 原点在页面的左下角, y 向上.
    # 框离页面的左边、下边留 PAGE_MARGIN
    def vx(x):
        return x * PX + PAGE_MARGIN

    def vy(y):
        return (block.h - y) * PX + PAGE_MARGIN

    for b in boxes:
        text = '\n'.join(b.lines)
        kind = 'process' if b.kind == 'break' else b.kind
        b.name = doc.add_box(kind, vx(b.cx), vy(b.cy), b.w * PX, b.h * PX, text, scale)

    def conn_pt(box, side):
        """框某个方位的连接点在页面上的坐标(英寸): 四条边各自的中点, 菱形就是四个顶点"""
        cx, cy = vx(box.cx), vy(box.cy)
        w, h = box.w * PX, box.h * PX
        return {'top': (cx, cy + h / 2), 'bottom': (cx, cy - h / 2),
                'left': (cx - w / 2, cy), 'right': (cx + w / 2, cy)}[side]

    for c in links:
        pts = [(vx(x), vy(y)) for x, y in c['pts']]
        a, b = c['from'], c['to']
        a_name = a.name if a is not None else None
        b_name = b.name if b is not None else None
        a_side = b_side = None
        if a is not None and c['from_side']:        # 端点没有落在框的边上时 from_side 是 None: 这一端不粘接
            kind = 'process' if a.kind == 'break' else a.kind
            a_side = (c['from_side'], CONN_ROW[kind][c['from_side']])
            pts[0] = conn_pt(a, c['from_side'])
        if b is not None and c['to_side']:
            kind = 'process' if b.kind == 'break' else b.kind
            b_side = (c['to_side'], CONN_ROW[kind][c['to_side']])
            pts[-1] = conn_pt(b, c['to_side'])
        # 两端换成连接点后, 不同框的连接点可能有 1e-6 级的舍入差, 竖直/水平线会被写成
        # Width≈0 或 Height≈0. 把近乎轴对齐的坐标收成同一个值, 避免 Visio 把宽度当成 0
        pts = _axis_align(pts)
        # 两端换成连接点的坐标后, 相邻的重复点(长度为 0 的线段)去掉, 否则 Visio 里会画出一个点
        dedup = [pts[0]]
        for p in pts[1:]:
            if abs(p[0] - dedup[-1][0]) > 1e-9 or abs(p[1] - dedup[-1][1]) > 1e-9:
                dedup.append(p)
        pts = dedup
        doc.add_link(a_name, b_name, pts, c['label'], arrow=c['arrow'], glue=True,
                     to_visio=lambda x, y: (vx(x), vy(y)), a_side=a_side, b_side=b_side, scale=scale)
    doc.links_to_front()
    doc.finish_page(w, h)
    return w, h


def _axis_align(pts, tol=1e-4):
    """把折线里近乎竖直/水平的相邻点收成同一条轴, 避免连接点舍入差造成 Width/Height 为 0.

    tol 单位英寸(约 0.01 像素 @96dpi). 只改与邻点已经几乎对齐的那一维, 不把斜线掰直.
    """
    out = [list(pts[0])]
    for x, y in pts[1:]:
        px, py = out[-1]
        if abs(x - px) <= tol:
            x = px
        if abs(y - py) <= tol:
            y = py
        out.append([x, y])
    # 从后往前再收一次, 让整条竖线/横线共用端点连接点上的坐标
    for i in range(len(out) - 2, -1, -1):
        if abs(out[i][0] - out[i + 1][0]) <= tol:
            out[i][0] = out[i + 1][0]
        if abs(out[i][1] - out[i + 1][1]) <= tol:
            out[i][1] = out[i + 1][1]
    return [tuple(p) for p in out]


# -----------------------------------------------------------------------------
#   调用本机的 Visio: 把 .vdx 转存成 .vsd, 并导出预览图
# -----------------------------------------------------------------------------
_NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)    # 桌面版是无控制台的界面程序, 不给子进程建窗口


def _pids():
    r = subprocess.run(['tasklist', '/fi', 'imagename eq VISIO.EXE', '/fo', 'csv', '/nh'],
                       capture_output=True, creationflags=_NO_WINDOW)
    return {line.split(',')[1].strip('"') for line in r.stdout.decode('gbk', 'replace').splitlines()
            if 'VISIO.EXE' in line.upper()}


def to_vsd(vdx_path, vsd_path, png_path=None, timeout=120):
    """用本机的 Visio 把 .vdx 转存成 .vsd, 并把第一页导出成预览图. 需要安装 Visio.

    返回 (是否成功, 说明). 调用 Visio 的过程放在一个线程里做: 超过 timeout 秒还没有结果就放弃,
    不让工具一直等着.
    """
    try:
        import win32com.client      # noqa: F401
    except ImportError:
        return False, '这个 Python 里没有 pywin32, 调用不了 Visio'
    result = []

    def run():
        # 线程里使用 COM 之前要先初始化(主线程里 pywin32 会自动做, 自己开的线程里不会)
        import pythoncom
        pythoncom.CoInitialize()
        try:
            result.append(_convert(os.path.abspath(vdx_path), os.path.abspath(vsd_path),
                                   os.path.abspath(png_path) if png_path else None))
        except Exception as e:                               # 不让线程里的异常无声无息地丢掉
            result.append((False, f'Visio 转换失败: {e}'))
        finally:
            pythoncom.CoUninitialize()

    worker = threading.Thread(target=run, daemon=True, name='visio-convert')
    worker.start()
    worker.join(timeout)
    if not result:
        # 线程还在等 Visio, 多半是 Visio 弹出了对话框. 不强行结束它: 它启动的隐藏 Visio 实例可能还留在后台
        return False, (f'调用 Visio 超过 {timeout} 秒没有反应, 已放弃. '
                       '后台可能留着一个隐藏的 Visio 进程, 重启电脑后会消失')
    return result[0]


def _convert(vdx_path, vsd_path, png_path):
    """to_vsd 在线程里调用的部分: 启动一个隐藏实例转换一次, 然后退出.

    只等自己启动的隐藏实例退出, 不动用户开着的 Visio. 一次性的转换用它;
    要转换很多个时用 VisioSession, 省掉每个函数启动、退出 Visio 的开销.
    """
    before = _pids()
    app = None
    try:
        import win32com.client
        app = win32com.client.Dispatch('Visio.InvisibleApp')
        app.AlertResponse = 7
        return _convert_with(app, vdx_path, vsd_path, png_path)
    finally:
        if app is not None:
            try:
                app.Quit()
            except Exception:
                pass
        # 等自己启动的 Visio 退出(最多 10 秒). 还不退的就留在那里并报告, 不强行结束:
        # 用户可能正开着自己的 Visio, 按"哪些进程是新出现的"来判断并不保险.
        waited = 0.0
        while waited < 10 and (_pids() - before):
            time.sleep(0.25)
            waited += 0.25
        if _pids() - before:
            print(f'警告: 有 {len(_pids() - before)} 个 Visio 进程没有自动退出, 可以在任务管理器里结束它们',
                  file=sys.stderr)


PAGE_MARGIN = 0.3                     # 页面边缘离最外面的形状留这么大(英寸)


def _fit_page(pg):
    """让页面大小刚好容得下这一页的所有形状(含连线路径). 在文档打开之后、另存和导出预览图之前调用.

    框在文件里已经放在离左边、下边 PAGE_MARGIN 的位置上, 所以直接按全部形状的范围设置页面宽高即可.
    """
    left, bottom, right, top = pg.CreateSelection(1, 0, 0).BoundingBox(4)
    sheet = pg.PageSheet
    sheet.CellsU('PageWidth').FormulaU = f'{max(right + PAGE_MARGIN, 1.0):.4f} in'
    sheet.CellsU('PageHeight').FormulaU = f'{max(top + PAGE_MARGIN, 1.0):.4f} in'


def _convert_with(app, vdx_path, vsd_path, png_path):
    """在一个已经启动的 Visio 实例里转换一个文件: 打开、贴合页面、另存、导出预览图、关闭."""
    doc = None
    try:
        doc = app.Documents.OpenEx(vdx_path, 2)          # 2 = 只读打开: 关闭时不会问"是否保存"
        for i in range(1, doc.Pages.Count + 1):
            try:
                _fit_page(doc.Pages.Item(i))
            except Exception:                            # 贴合页面失败不影响转换
                pass
        if os.path.exists(vsd_path):
            os.remove(vsd_path)
        doc.SaveAs(vsd_path)
        if png_path:
            if os.path.exists(png_path):
                os.remove(png_path)
            doc.Pages.Item(1).Export(png_path)
        doc.Saved = True
        doc.Close()
        return True, ''
    except Exception as e:                               # COM 错误的种类很多, 统一转成文字
        return False, f'Visio 转换失败: {str(e).strip()}'
    finally:
        if doc is not None:                              # 转到一半出错时也要把文档关掉, 不然会越积越多
            try:
                doc.Saved = True
                doc.Close()
            except Exception:
                pass


class VisioSession:
    """常驻的隐藏 Visio 实例: 启动一次, 逐个转换, 用完退出.

    每个函数都启动和退出一次 Visio 的话, 光是进程的启动、退出和等待就要一秒多; 常驻之后
    每个函数只花在打开、另存、导出这几步上. COM 的对象不能跨线程直接用, 所以实例和所有
    调用都固定在自己的线程里, 每次转换由调用方带超时等待——Visio 万一弹框卡住, 也只是
    那一次转换超时退回成普通图片, 不会拖住整个生成.
    """

    def __init__(self, timeout=120):
        self.timeout = timeout
        self._jobs = queue.Queue()
        self._result = (False, '')
        self._ready = threading.Event()      # 线程把 Visio 启动成功与否放在 _error, 然后置 _ready
        self._error = ''
        self._before = _pids()
        self._thread = threading.Thread(target=self._run, daemon=True, name='visio-session')
        self._thread.start()
        if not self._ready.wait(self.timeout):
            raise VisioError(f'调用 Visio 超过 {self.timeout} 秒没有反应, 已放弃')
        if self._error:
            raise VisioError(self._error)

    def _run(self):
        import pythoncom
        pythoncom.CoInitialize()
        try:
            try:
                import win32com.client
                app = win32com.client.Dispatch('Visio.InvisibleApp')
                # 弹"是否保存"这类提示时自动按"不保存"(7 = IDNO)回答, 不然会一直等着人去点
                app.AlertResponse = 7
            except Exception as e:
                self._error = f'没法调用本机的 Visio: {e}'
                return
            self._ready.set()                      # Visio 启动成功, 让构造函数别再等了
            while True:
                job = self._jobs.get()
                if job is None:                        # close() 放进来的结束标记
                    break
                vdx, vsd, png, done = job
                self._result = _convert_with(app, vdx, vsd, png)
                done.set()
            try:
                app.Quit()
            except Exception:
                pass
        finally:
            self._ready.set()                          # 出错时也让构造函数别等下去
            pythoncom.CoUninitialize()

    def convert(self, vdx_path, vsd_path, png_path):
        """转换一个文件, 返回 (是否成功, 说明). 超过 timeout 秒没有结果就放弃."""
        done = threading.Event()
        self._jobs.put((os.path.abspath(vdx_path), os.path.abspath(vsd_path),
                        os.path.abspath(png_path) if png_path else None, done))
        if not done.wait(self.timeout):
            return False, (f'调用 Visio 超过 {self.timeout} 秒没有反应, 已放弃. '
                           '后台可能留着一个隐藏的 Visio 进程, 重启电脑后会消失')
        return self._result

    def close(self, wait=10):
        """让 Visio 退出, 并等它真的退出(最多 wait 秒). 退不掉的留在那里并报告"""
        if self._thread.is_alive():
            self._jobs.put(None)
            self._thread.join(wait)
        left = _pids() - self._before
        waited = 0.0
        while waited < wait and left:
            time.sleep(0.25)
            waited += 0.25
            left = _pids() - self._before
        if left:
            print(f'警告: 有 {len(left)} 个 Visio 进程没有自动退出, 可以在任务管理器里结束它们',
                  file=sys.stderr)

    def make_flow(self, name, puml, out_dir, used_names=None):
        """画一个函数的流程图给 Word 文档用, 用法与 make_flow 相同, 但转换走本会话的 Visio 实例"""
        return make_flow(name, puml, out_dir, session=self, used_names=used_names)


# -----------------------------------------------------------------------------
#   给 Word 输出用: 一个函数的流程图 -> 可嵌入的 Visio 文件 + 预览图
# -----------------------------------------------------------------------------
_DRAWING_IDS = ('Visio.Drawing.15', 'Visio.Drawing.14', 'Visio.Drawing.11', 'Visio.Drawing.6')   # 新版本在前
_available = {}


def visio_available():
    """本机能不能调用 Visio, 以及 Visio 绘图对象在 Word 里的名字(ProgID). 装了 pywin32 和 Visio 才行.

    返回 ProgID; 不能用时返回 None. 结果只探测一次.
    """
    if 'progid' not in _available:
        _available['progid'] = None
        try:
            import winreg
        except ImportError:
            return None
        try:
            import win32com.client      # noqa: F401
        except ImportError:
            return None
        for progid in _DRAWING_IDS:
            try:
                winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, progid + '\\CLSID'))
            except OSError:
                continue
            _available['progid'] = progid
            break
    return _available['progid']


def _unique_flow_stem(name, out_dir, used_names=None):
    """生成同一输出目录内不重名的中间文件名前缀(Windows 大小写不敏感)."""
    base = _safe_name(name)
    stem = base
    idx = 2
    while True:
        key = stem.lower()
        busy = (used_names is not None and key in used_names) or any(
            os.path.exists(os.path.join(out_dir, f'flow_{stem}{ext}'))
            for ext in ('.png', '.vdx', '.vsd'))
        if not busy:
            if used_names is not None:
                used_names.add(key)
            return stem
        stem = f'{base}_{idx}'
        idx += 1


def make_flow(name, puml, out_dir, use_visio=True, timeout=120, session=None, scale=None,
              used_names=None):
    """画一个函数的流程图, 给 Word 文档用.

    返回 (预览图, Visio 文件, 宽, 高, 说明). 宽高是毫米. Visio 文件是 None 时说明流程图没能做成
    可编辑的 Visio 对象, 预览图是普通图片, 说明里写了原因.

    use_visio 为 False, 或者本机调用不了 Visio 时, 直接用现有的 PNG 流程图.
    session 给一个 VisioSession 时转换走它(常驻实例, 快很多); 不给就为这次转换单独启动、退出 Visio.
    scale 只影响 PNG 路径(输出倍数, 与界面"图片分辨率"一致); Visio 路径忽略它.
    used_names 可传入批次内的 set 避免不同函数名清洗/截断后碰撞覆盖.
    """
    safe = _unique_flow_stem(name, out_dir, used_names=used_names)
    png = os.path.join(out_dir, f'flow_{safe}.png')
    if not use_visio or visio_available() is None:
        flowchart.save_png(puml, png, scale if scale is not None else flowchart.OUTPUT_SCALE)
        return png, None, *_png_size_mm(png), ('' if not use_visio else '本机没有可调用的 Visio, 流程图是普通图片')
    vdx = os.path.join(out_dir, f'flow_{safe}.vdx')
    vsd = os.path.join(out_dir, f'flow_{safe}.vsd')
    doc = VdxDoc()
    _draw_page(doc, name, puml)
    doc.save(vdx)
    if session is not None:
        ok, why = session.convert(vdx, vsd, png)
    else:
        ok, why = to_vsd(vdx, vsd, png, timeout=timeout)
    if not ok:
        # Visio 转换失败: 不让整个文档生成不了, 这个函数的流程图退回成普通图片
        flowchart.save_png(puml, png)
        return png, None, *_png_size_mm(png), f'流程图没能转成 Visio 对象({why}), 已改用普通图片'
    # 预览图覆盖的是图上所有形状的范围, 不是整个页面: 连线由 Visio 布线后, 这个范围和排版算出的页面
    # 宽窄不一样了. 尺寸按预览图自己的比例算, 不然放进 Word 时图会被拉宽或者压扁
    return png, vsd, *_png_size_mm(png), ''


def _png_size_mm(path):
    """PNG 图片的宽高(毫米), 按图片自带的每英寸像素数换算; 没有就按 96 像素/英寸.

    超大流程图会超过 pillow 默认的解压炸弹上限; 用 flowchart.open_png 放宽后读取.
    """
    from . import flowchart
    with flowchart.open_png(path) as im:
        dpi = im.info.get('dpi')
        dpi = dpi[0] if dpi else 96
        return im.width / dpi * 25.4, im.height / dpi * 25.4
