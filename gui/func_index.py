#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# func_index.py
#
#   按目录扫描 C 源文件, 建立「函数名 → 定义位置」索引, 供「智能模式」使用.
#   扫描复用与生成相同的解码/解析路径, 但不画流程图、不写文档.
# -----------------------------------------------------------------------------

from __future__ import annotations

import contextlib
import io
import os
import re
import traceback
from dataclasses import dataclass, field


_MAX_SIG_LOOKBACK = 12
_MAX_DOXY_GAP = 1
_NON_SIG_START_RE = re.compile(r'^\s*(?:#|\}|//|/\*)')
_PARAM_CLEAN_RE = re.compile(r'/\*.*?\*/|//[^\n]*', re.S)


@dataclass(frozen=True)
class FuncEntry:
    """一条可生成的函数定义."""

    name: str
    file: str          # 绝对路径
    line: int          # 起始行号(与解析器 TK_START 一致)
    end_line: int = 0

    @property
    def key(self):
        return (self.name, self.file, self.line)

    def label(self, root=''):
        """列表显示: 函数名 + 相对路径:行号."""
        path = self.file
        if root:
            try:
                path = os.path.relpath(self.file, root)
            except ValueError:
                path = self.file
        path = path.replace('\\', '/')
        return f'{self.name}    {path}:{self.line}'


@dataclass
class ScanResult:
    """一次目录扫描的结果."""

    entries: list = field(default_factory=list)          # list[FuncEntry], 稳定顺序
    errors: list = field(default_factory=list)           # [(文件名或路径, 原因)]
    syntax_errors: list = field(default_factory=list)    # [(相对路径或基名, 报错条数, 示例列表)]
    file_count: int = 0
    skipped_empty: int = 0

    def by_name(self, ignore_case=False):
        """name -> [FuncEntry, ...]."""
        out = {}
        for e in self.entries:
            key = e.name.lower() if ignore_case else e.name
            out.setdefault(key, []).append(e)
        return out


def parse_name_list(text, ignore_case=False):
    """解析粘贴/导入的函数名名单: 一行一个, # 开头为注释, 空行忽略."""
    names = []
    seen = set()
    for raw in (text or '').splitlines():
        line = raw.strip()
        if not line or line.startswith('#'):
            continue
        # 允许 "foo()" / "foo ;" 等松散写法, 只取标识符开头一段
        token = line.split()[0]
        token = token.split('(')[0].strip().rstrip(';')
        key = token.lower() if ignore_case else token
        if not token or key in seen:
            continue
        seen.add(key)
        names.append(token)
    return names


def match_names(entries, names, ignore_case=False):
    """把名单里的名字对到索引条目.

    返回 (matched_entries按名单顺序展开重名, missing_names, dup_notes).
    dup_notes: [(name, count)] 同名多处被全部勾上时的提示.
    """
    by = {}
    for e in entries:
        key = e.name.lower() if ignore_case else e.name
        by.setdefault(key, []).append(e)

    matched = []
    missing = []
    dups = []
    seen_keys = set()
    for name in names:
        key = name.lower() if ignore_case else name
        found = by.get(key) or []
        if not found:
            missing.append(name)
            continue
        if len(found) > 1:
            dups.append((name, len(found)))
        for e in found:
            if e.key not in seen_keys:
                seen_keys.add(e.key)
                matched.append(e)
    return matched, missing, dups


def _build_name_prefilter(wanted, ignore_case):
    """构造预筛选函数: 判断源文件文本是否可能包含任意目标函数名."""
    ascii_names = set()
    other_names = []
    for name in wanted:
        if name.isascii() and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*', name):
            ascii_names.add(name)
        else:
            other_names.append(name)
    flags = re.IGNORECASE if ignore_case else 0
    rx = None
    id_rx = None
    if ascii_names:
        if len(ascii_names) <= 200:
            rx = re.compile(r'\b(?:' + '|'.join(re.escape(n) for n in sorted(ascii_names)) + r')\b',
                            flags)
        else:
            id_rx = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
    other_tuple = tuple(other_names)

    def may_contain(text):
        if rx is not None and rx.search(text) is not None:
            return True
        if id_rx is not None:
            hay = text.lower() if ignore_case else text
            if not ascii_names.isdisjoint(id_rx.findall(hay)):
                return True
        if other_tuple:
            hay = text.lower() if ignore_case else text
            if any(n in hay for n in other_tuple):
                return True
        return False

    return may_contain


