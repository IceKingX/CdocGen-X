# -*- coding: utf-8 -*-
# -----------------------------------------------------------------------------
# word_out.py
#
#   生成 Word 版的详细设计文档(.docx): 每个函数一小节, 里面是函数说明表和流程图.
#
#   做法: 读一份 Word 模板(templates/detail_design.docx). 模板里用书签 dd_begin...dd_end 圈出了
#   "一个函数长什么样"的样板: 标题、函数说明表的标题和表题、8 行的表格、"程序流程"的标题、
#   放图的位置、图题. 生成时每个函数复制一份样板来填, 最后把样板换成所有函数的内容.
#   标题的编号(5.1、5.1.1…)和题注(表1、图1…)由 Word 的自动编号接续, 这里不用管.
#
#   流程图有两种放法, 由 draw 参数决定(见 build):
#     - 可双击编辑的 Visio 对象: 数据部分是 Visio 存的 .vsd 文件, 显示用一张预览图. 需要装 Visio.
#     - 普通图片.
# -----------------------------------------------------------------------------

import copy
import os
import re
import shutil
import tempfile

import docx
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import Part
from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls
from docx.shared import Emu
from docx.text.paragraph import Paragraph

from .visio_out import template_path

W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
XML_SPACE = '{http://www.w3.org/XML/1998/namespace}space'
R_EMBED = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed'   # 图片元素上引用图片关系的属性
_TEMPLATE = template_path('detail_design.docx')
TABLE_ROWS = ('proto', 'brief', 'param', 'return', 'fcall', 'gvarin', 'gvarout', 'details')   # 表格 8 行对应的字段
NAME_ROWS = ('fcall', 'gvarin', 'gvarout')   # 这几行的内容是一组名字: 内核为了对齐把它们排成两列, 表格里要拆成一行一个
BLOCK = 7                       # 样板的元素个数: 标题, 表标题, 表题, 表格, 流程标题, 放图的段落, 图题
PROGID = 'Visio.Drawing.11'     # Visio 绘图对象在 Word 里的名字
OLE_TYPE = 'application/vnd.openxmlformats-officedocument.oleObject'


class WordError(Exception):
    """Word 文档没能生成"""


def require_docx():
    """检查能不能生成 Word 文档(需要 python-docx 库和模板). 不行时抛 WordError"""
    try:
        import docx      # noqa: F401
    except ImportError:
        raise WordError('这个 Python 里没有 python-docx 库, 生成不了 Word 文档.\n'
                        '请先安装: pip install python-docx')
    if not os.path.isfile(_TEMPLATE):
        raise WordError(f'找不到 Word 模板 { _TEMPLATE }\n请重新安装本工具')


def clean(text, split_names=False):
    """函数说明里的一项整理成适合放进表格的文字, 返回行列表.

    内核把函数头的各项排过版: 一项里可能有多行, 行里用一串空格对齐.
    split_names 为 True 时(内容是一组名字, 如引用函数), 把连续的两个以上空格当作分隔, 拆成一行一个名字;
    否则只把连续的空格合并成一个, 保留原来的换行.
    """
    lines = []
    for line in (text or '').splitlines():
        if split_names:
            lines.extend(part.strip() for part in re.split(r'\s{2,}', line.strip()) if part.strip())
        else:
            line = re.sub(r'\s{2,}', ' ', line.strip())
            if line:
                lines.append(line)
    return lines


def _bookmarks(el):
    return [b.get(W + 'name') for b in el.iter(W + 'bookmarkStart')]


# -----------------------------------------------------------------------------
#   模板
# -----------------------------------------------------------------------------
def load_template(template=_TEMPLATE):
    """打开模板. 返回 (文档对象, 样板元素列表). 样板是 dd_begin 所在的元素起, 到 dd_end 前一个元素止"""
    try:
        d = docx.Document(template)
    except Exception as e:
        raise WordError(f'读不了 Word 模板 {template}: {e}')
    els = list(d.element.body.iterchildren())
    begin = next((i for i, el in enumerate(els) if 'dd_begin' in _bookmarks(el)), None)
    end = next((i for i, el in enumerate(els) if 'dd_end' in _bookmarks(el)), None)
    if begin is None or end is None:
        raise WordError('Word 模板里找不到自动区域(书签 dd_begin 到 dd_end), 没法确定每个函数的样板')
    sample = els[begin:end]
    if len(sample) < BLOCK or sample[3].tag != W + 'tbl':
        raise WordError(f'Word 模板的自动区域里应该是 {BLOCK} 个元素(第 4 个是函数说明表), '
                        f'现在是 {len(sample)} 个')
    return d, sample


