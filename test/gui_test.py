#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# gui_test.py
#
#   桌面版界面(gui/lwuitk.py)的自测: 不需要人工点击, 在隐藏的窗口中驱动完整的生成过程,
#   并与命令行版的输出逐字节比对.
#
#   用法:  build\venv\Scripts\python.exe test\gui_test.py
#
#   检查项:
#     1. 普通模式: 界面生成的文件与命令行版 cdocgen.py 的输出逐字节一致
#     2. 流程图嵌入为在线图片链接(-e): 同上; 输出目录不存在时自动创建
#     3. 详细模式: 同上, 且日志中带有解析器自己打印的内容
#     4. 关键字文件: 含 UTF-8 中文注释和 BOM 的文件, 命令行版会悄悄忽略,
#        桌面版应能自动转码后正常使用
#     5. 添加目录: 按文件类型递归收集, 重复添加不产生重复项;
#        拖进窗口: 常规模式加入文件和文件夹, 智能模式只改代码目录; 生成中忽略
#     6. 生成期间: 界面保持响应, 窗口的反复创建销毁不会让进程崩溃,
#        状态栏显示解析进度, 函数很多时日志折叠
#     7. 启动参数的解析
#     8. 使用说明: 打开图片内嵌的 HTML 说明书
#     9. 源文件编码: 命令行版会读成乱码的 UTF-8 文件, 桌面版能读对;
#        GBK 文件的结果与命令行版一致; 带 BOM 的文件; 也可以手动指定编码
#    10. 个别文件有问题(空文件, 只有注释, 内容不完整, 语法报错, 无法识别编码)时,
#        其余文件照常生成, 并且有明确的提示
#    11. 覆盖确认: 用户选择不覆盖时不生成
#    12. 流程图保存为图片(默认方式): 每个函数一张 PNG 放在输出文件旁边, 文档里引用图片,
#        其余内容与命令行版一致; 同名函数、画不出来、缺少绘图库等情况
#    13. switch 的几种常见写法: case 的内容用花括号括起来、分支不带 break、default 写在最前面、
#        注释的横线或星号后面没留空格(以前会丢掉分支里的内容, 或者让解析器崩溃)
#    14. 流程图的版式(判断框自上而下排成阶梯), 以及太大的图片的处理
#    15. 函数头注释里带方向的参数(@param[in] 这类 doxygen 写法, 以前参数栏是错的)
#    16. 输出 Word 文档: 说明表和流程图填进 Word 模板, 输出文件的后缀和设置随之变化;
#        没装 Visio 时流程图是普通图片, 并有提示(自测按"没有 Visio"来进行)
#    17. Visio 输出的连线整理: 汇合的收尾段接进支路, 线的两端都落在框上并带箭头,
#        同一对框之间没有重复的连线; 写出的 .vdx 用静态粘接(不带动态连接线主控形状)
#    20. 窗口刚打开时, 「详细输出」等开关文字已经画在屏幕上; 切换模式后仍然可见
#
#   第 1~11 节需要与命令行版逐字节比对, 所以都把流程图选成"PlantUML 代码".
#
#   如果界面失去响应, 脚本会在 3 分钟后打印各线程的调用栈并退出.
# -----------------------------------------------------------------------------

import filecmp
import gc
import json
import os
import re
import subprocess
import sys
import tempfile
import tkinter as tk
import xml.etree.ElementTree as ET
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import gui.lwuitk as lwuitk  # noqa: E402
from gui import flowchart, func_index, update as app_update, visio_out  # noqa: E402

SAMPLE_A = '''/**
 * @brief sync_adjust 根据距离校正交叉点
 * @param dis 简单的距离
 * @param type 类型
 * @return 交叉点校正的数量
 */
int16_t sync_adjust(uint16_t dis, int16_t type)
{
\tint16_t index;
\t/*- 计数加一 */
\t_sync_count++;
\t/*- 类型合法? */
\tif (type >= 0) {
\t\t/*- 获取同步点 */
\t\tindex = sync_get_index(type, count - last_sync_dis, NULL);
\t} else {
\t\t/*- 非法类型 */
\t\tindex = -1;
\t}
\treturn index;
}

/**
 * @brief scan_all 扫描所有条目
 * @param num 条目数量
 * @return 0 成功
 */
int scan_all(int num)
{
\t/*- 索引置0;是否尾部?;索引递增 */
\tfor (i = 0; i < num; i++) {
\t\t/*- 取状态 */
\t\tst = get_state(i);
\t}
\treturn 0;
}
'''

SAMPLE_GBK = '''/** @brief gbk_fn GBK编码文件里的函数 */
void gbk_fn(void)
{
\t/*- 中文注释 */
\tdo_work();
}
'''

# "干活"的 UTF-8 字节恰好能拼成合法的 GBK, 命令行版"先按 GBK 读"会把它读成"骞叉椿"
SAMPLE_GANHUO = '''void ganhuo(void)
{
\t/*- 干活 */
\twork();
}
'''

SAMPLE_B = '''/** @brief b_fn 子目录里的函数 */
void b_fn(void)
{
\t/*- 干活 */
\twork();
}
'''

SAMPLE_KWD = '''/**
 * @brief k1 使用自定义类型
 * @param buf 缓冲区
 */
void k1(U8 *buf)
{
\t/*- 设置模式 */
\tU8 mode = 1;
\t/*- 模式为1? */
\tif (mode == 1) {
\t\t/*- 清缓冲 */
\t\tbuf[0] = 0;
\t}
}
'''

# 用了自定义类型却没有关键字文件: 解析器报语法错误, 这个函数不会出现在文档里
SAMPLE_BADTYPE = '''/** @brief badtype 用了自定义类型 */
int badtype(U8 x)
{
\t/*- 干活 */
\treturn x;
}
'''

KEYWORD_TEXT = '# 自定义关键字 = 标准关键字\nU8=INT\n'

# 流程结构比较全的函数: if / 多支路的 switch / for / while(里面有 break 和 continue) / do-while
SAMPLE_FLOW = '''/**
 * @brief msg_recv 处理一帧
 * @param buf 数据缓冲区
 * @param len 长度
 * @return 0 成功
 */
int msg_recv(unsigned char *buf, int len)
{
\t/*- 按类型处理 */
\tswitch (type) {
\tcase 1: /*-< 心跳帧 */
\t\t/*- 应答 */
\t\treply();
\t\tbreak;
\tcase 2: /*-< 数据帧 */
\tcase 3: /*-< 控制帧 */
\t\t/*- 保存 */
\t\tsave(buf, len);
\t\tbreak;
\tdefault: /*-< 其它类型 */
\t\t/*- 计数 */
\t\tunknown++;
\t\tbreak;
\t}
\t/*- 逐字节校验;还有字节?;取下一个 */
\tfor (i = 0; i < len; i++) {
\t\t/*- 累加 */
\t\tcrc += buf[i];
\t}
\t/*- 逐个处理 */
\twhile (pending > 0) {
\t\t/*- 结束? */
\t\tif (done()) {
\t\t\t/*- 跳出循环 */
\t\t\tbreak;
\t\t}
\t\t/*- 取一个 */
\t\titem = pop();
\t\t/*- 有效? */
\t\tif (item == NULL) {
\t\t\t/*- 跳过 */
\t\t\tcontinue;
\t\t}
\t\t/*- 处理 */
\t\thandle(item);
\t}
\t/*- 重试 */
\tdo {
\t\t/*- 发送 */
\t\tsend_once();
\t} while (failed());
\treturn 0;
}
'''

SAMPLE_DUP = '''/** @brief dup 两个文件里的同名函数 */
void dup(void)
{
\t/*- 干活 */
\twork();
}
'''

# switch 的几种常见写法. 解析器以前只认"case 的内容和 break 都直接写在 switch 里":
# 内容用花括号括起来(break 跟着被括在里面)或者分支不带 break 时, 整个分支被画成空的;
# default 写在最前面时输出的 PlantUML 语法是错的; switch 里一个分支都没有时解析器直接崩溃
SAMPLE_SWITCH = '''/** @brief brace_case case 的内容用花括号括起来, 里面还有嵌套的 switch 和循环 */
void brace_case(int type, int num)
{
\tint i;
\t/*- 分发 */
\tswitch (type) {
\t/*- 甲 */
\tcase 1:
\t{
\t\t/*- 内层分发 */
\t\tswitch (num) {
\t\t/*- 小 */
\t\tcase 0:
\t\t\t/*- 清零 */
\t\t\tclr();
\t\t\tbreak;
\t\t/*- 大 */
\t\tdefault:
\t\t\t/*- 逐个处理 */
\t\t\tfor (i = 0; i < num; i++) {
\t\t\t\t/*- 处理 */
\t\t\t\twork(i);
\t\t\t}
\t\t\tbreak;
\t\t}
\t\tbreak;
\t}
\t/*- 乙 */
\tcase 2:
\t\t/*- 乙的活 */
\t\tsecond();
\t/*- 丙: 接着往下做 */
\tcase 3:
\t\t/*- 丙的活 */
\t\tthird();
\t}
}

/** @brief default_first default 写在最前面 */
void default_first(int type)
{
\t/*- 分发 */
\tswitch (type) {
\tdefault: /*-< 兜底 */
\t\t/*- 计数 */
\t\tcnt++;
\t\tbreak;
\t/*- 空分支 */
\tcase 1:
\t\tbreak;
\t}
}

/** @brief tight_comment 注释的横线或星号后面没留空格 */
void tight_comment(void)
{
\t/*-申请远程筛选*/
\tapply();
\t/*-**两颗星**/
\ttwo();
}

/** @brief empty_brace case 后面是一对空的花括号 */
void empty_brace(int type)
{
\t/*- 分发 */
\tswitch (type) {
\t/*- 一 */
\tcase 1:
\t{
\t}
\t}
}

/** @brief empty_switch switch 里一个分支都没有 */
void empty_switch(int type)
{
\t/*- 分发 */
\tswitch (type) {
\t}
\t/*- 之后 */
\tafter();
}

/** @brief sw_in_loop 循环里的 switch break 只结束 switch, 不是跳出循环 */
void sw_in_loop(int type)
{
\t/*- 还有? */
\twhile (pending > 0) {
\t\t/*- 按类型 */
\t\tswitch (type) {
\t\tcase 1: /*-< 甲 */
\t\t\t/*- 甲的活 */
\t\t\twork_a();
\t\t\tbreak;
\t\tdefault: /*-< 其它 */
\t\t\t/*- 其它活 */
\t\t\twork_b();
\t\t\tbreak;
\t\t}
\t\t/*- 收尾 */
\t\tfinish_one();
\t}
\t/*- 之后 */
\tafter();
}

/** @brief loop_in_sw switch 里的循环 break 仍应跳出该循环 */
void loop_in_sw(int type)
{
\t/*- 分发 */
\tswitch (type) {
\tcase 1: /*-< 带循环 */
\t\t/*- 还有? */
\t\twhile (pending > 0) {
\t\t\t/*- 结束? */
\t\t\tif (done()) {
\t\t\t\t/*- 跳出循环 */
\t\t\t\tbreak;
\t\t\t}
\t\t\t/*- 干活 */
\t\t\twork();
\t\t}
\t\tbreak;
\tdefault: /*-< 其它 */
\t\t/*- 其它活 */
\t\tother();
\t\tbreak;
\t}
\t/*- 之后 */
\tafter();
}
'''

# 函数头注释里带方向的参数(doxy 风格). 内核以前把方括号里的方向当成了参数名,
# 参数栏里是一条没有说明的参数, 外加一条"[in] : ..."这样的垃圾
SAMPLE_PARAM = '''/**
 * @brief p1 方向后面带着类型和指针符号
 * @param[in] unsigned short wTrainID 列车号
 * @param[out] unsigned char *buf 输出缓冲区
 * @param[in,out] unsigned long *len 长度
 * @return 0 成功
 */
int p1(unsigned short wTrainID, unsigned char *buf, unsigned long *len)
{
\t/*- 写入 */
\tbuf[wTrainID] = (unsigned char)(*len);
\treturn 0;
}

/**
 * @brief p2 方向后面只有参数名
 * @param[in] a 输入
 * @param[out] b 输出
 * @return 无
 */
void p2(int a, int *b)
{
\t/*- 保存 */
\t*b = a;
}

/**
 * @brief p3 不带方向的写法
 * @param a 第一个参数
 * @param b 第二个参数
 */
void p3(int a, int b)
{
\t/*- 干活 */
\twork(a, b);
}
'''


def run_cli(out, files, keyword=None, embedded=False):
    """命令行版: 作为比对的基准.

    显式关闭 UTF-8 模式: 打包后的 exe 始终按系统编码读取文件, 环境变量 PYTHONUTF8=1
    只对源码方式运行生效, 不关闭的话关键字文件这部分的行为就和 exe 不一样了.
    """
    cmd = [sys.executable, '-X', 'utf8=0', os.path.join(ROOT, 'cdocgen.py')]
    if keyword:
        cmd += ['--keyword', keyword]
    if embedded:
        cmd += ['-e']
    cmd += ['-o', out] + list(files)
    r = subprocess.run(cmd, cwd=TMP, capture_output=True)
    if r.returncode != 0:
        print(r.stderr.decode('gbk', 'replace'))
    assert r.returncode == 0, '命令行版 cdocgen.py 运行失败'


def read_out(path):
    with open(path, encoding='utf-8') as f:
        return f.read()


class Run:
    """一次生成的结果.

    result 为 'done'/'fail'/None; funcs 为函数名; log 为日志文字; status/status_fg 为结束时
    状态栏的文字和颜色; files 为源文件列表里剩下的文件; failed/warned 为有问题的文件;
    flow_failed 为流程图没能画成图片的函数; image_dir 为图片目录(没有保存图片时为空)
    """


def _run_gui(files, out, keyword='', flow='puml', scale=None, verbose=False, churn=False,
             status_log=None, encoding=None, raw_files=None, auto_yes=False, fmt=None):
    """桌面版: 在隐藏的窗口中走一遍生成流程.

    flow 为流程图的输出方式(image/puml/online), 默认 puml: 与命令行版的默认输出一致.
    fmt 为输出格式(md/word), 不指定时为 Markdown 文档.
    churn=True 时在生成期间反复创建销毁窗口, 并把状态栏的文字记到 status_log 里.
    raw_files 直接放进源文件列表, 不检查是否存在, 用来测试"文件已经不存在"的情况.
    auto_yes=True 相当于用启动参数 --run 自动生成
    """
    root = tk.Tk()
    root.withdraw()
    run = Run()
    try:
        app = lwuitk.CDocGenGUI(root, settings_path=os.path.join(TMP, 'settings.json'))
        app.var_auto_open.set(False)   # 自测时不要真的打开文件
        # 源文件编码、流程图方式的选择会被保存进设置文件并影响后面的用例, 所以每次都显式指定
        app.var_encoding.set(encoding or lwuitk.ENC_LABELS['auto'])
        app.var_flow.set(lwuitk.FLOW_LABELS[flow])
        if scale:
            app.var_scale.set(lwuitk.SCALE_LABELS[scale])
        app.var_format.set(lwuitk.FORMAT_LABELS[fmt or 'md'])
        if files:
            assert app.add_paths(files) > 0, '添加源文件失败'
        for path in raw_files or ():
            app.lb_files.insert('end', path)
        app.var_out.set(out)
        app.var_keyword.set(keyword)
        app.var_verbose.set(verbose)
        app._auto_yes = auto_yes
        if status_log is not None:
            # 状态栏每 80 毫秒才刷新一次, 而几百个函数 0.1 秒就解析完了: 只靠采样状态栏的文字,
            # 可能赶上"正在解析"和"完成"在同一次刷新里先后设上去, 什么也采不到.
            # 所以把每次设置状态栏的文字也记下来
            real_set_status = app.set_status

            def recording_status(text, kind='normal'):
                status_log.append(text)
                real_set_status(text, kind)

            app.set_status = recording_status
        app.on_generate()
        run.started = app.busy   # 前置检查没通过时不会开始生成

        def wait():
            if churn:
                # 模拟生成期间弹出对话框: 制造带 tkinter 对象的循环引用垃圾,
                # 它们不能被后台线程回收, 否则进程会直接崩溃
                tk.Toplevel(root).destroy()
                if status_log is not None:
                    status_log.append(app.status.cget('text'))
            if app.busy:
                root.after(10, wait)
            else:
                root.after(300, root.quit)   # 再轮询几轮, 让最后一批日志也写出来

        root.after(10, wait)
        root.mainloop()
        # 控件的状态要在窗口销毁之前取出来
        run.result, run.funcs, run.log = app.last_result, list(app.last_funcs), app.get_log_text()
        run.status, run.status_fg = app.status.cget('text'), app.status.cget('fg')
        run.busy = app.busy
        run.files = list(app.lb_files.get(0, 'end'))
        run.failed, run.warned = list(app.last_failed), list(app.last_warned)
        run.flow_failed, run.image_dir = list(app.last_flow_failed), app.last_image_dir
    finally:
        # 先取消还没到点的定时器再销毁, 否则 Tk 会报 "invalid command name"
        for after_id in root.tk.splitlist(root.tk.call('after', 'info')):
            root.after_cancel(after_id)
        root.destroy()
    return run


def run_gui(files, out, **kw):
    ret = _run_gui(files, out, **kw)    # tkinter 对象的循环引用必须在主线程回收, 否则可能被后台线程回收而导致崩溃
    gc.collect()
    return ret


def same_file(a, b):
    return (os.path.isfile(a) and os.path.isfile(b)
            and filecmp.cmp(a, b, shallow=False))


def check(name, ok, detail=''):
    results.append(ok)
    print(('  [通过] ' if ok else '  [失败] ') + name + (': ' + detail if detail and not ok else ''))
    return ok


def make_samples():
    """准备测试用的源文件"""
    src = os.path.join(TMP, 'src')
    os.makedirs(os.path.join(src, 'sub'))
    with open(os.path.join(src, 'a.c'), 'w', encoding='utf-8') as f:
        f.write(SAMPLE_A)
    with open(os.path.join(src, 'gbk.c'), 'w', encoding='gbk') as f:
        f.write(SAMPLE_GBK)
    with open(os.path.join(src, 'sub', 'b.c'), 'w', encoding='utf-8') as f:
        f.write(SAMPLE_B)
    with open(os.path.join(src, 'kwd.c'), 'w', encoding='utf-8') as f:
        f.write(SAMPLE_KWD)
    with open(os.path.join(src, 'notes.txt'), 'w', encoding='utf-8') as f:
        f.write('not a source file\n')
    # 关键字文件: 一份带 BOM 的 UTF-8(含中文注释), 一份等价的 GBK
    with open(os.path.join(TMP, 'key_utf8.ini'), 'w', encoding='utf-8-sig') as f:
        f.write(KEYWORD_TEXT)
    with open(os.path.join(TMP, 'key_gbk.ini'), 'w', encoding='gbk') as f:
        f.write(KEYWORD_TEXT)
    os.makedirs(os.path.join(TMP, 'out'))
    return src


