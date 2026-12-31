# CdocGen-X

从 C 源文件的注释生成详细设计文档。桌面版是一个 Windows 程序 `cdocgen-gui.exe`，可以输出 Markdown 或 Word，流程图可以画成图片，也可以在安装了 Visio 时做成可双击编辑的对象。

当前版本：桌面版 v0.2.52.2026.12。

## 下载和使用

到 [Releases](https://github.com/IceKingX/CdocGen-X/releases/latest) 下载 `cdocgen-gui.exe`。分发给别人时只需要这一个 exe，不需要附带 `update.json`。

1. 把 `cdocgen-gui.exe` 放到有写权限的目录，不要放在 `C:\Windows` 这类系统目录下。
2. 双击打开，添加 `.c` 文件或文件夹，选择输出文件，点「生成文档」。
3. 完整说明见仓库里的 [README.cdocgen-gui.html](README.cdocgen-gui.html)，用浏览器打开即可。

程序可以检查更新：连上 GitHub 后，会读取最新 Release 里的版本说明。发现新版本并确认后，会下载、替换当前程序并重新打开。生成文档本身不需要联网。

## 从源码运行

需要 Python 3，以及 `ply`、`click`。画流程图图片还需要 `pillow`；输出 Word 还需要 `python-docx` 和 `pywin32`。

```bat
pip install -r requirements.txt
pip install pillow python-docx pywin32
python cdocgen_gui.py
```

打包桌面版：

```bat
build_exe.bat
```

发布新版本时，先打包，再生成更新清单，并在 GitHub 上创建对应版本的 Release，上传 `cdocgen-gui.exe` 和 `update.json`：

```bat
build\venv\Scripts\python.exe make_update_json.py --notes "本次更新说明"
```

## 许可证

本项目使用 [MIT License](LICENSE)。
