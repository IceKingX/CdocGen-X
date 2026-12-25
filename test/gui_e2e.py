#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# gui_e2e.py
#
#   桌面版的端到端测试: 启动真实的 cdocgen-gui.exe, 截取界面, 用 --run 让它自动生成,
#   把结果与命令行版 cdocgen.py 的输出逐函数比对, 最后关闭窗口.
#
#   用法:  build\venv\Scripts\python.exe test\gui_e2e.py [--shots 截图目录] [--timeout 秒]
#
#   依赖: pillow (保存截图、核对流程图图片; 桌面版自己画流程图也用它)
#
#   步骤:
#     1. 命令行版 cdocgen.py(用源码运行) 先跑一遍, 作为基准
#     2. 启动桌面版(不自动生成), 截主界面 gui_main.png
#     3. 用 --run --flow puml 启动: 自动生成, 截 gui_running.png, 与基准比对;
#        并检查 switch.c: case 的内容用花括号括起来、函数头注释带 @param[in] 时, 输出是否完整
#        (流程图选 PlantUML 代码, 输出才能与命令行版逐字节一致; 12000 个函数逐张画图太慢)
#     4. 用 --run --flow image 启动并混入几个有问题的文件: 其余文件照常生成并弹窗提醒,
#        截 gui_warn.png; 流程图保存成了图片
#     5. --scale 2 (高清): 流程图图片的尺寸正好是标准的两倍
#     6. 默认设置下生成一次, 截 gui_done.png
#     7. 输出格式选 Word: 生成 .docx, 每个函数的说明表和流程图填进 Word 模板, 截 gui_word.png
#
#   说明:
#     - 不模拟鼠标键盘: Tk 只认真实的指针位置, 投递过去的鼠标消息不会触发按钮.
#       所以用启动参数 --run 驱动生成, 它和点击"生成文档"按钮走的是同一个函数
#     - 窗口会在屏幕上出现十几秒钟, 不需要在前台, 不会移动鼠标
#     - 测试期间把子进程的 LOCALAPPDATA 指向临时目录, 程序保存的设置不会写到真实用户目录,
#       同时预先写入"生成后不自动打开", 避免测试时真的弹出 Markdown 编辑器.
#       每一步都显式带 --flow: 上一步的选择会被存进设置文件, 影响下一步
#     - util.c 是 UTF-8 编码, 其中"干活"的字节恰好能拼成合法的 GBK, 命令行版会把它读成
#       乱码"骞叉椿", 桌面版应当识别出是 UTF-8. 所以比对时只有这个函数允许不同
# -----------------------------------------------------------------------------

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from ctypes import wintypes as wt

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

WM_CLOSE = 0x0010
WINDOW_TITLE = 'cdocgen 文档生成工具'   # 主窗口标题的前缀
WARN_TITLE = '文档已生成, 但有文件存在问题'   # 有文件出问题时弹窗的标题
BIG_FUNCS = 12000                      # 大文件的函数个数, 用来让生成过程持续几秒钟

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
\t\t/*- 首次同步? */
\t\tif (sync_count() == 1) {
\t\t\t/*- 非首次 */
\t\t\tindex = 0;
\t\t}
\t} else {
\t\t/*- 非法类型 */
\t\tindex = -1;
\t}
\treturn index;
}
'''

# 真实代码里常见的写法: case 的内容用花括号括起来(break 跟着被括在里面), 里面还嵌套 switch 和循环,
# 有不带 break 的分支, 函数头注释里的参数带方向. 解析器以前会把花括号里的内容整个丢掉
SAMPLE_SWITCH = '''/**
 * @brief dispatch 按类型分发处理
 * @param[in] type 消息类型
 * @param[out] buf 输出缓冲区
 * @return 0 成功
 */
int dispatch(int type, char *buf)
{
\tint i;
\t/*- 分发 */
\tswitch (type) {
\t/*- 启动 */
\tcase 1:
\t{
\t\t/*- 内层分发 */
\t\tswitch (buf[0]) {
\t\t/*- 小 */
\t\tcase 0:
\t\t\t/*- 清零 */
\t\t\tclr();
\t\t\tbreak;
\t\t/*- 大 */
\t\tdefault:
\t\t\t/*- 逐个处理 */
\t\t\tfor (i = 0; i < type; i++) {
\t\t\t\t/*- 处理 */
\t\t\t\twork(buf[i]);
\t\t\t}
\t\t\tbreak;
\t\t}
\t\tbreak;
\t}
\t/*- 查询 */
\tcase 2:
\t\t/*- 查询的活 */
\t\tquery();
\t}
\treturn 0;
}
'''

SAMPLE_GBK = '''/** @brief comm_send 发送一帧数据
 * @param buf 数据缓冲区
 * @param len 数据长度
 * @return 0 成功
 */