def run_caption_check():
    """在独立进程里打开窗口, 核对开关文字是否真的画在屏幕上.

    PrintWindow 会让标签重新绘制, 漏画时它仍能取出文字, 所以这里直接截屏幕.
    """
    import json as _json
    import time as _time
    from PIL import ImageGrab

    lwuitk.enable_dpi_awareness()
    tmp = tempfile.mkdtemp(prefix='cdocgen_caption_')
    failed = 0

    def caption_visible(lab):
        lx, ly = lab.winfo_rootx() + 2, lab.winfo_rooty() + 2
        crop = ImageGrab.grab(bbox=(lx, ly, lx + max(8, lab.winfo_width() - 4),
                                    ly + max(8, lab.winfo_height() - 4)))
        px = list(crop.getdata())
        dark = sum(1 for p in px if p[0] < 180 and p[1] < 180 and p[2] < 180)
        white = sum(1 for p in px if p[0] > 245 and p[1] > 245 and p[2] > 245)
        return dark >= 80 and white > len(px) * 0.4, dark

    def visible_captions(app):
        missing, detail = [], []
        for w in app._theme_controls:
            if isinstance(w, lwuitk.IOSSwitch) and w.winfo_viewable():
                ok, dark = caption_visible(w._label)
                detail.append('%s:%s' % (w._label.cget('text'), dark))
                if not ok:
                    missing.append(w._label.cget('text'))
        return missing, ' '.join(detail)

    try:
        for mode_name, func_mode in (('常规模式', False), ('智能模式', True)):
            settings = os.path.join(tmp, 'settings_%s.json' % int(func_mode))
            with open(settings, 'w', encoding='utf-8') as f:
                _json.dump({'theme': 'light', 'func_mode': func_mode, 'format': 'word',
                            'flow': 'visio', 'auto_open': False}, f, ensure_ascii=False)
            root = tk.Tk()
            root.withdraw()
            try:
                root.attributes('-alpha', 0.0)
            except tk.TclError:
                pass
            try:
                app = lwuitk.CDocGenGUI(root, settings_path=settings, show_on_start=True)
                deadline = _time.time() + 3
                while _time.time() < deadline:
                    root.update()
                    _time.sleep(0.02)
                    if root.winfo_viewable():
                        try:
                            if float(root.attributes('-alpha')) >= 0.99:
                                break
                        except tk.TclError:
                            break
                end = _time.time() + 0.4
                while _time.time() < end:
                    root.update()
                    _time.sleep(0.02)
                root.lift()
                root.attributes('-topmost', True)
                root.update()
                _time.sleep(0.12)
                root.update()
                missing, detail = visible_captions(app)
                print(('  [通过] ' if not missing else '  [失败] ')
                      + '%s刚打开时开关文字可见' % mode_name
                      + ('' if not missing else ': ' + detail))
                failed += bool(missing)
                if func_mode:
                    app._select_file_mode()
                else:
                    app._select_func_mode()
                root.update()
                _time.sleep(0.25)
                root.update()
                if func_mode:
                    app._select_func_mode()
                else:
                    app._select_file_mode()
                root.update()
                _time.sleep(0.3)
                root.lift()
                root.update()
                missing, detail = visible_captions(app)
                print(('  [通过] ' if not missing else '  [失败] ')
                      + '%s切换模式后开关文字仍可见' % mode_name
                      + ('' if not missing else ': ' + detail))
                failed += bool(missing)
            finally:
                for after_id in root.tk.splitlist(root.tk.call('after', 'info')):
                    root.after_cancel(after_id)
                root.destroy()
                gc.collect()
    finally:
        import shutil
        shutil.rmtree(tmp, ignore_errors=True)
    return 1 if failed else 0