def scan_directory(root, patterns, recursive, encoding='auto',
                   keyword=None, progress=None, should_cancel=None,
                   target_names=None, ignore_case=False):
    """扫描目录, 返回 ScanResult.

    progress(done_files, total_files, basename) 可选;
    should_cancel() 返回真时提前结束(已扫到的保留).
    target_names 传入时只保留名单内的函数定义(跳过不含目标名的文件, 大幅加速大工程扫描).
    """
    # 延迟导入, 避免环依赖; collect_files/decode 与界面共用
    from . import lwuitk

    root = os.path.normpath(os.path.abspath(root))
    result = ScanResult()
    if not os.path.isdir(root):
        result.errors.append((root, '不是有效的目录'))
        return result

    wanted = None
    may_contain = None
    if target_names is not None:
        wanted = {n.lower() if ignore_case else n for n in target_names if n}
        if not wanted:
            return result
        may_contain = _build_name_prefilter(wanted, ignore_case)

    files = lwuitk.collect_files([root], patterns, recursive)
    result.file_count = len(files)
    if not files:
        return result

    key_tmp = None
    try:
        doc = None

        def _ensure_doc():
            nonlocal doc, key_tmp
            if doc is not None:
                return doc
            from app.cmarkdown import CMarddownDoc
            from common.cglobal import TK_START, TK_END

            kw = keyword
            if kw:
                kw, key_tmp = lwuitk.prepare_keyword_file(kw)

            doc = CMarddownDoc({'verbose': False, 'debug': False, 'silent': 1},
                               keyword_file=kw or '', output_fname=os.devnull,
                               embedded=False)

            def extend_printer(name, header, exp, depth):
                if wanted is not None:
                    key = name.lower() if ignore_case else name
                    if key not in wanted:
                        return
                try:
                    start = int(exp[TK_START])
                    end = int(exp[TK_END])
                except (TypeError, ValueError, IndexError):
                    start, end = 0, 0
                # 当前文件路径挂在 doc 上, 由扫描循环写入
                path = getattr(doc, '_scan_file', '') or ''
                result.entries.append(FuncEntry(name=name, file=path, line=start, end_line=end))

            doc.extend_printer = extend_printer
            return doc

        for index, fn in enumerate(files, 1):
            if should_cancel and should_cancel():
                break
            base = os.path.basename(fn)
            if progress:
                try:
                    progress(index - 1, len(files), base)
                except Exception:
                    pass
            try:
                with open(fn, 'rb') as f:
                    text, _enc = lwuitk.decode_source(f.read(), encoding)
            except (OSError, UnicodeError) as e:
                if isinstance(e, UnicodeDecodeError) and encoding != 'auto':
                    why = f'按指定编码读取失败'
                elif isinstance(e, UnicodeDecodeError):
                    why = '文件编码无法识别'
                else:
                    why = f'无法读取: {e}'
                result.errors.append((base, why))
                continue
            if not lwuitk.has_code(text):
                result.skipped_empty += 1
                continue
            if may_contain is not None and not may_contain(text):
                continue
            doc = _ensure_doc()
            doc._scan_file = fn
            mark = len(result.entries)
            try:
                doc.lex.lexer.lineno = 1
            except Exception:
                pass
            import contextlib
            import io
            syn_buf = io.StringIO()
            try:
                with contextlib.redirect_stdout(syn_buf):
                    doc.parser.parse(text, debug=False)
            except Exception as e:
                # 回滚本文件解析中途已追加的半截条目
                del result.entries[mark:]
                result.errors.append((base, f'解析失败 {type(e).__name__}: {e}'))
                try:
                    doc.reset()
                except Exception:
                    doc.doc_reset()
                try:
                    doc.lex.lexer.lineno = 1
                except Exception:
                    pass
                continue
            syn_lines = [ln.strip() for ln in syn_buf.getvalue().splitlines()
                         if ln.strip().startswith('c syntax error at ')]
            if syn_lines:
                try:
                    rel_fn = os.path.relpath(fn, root).replace('\\', '/')
                except ValueError:
                    rel_fn = base
                result.syntax_errors.append((rel_fn, len(syn_lines), syn_lines[:5]))
            try:
                doc.reset()
            except Exception:
                doc.doc_reset()
            try:
                doc.lex.lexer.lineno = 1
            except Exception:
                pass

        if progress:
            try:
                progress(len(files), len(files), '')
            except Exception:
                pass
    finally:
        if key_tmp:
            try:
                os.unlink(key_tmp)
            except OSError:
                pass

    return result