def _strip_bookmarks(el):
    """去掉元素里的书签. 每个函数都复制一份样板, 书签留着会重名, Word 会认为文档已损坏"""
    for tag in ('bookmarkStart', 'bookmarkEnd'):
        for mark in list(el.iter(W + tag)):
            mark.getparent().remove(mark)


# -----------------------------------------------------------------------------
#   改文字
# -----------------------------------------------------------------------------
def _set_text(p, text):
    """把一个段落里的文字换成新的.

    有文字片段时, 改第一个(保留它的字体、字号等格式), 其余的清空; 一个都没有时(模板里的空单元格)
    新建一个文字片段, 格式用段落的默认格式.
    """
    ts = list(p.iter(W + 't'))
    if not ts:
        p.append(parse_xml(f'<w:r {nsdecls("w")}><w:t xml:space="preserve"></w:t></w:r>'))
        ts = list(p.iter(W + 't'))
    ts[0].text = text
    ts[0].set(XML_SPACE, 'preserve')
    for t in ts[1:]:
        t.text = ''


def _fill_cell(cell, lines):
    """往表格的一个单元格填多行文字: 每一行是一个段落, 格式照抄单元格里原来的段落"""
    paras = cell.findall(W + 'p')
    if not paras:
        raise WordError('模板里函数说明表的单元格里没有段落')
    model = paras[0]
    for p in paras[1:]:
        cell.remove(p)
    _set_text(model, lines[0] if lines else '')
    for line in lines[1:]:
        p = copy.deepcopy(model)
        cell.append(p)
        _set_text(p, line)


# -----------------------------------------------------------------------------
#   放流程图
# -----------------------------------------------------------------------------
def _image_size(width, height):
    """流程图按比例缩小到能放进一页: 宽不超过 150 毫米, 高不超过 215 毫米"""
    width = max(float(width or 0), 1e-3)
    height = max(float(height or 0), 1e-3)
    ratio = min(150 / width, 215 / height, 1.0)
    return Emu(int(width * 36000 * ratio)), Emu(int(height * 36000 * ratio))    # 1 毫米 = 36000 EMU


def _put_picture(d, p_el, image, width, height):
    """往段落里放一张普通图片. p_el 是 <w:p> 元素"""
    w_emu, h_emu = _image_size(width, height)
    Paragraph(p_el, d).add_run().add_picture(image, width=w_emu, height=h_emu)


def _put_visio(d, p_el, vsd, image, width, height, progid=PROGID):
    """往段落里放一个可双击编辑的 Visio 对象.

    vsd 是 Visio 存的绘图文件(.vsd)——它本身就是 Visio 绘图对象的 OLE 数据, 原样嵌进文档;
    image 是显示用的预览图. 两者缺一不可. p_el 是放图的 <w:p> 元素.
    """
    run = Paragraph(p_el, d).add_run()
    # 宽高都要显式给出: 只给宽度的话, 高度会按预览图自己的宽高比来算, 流程图可能高过一页
    run.add_picture(image, width=_image_size(width, height)[0], height=_image_size(width, height)[1])
    rId_img = run._r.xpath('.//a:blip')[0].get(R_EMBED)
    if not rId_img:
        raise WordError('没能登记流程图的预览图')
    extent = run._r.xpath('.//wp:extent')[0]
    cx, cy = int(extent.get('cx')), int(extent.get('cy'))
    run._r.getparent().remove(run._r)        # 图片本身不要, 只留下它登记的图片关系

    doc_part = d.part
    # 这是文档里第几个嵌入对象: 编号用它来算, 连续且不重复
    n = 1 + sum(1 for part in doc_part.package.parts if '/embeddings/oleObject' in str(part.partname))
    with open(vsd, 'rb') as f:
        ole = Part(PackURI(f'/word/embeddings/oleObject{n}.bin'), OLE_TYPE, f.read(), doc_part)
    rId_ole = doc_part.relate_to(ole, RT.OLE_OBJECT)
    shape_id = f'_x0000_i{1025 + n}'
    xml = (
        f'<w:r {nsdecls("w")}>'
        '<w:object xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office">'
        f'<v:shape id="{shape_id}" type="#_x0000_t75" style="width:{cx // 12700}pt;height:{cy // 12700}pt" o:ole="">'
        f'<v:imagedata r:id="{rId_img}" o:title=""/></v:shape>'
        f'<o:OLEObject Type="Embed" ProgID="{progid}" ShapeID="{shape_id}" DrawAspect="Content" '
        f'ObjectID="_{1700000000 + n}" r:id="{rId_ole}"/></w:object></w:r>')
    p_el.append(parse_xml(xml))