if __name__ == '__main__':
    if sys.flags.utf8_mode:
        # 本界面最终是打包成 exe 使用的, exe 按系统编码读取文件.
        # 如果环境里有 PYTHONUTF8=1, 当前进程会改用 UTF-8, 与 exe 的行为不一致,
        # 所以关掉 UTF-8 模式重新运行一遍, 并转发它的退出码.
        sys.exit(subprocess.call([sys.executable, '-X', 'utf8=0',
                                  os.path.abspath(__file__)] + sys.argv[1:]))

    if '--caption-check' in sys.argv:
        sys.exit(run_caption_check())

    # 看门狗: 界面一旦失去响应(轮询停了), 超时后打印各线程的调用栈并退出
    import faulthandler
    faulthandler.dump_traceback_later(180, exit=True)

    # 自测过程中不弹出任何对话框, 只把弹出的内容记下来
    dialogs = []
    for name in ('showinfo', 'showwarning', 'showerror'):
        setattr(lwuitk.messagebox, name,
                lambda title, message='', **k: dialogs.append((title, message)))
    answer = {'yes': True, 'calls': 0}   # askyesno 的回答, 以及被询问的次数

    def askyesno(*a, **k):
        answer['calls'] += 1
        return answer['yes']

    lwuitk.messagebox.askyesno = askyesno

    TMP = tempfile.mkdtemp(prefix='cdocgen_gui_test_')
    results = []
    try:
        src = make_samples()
        out = lambda *parts: os.path.join(TMP, 'out', *parts)  # noqa: E731
        a_c, gbk_c = os.path.join(src, 'a.c'), os.path.join(src, 'gbk.c')
        kwd_c = os.path.join(src, 'kwd.c')

        print('1. 普通模式')
        run_cli(out('cli.md'), [a_c, gbk_c])
        r = run_gui([a_c, gbk_c], out('gui.md'))
        check('生成成功', r.result == 'done', r.log)
        check('输出与命令行版逐字节一致', same_file(out('cli.md'), out('gui.md')))
        check('识别出三个函数', r.funcs == ['sync_adjust', 'scan_all', 'gbk_fn'], str(r.funcs))
        check('日志列出了解析的文件和函数',
              '+++ 解析:' in r.log and '-> 函数 sync_adjust' in r.log
              and '-> 函数 scan_all' in r.log and '-> 函数 gbk_fn' in r.log, r.log)
        check('日志有完成提示', '完成: 共 3 个函数' in r.log, r.log)
        check('没有问题时状态栏是绿色的完成提示, 也没有弹窗',
              r.status_fg == lwuitk.STATUS_COLORS['ok']
              and r.status.startswith('完成: ') and not dialogs, str(dialogs))
        text = read_out(out('gui.md'))
        check('说明表取到了注释内容',
              '| 概    述 | 根据距离校正交叉点 |' in text
              and '| 参    数 | dis : 简单的距离<br>type : 类型 |' in text)

        print('2. 流程图嵌入为在线图片链接')
        run_cli(out('cli_e.md'), [a_c, gbk_c], embedded=True)
        # 输出放在一个还不存在的子目录里, 应该被自动创建
        r = run_gui([a_c, gbk_c], out('new_dir', 'sub', 'gui_e.md'), flow='online')
        check('生成成功', r.result == 'done', r.log)
        check('输出目录不存在时自动创建', os.path.isfile(out('new_dir', 'sub', 'gui_e.md')))
        check('输出与命令行版 -e 逐字节一致',
              same_file(out('cli_e.md'), out('new_dir', 'sub', 'gui_e.md')))
        text = read_out(out('new_dir', 'sub', 'gui_e.md'))
        check('流程图是在线图片链接',
              '](http://www.plantuml.com/plantuml/svg/' in text
              and '```plantuml' not in text)

        print('3. 详细模式')
        # -v 只增加终端输出, 不影响生成的文件
        run_cli(out('cli_v.md'), [a_c])
        r = run_gui([a_c], out('gui_v.md'), verbose=True)
        check('生成成功', r.result == 'done', r.log)
        check('输出与命令行版逐字节一致', same_file(out('cli_v.md'), out('gui_v.md')))
        check('日志中带有解析器打印的伪代码', '函数伪代码: sync_adjust' in r.log, r.log)
        check('日志中不残留颜色控制符', '\x1b' not in r.log)

        print('4. 关键字文件')
        run_cli(out('cli_badkey.md'), [kwd_c], os.path.join(TMP, 'key_utf8.ini'))
        run_cli(out('cli_gbkkey.md'), [kwd_c], os.path.join(TMP, 'key_gbk.ini'))
        badkey = read_out(out('cli_badkey.md'))
        check('命令行版已能直接读取带 BOM 的 UTF-8 关键字文件',
              '## 子函数k1' in badkey)
        before_keys = {n for n in os.listdir(tempfile.gettempdir()) if n.startswith('cdocgen_key_')}
        r = run_gui([kwd_c], out('gui_key.md'), keyword=os.path.join(TMP, 'key_utf8.ini'))
        check('生成成功且识别出 k1', r.result == 'done' and r.funcs == ['k1'], r.log)
        check('转码后的输出与命令行版使用 GBK 关键字文件一致',
              same_file(out('cli_gbkkey.md'), out('gui_key.md')))
        check('日志提示了转码', '已转存后使用' in r.log, r.log)
        after_keys = {n for n in os.listdir(tempfile.gettempdir()) if n.startswith('cdocgen_key_')}
        check('临时文件已清理',
              not (after_keys - before_keys), str(after_keys - before_keys))

        print('5. 添加目录')
        found = lwuitk.collect_files([src], ['*.c'], True)
        check('递归收集到 4 个 .c 文件, 不含 .txt',
              len(found) == 4 and not any(n.endswith('.txt') for n in found), str(found))
        flat = lwuitk.collect_files([src], ['*.c'], False)
        check('不包含子目录时为 3 个', len(flat) == 3, str(flat))
        dup = lwuitk.collect_files([src, a_c, a_c], ['*.c'], True)
        check('重复添加不产生重复项', len(dup) == 4, str(dup))

        # 拖进窗口: 与添加文件同一套规则; 不模拟 OS 拖放消息, 直接调 on_drop_files
        root = tk.Tk()
        root.withdraw()
        try:
            app = lwuitk.CDocGenGUI(root, settings_path=os.path.join(TMP, 'settings.json'))
            app.var_auto_open.set(False)
            app.var_pattern.set('*.c')
            app.root.update_idletasks()
            app._enable_file_drop()
            drop_ok = (sys.platform != 'win32'
                       or (app._drop_ole is not None and len(app._drop_targets) > 0))
            # 模拟 OLE 回调只往 pending 塞路径, 再由轮询取走.
            # 回调握着启用拖放时的那个列表, 轮询不能把它换成新列表.
            ole_pending = app._drop_pending
            before = list(app.lb_files.get(0, 'end'))
            sub_dir = os.path.join(src, 'sub')
            sub_file = os.path.normpath(os.path.abspath(os.path.join(sub_dir, 'b.c')))
            ole_pending.extend([a_c, sub_dir])
            app._poll_file_drop()
            after = list(app.lb_files.get(0, 'end'))
            folder_added = a_c in after and sub_file in after
            ole_pending.append(gbk_c)
            app._poll_file_drop()
            second_drop = gbk_c in list(app.lb_files.get(0, 'end'))
            after = list(app.lb_files.get(0, 'end'))
            app.var_func_mode.set(True)
            app._on_mode_change()
            files_before_smart = list(app.lb_files.get(0, 'end'))
            app.on_drop_files([gbk_c])
            smart_isolated = (os.path.normcase(app.var_code_dir.get())
                              == os.path.normcase(os.path.dirname(gbk_c))
                              and list(app.lb_files.get(0, 'end')) == files_before_smart)
            app.root.update_idletasks()
            ole_pending.append(([sub_dir], (0, 0)))
            app._poll_file_drop()
            smart_dir = os.path.normcase(app.var_code_dir.get()) == os.path.normcase(
                os.path.abspath(sub_dir))
            smart_after_switch = (smart_dir
                                  and list(app.lb_files.get(0, 'end')) == files_before_smart)
            app.var_func_mode.set(False)
            app._on_mode_change()
            app.busy = True
            app.on_drop_files([gbk_c])
            busy_same = list(app.lb_files.get(0, 'end')) == after
            app.busy = False
            app._disable_file_drop()
            disabled = app._drop_ole is None and not app._drop_targets
        finally:
            for after_id in root.tk.splitlist(root.tk.call('after', 'info')):
                root.after_cancel(after_id)
            root.destroy()
            gc.collect()
        check('拖进窗口能启用 OLE, 常规模式加入文件和文件夹, 智能模式只改代码目录, 生成中忽略, 关闭时撤销',
              drop_ok and len(after) > len(before) and folder_added and second_drop
              and smart_isolated and smart_dir and smart_after_switch and busy_same and disabled,
              f'drop_ok={drop_ok} after={after} folder_added={folder_added} second_drop={second_drop} '
              f'smart_isolated={smart_isolated} smart_dir={smart_dir} busy_same={busy_same} disabled={disabled}')
        # GetData(CF_HDROP) 常见返回 DROPFILES 二进制, 要能解析出中文路径
        import struct
        sample = a_c
        payload = (sample + '\0\0').encode('utf-16-le')
        blob = struct.pack('<IiiII', 20, 0, 0, 0, 1) + payload
        parsed = lwuitk.paths_from_dropfiles_blob(blob)
        check('DROPFILES 二进制能解析出带中文的路径',
              parsed == [sample], str(parsed))

        print('6. 生成期间界面保持响应, 且不会因对象回收而崩溃')
        big = os.path.join(src, 'big.c')
        with open(big, 'w', encoding='utf-8') as f:
            for i in range(600):
                f.write(f'/** @brief b{i} 第{i}个函数 */\n'
                        f'void b{i}(void)\n{{\n\t/*- 干活{i} */\n\twork{i}();\n}}\n\n')
        run_cli(out('cli_big.md'), [big])
        seen = []
        r = run_gui([big], out('gui_big.md'), churn=True, status_log=seen)
        check('生成成功, 识别出 600 个函数',
              r.result == 'done' and len(r.funcs) == 600, f'{r.result} {len(r.funcs)}')
        check('输出与命令行版逐字节一致',
              same_file(out('cli_big.md'), out('gui_big.md')))
        check('函数很多时日志折叠, 不再逐个列出',
              r.log.count('-> 函数 b') == lwuitk.MAX_LISTED_FUNCS
              and '其余函数不再逐个列出' in r.log, r.log[-400:])
        check('日志给出每个文件的函数个数', 'big.c 完成, 共 600 个函数' in r.log)
        check('生成期间状态栏显示解析进度(设置过"正在解析"的状态), 且是正常的文字',
              any(s.startswith('正在解析') for s in seen)
              and not any(s.startswith('[{(') for s in seen), str(seen[:5]))

        print('7. 启动参数(把文件拖到 exe 图标上, 或做一键生成的快捷方式时用到的形式)')
        parsed = lwuitk.parse_args(['a.c', 'dir', '-o', 'x.md', '--run', '-e', '-v'])
        check('文件、输出、自动生成及开关',
              parsed == (['a.c', 'dir'], 'x.md', True,
                         {'encoding': 'auto', 'flow': 'online', 'verbose': True}), str(parsed))
        parsed = lwuitk.parse_args(['--output=y.md', '--encoding=utf-8', 'b.c'])
        check('--output= 和 --encoding= 的写法, 不自动生成',
              parsed == (['b.c'], 'y.md', False, {'encoding': 'utf-8'}), str(parsed))
        parsed = lwuitk.parse_args(['--enc', 'GBK', 'c.c'])
        check('--enc 空格的写法, 编码不区分大小写',
              parsed == (['c.c'], '', False, {'encoding': 'gbk'}), str(parsed))
        parsed = lwuitk.parse_args(['d.c', '--flow', 'puml', '--scale', '2'])
        check('--flow / --scale 空格的写法',
              parsed == (['d.c'], '', False, {'encoding': 'auto', 'flow': 'puml', 'scale': 2}),
              str(parsed))
        parsed = lwuitk.parse_args(['e.c', '--flow=PNG', '--scale=200%'])
        check('--flow / --scale 等号的写法, 倍数写成 200% 也认',
              parsed == (['e.c'], '', False, {'encoding': 'auto', 'flow': 'image', 'scale': 2}),
              str(parsed))
        parsed = lwuitk.parse_args(['f.c', '--flow', '乱写', '--scale', '3'])
        check('写错的值被忽略, 沿用界面上的设置',
              parsed == (['f.c'], '', False, {'encoding': 'auto'}), str(parsed))
        parsed = lwuitk.parse_args(['g.c', '--format', 'word', '--flow=online'])
        check('--format 空格和等号的写法',
              parsed == (['g.c'], '', False, {'encoding': 'auto', 'flow': 'online', 'format': 'word'}),
              str(parsed))
        parsed = lwuitk.parse_args(['h.c', '--format', '乱写'])
        check('写错的 --format 被忽略',
              parsed == (['h.c'], '', False, {'encoding': 'auto'}), str(parsed))

        print('8. 使用说明')

        def open_help_once():
            """点一次"使用说明", 返回它试图打开的文件列表"""
            opened = []
            real_startfile = lwuitk.os.startfile
            root = tk.Tk()
            root.withdraw()
            try:
                lwuitk.os.startfile = lambda p: opened.append(p)
                app = lwuitk.CDocGenGUI(root, settings_path=os.path.join(TMP, 'settings.json'))
                app.open_help()
            finally:
                lwuitk.os.startfile = real_startfile
                for after_id in root.tk.splitlist(root.tk.call('after', 'info')):
                    root.after_cancel(after_id)
                root.destroy()
                gc.collect()
            return opened

        help_dir = os.path.join(tempfile.gettempdir(), 'cdocgen-gui-help')
        html_src = os.path.join(ROOT, lwuitk.HELP_HTML)
        if os.path.isfile(html_src):
            released = os.path.join(help_dir, lwuitk.HELP_HTML)
            opened = open_help_once()
            check('打开 HTML 使用说明',
                  opened == [released] and os.path.isfile(released), str(opened))
            with open(released, encoding='utf-8') as f:
                page = f.read()
            used = re.findall(r'src="([^"]+)"', page)
            check('使用说明里的图片全部内嵌, 没有外部图片链接',
                  page.count('data:image/png;base64') >= 7
                  and all(u.startswith('data:image/png;base64,') for u in used), str(used[:3]))
            ids = set(re.findall(r'<h[1-6] id="([^"]+)"', page))
            broken = [a for a in re.findall(r'href="#([^"]+)"', page) if a not in ids]
            check('使用说明目录里的链接都有对应的标题', not broken, str(broken))
            # 锚点规则要与 GitHub 一致 (每个空格换成一个连字符, "if / else" 的锚点是 if--else)
            wrong = []
            for hid, text in re.findall(r'<h[1-6] id="([^"]+)">([^<]+)</h[1-6]>', page):
                want = re.sub(r'\s', '-', re.sub(r'[^\w\s-]', '', text.lower()))
                if hid != want:
                    wrong.append((hid, want))
            check('使用说明的标题锚点与 GitHub 的规则一致', not wrong, str(wrong[:3]))
        else:
            print('  [跳过] 还没有使用说明文件 ' + lwuitk.HELP_HTML)

        print('9. 源文件编码')
        dec = lwuitk.decode_source
        utf8_ganhuo = '干活'.encode('utf-8')
        check('前提: "干活"的 UTF-8 字节恰好也是合法的 GBK', 
              utf8_ganhuo.decode('gbk') == '骞叉椿', utf8_ganhuo.decode('gbk'))
        check('UTF-8 内容按 UTF-8 读', dec(utf8_ganhuo) == ('干活', 'utf-8'))
        check('GBK 内容按 GBK 读', dec('干活'.encode('gbk')) == ('干活', 'gbk'))
        check('纯 ASCII', dec(b'int a;\r\n') == ('int a;\n', 'ascii'))
        check('带 BOM 的 UTF-8: 去掉 BOM 按 UTF-8 读',
              dec(b'\xef\xbb\xbf' + utf8_ganhuo) == ('干活', 'utf-8'))
        check('UTF-16: 按 BOM 读', dec('干活'.encode('utf-16')) == ('干活', 'utf-16'))
        check('GBK 的"路"(C2 B7)恰好是合法的 UTF-8: 仍然按 GBK 读',
              dec('路'.encode('gbk')) == ('路', 'gbk'), dec('路'.encode('gbk'))[0])
        check('UTF-8 里混有欧洲字母也能按 UTF-8 读',
              dec('干活·ok'.encode('utf-8'))[1] == 'utf-8')
        try:
            dec(b'\xff\xff')
            ok = False
        except UnicodeDecodeError:
            ok = True
        check('两种编码都解不开时报错', ok)
        # 同一文件前半 GBK、后半 UTF-8 中文注释: 严格解码失败, 容错读出代码
        mixed = (
            b'int ok_fn(void){return 1;}\n'
            b'/*' + '分步'.encode('gbk') + b'*/\n'
            b'/*' + '填充'.encode('utf-8') + b'*/\n'
        )
        mtext, menc = dec(mixed)
        check('混用 GBK/UTF-8 注释时容错解码(编码名带+)',
              menc.endswith('+') and 'ok_fn' in mtext and '\x00' not in mtext,
              (menc, mtext[:80]))
        for label, data in (('纯英文', 'int a;\n'.encode('utf-16-le')),
                            ('中英混合', 'int len; /*- 干活 */\n'.encode('utf-16-le'))):
            try:
                dec(data)
                ok = False
            except UnicodeDecodeError:
                ok = True
            check(f'不带 BOM 的 UTF-16 文件({label})判为无法识别, 而不是读成夹着空字符的乱码', ok,
                  repr(dec(data)[0]) if not ok else '')
        check('手动指定编码时不做判断',
              dec('干活'.encode('gbk'), 'gbk') == ('干活', 'gbk')
              and dec(b'\xef\xbb\xbf' + utf8_ganhuo, 'utf-8') == ('干活', 'utf-8'))
        check('去掉注释和预处理后判断文件里有没有代码',
              not lwuitk.has_code('') and not lwuitk.has_code('/* 注释 */\n// 行注释\n#include <x.h>\n')
              and lwuitk.has_code('int a;\n') and lwuitk.has_code('#define A 1\nint f(){}\n'))

        ganhuo_c = os.path.join(src, 'ganhuo.c')
        with open(ganhuo_c, 'w', encoding='utf-8', newline='') as f:
            f.write(SAMPLE_GANHUO)
        run_cli(out('cli_ganhuo.md'), [ganhuo_c])
        check('前提: 命令行版把这个 UTF-8 文件读成了乱码', ':骞叉椿;' in read_out(out('cli_ganhuo.md')))
        r = run_gui([ganhuo_c], out('gui_ganhuo.md'))
        check('桌面版自动识别为 UTF-8, 没有乱码',
              r.result == 'done' and ':干活;' in read_out(out('gui_ganhuo.md')), r.log)
        check('日志里标明了文件是按 UTF-8 读的', 'ganhuo.c 完成, 共 1 个函数  [UTF-8]' in r.log,
              r.log)
        r = run_gui([ganhuo_c], out('gui_force_gbk.md'), encoding='GBK')
        check('手动指定 GBK 时不做判断, 结果与命令行版相同(乱码)',
              r.result == 'done' and same_file(out('cli_ganhuo.md'), out('gui_force_gbk.md')),
              r.log)
        import json
        with open(os.path.join(TMP, 'settings.json'), encoding='utf-8') as f:
            check('源文件编码的选择会保存下来, 下次打开时沿用',
                  json.load(f).get('encoding') == 'gbk')
        r = run_gui([gbk_c], out('gui_force_utf8.md'), encoding='UTF-8')
        check('手动指定 UTF-8 去读 GBK 文件: 该文件报无法读取, 整体失败',
              r.result == 'fail' and '所有源文件都解析失败' in r.status
              and 'gbk.c 按 UTF-8 读取失败' in r.log and not os.path.exists(out('gui_force_utf8.md')),
              r.log)
        bom_c = os.path.join(src, 'bom.c')
        with open(bom_c, 'w', encoding='utf-8-sig') as f:
            f.write(SAMPLE_B)
        run_cli(out('cli_bom.md'), [bom_c])
        r = run_gui([bom_c], out('gui_bom.md'))
        check('带 BOM 的文件: 输出与命令行版一致, 但日志里没有 BOM 引起的报错',
              r.result == 'done' and same_file(out('cli_bom.md'), out('gui_bom.md'))
              and 'illegal character' not in r.log, r.log)

        print('10. 个别文件有问题时, 其余文件照常生成并有明确提示')
        bad = os.path.join(TMP, 'bad')
        os.makedirs(bad)
        paths = {}
        for fname, content in (('empty.c', ''), ('comment.c', '/* 只有注释 */\n// 行注释\n'),
                               ('badtype.c', SAMPLE_BADTYPE),
                               ('broken.c', '/** @brief broken */\nint broken(void)\n{\n\treturn 1;\n\n'),
                               ('badenc.c', SAMPLE_B)):
            paths[fname] = os.path.join(bad, fname)
            if fname == 'badenc.c':
                with open(paths[fname], 'wb') as f:
                    f.write(b'\xff\xff' * 10)   # 既不是 GBK 也不是 UTF-8
            else:
                with open(paths[fname], 'w', encoding='utf-8') as f:
                    f.write(content)
        run_cli(out('cli_bad.md'), [a_c])
        del dialogs[:]
        r = run_gui([paths['badtype.c'], a_c, paths['empty.c'], paths['comment.c'],
                     paths['broken.c'], paths['badenc.c']], out('gui_bad.md'))
        check('整体仍然生成成功', r.result == 'done', r.log)
        check('正常文件里的函数都在', r.funcs == ['sync_adjust', 'scan_all'], str(r.funcs))
        check('语法报错的文件不在文档里, 也没有影响后面的文件',
              '## 子函数badtype' not in read_out(out('gui_bad.md'))
              and '## 子函数sync_adjust' in read_out(out('gui_bad.md')))
        check('无法识别编码的文件被记录为解析失败',
              r.failed == [('badenc.c', '文件编码无法识别(既不是 UTF-8 也不是 GBK)')],
              str(r.failed))
        check('语法报错/不完整的文件被记录下来(不再因 EOF 崩溃整文件)',
              {n for n, _ in r.warned} == {'badtype.c', 'broken.c'}
              and all(c >= 1 for _, c in r.warned), str(r.warned))
        check('日志里说明了空文件和只有注释的文件被跳过',
              'empty.c 没有可解析的内容' in r.log and 'comment.c 没有可解析的内容' in r.log, r.log)
        check('日志末尾列出了有问题的文件',
              '以下 1 个文件解析失败' in r.log and '以下 2 个文件出现解析报错' in r.log
              and 'badtype.c    (' in r.log and 'broken.c    (' in r.log
              and 'badenc.c    (' in r.log, r.log[-600:])
        check('读不了的文件单独说明未进入文档',
              '以上文件没有被处理, 其中的函数没有进入文档' in r.log, r.log[-600:])
        check('状态栏用红色提示有文件解析失败',
              r.status_fg == lwuitk.STATUS_COLORS['fail']
              and r.status.startswith('完成, 但有 1 个文件解析失败 (共 2 个函数'),
              r.status)
        check('弹窗提醒有文件存在问题',
              len(dialogs) == 1 and dialogs[0][0] == '文档已生成, 但有文件存在问题'
              and 'badtype.c' in dialogs[0][1] and 'broken.c' in dialogs[0][1], str(dialogs))
        del dialogs[:]
        r = run_gui([paths['badtype.c'], gbk_c], out('gui_bad2.md'))
        check('只有语法报错时: 状态栏用橙色提示, 同样弹窗',
              r.result == 'done' and r.status_fg == lwuitk.STATUS_COLORS['warn']
              and r.status.startswith('完成, 有 1 个文件出现解析报错 (共 1 个函数')
              and len(dialogs) == 1, r.status + str(dialogs))
        del dialogs[:]
        r = run_gui([paths['badenc.c']], out('gui_allbad.md'))
        check('所有文件都失败时: 生成失败, 不产生输出文件, 弹出失败提示',
              r.result == 'fail' and '所有源文件都解析失败' in r.status
              and not os.path.exists(out('gui_allbad.md'))
              and [d[0] for d in dialogs] == ['生成失败'], str(dialogs))
        r = run_gui([paths['empty.c'], paths['comment.c']], out('gui_nocode.md'))
        check('所有文件都没有内容时: 提示没有可生成的内容',
              r.result == 'fail' and '没有可生成的内容' in r.status
              and not os.path.exists(out('gui_nocode.md')), r.log)
        r = run_gui([paths['broken.c'], paths['empty.c']], out('gui_nocode2.md'))
        check('不完整文件不再因 EOF 崩溃: 记入解析报错且无函数产出',
              r.warned and not r.funcs
              and (r.result == 'done' or '没有可生成' in r.status or '解析失败' in r.status),
              f'{r.result} {r.status} {r.warned}')
        u16 = os.path.join(bad, 'utf16_no_bom.c')
        with open(u16, 'wb') as f:
            f.write('void only_ascii(void)\n{\n\t/*- work */\n\twork();\n}\n'.encode('utf-16-le'))
        r = run_gui([a_c, u16], out('gui_u16.md'))
        check('不带 BOM 的 UTF-16 文件: 报告为编码无法识别, 其余文件照常生成, 文档里没有空字符',
              r.result == 'done' and len(r.failed) == 1 and r.failed[0][0] == 'utf16_no_bom.c'
              and '文件编码无法识别' in r.failed[0][1] and r.funcs == ['sync_adjust', 'scan_all']
              and '\x00' not in read_out(out('gui_u16.md')), f'{r.failed} {r.funcs}')

        print('11. 覆盖确认')
        target = out('gui.md')          # 第 1 步已经生成过
        with open(target, 'w', encoding='utf-8') as f:
            f.write('old')
        answer['yes'] = False
        r = run_gui([a_c], target)
        check('选择不覆盖时不生成, 原文件保持不变',
              not r.started and read_out(target) == 'old', r.log)
        answer['yes'] = True
        r = run_gui([a_c], target)
        check('选择覆盖时正常生成', r.result == 'done' and read_out(target) != 'old', r.log)
        answer['yes'] = False
        with open(a_c, encoding='utf-8') as f:
            keep = f.read()
        os.remove(a_c)
        r = run_gui([], out('gui_missing.md'), raw_files=[a_c])
        check('源文件已不存在且选择不跳过时不生成, 界面上保留着这个文件',
              not r.started and r.files == [a_c], r.log)
        answer['yes'] = True
        r = run_gui([], out('gui_missing.md'), raw_files=[a_c])
        check('选择跳过后, 不存在的文件从列表里移除, 没有剩余文件时不生成',
              not r.started and r.files == [], r.log)
        with open(a_c, 'w', encoding='utf-8') as f:
            f.write(keep)
        r = run_gui([], out('gui_ok.md'), raw_files=[gbk_c, os.path.join(src, 'no_such.c')])
        check('有正常文件时, 跳过不存在的文件后照常生成',
              r.result == 'done' and r.funcs == ['gbk_fn'] and r.files == [gbk_c], r.log)
        answer['yes'] = True
        answer['calls'] = 0
        with open(target, 'w', encoding='utf-8') as f:
            f.write('old')
        r = run_gui([], target, raw_files=[gbk_c, os.path.join(src, 'no_such.c')], auto_yes=True)
        check('--run 自动生成时不弹确认框: 直接覆盖输出文件, 直接跳过不存在的文件',
              r.result == 'done' and read_out(target) != 'old' and r.files == [gbk_c]
              and answer['calls'] == 0, f'{r.result} {answer["calls"]} {r.files}')
        with open(target, 'w', encoding='utf-8') as f:
            f.write('old')
        answer['yes'] = False
        r = run_gui([gbk_c], target)
        check('自动生成只作用于第一次, 之后点"生成文档"仍然会询问',
              not r.started and answer['calls'] == 1, f'{answer["calls"]}')
        answer['yes'] = True

        print('12. 流程图保存为图片(桌面版默认的方式)')
        from PIL import Image

        def new_app(settings_file):
            """按指定的设置文件打开一个隐藏的窗口, 返回 (界面对象, 窗口). 用完调用 close_app"""
            root = tk.Tk()
            root.withdraw()
            return lwuitk.CDocGenGUI(root, settings_path=settings_file), root

        def close_app(app, root):
            for after_id in root.tk.splitlist(root.tk.call('after', 'info')):
                root.after_cancel(after_id)
            root.destroy()
            gc.collect()   # tkinter 对象的循环引用必须在主线程回收

        def png(path):
            """读取图片: 返回 (宽, 高, 分辨率, 是否画有内容)"""
            with Image.open(path) as im:
                im.load()
                dpi = im.info.get('dpi', (0, 0))[0]
                return im.width, im.height, dpi, im.convert('L').getextrema()[0] < 128

        def skeleton(text):
            """把流程图那一段抹成占位符, 用来比较文档的其余部分"""
            text = re.sub(r'```plantuml\n.*?```\n', '@@FLOW@@\n', text, flags=re.S)
            return re.sub(r'(?m)^!\[图 函数[^\n]*\n', '@@FLOW@@\n', text)

        app, root = new_app(os.path.join(TMP, 'fresh.json'))
        try:
            default = (app.flow_key(), app.scale_key(), str(app.cb_scale.cget('state')))
        finally:
            close_app(app, root)
        check('第一次使用(没有设置文件)时, 流程图默认就是"图片文件", 分辨率为标准',
              default == ('image', 1, 'readonly'), str(default))
        app, root = new_app(os.path.join(TMP, 'settings.json'))
        try:
            # 第 2 节用过在线图片链接, 之后各次都用 PlantUML 代码: 沿用最后一次的选择
            last = (app.flow_key(), str(app.cb_scale.cget('state')))
            app.var_flow.set(lwuitk.FLOW_LABELS['image'])
            app._update_scale_state()      # 界面上是选完下拉框后自动触发
            enabled = str(app.cb_scale.cget('state'))
        finally:
            close_app(app, root)
        check('流程图的选择会保存下来; "图片分辨率"只在图片方式下可以改',
              last == ('puml', 'disabled') and enabled == 'readonly', str(last) + enabled)
        legacy = os.path.join(TMP, 'legacy.json')
        with open(legacy, 'w', encoding='utf-8') as f:
            f.write('{"embedded": true, "auto_open": false}')
        app, root = new_app(legacy)
        try:
            moved = app.flow_key()
        finally:
            close_app(app, root)
        check('旧版本设置里的"嵌入为在线图片链接"开关, 对应到"在线图片链接"',
              moved == 'online', moved)

        flow_c = os.path.join(src, 'flow.c')
        with open(flow_c, 'w', encoding='utf-8') as f:
            f.write(SAMPLE_FLOW)
        run_cli(out('cli_flow.md'), [a_c, gbk_c, flow_c])
        names = ['sync_adjust', 'scan_all', 'gbk_fn', 'msg_recv']
        img_md = out('img_dir', 'sub', 'gui_img.md')      # 输出目录还不存在
        images = out('img_dir', 'sub', 'images')
        del dialogs[:]
        r = run_gui([a_c, gbk_c, flow_c], img_md, flow='image')
        check('生成成功, 没有弹窗', r.result == 'done' and r.funcs == names and not dialogs,
              r.log + str(dialogs))
        check('每个函数一张图片, 保存在输出文件旁边的 images 目录',
              sorted(os.listdir(images)) == sorted(n + '.png' for n in names),
              str(os.listdir(images)) if os.path.isdir(images) else '没有 images 目录')
        text = read_out(img_md)
        refs = re.findall(r'(?m)^!\[图 函数(\S+?)流程图\]\(([^)]+)\)$', text)
        check('文档里按相对路径引用图片, 不再有 PlantUML 代码块',
              refs == [(n, f'images/{n}.png') for n in names] and '```plantuml' not in text,
              str(refs))
        check('除了流程图那一段, 其余内容与命令行版完全一致',
              skeleton(text) == skeleton(read_out(out('cli_flow.md'))))
        info = {n: png(os.path.join(images, n + '.png')) for n in names}
        check('图片都是有效的 PNG, 并且真的画了内容',
              all(w > 0 and h > 0 and ink for w, h, _, ink in info.values()), str(info))
        check('图片大小与流程的复杂程度相称',
              info['gbk_fn'][1] == min(i[1] for i in info.values())
              and info['msg_recv'][1] > info['gbk_fn'][1] * 4, str(info))
        check('标准分辨率: 图片里记的是 96 dpi', all(abs(i[2] - 96) < 0.5 for i in info.values()),
              str(info))
        check('日志里说明了图片的张数和保存位置',
              f'流程图图片 {len(names)} 张, 保存在: {images}' in r.log, r.log[-300:])
        check('状态栏是正常的完成提示',
              r.status_fg == lwuitk.STATUS_COLORS['ok'] and r.status.startswith('完成: ')
              and not r.flow_failed, r.status)
        with open(os.path.join(TMP, 'settings.json'), encoding='utf-8') as f:
            saved = json.load(f)
        check('流程图方式和分辨率都保存进了设置文件, 不再保存旧开关',
              saved.get('flow') == 'image' and saved.get('scale') == 1
              and 'embedded' not in saved, str(saved))

        r = run_gui([gbk_c], out('img_hi', 'gui_hi.md'), flow='image', scale=2)
        hi = png(out('img_hi', 'images', 'gbk_fn.png'))
        check('分辨率选"高清"时, 图片尺寸正好是两倍, 记的是 192 dpi',
              r.result == 'done' and hi[:2] == (info['gbk_fn'][0] * 2, info['gbk_fn'][1] * 2)
              and abs(hi[2] - 192) < 0.5, f'{hi} vs {info["gbk_fn"]}')
        check('另外两种方式不产生 images 目录',
              not os.path.exists(out('images'))
              and not os.path.exists(out('new_dir', 'sub', 'images')))

        dup1, dup2 = os.path.join(src, 'dup1.c'), os.path.join(src, 'dup2.c')
        for path in (dup1, dup2):
            with open(path, 'w', encoding='utf-8') as f:
                f.write(SAMPLE_DUP)
        r = run_gui([dup1, dup2], out('dup', 'gui_dup.md'), flow='image')
        dup_text = read_out(out('dup', 'gui_dup.md'))
        check('两个文件里的同名函数各有一张图片, 文件名不会互相覆盖',
              r.result == 'done' and sorted(os.listdir(out('dup', 'images'))) == ['dup.png', 'dup_2.png']
              and re.findall(r'\(images/([^)]+)\)', dup_text) == ['dup.png', 'dup_2.png']
              and png(out('dup', 'images', 'dup.png'))[3] and png(out('dup', 'images', 'dup_2.png'))[3],
              dup_text + str(os.listdir(out('dup', 'images'))))

        real_save = flowchart.save_png

        def broken_save(puml, path, scale=flowchart.OUTPUT_SCALE):
            if '函数scan_all流程图' in puml:
                raise ValueError('模拟绘图失败')
            return real_save(puml, path, scale)

        flowchart.save_png = broken_save
        del dialogs[:]
        try:
            r = run_gui([a_c], out('img3', 'gui_img3.md'), flow='image')
        finally:
            flowchart.save_png = real_save
        text = read_out(out('img3', 'gui_img3.md'))
        check('画不出来的那个函数保留 PlantUML 代码, 其余函数照常有图片',
              r.result == 'done' and r.funcs == ['sync_adjust', 'scan_all']
              and text.count('```plantuml') == 1 and '](images/sync_adjust.png)' in text
              and not os.path.exists(out('img3', 'images', 'scan_all.png')), text[-600:])
        check('日志里列出了没画成的函数和原因',
              '函数 scan_all 的流程图没能画成图片, 已保留 PlantUML 代码: ValueError: 模拟绘图失败'
              in r.log and '以下 1 个函数的流程图没能画成图片' in r.log, r.log[-500:])
        check('状态栏用橙色提示, 界面记下了没画成的函数',
              r.status_fg == lwuitk.STATUS_COLORS['warn']
              and r.status.startswith('完成, 有 1 张流程图未能画成图片 (共 2 个函数')
              and r.flow_failed == [('scan_all', 'ValueError: 模拟绘图失败')],
              r.status + str(r.flow_failed))
        check('弹窗里说明了哪些函数的流程图没有画成',
              len(dialogs) == 1 and 'scan_all' in dialogs[0][1] and 'PlantUML 代码' in dialogs[0][1],
              str(dialogs))

        real_image = flowchart.Image
        flowchart.Image = None                # 假装没有装 pillow
        try:
            r = run_gui([gbk_c], out('img4', 'gui_img4.md'), flow='image')
        finally:
            flowchart.Image = real_image
        check('环境里没有 pillow 时: 明确说出原因, 不生成文档, 也不留下 images 目录',
              r.result == 'fail' and 'pillow' in r.status
              and not os.path.exists(out('img4', 'gui_img4.md'))
              and not os.path.exists(out('img4', 'images')), r.status + r.log[-500:])
        os.makedirs(out('img5'), exist_ok=True)
        with open(out('img5', 'images'), 'w'):
            pass                              # 一个名叫 images 的文件, 挡住了图片目录
        del dialogs[:]
        r = run_gui([gbk_c], out('img5', 'gui_img5.md'), flow='image')
        check('图片目录建不出来时: 生成失败并说明原因',
              r.result == 'fail' and r.status.startswith('生成失败:')
              and 'images' in r.status and not os.path.exists(out('img5', 'gui_img5.md'))
              and [d[0] for d in dialogs] == ['生成失败'], r.status + str(dialogs))

        # 绘制器本身
        title, tree = flowchart.parse_puml(
            '@startuml\ntitle 函数f流程图\nstart\n:a;\nif (b?\n or c?) then (Y)\n:x;\n'
            'elseif (d?) then (Y)\n:y;\nelse (其他)\n:z;\nendif\nwhile (e?) is (Y)\n:q;\n'
            'endwhile (N)\nrepeat\n:r;\nrepeat while (s?)\nstop\n@enduml')
        check('解析: 标题、处理框、多支路、两种循环',
              title == '函数f流程图' and [type(n).__name__ for n in tree.items]
              == ['Start', 'Act', 'If', 'Loop', 'Loop', 'Stop']
              and tree.items[1].text == 'a' and len(tree.items[2].branches) == 3
              and tree.items[2].branches[1].cond == 'd?'
              and tree.items[2].branches[2].label == '其他' and tree.items[2].branches[2].is_else
              and (tree.items[3].kind, tree.items[3].exit) == ('while', 'N')
              and (tree.items[4].kind, tree.items[4].cond) == ('repeat', 's?'), title)
        check('解析: 被折成两行的条件拼了回来', tree.items[2].branches[0].cond == 'b? or c?',
              tree.items[2].branches[0].cond)
        title, tree = flowchart.parse_puml('start\nif (a?) then (Y)\n:x;\n  :多行\n   * 第二行;\n')
        check('解析: 没有关闭的分支也能解析; 多行的处理框合并成一个',
              tree.items[1].branches[0].body.items[1].text == '多行\n第二行',
              repr(tree.items[1].branches[0].body.items[1].text))
        check('图片文件名: 只保留字母数字下划线, 避开 Windows 的保留名',
              [flowchart.image_name(n) for n in ('foo', 'con', '2x', 'a-b', '', '中文', 'x' * 300)]
              == ['foo', 'con_', '_2x', 'a_b', 'func', 'func', 'x' * 64])
        sink = flowchart.ImageSink(os.path.join(TMP, 'names'))
        got = [sink.next_name(n) for n in ('Foo', 'foo', 'FOO_2', 'foo_2', 'Foo', 'foo')]
        check('仅大小写不同的函数名、与编号撞名的函数名, 图片文件名都不重复',
              got == ['Foo', 'foo_2', 'FOO_2_2', 'foo_2_3', 'Foo_3', 'foo_4'], str(got))
        weird = ['', '@startuml', 'start', 'start\nstop\n', 'start\nif (a?) then (Y)\nwhile (b?) then (Y)\n',
                 'start\n:\nstop', 'start\n' + 'if (a?) then (Y)\n' * 40 + 'stop',
                 'start\n' + ':x;\n' * 300 + 'stop', 'start\n:' + '长' * 3000 + ';\nstop',
                 'start\n' + 'garbage\n' * 20, 'start\nnote right\n多行\nend note\n:x;\nstop',
                 'start\r\n\tif (a?) then (Y)\r\n\t\t:b;\r\n\tendif\r\n\tstop\r\n']
        drawn = []
        for t in weird:
            try:
                im = flowchart.render(t)
                drawn.append((im.width, im.height, im.convert('L').getextrema()[0] < 128))
            except Exception as e:   # noqa: BLE001
                drawn.append(f'{type(e).__name__}: {e}')
        check('残缺的、乱写的、很深的、很长的文本都能画出图片, 不抛异常',
              all(isinstance(v, tuple) and v[0] > 0 and v[1] > 0 and v[2] for v in drawn),
              str([v for v in drawn if not isinstance(v, tuple)]))
        block = flowchart._Layout(4).build_act(flowchart.Act('长' * 3000))
        lines = next(p[3] for p in block.prims if p[0] == 'text')
        check('超长注释折到行数上限后用省略号结尾, 提示内容没有显示完',
              len(lines) == flowchart.ACT_MAX_LINES + 1 and lines[-1] == '…',
              f'{len(lines)} 行, 末行 {lines[-1]!r}')

        print('13. switch 的几种常见写法')
        switch_c = os.path.join(src, 'switch.c')
        with open(switch_c, 'w', encoding='utf-8') as f:
            f.write(SAMPLE_SWITCH)
        r = run_gui([switch_c], out('gui_switch.md'))

        def flow_of(text, name):
            """文档里某个函数的流程图(PlantUML 代码)"""
            return next((b for b in re.findall(r'```plantuml\n(.*?)```', text, flags=re.S)
                         if f'title 函数{name}流程图' in b), '')

        text = read_out(out('gui_switch.md'))
        check('七种写法都能解析, 没有文件让解析器崩溃',
              r.result == 'done' and not r.failed and not r.warned
              and r.funcs == ['brace_case', 'default_first', 'tight_comment', 'empty_brace',
                              'empty_switch', 'sw_in_loop', 'loop_in_sw'],
              f'{r.result} {r.failed} {r.warned} {r.funcs}')
        puml = flow_of(text, 'brace_case')
        check('case 的内容用花括号括起来时, 里面的嵌套 switch、循环都在, 分支不再是空的',
              all(s in puml for s in (':switch 内层分发;', ':清零;', 'while (逐个处理?) is (Y)', ':处理;',
                                      ':乙的活;', ':丙的活;')) and ':NOP;' not in puml, puml)
        check('不带 break 的分支(落到下一个分支)的内容也在',
              puml.index(':乙的活;') < puml.index('elseif (丙: 接着往下做?)') < puml.index(':丙的活;'), puml)
        puml = flow_of(text, 'default_first')
        check('default 写在最前面时, 输出里它排在所有分支的最后(PlantUML 要求 else 放在最后)',
              puml.count('else (兜底)') == 1
              and puml.index('if (空分支?) then (Y)') < puml.index('else (兜底)') < puml.index(':计数;'),
              puml)
        puml = flow_of(text, 'tight_comment')
        check('注释的横线或星号后面没留空格时, 不再丢掉第一个字',
              ':申请远程筛选;' in puml and ':两颗星;' in puml, puml)
        puml = flow_of(text, 'empty_brace')
        check('case 后面是一对空的花括号: 这个分支画成空的(NOP), 其余照常',
              puml.count(':NOP;') == 1 and 'if (一?) then (Y)' in puml, puml)
        puml = flow_of(text, 'empty_switch')
        check('switch 里一个分支都没有时: 不再让解析器崩溃, switch 后面的内容照常',
              ':switch 分发;' in puml and ':之后;' in puml and 'if (' not in puml, puml)
        def _has_break_node(node):
            if isinstance(node, flowchart.Break):
                return True
            if isinstance(node, flowchart.Seq):
                return any(_has_break_node(x) for x in node.items)
            if isinstance(node, flowchart.If):
                return any(_has_break_node(br.body) for br in node.branches)
            if isinstance(node, flowchart.Loop):
                return _has_break_node(node.body)
            return False

        puml = flow_of(text, 'sw_in_loop')
        bare_breaks = [ln for ln in puml.splitlines() if ln.strip() == 'break']
        check('循环里的 switch break 不再输出 PlantUML break(不会画成跳出循环), 收尾仍在循环体内',
              not bare_breaks and ':收尾;' in puml and ':之后;' in puml
              and puml.index('endif') < puml.index(':收尾;') < puml.index('endwhile'),
              puml)
        check('循环里的 switch break 排版后没有「跳出循环」节点',
              not _has_break_node(flowchart.parse_puml(puml)[1]), puml)
        puml = flow_of(text, 'loop_in_sw')
        bare_breaks = [ln for ln in puml.splitlines() if ln.strip() == 'break']
        check('switch 里的循环 break 仍输出 PlantUML break(真正跳出该循环)',
              len(bare_breaks) == 1 and ':干活;' in puml and ':之后;' in puml
              and _has_break_node(flowchart.parse_puml(puml)[1]), puml)
        del dialogs[:]
        r = run_gui([switch_c], out('img_sw', 'gui_sw.md'), flow='image')
        check('这些写法的流程图都能画成图片',
              r.result == 'done' and not r.flow_failed and not dialogs
              and sorted(os.listdir(out('img_sw', 'images'))) == sorted(n + '.png' for n in r.funcs),
              r.log[-300:] + str(r.flow_failed))

        print('14. 流程图的版式, 以及太大的图片')

        def puml_of(body):
            return '@startuml\n start\n' + body + '\n stop\n@enduml'

        def switch(n):
            """n 个分支的 switch, 每个分支一句"""
            return puml_of(':switch 分发;' + ''.join(
                ('if' if i == 0 else 'elseif') + ' (条件?) then (Y)\n :分支内容;\n' for i in range(n))
                + 'else (default)\n :其它;\nendif\n:之后;')

        def chain(n):
            """n 层 if, 每一层嵌在上一层的"否则"里(else-if 连着 else-if)"""
            return puml_of(''.join(('else (N)\n' if i else '') + f'if (条件{i}?) then (Y)\n :分支{i};\n'
                                   for i in range(n)) + 'else (N)\nendif\n' * n + ':结束;')

        sizes = {n: flowchart.render(switch(n)).size for n in (3, 6, 12)}
        check('多分支的 switch: 判断框自上而下排成阶梯, 分支再多图也不变宽, 只是变高',
              sizes[3][0] == sizes[6][0] == sizes[12][0] and sizes[3][1] < sizes[6][1] < sizes[12][1],
              str(sizes))
        sizes = {n: flowchart.render(chain(n)).size for n in (3, 6, 10)}
        check('一层套一层的"否则": 宽度只随层数缓慢增长, 不会越套越宽',
              sizes[3][0] <= sizes[6][0] <= sizes[10][0] < 700, str(sizes))
        im = flowchart.render('start\nif (甲?) then (Y)\nelseif (乙?) then (Y)\n:乙的内容;\nendif\n:之后;\nstop')
        check('前一个分支是空的时候也能画', im.convert('L').getextrema()[0] < 128)

        def labels_under_boxes(puml):
            """排好的图里被处理框盖住的标注 [(标注文字, 盖住它的框)]"""
            m = flowchart._Layout(4)
            prims = m.build_seq(flowchart.parse_puml(puml)[1].items).prims
            hits = []
            for p in prims:
                if p[0] != 'text' or p[4] != 'label' or p[5] != 'la':
                    continue
                x, y, w = p[1], p[2], m.label.getlength(p[3][0])
                hits += [(p[3][0], q[1:5]) for q in prims if q[0] == 'rrect'
                         and q[1] < x + w and q[1] + q[3] > x and q[2] < y + 12 * m.s and q[2] + q[4] > y]
            return hits

        hits = labels_under_boxes('start\n:switch 分发;\nif (数据帧?) then (Y)\n:数据逐字节写入缓冲区;\n'
                                  'else (其他类型)\n:丢弃;\nendif\n:之后;\nstop')
        check('"否则"的标注比较宽时(例如 default 的说明), 旁边的分支内容让开, 不盖住标注',
              not hits, str(hits))
        lines = flowchart._Layout(4)._diamond('条件' * 200)[0]
        check('很长的判断条件(没有注释时是原始表达式)折到行数上限后用省略号结尾',
              len(lines) == flowchart.COND_MAX_LINES + 1 and lines[-1] == '…', f'{len(lines)} 行')
        plan = [flowchart._plan(w, h, s) for w, h, s in ((300, 400, 2), (3033, 11897, 2), (9000, 9000, 2),
                                                          (5000, 20000, 1))]
        check('绘制方案: 普通的图放大绘制、2 倍输出; 太大的图不放大; 更大的图连绘制时的放大倍数也降低',
              plan == [(2, 4), (1, 2), (1, 1), (1, 1)], str(plan))
        # 逻辑尺寸本身已超 MAX_PIXELS 时, 1 倍绘制后仍须再缩小, 且读图不触发解压炸弹
        from PIL import Image as _PILImage
        huge = _PILImage.new('L', (20000, 12000), 255)   # 2.4 亿像素 > pillow 默认上限
        fitted = flowchart._fit_output(huge)
        check('超大输出图会被压进像素上限',
              fitted.width * fitted.height <= flowchart.MAX_PIXELS
              and fitted.width <= flowchart.MAX_SIDE and fitted.height <= flowchart.MAX_SIDE,
              f'{fitted.width}x{fitted.height}')
        tiny_big = os.path.join(TMP, 'tiny_flow.png')
        _PILImage.new('L', (64, 32), 255).save(tiny_big, format='PNG', dpi=(96, 96))
        mm = visio_out._png_size_mm(tiny_big)
        check('Word 读流程图尺寸不因解压限制失败',
              abs(mm[0] - 64 / 96 * 25.4) < 0.1 and abs(mm[1] - 32 / 96 * 25.4) < 0.1, str(mm))

        gbk_puml = '@startuml\ntitle 函数gbk_fn流程图\n start\n :中文注释;\n stop\n@enduml\n'
        real_side = flowchart.MAX_SIDE
        flowchart.MAX_SIDE = 200          # 把单边上限调小: 普通的图按 2 倍输出也会超过
        try:
            path = os.path.join(TMP, 'plan.png')
            used = flowchart.save_png(gbk_puml, path, 2)
            sink = flowchart.ImageSink(os.path.join(TMP, 'plan_img'), 2)
            sink.draw_puml('gbk_fn', gbk_puml)
            del dialogs[:]
            r = run_gui([gbk_c], out('img_plan', 'gui_plan.md'), flow='image', scale=2)
        finally:
            flowchart.MAX_SIDE = real_side
        w, h, dpi, _ = png(path)
        check('图片太大时不放大: 按标准倍数保存, 记 96 dpi, 尺寸与标准分辨率的图片相同',
              used == 1 and abs(dpi - 96) < 0.5 and (w, h) == info['gbk_fn'][:2]
              and sink.downscaled == [('gbk_fn', f'{w}x{h}')],
              f'{used} {dpi} {(w, h)} vs {info["gbk_fn"][:2]} {sink.downscaled}')
        with open(os.path.join(TMP, 'settings.json'), encoding='utf-8') as f:
            saved = json.load(f)
        check('没有放大的函数在日志里作了说明; 这不算生成失败, 用户选的分辨率也保留',
              r.result == 'done' and not r.flow_failed and not dialogs
              and r.status_fg == lwuitk.STATUS_COLORS['ok'] and saved.get('scale') == 2
              and f'函数 gbk_fn 的流程图很大 ({w}x{h}), 没有按高清分辨率保存' in r.log,
              r.log[-300:] + str(dialogs))

        print('15. 函数头注释里带方向的参数(@param[in] 这类 doxygen 写法)')
        param_c = os.path.join(src, 'param.c')
        with open(param_c, 'w', encoding='utf-8') as f:
            f.write(SAMPLE_PARAM)
        r = run_gui([param_c], out('gui_param.md'))
        text = read_out(out('gui_param.md'))

        def param_row(name):
            """文档里某个函数的参数一栏, 拆成一条条 参数名 : 说明"""
            m = re.search(r'## 子函数' + name + r'\n.*?\|\s*参\s+数\s*\|\s*(.*?)\s*\|\s*\n', text, flags=re.S)
            return sorted(m.group(1).split('<br>')) if m else []

        check('三个函数都生成了', r.result == 'done' and r.funcs == ['p1', 'p2', 'p3'], r.log[-300:])
        check('方向后面带着类型和指针符号: 说明对上了参数, 方向写在说明的前面',
              param_row('p1') == ['buf : [out] 输出缓冲区', 'len : [in,out] 长度', 'wTrainID : [in] 列车号'],
              str(param_row('p1')))
        check('方向后面只有参数名',
              param_row('p2') == ['a : [in] 输入', 'b : [out] 输出'], str(param_row('p2')))
        check('不带方向的写法不受影响',
              param_row('p3') == ['a : 第一个参数', 'b : 第二个参数'], str(param_row('p3')))

        print('16. 输出 Word 文档')
        from gui import visio_out, word_out
        real_visio = lwuitk.visio_out.visio_available
        lwuitk.visio_out.visio_available = lambda: None      # 自测不依赖本机装了 Visio: 按"没有 Visio"来测
        try:
            # 输出文件写成 .md: 生成 Word 文档时应该自动改成 .docx
            del dialogs[:]
            r = run_gui([a_c, gbk_c], out('word_out', 'gui_word.md'), flow='image', scale=2, fmt='word')
        finally:
            lwuitk.visio_out.visio_available = real_visio
        docx_path = out('word_out', 'gui_word.docx')
        check('生成成功, 输出文件的后缀改成了 .docx',
              r.result == 'done' and os.path.isfile(docx_path)
              and not os.path.exists(out('word_out', 'gui_word.md')), f'{r.result} {r.log[-300:]}')
        check('识别出三个函数', r.funcs == ['sync_adjust', 'scan_all', 'gbk_fn'], str(r.funcs))
        check('输出目录里只有 Word 文档: 没有 Markdown 文档, 也没有 images 目录',
              sorted(os.listdir(out('word_out'))) == ['gui_word.docx'], str(os.listdir(out('word_out'))))
        check('画流程图的临时文件已经清理',
              not [n for n in os.listdir(tempfile.gettempdir()) if n.startswith('cdocgen_word_')])

        def docx_parts():
            with zipfile.ZipFile(docx_path) as z:
                return z.namelist(), z.read('word/document.xml').decode('utf-8')

        names, xml = docx_parts()
        check('流程图是普通图片, 没有内嵌对象(本机按没有 Visio 来测)',
              len([n for n in names if n.startswith('word/media/')]) == 3
              and not [n for n in names if n.startswith('word/embeddings/')], str(names))
        # 1 毫米 = 36000 EMU. 流程图高过 215 毫米会把图题挤到下一页, 宽过 150 毫米会超出页面
        extents = [(int(w), int(h)) for w, h in re.findall(r'<wp:extent cx="(\d+)" cy="(\d+)"', xml)]
        check('文档里每个流程图都不超过 150 x 215 毫米',
              len(extents) == 3 and all(w <= 150 * 36000 and h <= 215 * 36000 for w, h in extents),
              str([(round(w / 36000), round(h / 36000)) for w, h in extents]))
        size = word_out._image_size
        cases = ((1000, 3000), (3000, 1000), (50, 60), (3000, 3000))     # (宽, 高) 毫米
        check('很窄很高的流程图按高度缩小, 很宽很扁的按宽度缩小, 两个都超的按较小的倍数, 小图不放大',
              [(round(w / 36000), round(h / 36000)) for w, h in
               (size(*c) for c in cases)] == [(72, 215), (150, 50), (50, 60), (150, 150)],
              str([(round(w / 36000), round(h / 36000)) for w, h in (size(*c) for c in cases)]))
        # 只数放图的段落: 模板里函数说明表的表题自带一个"与下段同页", 不算在内
        picture_paras = [p for p in re.findall(r'<w:p[ >].*?</w:p>', xml, flags=re.S)
                         if '<w:drawing' in p or '<w:object' in p]
        check('放流程图的段落都设置了"与下段同页"(图题不会再被单独挤到别的页)',
              len(picture_paras) == 3 and all('<w:keepNext/>' in p for p in picture_paras),
              str(len(picture_paras)))
        check('选 PNG 时流程图是普通图片, 不算 Visio 失败、不弹提醒',
              r.result == 'done' and not r.flow_failed and r.status_fg == lwuitk.STATUS_COLORS['ok']
              and not any('没能做成可编辑的 Visio 对象' in m for t, m in dialogs),
              f'{r.flow_failed} {r.status_fg} {dialogs}')

        # 选 Visio 但本机没有时: 降级为 PNG 并提示
        del dialogs[:]
        lwuitk.visio_out.visio_available = lambda: None
        try:
            r_fb = run_gui([a_c], out('word_visio_fb', 'gui_word_fb.md'), flow='visio', fmt='word')
        finally:
            lwuitk.visio_out.visio_available = real_visio
        check('选 Visio 但本机没有时提示流程图是普通图片',
              r_fb.result == 'done' and len(r_fb.flow_failed) == 2
              and r_fb.status_fg == lwuitk.STATUS_COLORS['warn']
              and any(t == '文档已生成, 但有文件存在问题' and '没能做成可编辑的 Visio 对象' in m
                      for t, m in dialogs), f'{r_fb.flow_failed} {r_fb.status_fg} {dialogs}')

        check('文档里有三个函数的标题和三个说明表(模板只有详细设计一章, 表格全是函数说明表)',
              xml.count('>sync_adjust</w:t>') >= 1 and xml.count('>scan_all</w:t>') >= 1
              and xml.count('>gbk_fn</w:t>') >= 1 and xml.count('<w:tbl>') == 3,
              str(xml.count('<w:tbl>')))
        check('说明表的内容填对了: 概述、拆成一行一个的引用函数和全局变量',
              '根据距离校正交叉点' in xml and '>sync_get_index</w:t>' in xml
              and '>dis : 简单的距离</w:t>' in xml and '>type : 类型</w:t>' in xml
              and '>交叉点校正的数量</w:t>' in xml, '')
        check('文档末尾没有空段落(否则会多出一页空白): 节属性紧跟在最后一个图题后面',
              re.search(r'</w:p>\s*<w:sectPr[ >].*</w:sectPr>\s*</w:body>\s*</w:document>\s*$', xml,
                        flags=re.S) is not None, xml[-400:])
        with open(os.path.join(TMP, 'settings.json'), encoding='utf-8') as f:
            saved = json.load(f)
        check('输出格式记进了设置', saved.get('format') == 'word', str(saved))

        # 切换输出格式时, 输出文件的后缀跟着变; 与格式一致时保持原样
        root = tk.Tk()
        root.withdraw()
        try:
            app = lwuitk.CDocGenGUI(root, settings_path=os.path.join(TMP, 'settings.json'))
            app.var_out.set(r'C:\doc\报告.md')
            app.var_format.set(lwuitk.FORMAT_LABELS['word'])
            app._on_format_change()
            to_word = app.var_out.get()
            flow_state = app.cb_flow.instate(['disabled'])
            flow_word = app.var_flow.get()
            flow_values_word = list(app.cb_flow.cget('values'))
            app.var_out.set(r'C:\doc\报告.docx')
            app._on_format_change()
            same = app.var_out.get()
            # Word 下选 PNG 时"图片分辨率"可用; 选 Visio 时变灰
            app.var_flow.set(lwuitk.WORD_FLOW_LABELS['image'])
            app._update_scale_state()
            scale_on_png = not app.cb_scale.instate(['disabled'])
            app.var_flow.set(lwuitk.WORD_FLOW_LABELS['visio'])
            app._update_scale_state()
            scale_on_visio = app.cb_scale.instate(['disabled'])
            app.var_format.set(lwuitk.FORMAT_LABELS['md'])
            app._on_format_change()
            to_md = app.var_out.get()
            flow_state_md = app.cb_flow.instate(['disabled'])
            flow_values_md = list(app.cb_flow.cget('values'))
        finally:
            for after_id in root.tk.splitlist(root.tk.call('after', 'info')):
                root.after_cancel(after_id)
            root.destroy()
            gc.collect()
        check('切换到 Word 时输出文件的后缀改成 .docx, "流程图"可选 Visio/PNG(默认 Visio); 已经是 .docx 时不改动',
              to_word == r'C:\doc\报告.docx' and same == r'C:\doc\报告.docx'
              and not flow_state and flow_word == lwuitk.WORD_FLOW_LABELS['visio']
              and flow_values_word == list(lwuitk.WORD_FLOW_LABELS.values())
              and scale_on_png and scale_on_visio,
              f'{to_word} {same} {flow_state} {flow_word} {flow_values_word} '
              f'scale_png={scale_on_png} scale_visio={scale_on_visio}')
        check('切换回 Markdown 时后缀改回 .md, "流程图"恢复 Markdown 的三项',
              to_md == r'C:\doc\报告.md' and not flow_state_md
              and flow_values_md == list(lwuitk.MD_FLOW_LABELS.values()),
              f'{to_md} {flow_state_md} {flow_values_md}')

        print('17. Visio 输出的连线整理(不需要 Visio, collect 和 .vdx 的写出都是纯 XML 操作)')

        def visio_puml(body):
            return '@startuml\n start\n' + body + '\n stop\n@enduml'

        # 带else的if、多分支的switch、while循环: 汇合的收尾段要接进各支路, 两端都落到框上
        visio_cases = [
            ('if_else', visio_puml('if (甲?) then (Y)\n:乙;\nelse (N)\n:丙;\nendif\n:之后;')),
            ('switch3', visio_puml(':switch 分发;\nif (条件1?) then (Y)\n:分支1;\n'
                                   'elseif (条件2?) then (Y)\n:分支2;\nelse (default)\n:其它;\nendif\n:之后;')),
            ('while1', visio_puml('while (条件?) is (Y)\n:干活;\nendwhile\n:之后;')),
            # 条件折成 5 行以上的判断框非常高, "否则"分支的框排到了菱形下尖的上面, 它的入口点落在
            # 菱形的外接矩形里(2026-12-14 用户反馈: 这种函数生成 Word 文档时报错). 条件短了不会触发:
            # 折成 4 行(高 176)时"否则"分支还在菱形下方, 5 行(高 220)才出问题
            ('tall_if', visio_puml('if (' + '机械编组列车处于远程RM模式或者ZC允许了远程RM或者列车申请了远程RM，' * 3
                                   + '编组异常时需要清除免筛序列?) then (Y)\n:甲;\nelse (N)\n:乙;\nendif\n:之后;')),
            # 分支里再套一层: 里层分支的框(丙)整个在主线上的框(之后)的右边
            ('right_in', visio_puml(':甲;\nif (外层?) then (Y)\n:乙;\nif (里层?) then (Y)\n:丙;\nendif\nendif\n:之后;')),
            # break 跳出循环: "跳出循环"标签的线要连到循环之后的下一个框, 绕过循环体里剩下的部分
            # (2026-12-15 用户反馈: break 后应连线到下一步的框)
            ('break_while', visio_puml(':甲;\nwhile (条件?) is (Y)\n:干活;\nif (跳出?) then (Y)\n:准备;\nbreak\nendif\n:收尾;\nendwhile\n:之后;')),
            ('break_repeat', visio_puml(':甲;\nrepeat\n:干活;\nif (跳出?) then (Y)\n:准备;\nbreak\nendif\n:再干;\nrepeat while (条件?)\n:之后;')),
            # 嵌套循环: break 只跳出所在的那一层, 连到内层循环之后的下一个框
            ('break_nested', visio_puml(':甲;\nwhile (外?) is (Y)\nwhile (内?) is (Y)\nif (跳?) then (Y)\n:备;\nbreak\nendif\nendwhile\n:外体;\nendwhile\n:之后;')),
            # 很长的顺序块: 页面高超过 10 英寸, 触发笔画缩放(线宽/框边/标注字号按页面大小放大)
            ('long_seq', visio_puml(':甲;\n' + ':干活;\n' * 24 + ':之后;')),
        ]
        stats, clean, below_ok = [], True, True
        for name, puml in visio_cases:
            block = flowchart._Layout(1, terminators=True).build(flowchart.parse_puml(puml)[1])
            links = visio_out.collect(block.prims)[1]
            dangling = sum(1 for c in links if not (c['from'] and c['to'] and c['from_side'] and c['to_side']))
            # 排在判断框下方、与它同在一条竖线上的框, 上沿不能高于判断框的下顶点(条件很长时判断框很高)
            for d in (p for p in block.prims if p[0] == 'diamond'):
                d_bot = d[2] + d[4] / 2
                for r in (p for p in block.prims if p[0] == 'rrect' and abs(p[1] + p[3] / 2 - d[1]) < 0.5
                          and d[2] < p[2] < d_bot + 120):
                    below_ok = below_ok and r[2] >= d_bot
            no_arrow = sum(1 for c in links if not c['arrow'])
            uniq = {(id(c['from']), id(c['to']), tuple(c['pts'])) for c in links}
            stats.append(f'{name} {len(links)} 条线(悬空 {dangling}, 无箭头 {no_arrow}, 重复 {len(links) - len(uniq)})')
            clean = clean and dangling == 0 and no_arrow == 0 and len(uniq) == len(links)
        check('Visio 输出的连线: 每条线的两端都落在框的边上、都带箭头, 同一对框之间没有重复的连线(汇合的收尾段接进了支路)',
              clean, ' '.join(stats))
        check('判断框很高时(条件折成很多行), 排在它下面的框在菱形下顶点以下, 不会压住菱形', below_ok)

        # 连线现在自己写路径(与 PNG 流程图同一条走线): 路径必须横平竖直, 不能有斜线段; 端点都落在
        # 框的连接点上(主线的进入点是框的上连接点). 2026-12-15 起不再由 Visio 布线(它不避障, 会让
        # 连线从别的框后面穿过), "来源框在目标框右边就从右侧进入"的规则也一并去掉了: 路径自己画
        # 之后, 把粘接点改到右侧而路径末端还在顶点上, 两者对不上会画出斜线
        links_r = visio_out.collect(flowchart._Layout(1, terminators=True).build(
            flowchart.parse_puml(dict(visio_cases)['right_in'])[1]).prims)[1]
        side = {(c['from'].lines[0], c['to'].lines[0]): c['to_side'] for c in links_r}

        def slants(pts):
            return [(p, q) for p, q in zip(pts, pts[1:])
                    if abs(p[0] - q[0]) > 1e-6 and abs(p[1] - q[1]) > 1e-6]

        check('连线的路径都是横平竖直的, 没有斜线段; 目标框的进入点是它的上连接点(与 PNG 流程图的走线一致)',
              not any(slants(c['pts']) for c in links_r)
              and side.get(('丙', '之后')) == 'top' and side.get(('乙', '里层?')) == 'top'
              and side.get(('里层?', '之后')) == 'top', side)

        # then 支路汇合: 出口正下方没有框时直下再左回主线, 不再无条件拐到右侧通道;
        # 下面还有同列 elseif 时仍绕 rail, 避免竖线穿过兄弟框(2026-12-16 用户反馈)
        def join_max_x(puml_key, from_text):
            links = visio_out.collect(flowchart._Layout(1, terminators=True).build(
                flowchart.parse_puml(dict(visio_cases)[puml_key])[1]).prims)[1]
            hit = next(c for c in links
                       if c['from'] and c['from'].lines and c['from'].lines[0] == from_text)
            return max(p[0] for p in hit['pts']), hit['pts'][0][0]

        if_else_max, if_else_exit = join_max_x('if_else', '乙')
        sw1_max, sw1_exit = join_max_x('switch3', '分支1')
        sw2_max, sw2_exit = join_max_x('switch3', '分支2')
        check('简单 if/else 的 then 汇合直下(最大 x 等于出口 x, 不拐到 rail)',
              abs(if_else_max - if_else_exit) < 1e-6, f'max={if_else_max} exit={if_else_exit}')
        check('多 elseif 时上支仍绕 rail(最大 x 大于出口 x); 最下支无遮挡则直下',
              sw1_max > sw1_exit + 1 and abs(sw2_max - sw2_exit) < 1e-6,
              f'分支1 max={sw1_max} exit={sw1_exit}; 分支2 max={sw2_max} exit={sw2_exit}')

        # 写出 .vdx(不调 Visio), 检查连线的写法: 不带主控形状(带了"动态连接线"主控形状的话, Visio 打开时
        # 会把写好的路径整个替换掉), 自己写 XForm/Geom(中间的走向照着排版画, 不会从别的框后面穿过),
        # 两端静态粘到框的连接点上(BeginX/EndX 写成对框连接点的引用公式); 页面设置成连线交叉处不画跨线弧
        VIS = '{http://schemas.microsoft.com/visio/2003/core}'
        vdoc = visio_out.VdxDoc()
        for name, puml in visio_cases:
            visio_out._draw_page(vdoc, name, puml)
        vdx_path = os.path.join(TMP, 'flows.vdx')
        vdoc.save(vdx_path)
        vpages = ET.parse(vdx_path).getroot().find(VIS + 'Pages')
        vshapes = [s for page in vpages for s in page.iter(VIS + 'Shape')]
        vnames = {s.get('NameU') for s in vshapes}
        vlines = [s for s in vshapes if s.find(VIS + 'XForm1D') is not None]
        bad_f = []
        for s in vlines:
            for tag in ('BeginX', 'EndX'):
                f = s.find(VIS + 'XForm1D/' + VIS + tag).get('F', '')
                ref = f[len('PAR(PNT('):].split('!')[0] if f.startswith('PAR(PNT(') else None
                if ref is None or ref not in vnames:
                    bad_f.append((s.get('NameU'), tag, f))
        slanted, no_geom = [], []
        for s in vlines:
            if s.find(VIS + 'Geom') is None:
                no_geom.append(s.get('NameU'))
                continue
            x1d = s.find(VIS + 'XForm1D')
            bx, by = float(x1d.find(VIS + 'BeginX').text), float(x1d.find(VIS + 'BeginY').text)
            pts = [(bx, by)]
            for e in s.find(VIS + 'Geom'):
                if e.tag in (VIS + 'MoveTo', VIS + 'LineTo'):
                    pts.append((bx + float(e.find(VIS + 'X').text), by + float(e.find(VIS + 'Y').text)))
            slanted += [(s.get('NameU'), p, q) for p, q in slants(pts)]
        check('.vdx 里的连线不带主控形状, 自己写 XForm/Geom(路径按排版画, 没有斜线段), '
              'BeginX/EndX 都写成对框连接点的引用公式, 引用的形状名都存在',
              bool(vlines) and not any(s.get('Master') for s in vlines) and not no_geom
              and not slanted and not bad_f,
              f'{len(vlines)} 条连线, 带了主控形状 {[s.get("NameU") for s in vlines if s.get("Master")]}, '
              f'没写路径 {no_geom}, 斜线段 {slanted[:3]}, 公式不对 {bad_f[:3]}')
        jumps = [e.text for page in vpages for e in page.findall(VIS + 'PageSheet/' + VIS + 'PageLayout/' + VIS + 'LineJumpCode')]
        check('.vdx 里每一页都设置了连线交叉处不画跨线弧(LineJumpCode 为 0)',
              bool(jumps) and all(t == '0' for t in jumps), jumps)

        # 连线要排在框后面(后画的盖住先画的): 箭头尖和线端露在框边上面, 双击进 Visio 时
        # 不会被框的填充挡住而看起来离框还有空隙. 有 Master 的是框, 没有的是连线.
        stacked = all(
            [bool(s.get('Master')) for s in page.iter(VIS + 'Shape')]
            == sorted((bool(s.get('Master')) for s in page.iter(VIS + 'Shape')), reverse=True)
            for page in vpages)
        check('.vdx 里每一页的连线都排在框后面(线盖住框边, 端点贴在连接点上)', stacked)

        # 笔画缩放: 大页面用 stroke_scale 略加粗(平方根封顶); 框边始终写线宽; 框内字/标注字号固定
        scaled_ok, scaled_note = True, []
        for i, page in enumerate(vpages):
            sheet = page.find(VIS + 'PageSheet/' + VIS + 'XForm')
            w_in = float(sheet.find(VIS + 'Width').text)
            h_in = float(sheet.find(VIS + 'Height').text)
            f = visio_out.stroke_scale(w_in, h_in)
            n_line = n_box = n_label = 0
            for s in page.iter(VIS + 'Shape'):
                one_d = s.find(VIS + 'XForm1D') is not None
                lw = s.find(VIS + 'Line/' + VIS + 'LineWeight')
                if one_d:
                    scaled_ok = scaled_ok and lw is not None and abs(float(lw.text) - visio_out.LINE_WEIGHT * f) < 1e-6
                    n_line += 1
                else:
                    scaled_ok = scaled_ok and lw is not None and abs(float(lw.text) - visio_out.LINE_WEIGHT * f) < 1e-6
                    n_box += 1
                    # 有文字的框用 BOX_FONT_SIZE
                    if s.find(VIS + 'Text') is not None and ''.join(s.find(VIS + 'Text').itertext()).strip():
                        cs = s.find(VIS + 'Char/' + VIS + 'Size')
                        scaled_ok = scaled_ok and cs is not None and abs(float(cs.text) - visio_out.BOX_FONT_SIZE / 72) < 1e-6
                tx = s.find(VIS + 'TextXForm')
                if tx is not None:
                    text = ''.join(s.find(VIS + 'Text').itertext())
                    want_w = max(len(text), 1) * visio_out.LABEL_SIZE / 72
                    scaled_ok = scaled_ok and abs(float(tx.find(VIS + 'TxtWidth').text) - want_w) < 1e-4
                    cs = s.find(VIS + 'Char/' + VIS + 'Size')
                    scaled_ok = scaled_ok and cs is not None and abs(float(cs.text) - visio_out.LABEL_SIZE / 72) < 1e-6
                    n_label += 1
            scaled_note.append(f'{vpages[i].get("NameU")} {w_in:.1f}x{h_in:.1f}寸 系数{f:.2f}(线{n_line} 框{n_box} 标注{n_label})')
        check('.vdx 里的线宽/框边按页面平方根略加粗(封顶 2.5), 框内字与标注字号固定',
              scaled_ok, '; '.join(scaled_note))

        # 连线上的标注(是/否): 归给离它最近的那条线, 按"标注到线的距离"找. 排版器把"是"写在横线的中间,
        # 支路的内容很宽时这条横线很长, 标注离线的两个端点都有几十到几百像素, 按"离端点 40 像素以内"去找
        # 就把它丢了(2026-12-14 用户反馈: 有些"是"没有加上)
        label_cases = visio_cases + [
            ('wide_box', visio_puml(':甲;\nif (条件?) then (Y)\n:一段非常非常长的分支内容用来把横线拉得很长很长很长很长;\nendif\n:之后;')),
            # 标注是多个字: 文字块的宽度按字数估, 去掉文字块的内边距才放得下(不然 Visio 把它折成两行)
            ('long_label', visio_puml(':甲;\nif (条件满足?) then (条件满足)\n:乙;\nelse (条件不满足)\n:丙;\nendif\n:之后;')),
        ]
        kept, missing, wide = [], [], None
        for name, puml in label_cases:
            block = flowchart._Layout(1, terminators=True).build(flowchart.parse_puml(puml)[1])
            links = visio_out.collect(block.prims)[1]
            n_labels = sum(1 for p in block.prims if p[0] == 'text' and p[4] == 'label')
            kept.append((name, sum(len(c['label']) for c in links), n_labels))
            # 判断框出来的两条线("是"和"否")各带一个标注
            missing += [f'{name} {c["from"].lines[0]} {c["from_side"]}' for c in links
                        if c['from'] is not None and c['from'].kind == 'decision' and len(c['label']) != 1]
            if name == 'wide_box':
                lab = next(lab for c in links for lab in c['label'])
                c = next(c for c in links if lab in c['label'])
                # 标注离最近的一个线端点的距离(旧的归属规则只认 40 像素以内的), 以及它到所在线的距离
                wide = (lab['text'], c['from_side'],
                        round(min(min((q['pts'][0][0] - lab['x']) ** 2 + (q['pts'][0][1] - lab['y']) ** 2,
                                      (q['pts'][-1][0] - lab['x']) ** 2 + (q['pts'][-1][1] - lab['y']) ** 2) ** 0.5
                                  for q in links)),
                        round(visio_out._line_dist((lab['x'], lab['y']), c['pts']), 1))
        check('Visio 连线上的标注(是/否)一个不丢: 按标注到线的距离归给离它最近的线, 不按到线端点的距离',
              all(k[1] == k[2] for k in kept) and not missing
              and wide is not None and wide[0] == '是' and wide[1] == 'right' and wide[2] > 40 and wide[3] <= 20,
              f'保留/共有 {[f"{k[0]} {k[1]}/{k[2]}" for k in kept]}; 判断框出来却没有恰好一个标注的线 {missing}; '
              f'分支很宽时的"是"(文字, 起点在判断框的哪一侧, 离最近线端的距离, 到所在线的距离) {wide}')

        # 标注写进 .vdx: 文字块不留内边距、按锚点对齐(多字的标注才不会被折成两行); 连线不带主控形状,
        # 写在文件里的文字块位置 Visio 打开时原样保留, 所以位置直接就是排版指定的那个(离连线起点的偏移)
        vdoc2 = visio_out.VdxDoc()
        for name, puml in label_cases:
            visio_out._draw_page(vdoc2, name, puml)
        vdx_path2 = os.path.join(TMP, 'flows_label.vdx')
        vdoc2.save(vdx_path2)
        vpages2 = ET.parse(vdx_path2).getroot().find(VIS + 'Pages')
        placed, style, n_labels = True, True, 0
        for i, (name, puml) in enumerate(label_cases):
            labeled = [s for s in vpages2[i].iter(VIS + 'Shape')
                       if s.find(VIS + 'TextXForm') is not None and s.find(VIS + 'XForm1D') is not None
                       and s.find(VIS + 'Text') is not None]
            links = visio_out.collect(flowchart._Layout(1, terminators=True).build(flowchart.parse_puml(puml)[1]).prims)[1]
            anchors = [lab['anchor'] for c in links for lab in c['label']]
            for s, anchor in zip(labeled, anchors):
                tx, x1 = s.find(VIS + 'TextXForm'), s.find(VIS + 'XForm1D')
                # 文字块的定位点 = 连线起点 + 文件里写的偏移, 落在连线的第一个点上(竖线旁的"否")或
                # 连线的横段上方(横线上方的"是"): 偏移非空说明位置是按排版写的, 没有被挪到起点上
                dx, dy = float(tx.find(VIS + 'TxtPinX').text), float(tx.find(VIS + 'TxtPinY').text)
                placed = placed and not (abs(dx) < 1e-9 and abs(dy) < 1e-9)
                tb = s.find(VIS + 'TextBlock')
                margins = [e.text for e in tb] if tb is not None else None
                style = (style and margins == ['0'] * 4 + [{'a': '0', 'm': '1', 's': '2'}[anchor[1]]]
                         and s.find(VIS + 'Para/' + VIS + 'HorzAlign').text == {'l': '0', 'm': '1', 'r': '2'}[anchor[0]]
                         # 文字块的宽度 = 字数 x 字号: 没有内边距时每个字都放得下
                         and abs(float(tx.find(VIS + 'TxtWidth').text)
                                 - len(''.join(s.find(VIS + 'Text').itertext())) * visio_out.LABEL_SIZE / 72) < 1e-4)
            n_labels += len(labeled)
        check('.vdx 里的连线标注: 文字块不留内边距、按锚点对齐, 位置按排版写进文件(连线不带主控形状, 打开时不会被挪走)',
              placed and style and n_labels > 10, f'位置 {placed}, 文字块样式 {style}, {n_labels} 个标注')

        # break 跳出循环: "跳出循环"标签有一条线连到循环之后的下一个框, 绕过循环体里剩下的部分;
        # 嵌套循环时只跳出所在的那一层. 连线的两端都落在框上(标签和目标框), 路径横平竖直
        brk_detail, brk_ok = [], True
        for name, want in (('break_while', '之后'), ('break_repeat', '之后'), ('break_nested', '外体')):
            links = visio_out.collect(flowchart._Layout(1, terminators=True).build(
                flowchart.parse_puml(dict(visio_cases)[name])[1]).prims)[1]
            bl = [c for c in links if c['from'] is not None and c['from'].kind == 'break']
            ok = (len(bl) == 1 and bl[0]['to'] is not None and bl[0]['to'].lines[0] == want
                  and bl[0]['from_side'] and bl[0]['to_side'] and not slants(bl[0]['pts']))
            # 路径在循环体的右边绕过去: 最靠右的一点在"准备"框(标签上面那个框)的右边
            prep = next((b for b in visio_out.collect(flowchart._Layout(1, terminators=True).build(
                flowchart.parse_puml(dict(visio_cases)[name])[1]).prims)[0] if b.lines == ['准备']), None)
            if bl and prep is not None:
                ok = ok and max(p[0] for p in bl[0]['pts']) > prep.x + prep.w
            brk_ok = brk_ok and ok
            brk_detail.append(f'{name} {[(c["from"].lines[0] if c["from"] else None, c["to"].lines[0] if c["to"] else None) for c in bl]}')
        check('break 跳出循环: "跳出循环"标签有线连到循环后的下一个框(嵌套时连到所在循环之后的框), 绕过循环体里剩下的部分',
              brk_ok, brk_detail)

        print('18. PNG 流程图: 首尾相接的两段线只在线的终点画一个箭头(不需要 Visio)')
        # 排版器把连线画成首尾相接的两段(上一段结束在"如果"模块的顶上, 模块自己再画入口线), 两段都带箭头,
        # 看起来是一条线上有两个箭头(2026-12-14 用户反馈过). 排版的做法与 render 相同
        layout = flowchart._Layout(1)
        prims = layout.build_seq(flowchart.parse_puml(visio_cases[0][1])[1].items).prims
        no_arrow = flowchart._seam_ends(prims)
        paths = [p for p in prims if p[0] == 'path']
        detail = []
        seams_ok = bool(no_arrow)
        for i in no_arrow:
            pts = prims[i][1]
            follows = [q for q in paths if q[2] and q[1] is not pts and q[1][0] == pts[-1]]
            (ax, ay), (bx, by) = pts[-2], pts[-1]
            straight = any(abs((bx - ax) * (q[1][1][1] - q[1][0][1]) - (by - ay) * (q[1][1][0] - q[1][0][0])) < 1e-6
                           for q in follows)
            seams_ok = seams_ok and straight
            detail.append((i, prims[i][1][-1], len(follows)))
        check('"开始"到判断框之间的线是首尾相接的两段: 前一段(结束在接缝上)不再画箭头', seams_ok, detail)
        # 看像素: 接缝处是一条细线; 线真正的终点上(判断框的上顶点)还有箭头
        img = flowchart.render(visio_cases[0][1], 1)
        px = img.load()
        margin = layout.margin             # 没有 title 时, 图片坐标 = 排版坐标 + 页边距

        def widest_dark(x, y0, y1):
            """以 x 为中心的一列附近, 第 y0..y1 行里横向连续的深色像素最多有几个"""
            best = 0
            for y in range(y0, y1 + 1):
                run = 0
                for xx in range(x - 20, x + 21):
                    run = run + 1 if px[xx, y] < 128 else 0
                    best = max(best, run)
            return best

        first = sorted(no_arrow)[0]
        seam = next(p for p in paths if p[2] and p[1][0] == prims[first][1][-1])[1]     # 接在后面的那一段
        sx, sy = (round(v + margin) for v in seam[0])
        ex, ey = (round(v + margin) for v in seam[-1])
        thin = widest_dark(sx, sy - 8, sy - 1)      # 接缝上方: 原来箭头所在的地方
        head = widest_dark(ex, ey - 10, ey - 3)     # 线的终点(判断框的上顶点)上方: 箭头的最宽处
        check('图上接缝处是细线(没有箭头), 线的终点上仍有箭头', thin <= 4 and head >= 6, f'接缝处宽 {thin}, 终点处宽 {head}')

        print('19. 智能模式: 扫描目录、勾选/名单、只生成选中的函数')
        fdir = os.path.join(TMP, 'func_mode')
        os.makedirs(fdir, exist_ok=True)
        with open(os.path.join(fdir, 'one.c'), 'w', encoding='utf-8') as f:
            f.write('/** @brief alpha */\nint alpha(void)\n{\n\t/*- a */\n\ta();\n\treturn 0;\n}\n'
                    '/** @brief beta */\nint beta(void)\n{\n\t/*- b */\n\tb();\n\treturn 0;\n}\n')
        with open(os.path.join(fdir, 'two.c'), 'w', encoding='utf-8') as f:
            f.write('/** @brief gamma */\nint gamma(void)\n{\n\t/*- g */\n\tg();\n\treturn 0;\n}\n'
                    '/** @brief alpha other */\nint alpha(void)\n{\n\t/*- a2 */\n\ta2();\n\treturn 0;\n}\n')
        scanned = func_index.scan_directory(fdir, ['*.c'], True)
        check('扫描目录得到函数索引(含同名)',
              len(scanned.entries) == 4 and not scanned.errors
              and [e.name for e in scanned.entries] == ['alpha', 'beta', 'gamma', 'alpha'],
              [(e.name, os.path.basename(e.file), e.line) for e in scanned.entries])

        # 工程根下源码在子目录: 未含子目录 → 0 文件; 含子目录 → 能扫到
        nest_root = os.path.join(TMP, 'func_nested')
        nest_src = os.path.join(nest_root, 'Code')
        os.makedirs(nest_src, exist_ok=True)
        with open(os.path.join(nest_src, 'deep.c'), 'w', encoding='utf-8') as f:
            f.write('/** @brief deep_fn */\nint deep_fn(void)\n{\n\treturn 1;\n}\n')
        flat = lwuitk.collect_files([nest_root], ['*.c'], False)
        deep = lwuitk.collect_files([nest_root], ['*.c'], True)
        check('未含子目录时工程根收集到 0 个文件', flat == [], flat)
        check('含子目录时可收集到子目录中的 .c',
              len(deep) == 1 and os.path.basename(deep[0]) == 'deep.c', deep)
        nested_scan = func_index.scan_directory(nest_root, ['*.c'], True)
        check('含子目录扫描能解析到子目录函数',
              nested_scan.file_count == 1 and [e.name for e in nested_scan.entries] == ['deep_fn'],
              nested_scan.entries)

        # 函数注释带空的 @author/@file 等文件级标签时, 不应 KeyError 整文件失败
        tag_dir = os.path.join(TMP, 'func_tags')
        os.makedirs(tag_dir, exist_ok=True)
        with open(os.path.join(tag_dir, 'tagged.c'), 'w', encoding='utf-8') as f:
            f.write('/**\n * @brief clear area\n * @name tagged_fn\n * @author\n'
                    ' * @date 2022/11/17\n * @file tagged.c\n * @details 无\n'
                    ' * @return 无\n */\nvoid tagged_fn(void)\n{\n\treturn;\n}\n')
        tagged = func_index.scan_directory(tag_dir, ['*.c'], True)
        check('空 @author/@file 注释不导致扫描失败',
              tagged.file_count == 1 and not tagged.errors
              and [e.name for e in tagged.entries] == ['tagged_fn'],
              (tagged.errors, [e.name for e in tagged.entries]))

        # 文件以无换行的 #endif 结尾时, 不应再因 p_error(None) 整文件失败
        endif_dir = os.path.join(TMP, 'func_endif')
        os.makedirs(endif_dir, exist_ok=True)
        with open(os.path.join(endif_dir, 'endif.c'), 'wb') as f:
            f.write(b'#ifdef X\n/** @brief x */\nint endif_fn(void)\n{\n\treturn 0;\n}\n#endif')
        endif_scan = func_index.scan_directory(endif_dir, ['*.c'], True)
        check('末尾无换行 #endif 不导致扫描 AttributeError',
              endif_scan.file_count == 1 and not endif_scan.errors
              and [e.name for e in endif_scan.entries] == ['endif_fn'],
              str((endif_scan.errors, [e.name for e in endif_scan.entries])))

        # /*- */ 去掉标记后是空注释. 它挂在 for 上时, 不应因空串取下标让整文件扫描失败
        empty_dir = os.path.join(TMP, 'func_empty_cmt')
        os.makedirs(empty_dir, exist_ok=True)
        with open(os.path.join(empty_dir, 'empty_cmt.c'), 'w', encoding='utf-8') as f:
            f.write('/** @brief empty comment before for */\n'
                    'void empty_cmt_fn(void)\n{\n'
                    '\tint i;\n'
                    '\t/*- */\n'
                    '\tfor (i = 0; i < 1; i++)\n'
                    '\t{\n\t\ti++;\n\t}\n}\n')
        empty_scan = func_index.scan_directory(empty_dir, ['*.c'], True)
        check('for 前的空 /*- */ 注释不导致扫描 IndexError',
              empty_scan.file_count == 1 and not empty_scan.errors
              and [e.name for e in empty_scan.entries] == ['empty_cmt_fn'],
              str((empty_scan.errors, [e.name for e in empty_scan.entries])))

        # 关键字把宏常量标成类型时, (UINT32)TIME_XXX 仍应能抽出函数; struct_ 前缀无关键字也当类型
        compat_dir = os.path.join(TMP, 'func_compat')
        os.makedirs(compat_dir, exist_ok=True)
        key_compat = os.path.join(compat_dir, 'key.ini')
        with open(key_compat, 'w', encoding='ascii') as f:
            f.write('UINT8=INT\nUINT32\nTIME_ZCCYCRUN\n')
        with open(os.path.join(compat_dir, 'compat.c'), 'w', encoding='utf-8') as f:
            f.write('/** @brief uses macro-as-type and struct_ type */\n'
                    'UINT8 compat_fn(struct_IntfZC_FGInfo *p)\n{\n'
                    '\tUINT32 d = 400;\n'
                    '\tUINT8 x = (UINT8)(d / (UINT32)TIME_ZCCYCRUN);\n'
                    '\t(void)p;\n\treturn x;\n}\n')
        compat = func_index.scan_directory(compat_dir, ['*.c'], True, keyword=key_compat)
        check('宏常量误标类型 + struct_ 前缀仍能扫描出函数',
              not compat.errors and [e.name for e in compat.entries] == ['compat_fn'],
              str((compat.errors, [e.name for e in compat.entries])))
        # 新版智能模式: 按名单提取到 yy.mm.dd-hh.mm.ss.c, 再衔接常规模式生成
        ext_dir = os.path.join(TMP, 'smart_extract_src')
        ext_out_dir = os.path.join(TMP, 'smart_extract_out')
        os.makedirs(ext_dir, exist_ok=True)
        os.makedirs(ext_out_dir, exist_ok=True)

        # UTF-8 文件: 正常 Doxygen 头 + 跨行签名 + 字符串/注释中的花括号
        with open(os.path.join(ext_dir, 'ok_utf8.c'), 'w', encoding='utf-8') as f:
            f.write(
                '/* 文件版权头, 不应被抓成函数注释 */\n\n\n'
                '/**\n'
                ' * @brief 中文说明函数\n'
                ' * @param a 输入值\n'
                ' * @return 结果\n'
                ' */\n'
                'static\n'
                'int\n'
                'good_fn(int a)\n'
                '{\n'
                '\t/* 注释里的花括号 { } */\n'
                '\tconst char *s = "{not_end}";\n'
                '\t(void)s;\n'
                '\t/*- 计算结果 */\n'
                '\treturn a + 1;\n'
                '}\n'
            )

        # GBK 文件: 缺少 Doxygen 注释头(只有普通注释)
        with open(os.path.join(ext_dir, 'no_doxy_gbk.c'), 'wb') as f:
            f.write(
                ('// 普通单行注释\n'
                 'int plain_fn(int x)\n{\n\t/*- 干活 */\n\treturn x * 2;\n}\n').encode('gbk')
            )

        # 无 @brief 的不合法 Doxygen 头
        with open(os.path.join(ext_dir, 'bad_doxy.c'), 'w', encoding='utf-8') as f:
            f.write(
                '/**\n'
                ' * @author someone\n'
                ' */\n'
                'void bad_doxy_fn(void)\n{\n\treturn;\n}\n'
            )

        # target_names 只保留名单内函数
        req_names = ['good_fn', 'plain_fn', 'bad_doxy_fn', 'not_exist_fn']
        t_scan = func_index.scan_directory(ext_dir, ['*.c'], True, target_names=req_names)
        check('target_names 仅收集名单内函数',
              not t_scan.errors
              and {e.name for e in t_scan.entries} == {'good_fn', 'plain_fn', 'bad_doxy_fn'},
              str((t_scan.errors, [e.name for e in t_scan.entries])))

        s_single, s_dups, s_missing = func_index.group_matches_by_name(t_scan.entries, req_names)
        check('group_matches_by_name 区分唯一命中/重名/未找到',
              [e.name for e in s_single] == ['good_fn', 'plain_fn', 'bad_doxy_fn']
              and s_dups == [] and s_missing == ['not_exist_fn'],
              f'{[e.name for e in s_single]} {s_dups} {s_missing}')

        # 同名分组检查
        g_single, g_dups, g_missing = func_index.group_matches_by_name(
            scanned.entries, func_index.parse_name_list('alpha\nbeta\nnope\n'))
        check('group_matches_by_name 正确分出重名组',
              [e.name for e in g_single] == ['beta']
              and len(g_dups) == 1 and g_dups[0][0] == 'alpha' and len(g_dups[0][1]) == 2
              and g_missing == ['nope'],
              f'{g_single} {g_dups} {g_missing}')

        # 全部未找到时不写空 .c
        empty_c = os.path.join(ext_out_dir, 'should_not_exist.c')
        empty_rep = func_index.write_extracted_c(
            empty_c, [], root_dir=ext_dir, missing_names=['ghost_fn'])
        check('全部未找到时不生成空 .c 文件',
              not os.path.exists(empty_c) and empty_rep.missing == ['ghost_fn'],
              str(empty_rep))

        # 正常写入提取 .c (含混编码/跨行签名/补默认头/普通单星 source 注释)
        import re as _re
        import time as _t
        today_c = os.path.join(ext_out_dir, _t.strftime('%y.%m.%d-%H.%M.%S.c'))
        rep = func_index.write_extracted_c(
            today_c, s_single, root_dir=ext_dir, missing_names=s_missing)
        ext_code = open(today_c, encoding='utf-8').read() if os.path.isfile(today_c) else ''
        check('提取 .c 写出 UTF-8 且包含三个函数与中文',
              len(rep.written) == 3
              and '中文说明函数' in ext_code
              and '干活' in ext_code
              and '文件版权头' not in ext_code
              and '/* source: ok_utf8.c:' in ext_code
              and '/** source:' not in ext_code
              and '{not_end}' in ext_code
              and 'static\nint\ngood_fn(int a)' in ext_code,
              ext_code[:400])
        check('缺失/不合法 Doxygen 自动补默认头并记录提醒',
              {n for n, _, _ in rep.fixed_doxygen} == {'plain_fn', 'bad_doxy_fn'}
              and '@brief plain_fn (自动补充默认注释头)' in ext_code
              and '@param x 待补充说明' in ext_code
              and '@brief bad_doxy_fn (自动补充默认注释头)' in ext_code
              and '/* 原注释保留:' in ext_code,
              str(rep.fixed_doxygen))
        check('未找到函数记入报告', rep.missing == ['not_exist_fn'], str(rep.missing))

        # 界面: 仅提取 .c -> 切回常规模式并填入 yy.mm.dd-hh.mm.ss.c -> 常规模式可直接生成文档
        root = tk.Tk()
        root.withdraw()
        try:
            fm_settings = os.path.join(TMP, 'settings_fm.json')
            app = lwuitk.CDocGenGUI(root, settings_path=fm_settings)
            check('智能模式已启用', lwuitk.FUNC_SELECT_ENABLED is True)
            app.var_auto_open.set(False)
            app.var_func_mode.set(True)
            app._on_mode_change()
            root.update_idletasks()
            side_req_h = app._names_side.winfo_reqheight()
            row_min_h = app._names_box.rowconfigure(1).get('minsize', 0)
            check('智能模式清空名单所在行设有不小于按钮组的最小高度',
                  row_min_h >= side_req_h > 0,
                  f'minsize={row_min_h} side_req={side_req_h}')
            app.var_code_dir.set(ext_dir)
            app.var_smart_out_dir.set(ext_out_dir)
            app.txt_func_names.insert('1.0', 'good_fn\nplain_fn\nbad_doxy_fn\n')
            app._update_func_names_stat()
            check('智能模式函数名统计正确',
                  '3' in app.lbl_func_stat.cget('text'),
                  app.lbl_func_stat.cget('text'))

            # 模拟扫描完成回调(不弹窗: 屏蔽 messagebox)
            orig_warn = lwuitk.messagebox.showwarning
            alerts = []
            lwuitk.messagebox.showwarning = lambda title, msg, **kw: alerts.append((title, msg))
            try:
                app._smart_auto_gen = False
                app._smart_pending_ctx = {
                    'root': ext_dir, 'out_dir': ext_out_dir, 'c_path': today_c,
                    'names': ['good_fn', 'plain_fn', 'bad_doxy_fn'],
                    'encoding': 'auto', 'ignore_case': False, 'recursive': True, 'auto': True,
                }
                app._on_scan_done((ext_dir, t_scan, None, True))
            finally:
                lwuitk.messagebox.showwarning = orig_warn

            check('常规模式左上角标题正确',
                  app._src_frame.cget('text').strip() == '常规模式',
                  repr(app._src_frame.cget('text')))
            check('智能模式输出文件名格式为 yy.mm.dd-hh.mm.ss.c',
                  bool(_re.fullmatch(r'\d{2}\.\d{2}\.\d{2}-\d{2}\.\d{2}\.\d{2}\.c',
                                     os.path.basename(app._smart_output_c_path(ext_out_dir)))),
                  app._smart_output_c_path(ext_out_dir))
            check('提取后切回常规模式并填入提取的 .c 文件',
                  not app.func_mode()
                  and list(app.lb_files.get(0, 'end')) == [today_c]
                  and bool(alerts),
                  f'mode={app.func_mode()} files={app.lb_files.get(0, "end")} alerts={alerts}')
            expected_out = os.path.join(ext_out_dir, lwuitk.DEFAULT_OUTPUT)
            check('仅提取后输出文件为空时填入输出目录下的默认文档',
                  os.path.normcase(app.var_out.get()) == os.path.normcase(expected_out),
                  app.var_out.get())
            kept_out = os.path.join(ext_out_dir, 'user_chosen.md')
            app.var_out.set(kept_out)
            app._smart_auto_gen = False
            app._smart_pending_ctx = {
                'root': ext_dir, 'out_dir': ext_out_dir, 'c_path': today_c,
                'names': ['good_fn', 'plain_fn', 'bad_doxy_fn'],
                'encoding': 'auto', 'ignore_case': False, 'recursive': True, 'auto': True,
            }
            lwuitk.messagebox.showwarning = lambda title, msg, **kw: alerts.append((title, msg))
            try:
                app._on_scan_done((ext_dir, t_scan, None, True))
            finally:
                lwuitk.messagebox.showwarning = orig_warn
            check('仅提取时已填写的输出文件保持不变',
                  app.var_out.get() == kept_out, app.var_out.get())
            app.var_out.set('')
            app.var_format.set(lwuitk.FORMAT_LABELS['word'])
            app._on_format_change()
            app._smart_auto_gen = False
            lwuitk.messagebox.showwarning = lambda title, msg, **kw: alerts.append((title, msg))
            try:
                app._on_scan_done((ext_dir, t_scan, None, True))
            finally:
                lwuitk.messagebox.showwarning = orig_warn
            expected_docx = os.path.join(ext_out_dir, lwuitk.DEFAULT_WORD)
            check('仅提取且输出格式为 Word 时默认填 auto_output.docx',
                  os.path.normcase(app.var_out.get()) == os.path.normcase(expected_docx),
                  app.var_out.get())
            app.var_format.set(lwuitk.FORMAT_LABELS['md'])
            app._on_format_change()

            # 保存设置应记录 smart_out_dir
            app._save_settings()
            import json as _json
            saved_fm = _json.load(open(fm_settings, encoding='utf-8'))
            check('smart_out_dir 已写入设置',
                  saved_fm.get('smart_out_dir') == ext_out_dir, str(saved_fm))

            # 用生成的 yy.mm.dd-hh.mm.ss.c 按常规模式生成 Markdown 详细设计
            app.var_flow.set(lwuitk.FLOW_LABELS['puml'])
            app.var_format.set(lwuitk.FORMAT_LABELS['md'])
            out_fm = os.path.join(ext_out_dir, 'smart_out.md')
            app.var_out.set(out_fm)
            app._auto_yes = True
            app.on_generate()

            def wait():
                if app.busy:
                    root.after(10, wait)
                else:
                    root.after(200, root.quit)

            root.after(10, wait)
            root.mainloop()
            funcs = list(app.last_funcs)
            text = open(out_fm, encoding='utf-8').read() if os.path.isfile(out_fm) else ''
            check('提取后的 yy.mm.dd-hh.mm.ss.c 可被常规模式直接生成完整详细设计',
                  app.last_result == 'done'
                  and funcs == ['good_fn', 'plain_fn', 'bad_doxy_fn']
                  and '## 子函数good_fn' in text
                  and '中文说明函数' in text
                  and '## 子函数plain_fn' in text
                  and '自动补充默认注释头' in text
                  and '## 子函数bad_doxy_fn' in text,
                  f'{app.last_result} {funcs}')
        finally:
            for after_id in root.tk.splitlist(root.tk.call('after', 'info')):
                root.after_cancel(after_id)
            root.destroy()
            gc.collect()

        print('20. 窗口刚打开时开关文字已经画在屏幕上')
        # 另开进程: 截屏核对需要先打开高 DPI 感知, 本进程已经创建过窗口, 不能再改
        cap = subprocess.run(
            [sys.executable, '-X', 'utf8=0', os.path.abspath(__file__), '--caption-check'],
            capture_output=True, text=True, encoding='utf-8', errors='replace')
        if cap.stdout:
            print(cap.stdout, end='' if cap.stdout.endswith('\n') else '\n')
        check('刚打开以及切换模式后, 开关文字都画在屏幕上',
              cap.returncode == 0, (cap.stdout + cap.stderr)[-800:])

        print('21. 隐藏缺陷修复回归验证')
        # 21.1 puml_drawer: break/do/for 不报 NameError, @alias 非 ? 结尾, 异常不泄漏 sys.stdout, 扁平 DONENODE
        from app import puml_drawer, cmarkdown
        from common import chandler, ccondraw, cgrammar
        from clang import doxyyacc, clex, vlex
        import io
        import threading
        import xml.etree.ElementTree as ET
        import build_common
        from gui import visio_out, word_out

        # puml_drawer.print_func_exp: break / do / for / @alias 非 ? 结尾 / 扁平 DONENODE
        try:
            old_so = sys.stdout
            pd = puml_drawer.puml_drawer('t')
            flat_done = ('DONENODE', 1, 1, 'x = 1')
            buf_s = io.StringIO()
            sys.stdout = buf_s
            try:
                # 节点元组格式: (TK_TYPE=0, TK_START=1, TK_END=2, TK_EXPR=3, TK_EXPR0=4)
                pd.print_func_exp(('DONEBREAK', 1, 1, [('BREAK', 1, 1, 'break;')]), 0, break_stack=['loop'])
                pd.print_func_exp(('DONEDO', 1, 3, [('DO', 1, 3, 'cond'), flat_done]), 0)
                pd.print_func_exp(('DONEFOR', 1, 3, [('FOR', 1, 3, 'i<3', 'i=0', 'i++'), flat_done]), 0)
                pd.print_func_exp(('DONEIF', 1, 2, [('IF', 1, 2, '/* @alias hello world */ a'), flat_done]), 0)
                pd.print_func_exp(flat_done, 0)
            finally:
                sys.stdout = old_so
            check('puml_drawer 处理 break/do/for/@alias/扁平 DONENODE 不崩溃',
                  'repeat' in buf_s.getvalue() and 'break' in buf_s.getvalue(),
                  buf_s.getvalue())
        except Exception as e:
            check('puml_drawer 处理 break/do/for/@alias/扁平 DONENODE 不崩溃', False, repr(e))

        # draw_fun 异常时恢复 sys.stdout
        saved_so = sys.stdout
        pd_err = puml_drawer.puml_drawer('t')
        try:
            pd_err.draw_fun('bad_fn', 'not-a-valid-item', 0, 0)
        except Exception:
            pass
        check('puml_drawer.draw_fun 异常时恢复 sys.stdout', sys.stdout is saved_so)

        # ccondraw 扁平 DONENODE
        try:
            saved_so = sys.stdout
            sys.stdout = io.StringIO()
            try:
                ccondraw.print_func_exp(('DONENODE', 1, 1, 'y = 2'), 0)
            finally:
                sys.stdout = saved_so
            check('ccondraw 兼容扁平 DONENODE', True)
        except Exception as e:
            check('ccondraw 兼容扁平 DONENODE', False, repr(e))

        # chandler.fbasic.reset 清理 code_lines & extra_* 短字符串安全
        ch = chandler.fbasic()
        ch.code_push(10, 'int a = 1;')
        ch.fcall_map['f'] = 1
        ch.var_map['v'] = 1
        ch.reset()
        check('chandler.reset 清理 code_lines/fcall_map/var_map',
              not ch.code_lines and not ch.fcall_map and not ch.var_map)
        class _FakeProd(list):
            def linespan(self, idx):
                return (1, 1)

            def lineno(self, idx):
                return 1

        try:
            ch.extra_push(_FakeProd([';']), 0)
            ch.sextra_push(_FakeProd(['x', ';']), 0)
            ch.extra_get(_FakeProd(['y;']), 0)
            check('chandler extra_* 短字符串不越界', True)
        except Exception as e:
            check('chandler extra_* 短字符串不越界', False, repr(e))

        # doxyyacc 独立 elist 实例
        _, el1, _ = doxyyacc.doxyyacc()
        _, el2, _ = doxyyacc.doxyyacc()
        el1.append(('TAG', 'val'))
        check('doxyyacc 多次构造不共享 elist', len(el2) == 0)

        # clex 空行 + EOF 无换行 // 注释
        cl = clex.clex({})
        try:
            cl.load_key_text(['', '  ', '# comment', 'MY_KEY'])
            check('clex.load_key_text 跳过空行与注释行', 'MY_KEY' in cl.keyword_map)
        except Exception as e:
            check('clex.load_key_text 跳过空行与注释行', False, repr(e))
        cl.lexer.input('int a; // tail')
        toks = [t.type for t in cl.lexer]
        check('clex 识别 EOF 无换行的单行注释', 'INT' in toks and 'ID' in toks, str(toks))

        # vlex _t 识别
        vl = vlex.vlex({})
        vl.lexer.input('my_type_t x;')
        vtoks = [(t.type, t.value) for t in vl.lexer]
        check('vlex 识别 _t 后缀类型',
              any(tp == 'INT' and val == 'my_type_t' for tp, val in vtoks), str(vtoks))

        # cmarkdown.init_doc 目录计算与 mddoc.draw_puml 不误切 @startuml/@enduml
        md_path = os.path.join(TMP, 'sub_md', 'out.md')
        cm = cmarkdown.CMarddownDoc(output_fname=md_path)
        check('cmarkdown.init_doc 使用输出文件所在目录',
              os.path.normcase(os.path.abspath(cm.curdir))
              == os.path.normcase(os.path.abspath(os.path.dirname(md_path))),
              cm.curdir)
        md_doc = cmarkdown.mddoc(md_path, embedded=True)
        md_doc.draw_puml('demo', '```plantuml\n@startuml\nstart\nstop\n@enduml\n```\n')
        md_txt = ''.join(md_doc.texts)
        expect_url = cmarkdown.get_full_url('@startuml\nstart\nstop\n@enduml')
        check('cmarkdown.mddoc.draw_puml 不剥离 @startuml/@enduml 内容',
              expect_url in md_txt, md_txt)

        # clex C99 LL/ULL/LLU 后缀与 va_arg 宏
        cl.lexer.input('long long x = 0LL; unsigned long long y = 0x1ULL;')
        c99_toks = [(t.type, t.value) for t in cl.lexer]
        check('clex 识别 LL/ULL/0x..ULL 整型后缀',
              ('ICONST', '0LL') in c99_toks and ('ICONST', '0x1ULL') in c99_toks,
              str(c99_toks))

        # func_index 扫描包含 va_arg(args, type) 的函数 + 语法错误提示记录
        va_dir = os.path.join(TMP, 'fi_va')
        os.makedirs(va_dir, exist_ok=True)
        with open(os.path.join(va_dir, 'va.c'), 'w', encoding='utf-8') as f:
            f.write('void my_va(int n)\n{\n    long long v = 0LL;\n    v = va_arg(n, long long);\n    (void)va_arg(n, void*);\n}\n')
        va_res = func_index.scan_directory(va_dir, ['*.c'], False)
        check('解析器支持 0LL 与 va_arg(args, type) 函数提取',
              [e.name for e in va_res.entries] == ['my_va'] and not va_res.syntax_errors,
              f'entries={va_res.entries} syn={va_res.syntax_errors}')

        syn_dir = os.path.join(TMP, 'fi_syn')
        os.makedirs(syn_dir, exist_ok=True)
        with open(os.path.join(syn_dir, 'syn.c'), 'w', encoding='utf-8') as f:
            f.write('void miss_fn(UnknownType_X p)\n{\n}\n')
        syn_res = func_index.scan_directory(syn_dir, ['*.c'], False)
        check('func_index.scan_directory 记录语法错误用于缺失关键字提示',
              len(syn_res.syntax_errors) == 1 and syn_res.syntax_errors[0][1] >= 1,
              str(syn_res.syntax_errors))

        # func_index: 解析异常回滚 + parse_name_list ignore_case + _find_body_end 忽略注释/字符串分号
        err_dir = os.path.join(TMP, 'fi_err')
        os.makedirs(err_dir, exist_ok=True)
        with open(os.path.join(err_dir, 'a.c'), 'w', encoding='utf-8') as f:
            f.write('int ok_before(void)\n{\n    return 1;\n}\n')
        orig_reset_ply = cmarkdown.CMarddownDoc.reset_ply

        def _boom_reset_ply(self):
            orig_reset_ply(self)
            real_parse = self.parser.parse

            class _BoomParser:
                def parse(self, text, debug=False):
                    real_parse(text, debug=debug)
                    raise RuntimeError('simulated parse boom')

            self.parser = _BoomParser()

        cmarkdown.CMarddownDoc.reset_ply = _boom_reset_ply
        try:
            bad_res = func_index.scan_directory(err_dir, ['*.c'], True)
        finally:
            cmarkdown.CMarddownDoc.reset_ply = orig_reset_ply
        check('func_index.scan_directory 解析失败时回滚半截条目',
              len(bad_res.entries) == 0 and len(bad_res.errors) == 1,
              f'entries={len(bad_res.entries)} errors={bad_res.errors}')
        check('func_index.parse_name_list 支持 ignore_case 去重',
              func_index.parse_name_list('Foo\nfoo\nBar\n', ignore_case=True) == ['Foo', 'Bar'])
        fake_lines = ['int f(void) /* a; b */', '{', '    return 0;', '}']
        check('func_index._find_body_end 不把注释内分号误判为声明',
              func_index._find_body_end(fake_lines, 0, fallback_end_idx=0) == 3,
              str(func_index._find_body_end(fake_lines, 0, fallback_end_idx=0)))

        # word_out 零尺寸保护
        try:
            w_emu, h_emu = word_out._image_size(0, 0)
            check('word_out._image_size 对 0 宽高不除零', w_emu > 0 and h_emu > 0)
        except Exception as e:
            check('word_out._image_size 对 0 宽高不除零', False, repr(e))

        # visio_out 重名防覆盖 & VdxDoc._text 单一 <Text> & 单点折线保护
        used = set()
        s1 = visio_out._unique_flow_stem('foo:bar', TMP, used_names=used)
        s2 = visio_out._unique_flow_stem('foo/bar', TMP, used_names=used)
        check('visio_out._unique_flow_stem 碰撞时自动加后缀', s1 != s2 and s2.endswith('_2'),
              f'{s1}, {s2}')
        vdoc = visio_out.VdxDoc()
        vdoc.add_page('p1')
        sh = ET.SubElement(vdoc.shapes, visio_out.V + 'Shape', ID='99')
        vdoc._text(sh, 'a')
        vdoc._text(sh, 'b')
        check('VdxDoc._text 复用已有 <Text> 不重复创建',
              len(sh.findall(visio_out.V + 'Text')) == 1)
        try:
            visio_out.collect([('line', [(0, 0)], True)])
            check('visio_out.collect 单点折线不越界', True)
        except Exception as e:
            check('visio_out.collect 单点折线不越界', False, repr(e))

        # flowchart.build_break 宽度计算使用 pad
        lay = flowchart._Layout(flowchart.OUTPUT_SCALE)
        blk = lay.build_break(flowchart.Break())
        expect_bw = lay.bold.getlength(flowchart.BREAK_TEXT) + 2 * lay.pad
        check('flowchart.build_break 宽度使用水平 pad', abs(blk.w - expect_bw) < 1e-6,
              f'{blk.w} vs {expect_bw}')

        # build_common.read_version 缺失变量抛 ValueError
        miss_py = os.path.join(TMP, 'no_ver.py')
        with open(miss_py, 'w', encoding='utf-8') as f:
            f.write('X = 1\n')
        try:
            build_common.read_version(TMP, 'no_ver.py', '__version__')
            check('build_common.read_version 缺失变量抛 ValueError', False)
        except ValueError:
            check('build_common.read_version 缺失变量抛 ValueError', True)

        # GUI 回归: show_on_start=False alpha 恢复、扫描锁定生成与拖放、字符串 scale、poll 保护、多笔 drop
        root_r = tk.Tk()
        root_r.withdraw()
        try:
            reg_settings = os.path.join(TMP, 'reg_settings.json')
            with open(reg_settings, 'w', encoding='utf-8') as f:
                f.write('{"scale": "2"}')
            app_r = lwuitk.CDocGenGUI(root_r, settings_path=reg_settings, show_on_start=False)
            app_r.root.update()
            alpha_val = float(app_r.root.attributes('-alpha'))
            check('show_on_start=False 窗口 alpha 恢复到 1.0', alpha_val >= 0.99, str(alpha_val))
            check('_load_settings 字符串 scale 安全转为整数', app_r.scale_key() == 2,
                  str(app_r.scale_key()))
            # 扫描期间禁用 btn_gen 并拦截 on_generate / on_drop_files
            app_r._smart_set_scanning(True)
            gen_disabled = str(app_r.btn_gen.cget('state')) == 'disabled'
            app_r.on_generate()
            app_r.on_drop_files([a_c])
            app_r._smart_set_scanning(False)
            check('扫描期间禁用生成按钮且忽略拖入',
                  gen_disabled and app_r.lb_files.size() == 0 and not app_r.busy,
                  f'gen_disabled={gen_disabled} files={app_r.lb_files.size()} busy={app_r.busy}')
            # 多笔 drop 分别保留各自 xy
            routed = []
            orig_apply = app_r._apply_dropped_paths
            app_r._apply_dropped_paths = lambda p, source='拖入', xy=None: routed.append((list(p), xy))
            try:
                app_r._drop_pending.extend([([a_c], (10, 20)), ([a_c], (300, 400))])
                app_r._poll_file_drop()
            finally:
                app_r._apply_dropped_paths = orig_apply
            check('_poll_file_drop 多笔拖放逐笔保留坐标',
                  len(routed) == 2 and routed[0][1] == (10, 20) and routed[1][1] == (300, 400),
                  str(routed))
            # poll() 遇异常但后台 worker 仍存活时不得清 busy
            stop_ev = threading.Event()
            alive_worker = threading.Thread(target=stop_ev.wait, args=(5,), daemon=True)
            alive_worker.start()
            try:
                app_r.busy = True
                app_r.worker = alive_worker
                app_r.q.put(('__nonexistent_event__', None))
                orig_exc = app_r._tk_exception
                app_r._tk_exception = lambda *a: None
                try:
                    app_r.poll()
                finally:
                    app_r._tk_exception = orig_exc
                check('poll 异常但 worker 存活时不清空 busy', app_r.busy is True)
            finally:
                stop_ev.set()
                alive_worker.join(timeout=2)
                app_r.busy = False
                app_r.worker = None
        finally:
            for after_id in root_r.tk.splitlist(root_r.tk.call('after', 'info')):
                root_r.after_cancel(after_id)
            root_r.destroy()
            gc.collect()

        # 检查更新: 版本比较、清单校验、本机 HTTP 下载与哈希
        check('默认更新地址指向 GitHub 最新 Release',
              app_update.UPDATE_MANIFEST_URL ==
              'https://github.com/IceKingX/CdocGen-X/releases/latest/download/update.json')
        check('远端版本高于本机时判定为有更新',
              app_update.is_newer('0.2.53.2026.12', '0.2.52.2026.12'))
        check('版本相同或更低时不提示更新',
              not app_update.is_newer('0.2.52.2026.12', '0.2.52.2026.12')
              and not app_update.is_newer('0.2.51.2026.12', '0.2.52.2026.12'))
        try:
            app_update.parse_version('不是版本')
            check('无法解析的版本号被拒绝', False)
        except app_update.UpdateError:
            check('无法解析的版本号被拒绝', True)
        try:
            app_update.validate_manifest({'version': '0.2.53.2026.12', 'url': 'http://x/a.exe'})
            check('清单缺少字段时被拒绝', False)
        except app_update.UpdateError as e:
            check('清单缺少字段时被拒绝', '缺少字段' in str(e), str(e))
        try:
            app_update.validate_manifest({
                'version': '0.2.53.2026.12', 'url': 'file:///tmp/a.exe',
                'sha256': 'a' * 64, 'size': 10})
            check('非 http 下载地址被拒绝', False)
        except app_update.UpdateError:
            check('非 http 下载地址被拒绝', True)

        import hashlib
        import http.server
        import threading
        payload = b'cdocgen-update-payload'
        digest = hashlib.sha256(payload).hexdigest()
        manifest_ok = {
            'version': '9.9.9.2026.12',
            'url': '',
            'sha256': digest,
            'size': len(payload),
            'notes': '测试更新',
        }

        class _H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path == '/update.json':
                    body = json.dumps(manifest_ok).encode('utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                elif self.path == '/cdocgen-gui.exe':
                    self.send_response(200)
                    self.send_header('Content-Length', str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                else:
                    self.send_error(404)

            def log_message(self, *_args):
                pass

        httpd = http.server.HTTPServer(('127.0.0.1', 0), _H)
        port = httpd.server_address[1]
        manifest_ok['url'] = 'http://127.0.0.1:%d/cdocgen-gui.exe' % port
        th = threading.Thread(target=httpd.serve_forever, daemon=True)
        th.start()
        old_env = os.environ.get('CDOCGEN_UPDATE_URL')
        os.environ['CDOCGEN_UPDATE_URL'] = 'http://127.0.0.1:%d/update.json' % port
        try:
            got = app_update.fetch_manifest()
            check('能从本机地址读到更新清单',
                  got['version'] == '9.9.9.2026.12' and got['sha256'] == digest, str(got))
            dest = os.path.join(TMP, 'downloaded.exe')
            app_update.download_update(got, dest)
            check('下载文件大小和哈希一致',
                  os.path.isfile(dest) and open(dest, 'rb').read() == payload)
            bad = dict(got)
            bad['sha256'] = '0' * 64
            bad_dest = os.path.join(TMP, 'bad.exe')
            try:
                app_update.download_update(bad, bad_dest)
                check('哈希不符时拒绝并删除下载文件', False)
            except app_update.UpdateError:
                check('哈希不符时拒绝并删除下载文件', not os.path.isfile(bad_dest))
        finally:
            httpd.shutdown()
            if old_env is None:
                os.environ.pop('CDOCGEN_UPDATE_URL', None)
            else:
                os.environ['CDOCGEN_UPDATE_URL'] = old_env

        root_u = tk.Tk()
        root_u.withdraw()
        try:
            app_u = lwuitk.CDocGenGUI(root_u, settings_path=os.path.join(TMP, 'upd_settings.json'))
            check('界面有检查更新按钮', hasattr(app_u, 'on_check_update'))
            infos = []
            orig_info = lwuitk.messagebox.showinfo
            lwuitk.messagebox.showinfo = lambda title, msg, **kw: infos.append((title, msg))
            old_url = app_update.UPDATE_MANIFEST_URL
            old_env2 = os.environ.pop('CDOCGEN_UPDATE_URL', None)
            app_update.UPDATE_MANIFEST_URL = ''
            try:
                app_u.on_check_update()
            finally:
                lwuitk.messagebox.showinfo = orig_info
                app_update.UPDATE_MANIFEST_URL = old_url
                if old_env2 is not None:
                    os.environ['CDOCGEN_UPDATE_URL'] = old_env2
            check('未配置更新地址时给出提示',
                  infos and '尚未配置' in infos[0][0], str(infos))
        finally:
            for after_id in root_u.tk.splitlist(root_u.tk.call('after', 'info')):
                root_u.after_cancel(after_id)
            root_u.destroy()

        # 启动时主窗口居中
        import ctypes
        import time as _time
        from ctypes import wintypes as _wt

        class _RECT(ctypes.Structure):
            _fields_ = [('left', _wt.LONG), ('top', _wt.LONG),
                        ('right', _wt.LONG), ('bottom', _wt.LONG)]

        class _MONITORINFO(ctypes.Structure):
            _fields_ = [('cbSize', _wt.DWORD), ('rcMonitor', _RECT),
                        ('rcWork', _RECT), ('dwFlags', _wt.DWORD)]

        root_c = tk.Tk()
        root_c.withdraw()
        try:
            app_c = lwuitk.CDocGenGUI(
                root_c, settings_path=os.path.join(TMP, 'center_settings.json'),
                show_on_start=True)
            deadline = _time.time() + 3
            while _time.time() < deadline:
                root_c.update()
                _time.sleep(0.02)
                if root_c.winfo_viewable():
                    try:
                        if float(root_c.attributes('-alpha')) >= 0.99:
                            break
                    except tk.TclError:
                        break
            root_c.update_idletasks()
            root_c.update()
            user32 = ctypes.windll.user32
            user32.GetAncestor.restype = _wt.HWND
            user32.GetAncestor.argtypes = [_wt.HWND, _wt.UINT]
            user32.GetWindowRect.argtypes = [_wt.HWND, ctypes.POINTER(_RECT)]
            user32.MonitorFromWindow.restype = _wt.HANDLE
            user32.MonitorFromWindow.argtypes = [_wt.HWND, _wt.DWORD]
            user32.GetMonitorInfoW.argtypes = [_wt.HANDLE, ctypes.POINTER(_MONITORINFO)]
            hwnd = user32.GetAncestor(root_c.winfo_id(), 2)
            rect = _RECT()
            user32.GetWindowRect(hwnd, ctypes.byref(rect))
            info = _MONITORINFO()
            info.cbSize = ctypes.sizeof(_MONITORINFO)
            mon = user32.MonitorFromWindow(hwnd, 2)
            user32.GetMonitorInfoW(mon, ctypes.byref(info))
            work = info.rcWork
            dx = ((rect.left + rect.right) / 2.0) - ((work.left + work.right) / 2.0)
            dy = ((rect.top + rect.bottom) / 2.0) - ((work.top + work.bottom) / 2.0)
            check('启动时主窗口位于当前显示器工作区中央',
                  abs(dx) <= 24 and abs(dy) <= 24,
                  'dx=%.1f dy=%.1f rect=%s work=%s' % (
                      dx, dy,
                      (rect.left, rect.top, rect.right, rect.bottom),
                      (work.left, work.top, work.right, work.bottom)))
        finally:
            for after_id in root_c.tk.splitlist(root_c.tk.call('after', 'info')):
                root_c.after_cancel(after_id)
            root_c.destroy()
    finally:
        import shutil
        shutil.rmtree(TMP, ignore_errors=True)

    failed = results.count(False)
    print('-' * 60)
    print('共 %d 项, 通过 %d, 失败 %d' % (len(results), len(results) - failed, failed))
    sys.exit(1 if failed else 0)