def match_pending(pending, file_path, name, line, ignore_case=False):
    """生成时从待匹配列表取出一条: 优先 (文件,名,行) 精确, 否则同文件同名仅剩一条时放宽.

    pending: list[FuncEntry], 会被原地删除已匹配项.
    返回匹配到的 FuncEntry 或 None.
    """
    file_path = os.path.normpath(file_path)
    want = name.lower() if ignore_case else name
    for i, e in enumerate(pending):
        ename = e.name.lower() if ignore_case else e.name
        if os.path.normpath(e.file) == file_path and ename == want and e.line == line:
            return pending.pop(i)
    cands = [i for i, e in enumerate(pending)
             if os.path.normpath(e.file) == file_path
             and (e.name.lower() if ignore_case else e.name) == want]
    if len(cands) == 1:
        return pending.pop(cands[0])
    return None


# -----------------------------------------------------------------------------
#   智能模式: 按名单提取函数实现与 Doxygen 注释校验/补全
# -----------------------------------------------------------------------------
@dataclass
class ExtractedItem:
    """单个提取出的函数源码片段及注释校验结果."""

    entry: FuncEntry
    source_code: str
    doxygen_status: str = 'ok'    # 'ok' | 'missing' | 'invalid'
    doxygen_note: str = ''
    signature_preview: str = ''
    raw_header: str = ''


@dataclass
class ExtractReport:
    """写入 yy.mm.dd-hh.mm.ss.c 后的汇总报告."""

    out_path: str
    written: list = field(default_factory=list)          # list[ExtractedItem]
    missing: list = field(default_factory=list)          # list[str]
    fixed_doxygen: list = field(default_factory=list)    # [(name, 'rel:line', note)]
    errors: list = field(default_factory=list)           # [(file_or_name, reason)]
    skipped_dups: list = field(default_factory=list)     # list[str]


def _make_doxy_bundle():
    """创建独立的 Doxygen 解析器元组 (parser, elist, lexer)."""
    from clang import doxylex, doxyyacc
    lx = doxylex.doxylex()
    el = doxyyacc.elem_list()
    p, cm, lexer = doxyyacc.doxyyacc(mylexer=lx, elist=el)
    return p, cm, lexer


def _strip_comment_body(raw_comment):
    """去掉 /** 与 */ 及每行前导 '*', 对齐 clang/clex.py t_CCOMMENT 的处理."""
    s = (raw_comment or '').strip()
    if s.startswith('/**'):
        s = s[3:]
    elif s.startswith('/*-'):
        s = s[3:]
    elif s.startswith('/*'):
        s = s[2:]
    if s.endswith('*/'):
        s = s[:-2]
    return s.strip('*').strip()


def _clean_for_plain_comment(text):
    """把原注释内容转成安全的单星普通注释文本, 避免含 '*/' 或嵌套 '/*'."""
    s = (text or '').replace('*/', '* /').replace('/*', '/ *')
    return s.strip()


def _find_sig_start(lines, anchor_idx):
    """从 TK_START 行号向上有限回溯, 找到函数签名的真实起始行(0-based)."""
    n = len(lines)
    if n == 0:
        return 0
    idx = max(0, min(anchor_idx, n - 1))

    # 若锚点落在了纯 '{' 行, 先往上找签名最后一行
    while idx > 0 and lines[idx].strip() == '{':
        idx -= 1

    # 向上合并跨行的返回类型 / static / inline 等修饰符
    steps = 0
    while idx > 0 and steps < _MAX_SIG_LOOKBACK:
        prev = lines[idx - 1]
        ps = prev.strip()
        if not ps:
            break
        if _NON_SIG_START_RE.match(ps):
            break
        if ps.endswith((';', '}', '{', '*/', ':')):
            break
        # 防止把前一行尾注释 /* ... */ 当成签名
        if '*/' in ps or ps.startswith('/*') or ps.startswith('//'):
            break
        idx -= 1
        steps += 1
    return idx