int comm_send(char *buf, int len)
{
\t/*- 检查长度 */
\tif (len <= 0) {
\t\t/*- 参数非法 */
\t\treturn -1;
\t}
\t/*- 发送 */
\tuart_write(buf, len);
\treturn 0;
}
'''

SAMPLE_GANHUO = '''/** @brief util_clear */
void util_clear(void)
{
\t/*- 干活 */
\twork();
}
'''

SAMPLE_BADTYPE = '''/** @brief bad_type 用了自定义类型却没有关键字文件 */
int bad_type(U8 x)
{
\t/*- 干活 */
\treturn x;
}
'''

SAMPLE_BROKEN = '''/** @brief broken 少了右花括号, 会让解析器崩溃 */
int broken(void)
{
\treturn 1;

'''


def sections(path):
    """把生成的文档按函数拆开: {函数名: 这一段的原文}"""
    with open(path, encoding='utf-8') as f:
        text = f.read()
    parts = re.split(r'(?m)^(?=## 子函数)', text)
    return {p.splitlines()[0][len('## 子函数'):].strip(): p
            for p in parts if p.startswith('## 子函数')}


def flow_of(section, name):
    """某个函数那一段里的流程图(PlantUML 代码)"""
    return next((b for b in re.findall(r'```plantuml\n(.*?)```', section, flags=re.S)
                 if f'title 函数{name}流程图' in b), '')


def param_row(section):
    """某个函数那一段里的参数一栏, 拆成一条条 参数名 : 说明"""
    m = re.search(r'\|\s*参\s+数\s*\|\s*(.*?)\s*\|\s*\n', section, flags=re.S)
    return sorted(m.group(1).split('<br>')) if m else []


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [('biSize', wt.DWORD), ('biWidth', wt.LONG), ('biHeight', wt.LONG),
                ('biPlanes', wt.WORD), ('biBitCount', wt.WORD),
                ('biCompression', wt.DWORD), ('biSizeImage', wt.DWORD),
                ('biXPelsPerMeter', wt.LONG), ('biYPelsPerMeter', wt.LONG),
                ('biClrUsed', wt.DWORD), ('biClrImportant', wt.DWORD)]


class BITMAPINFO(ctypes.Structure):
    _fields_ = [('bmiHeader', BITMAPINFOHEADER), ('bmiColors', wt.DWORD * 3)]


def load_win32():
    """设置会用到的 win32 接口: 64位下句柄是指针宽度, 必须声明类型否则会被截断"""
    user32 = ctypes.WinDLL('user32', use_last_error=True)
    gdi32 = ctypes.WinDLL('gdi32', use_last_error=True)
    user32.GetDC.restype, user32.GetDC.argtypes = wt.HDC, [wt.HWND]
    user32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    user32.GetClientRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    user32.GetWindowRect.argtypes = [wt.HWND, ctypes.POINTER(wt.RECT)]
    user32.GetWindowTextW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.GetClassNameW.argtypes = [wt.HWND, wt.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wt.HWND]
    user32.GetWindowThreadProcessId.argtypes = [wt.HWND, ctypes.POINTER(wt.DWORD)]
    user32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    user32.PrintWindow.argtypes = [wt.HWND, wt.HDC, wt.UINT]
    gdi32.CreateCompatibleDC.restype, gdi32.CreateCompatibleDC.argtypes = wt.HDC, [wt.HDC]
    gdi32.CreateCompatibleBitmap.restype = wt.HBITMAP
    gdi32.CreateCompatibleBitmap.argtypes = [wt.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.SelectObject.restype, gdi32.SelectObject.argtypes = wt.HGDIOBJ, [wt.HDC, wt.HGDIOBJ]
    gdi32.GetDIBits.argtypes = [wt.HDC, wt.HBITMAP, wt.UINT, wt.UINT, ctypes.c_void_p,
                                ctypes.POINTER(BITMAPINFO), wt.UINT]
    gdi32.DeleteObject.argtypes = [wt.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wt.HDC]
    return user32, gdi32


def find_window(user32, title_prefix, timeout):
    """等待标题以 title_prefix 开头的可见窗口出现, 返回 (句柄, 进程id)"""
    found = []
    callback_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value.startswith(title_prefix):
                found.append(hwnd)
        return True

    deadline = time.time() + timeout
    while time.time() < deadline:
        found.clear()
        user32.EnumWindows(callback_type(visit), 0)
        if found:
            pid = wt.DWORD()
            user32.GetWindowThreadProcessId(found[0], ctypes.byref(pid))
            return found[0], pid.value
        time.sleep(0.2)
    return None, None


def capture(user32, gdi32, hwnd, path, flags=0):
    """把整个窗口(含标题栏)保存为 png, 返回耗时.

    flags=0 让窗口当场重画一遍, 内容是最新的, 所以默认用它.
    flags=2 取系统合成后的画面, 窗口被别的窗口挡住时系统不会重新合成, 拿到的可能是旧画面.
    """
    begin = time.time()
    rect = wt.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    width, height = rect.right - rect.left, rect.bottom - rect.top
    dc = user32.GetDC(hwnd)
    mem = gdi32.CreateCompatibleDC(dc)
    bmp = gdi32.CreateCompatibleBitmap(dc, width, height)
    old = gdi32.SelectObject(mem, bmp)
    try:
        user32.PrintWindow(hwnd, mem, flags)
        info = BITMAPINFO()
        info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        info.bmiHeader.biWidth, info.bmiHeader.biHeight = width, -height
        info.bmiHeader.biPlanes, info.bmiHeader.biBitCount = 1, 32
        pixels = ctypes.create_string_buffer(width * height * 4)
        gdi32.GetDIBits(mem, bmp, 0, height, pixels, ctypes.byref(info), 0)
    finally:
        gdi32.SelectObject(mem, old)
        gdi32.DeleteObject(bmp)
        gdi32.DeleteDC(mem)
        user32.ReleaseDC(hwnd, dc)
    from PIL import Image
    Image.frombuffer('RGB', (width, height), pixels, 'raw', 'BGRX', 0, 1).save(path)
    return time.time() - begin


def has_console(user32, pids):
    """给定进程有没有可见的控制台窗口"""
    callback_type = ctypes.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    found = []

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, name, 256)
            if name.value == 'ConsoleWindowClass':
                pid = wt.DWORD()
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                found.append(pid.value)
        return True

    user32.EnumWindows(callback_type(visit), 0)
    return any(p in found for p in pids)


def wait_file(path, timeout):
    """等待文件出现并停止变化(写完了)"""
    deadline = time.time() + timeout
    last, stable = (-1, -1), 0
    while time.time() < deadline:
        if os.path.isfile(path):
            st = os.stat(path)
            now = (st.st_size, st.st_mtime_ns)
            stable = stable + 1 if now == last else 0
            last = now
            if stable >= 3:
                return True
        time.sleep(0.2)
    return False


def check(results, name, ok, detail=''):
    results.append(ok)
    print(('  [通过] ' if ok else '  [失败] ') + name + (f': {detail}' if detail and not ok else ''))


def main():
    parser = argparse.ArgumentParser(description='cdocgen-gui.exe 的端到端测试')
    parser.add_argument('--shots', default=os.path.join(ROOT, 'build', 'shots'),
                        help='截图保存目录')
    parser.add_argument('--timeout', type=int, default=120,
                        help='等待窗口出现和生成完成的时间(秒)')
    args = parser.parse_args()
    os.makedirs(args.shots, exist_ok=True)

    try:
        ctypes.WinDLL('shcore').SetProcessDpiAwareness(1)   # 与被测程序一致, 取真实像素
    except Exception:
        pass
    user32, gdi32 = load_win32()

    exe = os.path.join(ROOT, 'dist', 'cdocgen-gui.exe')
    # 命令行版不再打包成 exe, 基准改用源码运行的 cdocgen.py; -X utf8=0 让它和打包的 exe 一样按系统编码读文件
    cli = [sys.executable, '-X', 'utf8=0', os.path.join(ROOT, 'cdocgen.py')]
    # 用固定名字的演示目录, 让截图里的路径接近真实使用的样子; 顺带用上中文文件名
    tmp = os.path.join(tempfile.gettempdir(), 'cdocgen_demo')
    shutil.rmtree(tmp, ignore_errors=True)
    results = []
    try:
        src = os.path.join(tmp, 'src')
        out_dir = os.path.join(tmp, 'out')
        home = os.path.join(tmp, 'home', 'cdocgen')
        for d in (src, out_dir, home):
            os.makedirs(d)
        files = [os.path.join(src, n) for n in ('main.c', '通信模块.c', 'util.c', 'big.c')]
        with open(files[0], 'w', encoding='utf-8') as f:
            f.write(SAMPLE_A)
        with open(files[1], 'w', encoding='gbk') as f:
            f.write(SAMPLE_GBK)
        with open(files[2], 'w', encoding='utf-8', newline='') as f:
            f.write(SAMPLE_GANHUO)
        with open(files[3], 'w', encoding='utf-8') as f:
            for i in range(BIG_FUNCS):
                f.write(f'/** @brief b{i} 第{i}个函数 */\n'
                        f'void b{i}(void)\n{{\n\t/*- 干活{i} */\n\twork{i}();\n}}\n\n')
        switch_c = os.path.join(src, 'switch.c')
        with open(switch_c, 'w', encoding='utf-8') as f:
            f.write(SAMPLE_SWITCH)
        files_all = files + [switch_c]     # 第 1~3 步: 连同大文件一起生成
        small = files[:3] + [switch_c]     # 第 4~6 步: 只用小文件, 流程图存成图片
        # 设置文件: 关掉"生成后自动打开", 免得测试时弹出 Markdown 编辑器
        with open(os.path.join(home, 'gui_settings.json'), 'w', encoding='utf-8') as f:
            json.dump({'auto_open': False}, f)
        env = dict(os.environ, LOCALAPPDATA=os.path.join(tmp, 'home'))

        def launch(extra=()):
            return subprocess.Popen([exe] + files_all + ['-o', gui_md] + list(extra),
                                    cwd=tmp, env=env)

        def close(proc, hwnd, label):
            user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
            try:
                code = proc.wait(30)
                check(results, label, code == 0, f'退出码 {code}')
            except subprocess.TimeoutExpired:
                check(results, label, False, '30 秒内没有退出')
                proc.kill()

        print(f'1. 命令行版作为基准(四个小文件 + 一个 {BIG_FUNCS} 个函数的大文件)')
        gui_md = os.path.join(out_dir, '详细设计.md')
        cli_md = os.path.join(out_dir, 'cli.md')
        begin = time.time()
        r = subprocess.run(cli + ['-o', cli_md] + files_all, cwd=tmp, capture_output=True)
        cli_seconds = time.time() - begin
        check(results, '命令行版(cdocgen.py) 运行成功', r.returncode == 0 and os.path.isfile(cli_md),
              r.stderr.decode('gbk', 'replace'))
        print(f'  命令行版耗时 {cli_seconds:.1f} 秒')

        print('2. 启动桌面版(通过启动参数带入文件和输出路径, 不自动生成)')
        begin = time.time()
        proc = launch(['--flow', 'image'])   # 截图里显示的是默认的"图片文件"
        hwnd, pid = find_window(user32, WINDOW_TITLE, args.timeout)
        check(results, '主窗口出现', hwnd is not None,
              f'{args.timeout} 秒内没有等到窗口')
        if not hwnd:
            raise SystemExit(1)
        print(f'  窗口出现耗时 {time.time() - begin:.1f} 秒')
        time.sleep(1.5)   # 等界面完全绘制好
        capture(user32, gdi32, hwnd, os.path.join(args.shots, 'gui_main.png'))
        check(results, '没有等待用户操作就开始生成', not os.path.exists(gui_md))
        check(results, '运行期间没有产生控制台窗口', not has_console(user32, (proc.pid, pid)))
        close(proc, hwnd, '关闭窗口后程序正常退出')

        print('3. 用 --run 启动: 打开窗口后自动生成(流程图选 PlantUML 代码, 便于与命令行版比对)')
        begin = time.time()
        proc = launch(['--run', '--flow', 'puml'])
        hwnd, pid = find_window(user32, WINDOW_TITLE, args.timeout)
        check(results, '主窗口出现', hwnd is not None,
              f'{args.timeout} 秒内没有等到窗口')
        if not hwnd:
            raise SystemExit(1)
        time.sleep(0.9)
        running = os.path.join(args.shots, 'gui_running.png')
        if not os.path.exists(gui_md):
            # 趁还在生成, 截一张进行中的图. 用"让窗口当场重画"的方式才能拿到最新画面
            cost = capture(user32, gdi32, hwnd, running, flags=0)
            print(f'  生成期间窗口响应一次重画用了 {cost:.2f} 秒')
        ok = wait_file(gui_md, args.timeout)
        seconds = time.time() - begin
        check(results, '自动开始并生成了输出文件', ok, f'{args.timeout} 秒内没有生成')
        print(f'  从启动到生成完成共 {seconds:.1f} 秒(含程序启动)')
        # 让窗口当场重画一遍, 量的是界面线程的响应速度: 生成刚结束时界面不该卡住
        cost = capture(user32, gdi32, hwnd, os.path.join(args.shots, 'gui_done_big.png'))
        print(f'  文档写完后界面响应一次重画用了 {cost:.2f} 秒')
        time.sleep(1.0)   # 等状态栏刷新
        if ok:
            gui_sec, cli_sec = sections(gui_md), sections(cli_md)
            check(results, f'函数清单与命令行版一致, 共 {BIG_FUNCS + 4} 个',
                  list(gui_sec) == list(cli_sec) and len(gui_sec) == BIG_FUNCS + 4,
                  f'{len(gui_sec)} vs {len(cli_sec)}')
            diff = [n for n in gui_sec if gui_sec[n] != cli_sec.get(n)]
            check(results, '除 util_clear 外, 每个函数的内容与命令行版逐字节一致',
                  diff == ['util_clear'], str(diff))
            check(results, '命令行版把 util.c 的中文读成了乱码, 桌面版读对了',
                  ':骞叉椿;' in cli_sec.get('util_clear', '')
                  and ':干活;' in gui_sec.get('util_clear', '')
                  and '骞叉椿' not in ''.join(gui_sec.values()),
                  gui_sec.get('util_clear', ''))
            section = gui_sec.get('dispatch', '')
            puml = flow_of(section, 'dispatch')
            check(results, 'switch 的 case 用花括号括起来、里面还嵌套 switch 和循环时, 分支的内容都在(不是 NOP)',
                  all(s in puml for s in (':switch 内层分发;', ':清零;', 'while (逐个处理?) is (Y)', ':处理;',
                                          ':查询的活;')) and ':NOP;' not in puml, puml)
            check(results, '函数头注释里的 @param[in] / @param[out]: 方向写在说明的前面, 不再被当成参数名',
                  param_row(section) == ['buf : [out] 输出缓冲区', 'type : [in] 消息类型'],
                  str(param_row(section)))
        check(results, '运行期间没有产生控制台窗口', not has_console(user32, (proc.pid, pid)))
        close(proc, hwnd, '关闭窗口后程序正常退出')
        # 关闭窗口时程序会同步保存设置, 所以关掉之后再读, 结果才是确定的
        settings_file = os.path.join(home, 'gui_settings.json')
        saved = {}
        if os.path.isfile(settings_file):
            with open(settings_file, encoding='utf-8') as f:
                saved = json.load(f)
        check(results, '设置保存在 LOCALAPPDATA 指定的位置', saved.get('auto_open') is False,
              str(saved))
        check(results, '启动参数里的流程图方式存进了设置', saved.get('flow') == 'puml', str(saved))

        print('4. 个别文件有问题时: 其余文件照常生成, 并弹窗提醒; 流程图保存为图片')
        bad = os.path.join(tmp, 'bad')
        os.makedirs(bad)
        bad_files = []
        for name, text in (('bad_type.c', SAMPLE_BADTYPE), ('empty.c', ''), ('broken.c', SAMPLE_BROKEN)):
            path = os.path.join(bad, name)
            with open(path, 'w', encoding='utf-8') as f:
                f.write(text)
            bad_files.append(path)
        warn_md = os.path.join(out_dir, '有问题.md')
        with open(warn_md, 'w', encoding='utf-8') as f:
            f.write('old')   # 输出文件事先存在: --run 自动生成时不应被"覆盖确认"挡住
        proc = subprocess.Popen([exe, files[0], bad_files[0], bad_files[1], bad_files[2], files[1], switch_c,
                                 '-o', warn_md, '--run', '--flow', 'image'], cwd=tmp, env=env)
        hwnd, pid = find_window(user32, WINDOW_TITLE, args.timeout)
        check(results, '主窗口出现', hwnd is not None, f'{args.timeout} 秒内没有等到窗口')
        if not hwnd:
            proc.kill()
            raise SystemExit(1)
        dialog, _ = find_window(user32, WARN_TITLE, args.timeout)
        check(results, '生成结束后弹出提醒窗口', dialog is not None,
              f'{args.timeout} 秒内没有等到提醒窗口')
        if dialog:
            user32.PostMessageW(dialog, WM_CLOSE, 0, 0)   # 相当于点"确定"
        # 输出文件事先放了一份旧内容, 所以等到最后一个函数写进去才算生成完成
        ok = False
        deadline = time.time() + args.timeout
        while time.time() < deadline:
            try:
                with open(warn_md, encoding='utf-8') as f:
                    ok = '## 子函数dispatch' in f.read()
            except OSError:
                pass
            if ok:
                break
            time.sleep(0.2)
        check(results, '其余文件照常生成了文档(没有被覆盖确认挡住)', ok,
              f'{args.timeout} 秒内没有生成')
        time.sleep(1.0)   # 等状态栏刷新
        capture(user32, gdi32, hwnd, os.path.join(args.shots, 'gui_warn.png'))
        if ok:
            with open(warn_md, encoding='utf-8') as f:
                text = f.read()
            check(results, '正常文件里的函数都在, 有语法错误的文件里的函数不在',
                  '## 子函数sync_adjust' in text and '## 子函数comm_send' in text
                  and '## 子函数dispatch' in text and '## 子函数bad_type' not in text)
        check(results, '运行期间没有产生控制台窗口', not has_console(user32, (proc.pid, pid)))
        close(proc, hwnd, '关闭窗口后程序正常退出')

        from PIL import Image

        def image_files(folder):
            """图片目录里的文件及其尺寸 {文件名: (宽, 高)}"""
            ret = {}
            for name in sorted(os.listdir(folder)):
                with Image.open(os.path.join(folder, name)) as im:
                    im.load()
                    ret[name] = im.size
            return ret

        def refs(path):
            """文档里引用的流程图图片 [函数名, 文件名]"""
            with open(path, encoding='utf-8') as f:
                return re.findall(r'(?m)^!\[图 函数(\S+?)流程图\]\(images/([^)]+)\)', f.read())

        img_dir = os.path.join(out_dir, 'images')
        normal = image_files(img_dir)
        check(results, '每个函数一张 PNG, 保存在输出文件旁边的 images 目录',
              sorted(normal) == ['comm_send.png', 'dispatch.png', 'sync_adjust.png']
              and all(w > 0 and h > 0 for w, h in normal.values()), str(normal))
        check(results, '文档里引用的是本地图片, 没有 PlantUML 代码块',
              refs(warn_md) == [('sync_adjust', 'sync_adjust.png'), ('comm_send', 'comm_send.png'),
                                ('dispatch', 'dispatch.png')]
              and '```plantuml' not in open(warn_md, encoding='utf-8').read(), str(refs(warn_md)))

        print('5. 流程图图片的分辨率: 高清(200%)')
        hi_md = os.path.join(out_dir, '高清.md')
        proc = subprocess.Popen([exe] + small + ['-o', hi_md, '--run',
                                                 '--flow', 'image', '--scale', '2'], cwd=tmp, env=env)
        hwnd, pid = find_window(user32, WINDOW_TITLE, args.timeout)
        check(results, '主窗口出现', hwnd is not None, f'{args.timeout} 秒内没有等到窗口')
        if not hwnd:
            proc.kill()
            raise SystemExit(1)
        ok = wait_file(hi_md, args.timeout)
        check(results, '生成成功', ok, f'{args.timeout} 秒内没有生成')
        if ok:
            time.sleep(1.0)   # 等界面把最后的状态写完
            sizes = image_files(img_dir)
            check(results, '高清图片的尺寸正好是标准图片的两倍',
                  all(sizes.get(n) == (w * 2, h * 2) for n, (w, h) in normal.items())
                  and 'util_clear.png' in sizes, f'{normal} -> {sizes}')
            check(results, '中文文件名、UTF-8 文件里的函数也都画了图',
                  [n for n, _ in refs(hi_md)] == ['sync_adjust', 'comm_send', 'util_clear', 'dispatch'],
                  str(refs(hi_md)))
        check(results, '运行期间没有产生控制台窗口', not has_console(user32, (proc.pid, pid)))
        close(proc, hwnd, '关闭窗口后程序正常退出')

        print('6. 标准分辨率下再生成一次, 截完成后的界面')
        img_md = os.path.join(out_dir, '流程图.md')
        proc = subprocess.Popen([exe] + small + ['-o', img_md, '--run',
                                                 '--scale', '1'], cwd=tmp, env=env)   # 流程图方式沿用上一步存下的"图片文件"
        hwnd, pid = find_window(user32, WINDOW_TITLE, args.timeout)
        check(results, '主窗口出现', hwnd is not None, f'{args.timeout} 秒内没有等到窗口')
        if not hwnd:
            proc.kill()
            raise SystemExit(1)
        ok = wait_file(img_md, args.timeout)
        check(results, '生成成功', ok, f'{args.timeout} 秒内没有生成')
        time.sleep(1.0)   # 等状态栏刷新
        capture(user32, gdi32, hwnd, os.path.join(args.shots, 'gui_done.png'))
        if ok:
            sizes = image_files(img_dir)
            check(results, '图片又变回标准尺寸',
                  all(sizes.get(n) == size for n, size in normal.items()), str(sizes))
        check(results, '运行期间没有产生控制台窗口', not has_console(user32, (proc.pid, pid)))
        close(proc, hwnd, '关闭窗口后程序正常退出')

        print('7. 输出 Word 文档(流程图做成可编辑的 Visio 对象; 没装 Visio 时是普通图片)')
        docx_path = os.path.join(out_dir, '详细设计.docx')
        before = set(os.listdir(out_dir))
        # 只用三个小文件(sync_adjust / comm_send / dispatch): 每个函数的流程图都要调用一次 Visio, 约几秒钟
        proc = subprocess.Popen([exe] + files[:2] + [switch_c] + ['-o', docx_path, '--run', '--format', 'word'],
                                cwd=tmp, env=env)
        hwnd, pid = find_window(user32, WINDOW_TITLE, args.timeout)
        check(results, '主窗口出现', hwnd is not None, f'{args.timeout} 秒内没有等到窗口')
        if not hwnd:
            proc.kill()
            raise SystemExit(1)
        ok = wait_file(docx_path, args.timeout)
        time.sleep(1.0)   # 等状态栏刷新
        capture(user32, gdi32, hwnd, os.path.join(args.shots, 'gui_word.png'))
        check(results, '生成成功', ok, f'{args.timeout} 秒内没有生成')
        if ok:
            time.sleep(1.0)
            with zipfile.ZipFile(docx_path) as z:
                names = z.namelist()
                xml = z.read('word/document.xml').decode('utf-8')
            pictures = len([n for n in names if n.startswith('word/media/')])
            objects = len([n for n in names if n.startswith('word/embeddings/')])
            print(f'  流程图: {objects} 个 Visio 对象, {pictures - objects} 张普通图片')
            check(results, '三个函数的流程图都放进了文档, 输出目录里没有多出别的文件',
                  pictures == 3 and set(os.listdir(out_dir)) - before == {'详细设计.docx'},
                  f'{pictures} {sorted(set(os.listdir(out_dir)) - before)}')
            check(results, '文档里有三个函数的标题和说明表(模板只有详细设计一章, 表格全是函数说明表)',
                  all(f'>{name}</w:t>' in xml for name in ('sync_adjust', 'comm_send', 'dispatch'))
                  and xml.count('<w:tbl>') == 3, str(xml.count('<w:tbl>')))
        settings_file = os.path.join(home, 'gui_settings.json')
        saved = {}
        if os.path.isfile(settings_file):
            with open(settings_file, encoding='utf-8') as f:
                saved = json.load(f)
        check(results, '启动参数里的输出格式存进了设置', saved.get('format') == 'word', str(saved))
        check(results, '运行期间没有产生控制台窗口', not has_console(user32, (proc.pid, pid)))
        close(proc, hwnd, '关闭窗口后程序正常退出')
        print(f'  截图: {args.shots}')
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    failed = results.count(False)
    print('-' * 60)
    print('共 %d 项, 通过 %d, 失败 %d' % (len(results), len(results) - failed, failed))
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
