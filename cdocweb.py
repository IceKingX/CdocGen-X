# -*- coding: utf-8 -*-
#
import os
import tempfile
from gui.lwuiweb import CUIWindow, mkmain
from app.cmarkdown import CMarddownDoc

DEFAULT_SEP = 15

_version = 'v0.4'  #

# 界面描述
UIDESC = [
    '@M@Web-docgen 文档生成工具', None, {
        '@G@语法解析': [
            '@B@load_kwfile@加载关键字文件',
            None,
            '@T@keyword',
            None,
            '@B@load_cfile@加载c文件',
            '@B@generate_md@生成md文件',
            '@CMB@cfile_list',
            None,
        ]
    }, None, {
        '@G@生成word': [
            '输入md',
            '@B@load_md@加载md',
        ],
    }
]


class WebDocGen(CUIWindow):

    def btnE_load_kwfile(self):
        kwfile_data = self.load_file('kwfile', 'application/text', '*.txt')
        try:
            data = kwfile_data.decode('utf-8')
        except:
            data = kwfile_data.decode('gbk')
        self.set_etext('keyword', data)

    def btnE_load_cfile(self):
        files = self.load_files('加载C文件', 'application/text', '*.c')
        print(files)
        print(self.uploads)

    def btnE_generate_md(self):
        amap = {'verbose': False, 'debug': False, 'embedded': True}
        # create a tmp file
        # 创建一个临时文件
        temp_file = tempfile.mkstemp()

        # 获取文件描述符和文件路径
        file_descriptor = temp_file[0]
        file_path = temp_file[1]
        os.close(file_descriptor)

        doc = CMarddownDoc(amap,
                           keyword_file="",
                           output_fname=file_path,
                           embedded=amap.get('embedded'))
        doc.generate_md()
        # 允许使用链接的方式来下载file_path

    def btnE_load_md(self):
        filename = self.get_etext('edt_cur_md')
        if filename:
            self.popup_dialog('md文件加载成功', filename)


if __name__ == '__main__':
    mkmain(WebDocGen, UIDESC)
