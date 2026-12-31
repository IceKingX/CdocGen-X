#!/usr/bin/env python3
# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# update.py
#
#   桌面版检查更新: 读取 GitHub Release 上的 update.json, 比较版本,
#   下载并校验新的 exe, 再交给独立脚本在程序退出后替换当前文件并重新打开.
# -----------------------------------------------------------------------------

import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

# GitHub 最新 Release 上的 update.json. 仓库必须公开, 未登录也能下载.
# 测试可用环境变量 CDOCGEN_UPDATE_URL 临时覆盖, 不把测试地址写进正式包.
UPDATE_MANIFEST_URL = (
    'https://github.com/IceKingX/CdocGen-X/releases/latest/download/update.json'
)

_VERSION_RE = re.compile(r'^\d+(?:\.\d+)+$')
_SHA256_RE = re.compile(r'^[0-9a-fA-F]{64}$')
_MAX_MANIFEST = 64 * 1024
_USER_AGENT = 'cdocgen-gui-update'


class UpdateError(Exception):
    """检查、下载或替换更新失败."""


def manifest_url():
    """当前使用的清单地址. 环境变量优先, 便于测试覆盖."""
    override = os.environ.get('CDOCGEN_UPDATE_URL', '').strip()
    if override:
        return override
    return (UPDATE_MANIFEST_URL or '').strip()


def parse_version(text):
    """把 0.2.51.2026.12 解析成整数元组. 无法解析时抛 UpdateError."""
    s = (text or '').strip()
    if s[:1] in ('v', 'V'):
        s = s[1:]
    if not _VERSION_RE.match(s):
        raise UpdateError('版本号无法解析: %s' % (text or ''))
    return tuple(int(part) for part in s.split('.'))


def is_newer(remote, local):
    """远端版本是否严格高于本机版本."""
    a, b = parse_version(remote), parse_version(local)
    n = max(len(a), len(b))
    a = a + (0,) * (n - len(a))
    b = b + (0,) * (n - len(b))
    return a > b


def _check_http_url(url, what):
    if not isinstance(url, str) or not url.strip():
        raise UpdateError('%s为空' % what)
    url = url.strip()
    if not (url.startswith('http://') or url.startswith('https://')):
        raise UpdateError('%s必须是 http 或 https 地址' % what)
    return url


def validate_manifest(data):
    """检查清单字段, 返回规范化后的字典."""
    if not isinstance(data, dict):
        raise UpdateError('更新清单不是 JSON 对象')
    missing = [k for k in ('version', 'url', 'sha256', 'size') if k not in data]
    if missing:
        raise UpdateError('更新清单缺少字段: %s' % ', '.join(missing))
    version = str(data.get('version') or '').strip()
    parse_version(version)
    url = _check_http_url(data.get('url'), '下载地址')
    sha = str(data.get('sha256') or '').strip().lower()
    if not _SHA256_RE.match(sha):
        raise UpdateError('更新清单里的 sha256 不是 64 位十六进制')
    try:
        size = int(data.get('size'))
    except (TypeError, ValueError):
        raise UpdateError('更新清单里的 size 不是整数')
    if size <= 0:
        raise UpdateError('更新清单里的 size 必须大于 0')
    notes = data.get('notes') or ''
    if not isinstance(notes, str):
        notes = str(notes)
    return {'version': version, 'url': url, 'sha256': sha, 'size': size, 'notes': notes.strip()}