def _find_body_end(lines, sig_start_idx, fallback_end_idx=None):
    """从签名起始行向后词法扫描花括号配对, 返回函数体右花括号所在行(0-based)."""
    n = len(lines)
    if n == 0:
        return 0
    in_block_comment = False
    in_string = False
    in_char = False
    escape = False
    depth = 0
    started = False

    for i in range(sig_start_idx, n):
        line = lines[i]
        j = 0
        ln = len(line)
        saw_decl_semi = False
        while j < ln:
            ch = line[j]
            nxt = line[j + 1] if j + 1 < ln else ''
            if in_block_comment:
                if ch == '*' and nxt == '/':
                    in_block_comment = False
                    j += 2
                    continue
                j += 1
                continue
            if in_string:
                if escape:
                    escape = False
                elif ch == '\\':
                    escape = True
                elif ch == '"':
                    in_string = False
                j += 1
                continue
            if in_char:
                if escape:
                    escape = False
                elif ch == '\\':
                    escape = True
                elif ch == "'":
                    in_char = False
                j += 1
                continue

            if ch == '/' and nxt == '/':
                break
            if ch == '/' and nxt == '*':
                in_block_comment = True
                j += 2
                continue
            if ch == '"':
                in_string = True
                j += 1
                continue
            if ch == "'":
                in_char = True
                j += 1
                continue
            if ch == '{':
                depth += 1
                started = True
            elif ch == '}' and started:
                depth -= 1
                if depth == 0:
                    return i
            elif ch == ';' and not started and depth == 0:
                # 纯声明没有函数体, 直接回退到 fallback
                saw_decl_semi = True
                break
            j += 1
        if not started and saw_decl_semi:
            # 仅当分号位于真实代码(非注释/字符串)且无 '{' 时, 才认为是纯声明并交给 fallback
            if fallback_end_idx is not None and 0 <= fallback_end_idx < n:
                return fallback_end_idx
    if fallback_end_idx is not None and 0 <= fallback_end_idx < n:
        return max(sig_start_idx, fallback_end_idx)
    return n - 1


def _extract_leading_comment(lines, sig_start_idx):
    """查找紧邻函数签名上方的注释块.

    返回 (start_idx, end_idx, raw_comment, kind), kind 为 'doxygen' | 'other' | 'none'.
    允许注释与函数签名之间最多隔 _MAX_DOXY_GAP 个空行.
    """
    j = sig_start_idx - 1
    gap = 0
    while j >= 0 and not lines[j].strip():
        gap += 1
        if gap > _MAX_DOXY_GAP:
            return None, None, '', 'none'
        j -= 1
    if j < 0:
        return None, None, '', 'none'

    line = lines[j].strip()
    # 块注释结尾
    if line.endswith('*/'):
        end_idx = j
        start_idx = j
        while start_idx >= 0:
            if '/*' in lines[start_idx]:
                break
            start_idx -= 1
        if start_idx < 0:
            return None, None, '', 'none'
        raw = '\n'.join(lines[start_idx:end_idx + 1])
        head = lines[start_idx].lstrip()
        kind = 'doxygen' if head.startswith('/**') else 'other'
        return start_idx, end_idx, raw, kind

    # 连续单行注释 //
    if line.startswith('//'):
        end_idx = j
        start_idx = j
        while start_idx > 0 and lines[start_idx - 1].strip().startswith('//'):
            start_idx -= 1
        raw = '\n'.join(lines[start_idx:end_idx + 1])
        return start_idx, end_idx, raw, 'other'

    return None, None, '', 'none'


def _signature_text(lines, sig_start_idx, body_end_idx):
    """截取函数签名文本(到首个 '{' 之前)."""
    buf = []
    for i in range(sig_start_idx, min(len(lines), body_end_idx + 1)):
        ln = lines[i]
        if '{' in ln:
            buf.append(ln.split('{', 1)[0])
            break
        buf.append(ln)
    return '\n'.join(buf).strip()


def _parse_params_and_return(sig_text):
    """从函数签名粗提取 (params_list, has_return_value)."""
    clean = _PARAM_CLEAN_RE.sub(' ', sig_text or '')
    clean = re.sub(r'\s+', ' ', clean).strip()
    lp = clean.find('(')
    rp = clean.rfind(')')
    if lp < 0 or rp < lp:
        return [], False
    ret_part = clean[:lp].strip()
    param_part = clean[lp + 1:rp].strip()
    # 去掉末尾函数名
    tokens = ret_part.split()
    ret_tokens = tokens[:-1] if len(tokens) > 1 else []
    ret_type = ' '.join(t for t in ret_tokens if t not in ('static', 'inline', 'extern', 'const'))
    has_ret = bool(ret_type) and ret_type != 'void'

    params = []
    if param_part and param_part != 'void':
        for item in param_part.split(','):
            p = item.strip()
            if not p or p == '...':
                continue
            # 去掉数组下标后缀
            p = re.sub(r'\[[^\]]*\]', '', p).strip()
            m = re.search(r'([A-Za-z_][A-Za-z0-9_]*)\s*$', p)
            if m:
                pname = m.group(1)
                if pname != 'void':
                    params.append(pname)
    return params, has_ret