# -----------------------------------------------------------------------------
#   生成
# -----------------------------------------------------------------------------
def build(funcs, out, template=_TEMPLATE, draw=None, progress=None, progid=None):
    """生成 Word 文档, 返回 (函数个数, [(函数名, 流程图没能做成 Visio 对象的原因)]).

    funcs:    [(函数名, 说明信息的字典, 流程图的 PlantUML 文本)]
    out:      输出的 .docx 文件
    draw:     画流程图的函数 draw(函数名, PlantUML 文本, 输出目录) -> (预览图, .vsd 文件或 None, 宽, 高, 说明).
              宽高是毫米. 不给 draw 时流程图的位置是空的.
    progress: 回调函数 progress(当前第几个函数(从 1 开始), 函数总数, 当前函数名), 用来显示进度.
    progid:   Visio 绘图对象在 Word 里的名字, 由 visio_out.visio_available() 给出. 不给时用 Visio 2010 的.
    """
    if not funcs:
        raise WordError('没有函数, 没法生成 Word 文档')
    d, sample = load_template(template)
    body = d.element.body
    anchor = sample[0]                      # 样板的第一个元素, 新内容插在它前面
    count, fallback = 0, []
    # 画流程图的中间文件(.vdx/.vsd/预览图)放在临时目录里, 读进文档后就删掉, 不留在输出目录里
    work_dir = tempfile.mkdtemp(prefix='cdocgen_word_')
    try:
        return _fill(d, sample, funcs, out, draw, progress, progid, work_dir)
    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


def _fill(d, sample, funcs, out, draw, progress, progid, work_dir):
    body = d.element.body
    anchor = sample[0]                      # 样板的第一个元素, 新内容插在它前面
    count, fallback = 0, []
    for name, header, puml in funcs:
        count += 1
        if progress:
            progress(count, len(funcs), name)
        block = [copy.deepcopy(el) for el in sample]
        for el in block:
            _strip_bookmarks(el)
        title, _, _, table, _, pic_para, _ = block
        _set_text(title, name)              # 标题: 函数名
        rows = table.findall(W + 'tr')
        if len(rows) < len(TABLE_ROWS):
            raise WordError('Word 模板里的函数说明表不足 8 行')
        for row, key in zip(rows, TABLE_ROWS):
            _fill_cell(row.findall(W + 'tc')[1], clean(header.get(key), split_names=key in NAME_ROWS))
        if draw is not None:
            image, vsd, width, height, why = draw(name, puml, work_dir)
            if vsd:
                _put_visio(d, pic_para, vsd, image, width, height, progid or PROGID)
            else:
                _put_picture(d, pic_para, image, width, height)
                # why 为空表示用户本来就选了 PNG, 不是 Visio 降级, 不算失败
                if why:
                    fallback.append((name, why))
            _keep_with_caption(pic_para)
        for el in block:
            anchor.addprevious(el)
    for el in sample:
        body.remove(el)
    _drop_trailing_blanks(body)
    try:
        d.save(out)
    except OSError as e:
        # 原样抛出: 界面靠 PermissionError 判断"输出文件正被其他程序打开"
        raise
    except Exception as e:
        raise WordError(f'Word 文档没能保存到 {out}: {e}')
    if progress:
        progress(count, len(funcs), '')
    return count, fallback


def _keep_with_caption(p_el):
    """让放流程图的段落"与下段同页".

    流程图占满一页时, 下面的图题放不下, 会被单独挤到下一页, 图和图题就分开了.
    设了之后 Word 会把图连同图题一起挪到下一页.
    """
    ppr = p_el.find(W + 'pPr')
    if ppr is None:
        ppr = parse_xml(f'<w:pPr {nsdecls("w")}/>')
        p_el.insert(0, ppr)
    if ppr.find(W + 'keepNext') is None:
        # 按规范, 段落属性里的元素有固定顺序: keepNext 紧跟在 pStyle 之后, 排在其余元素之前
        pos = 1 if len(ppr) and ppr[0].tag == W + 'pStyle' else 0
        ppr.insert(pos, parse_xml(f'<w:keepNext {nsdecls("w")}/>'))


def _is_blank(el):
    """一个段落是不是空段落: 没有文字、图、分页符"""
    if el.tag != W + 'p':
        return False
    if any((t.text or '').strip() for t in el.iter(W + 't')):
        return False
    return all(next(el.iter(W + tag), None) is None for tag in ('drawing', 'pict', 'object', 'br', 'fldChar'))


def _drop_trailing_blanks(body):
    """去掉文档末尾的空段落.

    模板在自动区域后面留了几个空段落, 填完内容后它们会被挤到新的一页上, 文档末尾多出一页空白.
    从最后一个元素往前逐个看: 是空段落就去掉, 碰到有内容的元素就停. 页面设置(节属性)不动.
    """
    el = body[-1] if len(body) else None
    if el is not None and el.tag == W + 'sectPr':      # 节属性可能单独放在最后
        el = el.getprevious()
    while el is not None and _is_blank(el):
        prev = el.getprevious()
        body.remove(el)
        el = prev