def fetch_manifest(url=None, timeout=8):
    """下载并校验 update.json."""
    url = _check_http_url(url if url is not None else manifest_url(), '更新地址')
    req = urllib.request.Request(url, headers={'User-Agent': _USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(_MAX_MANIFEST + 1)
    except urllib.error.HTTPError as e:
        raise UpdateError('读取更新清单失败: HTTP %s' % e.code)
    except urllib.error.URLError as e:
        raise UpdateError('无法连接更新地址: %s' % e.reason)
    except TimeoutError:
        raise UpdateError('读取更新清单超时')
    if len(raw) > _MAX_MANIFEST:
        raise UpdateError('更新清单过大')
    try:
        data = json.loads(raw.decode('utf-8-sig'))
    except (UnicodeError, ValueError):
        raise UpdateError('更新清单不是有效的 JSON')
    return validate_manifest(data)


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def download_update(manifest, dest, progress=None, timeout=60):
    """下载新程序到 dest, 并核对大小和 SHA-256. 失败时删除不完整文件."""
    url = _check_http_url(manifest['url'], '下载地址')
    expected_size = int(manifest['size'])
    expected_sha = manifest['sha256']
    parent = os.path.dirname(dest)
    if parent:
        os.makedirs(parent, exist_ok=True)
    req = urllib.request.Request(url, headers={'User-Agent': _USER_AGENT})
    got = 0
    h = hashlib.sha256()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            with open(dest, 'wb') as out:
                while True:
                    chunk = resp.read(64 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    h.update(chunk)
                    got += len(chunk)
                    if got > expected_size:
                        raise UpdateError('下载的文件比清单声明的更大')
                    if progress:
                        progress(got, expected_size)
    except UpdateError:
        _remove_quiet(dest)
        raise
    except urllib.error.HTTPError as e:
        _remove_quiet(dest)
        raise UpdateError('下载新版本失败: HTTP %s' % e.code)
    except urllib.error.URLError as e:
        _remove_quiet(dest)
        raise UpdateError('下载新版本失败: %s' % e.reason)
    except OSError as e:
        _remove_quiet(dest)
        raise UpdateError('无法保存下载的文件: %s' % e)
    if got != expected_size:
        _remove_quiet(dest)
        raise UpdateError('下载的文件大小与清单不一致 (%d / %d)' % (got, expected_size))
    if h.hexdigest() != expected_sha:
        _remove_quiet(dest)
        raise UpdateError('下载的文件校验失败, 已丢弃')
    return dest


def update_dir():
    path = os.path.join(tempfile.gettempdir(), 'cdocgen-update')
    os.makedirs(path, exist_ok=True)
    return path


def downloaded_exe_path():
    return os.path.join(update_dir(), 'cdocgen-gui.exe.new')


def dir_writable(directory):
    """目录是否可写. 不能写时更新前就停下来."""
    if not directory or not os.path.isdir(directory):
        return False
    probe = os.path.join(directory, '.cdocgen_write_test')
    try:
        with open(probe, 'w', encoding='ascii') as f:
            f.write('ok')
        os.remove(probe)
        return True
    except OSError:
        return False


def write_replace_script(pid, exe_path, new_path):
    """写出替换脚本, 返回脚本路径. 脚本等当前进程退出后再替换并重新打开."""
    script = os.path.join(update_dir(), 'apply_update.ps1')
    # UTF-8 BOM, 让 Windows PowerShell 5 按 UTF-8 读取中文路径
    body = r'''param(
    [Parameter(Mandatory=$true)][int]$WaitPid,
    [Parameter(Mandatory=$true)][string]$ExePath,
    [Parameter(Mandatory=$true)][string]$NewPath
)
$ErrorActionPreference = 'Stop'
$deadline = (Get-Date).AddSeconds(90)
while (Get-Process -Id $WaitPid -ErrorAction SilentlyContinue) {
    if ((Get-Date) -gt $deadline) { exit 2 }
    Start-Sleep -Milliseconds 200
}
$oldPath = $ExePath + '.old'
$ok = $false
for ($i = 0; $i -lt 25; $i++) {
    try {
        if (Test-Path -LiteralPath $oldPath) {
            Remove-Item -LiteralPath $oldPath -Force
        }
        if (Test-Path -LiteralPath $ExePath) {
            Move-Item -LiteralPath $ExePath -Destination $oldPath -Force
        }
        Move-Item -LiteralPath $NewPath -Destination $ExePath -Force
        $ok = $true
        break
    } catch {
        Start-Sleep -Milliseconds 300
    }
}
if (-not $ok) {
    if (-not (Test-Path -LiteralPath $ExePath) -and (Test-Path -LiteralPath $oldPath)) {
        Move-Item -LiteralPath $oldPath -Destination $ExePath -Force
    }
    exit 1
}
Start-Process -FilePath $ExePath
'''
    with open(script, 'w', encoding='utf-8-sig', newline='\r\n') as f:
        f.write(body)
    return script


def launch_replace(pid, exe_path, new_path):
    """后台启动替换脚本. 调用方随后应退出当前进程."""
    if not os.path.isfile(new_path):
        raise UpdateError('没有找到已下载的新程序')
    if not dir_writable(os.path.dirname(exe_path)):
        raise UpdateError('程序所在目录不能写入, 请把程序放到有写权限的目录后再更新')
    script = write_replace_script(pid, exe_path, new_path)
    flags = 0
    if os.name == 'nt':
        flags = 0x08000000 | 0x00000008  # CREATE_NO_WINDOW | DETACHED_PROCESS
    try:
        subprocess.Popen(
            ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', script,
             '-WaitPid', str(int(pid)), '-ExePath', exe_path, '-NewPath', new_path],
            cwd=os.path.dirname(script),
            close_fds=True,
            creationflags=flags,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError as e:
        raise UpdateError('无法启动更新程序: %s' % e)


def cleanup_old_exe(exe_path=None):
    """新版本启动后删除替换时留下的 .old 文件."""
    path = exe_path or (sys.executable if getattr(sys, 'frozen', False) else '')
    if not path:
        return
    old = path + '.old'
    if os.path.isfile(old):
        try:
            os.remove(old)
        except OSError:
            pass


def _remove_quiet(path):
    try:
        if path and os.path.isfile(path):
            os.remove(path)
    except OSError:
        pass