def validate_doxygen(raw_comment, kind='doxygen', doxy_bundle=None):
    """校验前置注释是否为合法 Doxygen 函数头.

    返回 (status, reason): status 为 'ok' | 'missing' | 'invalid'.
    """
    if not raw_comment or kind == 'none':
        return 'missing', '缺少 Doxygen 注释头'
    if kind != 'doxygen':
        return 'missing', '函数上方为普通注释, 缺少 /** ... */ Doxygen 注释头'

    body = _strip_comment_body(raw_comment)
    if not body:
        return 'invalid', 'Doxygen 注释头内容为空'

    if doxy_bundle is None:
        doxy_bundle = _make_doxy_bundle()
    p, elist, lexer = doxy_bundle
    del elist[:]
    buf = io.StringIO()
    err = None
    with contextlib.redirect_stdout(buf):
        try:
            p.parse(body + '\n', lexer=lexer)
        except Exception as e:
            err = f'{type(e).__name__}: {e}'
    out = buf.getvalue()
    elems = list(elist)
    del elist[:]

    if err:
        return 'invalid', f'Doxygen 解析异常: {err}'
    if 'doxy syntax error' in out.lower():
        return 'invalid', 'Doxygen 语法错误'
    if not elems:
        return 'invalid', 'Doxygen 注释头缺少有效标签(如 @brief)'
    briefs = [v.strip() for k, v in elems if k.lower() == 'brief' and (v or '').strip()]
    if not briefs:
        return 'invalid', 'Doxygen 注释头缺少 @brief 说明'
    return 'ok', ''


def build_default_doxygen(name, sig_text='', orig_note=''):
    """生成符合内核 doxylex / cgrammar 规范的默认 Doxygen 注释头."""
    params, has_ret = _parse_params_and_return(sig_text)
    out = [
        '/**',
        f' * @brief {name} (自动补充默认注释头)',
    ]
    for pname in params:
        out.append(f' * @param {pname} 待补充说明')
    out.append(f' * @return {"待补充返回值说明" if has_ret else "无"}')
    if orig_note:
        cleaned = _clean_for_plain_comment(orig_note)
        # 逐行放入普通单星备注中, 避免 Doxygen 语法污染
        note_lines = [ln.strip() for ln in cleaned.splitlines() if ln.strip()]
        if note_lines:
            out.append(' * @details 原注释内容待人工核对')
    out.append(' */')
    return '\n'.join(out)


def _format_plain_backup_comment(orig_comment):
    """把原非标准/不合法注释转为普通 /* ... */ 备份注释(不干扰 /** 解析)."""
    cleaned = _clean_for_plain_comment(orig_comment)
    if not cleaned:
        return ''
    lines = cleaned.splitlines()
    if len(lines) == 1:
        return f'/* 原注释保留: {lines[0].strip()} */'
    body = '\n'.join(' * ' + ln.strip() for ln in lines)
    return '/* 原注释保留:\n' + body + '\n */'


def extract_function_source(text, entry, doxy_bundle=None):
    """从源码文本中提取单个函数定义(含 Doxygen 注释头), 缺失/不合法时补默认头."""
    norm_text = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    lines = norm_text.split('\n')
    anchor = max(0, int(entry.line) - 1) if entry.line else 0
    fallback_end = (int(entry.end_line) - 1) if entry.end_line else None
    sig_start = _find_sig_start(lines, anchor)
    body_end = _find_body_end(lines, sig_start, fallback_end)
    sig_text = _signature_text(lines, sig_start, body_end)
    sig_preview = re.sub(r'\s+', ' ', sig_text).strip()
    if len(sig_preview) > 96:
        sig_preview = sig_preview[:93] + '...'

    _cstart, _cend, raw_comment, kind = _extract_leading_comment(lines, sig_start)
    status, note = validate_doxygen(raw_comment, kind=kind, doxy_bundle=doxy_bundle)
    func_body = '\n'.join(lines[sig_start:body_end + 1]).rstrip()

    if status == 'ok':
        code = raw_comment.rstrip() + '\n' + func_body
    else:
        default_hdr = build_default_doxygen(entry.name, sig_text, raw_comment)
        backup = _format_plain_backup_comment(raw_comment) if raw_comment else ''
        parts = [p for p in (backup, default_hdr, func_body) if p]
        code = '\n'.join(parts)

    return ExtractedItem(
        entry=entry,
        source_code=code,
        doxygen_status=status,
        doxygen_note=note,
        signature_preview=sig_preview,
        raw_header=raw_comment,
    )


def read_signature_preview(file_path, entry, encoding='auto', file_texts=None):
    """读取某个函数条目的签名首行预览(供重名选择弹窗使用)."""
    from . import lwuitk
    ap = os.path.normpath(os.path.abspath(file_path))
    text = None
    if file_texts is not None and ap in file_texts:
        text = file_texts[ap]
    else:
        try:
            with open(ap, 'rb') as f:
                text, _enc = lwuitk.decode_source(f.read(), encoding)
            if file_texts is not None:
                file_texts[ap] = text
        except (OSError, UnicodeError):
            return entry.name
    norm = (text or '').replace('\r\n', '\n').replace('\r', '\n')
    lines = norm.split('\n')
    anchor = max(0, int(entry.line) - 1) if entry.line else 0
    fallback_end = (int(entry.end_line) - 1) if entry.end_line else None
    sig_start = _find_sig_start(lines, anchor)
    body_end = _find_body_end(lines, sig_start, fallback_end)
    sig = re.sub(r'\s+', ' ', _signature_text(lines, sig_start, body_end)).strip()
    return sig[:96] + ('...' if len(sig) > 96 else '') if sig else entry.name


def group_matches_by_name(entries, names, ignore_case=False):
    """按用户输入名单分组匹配结果.

    返回 (single_entries, dup_groups, missing_names):
      single_entries: list[FuncEntry]  唯一命中的条目(按名单顺序)
      dup_groups: list[(req_name, list[FuncEntry])]  存在多处实现的分组
      missing_names: list[str]  未找到的函数名
    """
    by = {}
    for e in entries:
        key = e.name.lower() if ignore_case else e.name
        by.setdefault(key, []).append(e)

    single = []
    dups = []
    missing = []
    for name in names:
        key = name.lower() if ignore_case else name
        found = by.get(key) or []
        if not found:
            missing.append(name)
        elif len(found) == 1:
            single.append(found[0])
        else:
            dups.append((name, list(found)))
    return single, dups, missing


def write_extracted_c(out_path, entries, root_dir='', encoding='auto',
                      missing_names=(), scan_errors=(), skipped_dups=(),
                      file_texts=None):
    """提取给定 FuncEntry 列表的源码并写入统一的 UTF-8 .c 文件.

    若 entries 为空, 不生成空文件, 只返回报告.
    """
    from . import lwuitk

    report = ExtractReport(
        out_path=out_path,
        missing=list(missing_names),
        errors=list(scan_errors),
        skipped_dups=list(skipped_dups),
    )
    if not entries:
        return report

    cache = dict(file_texts) if file_texts is not None else {}
    doxy_bundle = _make_doxy_bundle()
    chunks = [
        '/* 由 cdocgen 智能模式自动提取, 文件编码 UTF-8 */',
    ]

    for e in entries:
        ap = os.path.normpath(os.path.abspath(e.file))
        if ap not in cache:
            try:
                with open(ap, 'rb') as f:
                    text, _enc = lwuitk.decode_source(f.read(), encoding)
                cache[ap] = text
            except (OSError, UnicodeError) as exc:
                report.errors.append((os.path.basename(ap), f'无法读取: {exc}'))
                continue

        rel = ap
        if root_dir:
            try:
                rel = os.path.relpath(ap, root_dir)
            except ValueError:
                rel = ap
        rel = rel.replace('\\', '/')

        item = extract_function_source(cache[ap], e, doxy_bundle=doxy_bundle)
        # 来源标记必须用普通单星注释 /* ... */, 不能用 /** 或 /*-
        chunks.append(f'/* source: {rel}:{e.line} */')
        chunks.append(item.source_code)
        report.written.append(item)
        if item.doxygen_status != 'ok':
            report.fixed_doxygen.append((e.name, f'{rel}:{e.line}', item.doxygen_note))

    if not report.written:
        return report

    parent = os.path.dirname(os.path.abspath(out_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(out_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write('\n\n'.join(chunks) + '\n')
    return report
