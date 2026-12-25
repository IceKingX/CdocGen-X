#!/usr/bin/python
# -*- coding: utf-8 -*-

import os
import codecs
import logging
import click
from pprint import pprint

from common.cglobal import *
from .puml_url_generator import get_full_url

md_dd_head = "# 详细设计"

md_dd_tpl_base = """
## 子函数%(name)s

### 函数说明表

Table: 函数%(name)s描述表

| 条    目 | 内容 | 
|-----|-----|
| 原    型 | %(proto)s | 
| 概    述 | %(brief)s | 
| 参    数 | %(param)s | 
| 返 回 值 | %(return)s | 
| 引    用 | %(fcall)s | 
| 全局变量<br>引用 | %(gvarin)s | 
| 全局变量<br>修改 | %(gvarout)s | 
| 说    明 | %(details)s | 

### 程序流程

"""

md_dd_tpl = md_dd_tpl_base + """
![图 函数%(name)s流程图](images/%(name)s.png)

"""


class mddoc:
    """
    markdown doc class
    """

    def __init__(self, filename='', add_title=False, embedded=False):
        """
         @brief 初始化函数
         @param filename 文件名
         @param add_title 是否增加标题
        """
        self.fname = filename
        self.embedded_puml_url = embedded
        self.reset()
        if add_title:
            self.texts.append(md_dd_head)

    def reset(self):
        self.texts = []

    def insert_fun(self, title, finfo=None, nopic=False):
        """
         @brief 插入函数
         @param title 标题
         @param finfo 函数相关信息
        """
        if finfo is None:
            finfo = {}
        dinfo = {}
        a = ""
        for k, v in list(finfo.items()):
            dinfo[k] = v.strip().replace('\r', '<br>').replace('\n', '<br>')
        dinfo['name'] = title
        if nopic:
            raw_text = md_dd_tpl_base % dinfo
        else:
            raw_text = md_dd_tpl % dinfo
        self.texts.append(raw_text)

    def save(self, fname=''):
        """
         @brief 关闭
        """
        fname = fname if fname else self.fname
        logging.debug('writing md %s', fname)
        with codecs.open(fname, 'w', 'utf-8') as f:
            f.writelines(self.texts)

    def draw_puml(self, name, puml):
        """
         @brief 插入puml
            @param name 函数名
            @param puml puml内容
         """
        if self.embedded_puml_url:
            lines = puml.splitlines()
            if lines and lines[0].lstrip().startswith('```'):
                lines = lines[1:]
            if lines and lines[-1].strip() == '```':
                lines = lines[:-1]
            url = get_full_url('\n'.join(lines))
            puml = f'![图 函数{name}流程图]({url})\n'
        self.texts.append(puml)


import clang.clex as clex
import clang.cyacc as cyacc
from common.cgrammar import cgrammar

from .tvisio import tvisio
from .puml_drawer import puml_drawer


def open_file(filename, encode='utf-8'):
    ret = ""
    try:
        ret = codecs.open(filename, 'r', 'gbk').read()
    except Exception as e:
        ret = codecs.open(filename, 'r', encode).read()
    return ret


def write_file(filename, nstr, encode='utf-8'):
    with codecs.open(filename, 'w+', encode) as f:
        f.write(nstr)
        f.close()


import glob

class CMarddownDoc(cgrammar):

    def __init__(self,
                 flag_map={},
                 keyword_file="",
                 output_fname="",
                 embedded=False, 
                 logs_kw='KGLOG EGLOG'.split()):
        """
            @brief 初始化函数
            @param flag_map 标志位
            @param keyword_file 关键字文件
            @param output_fname 输出文件名
            @param embedded 是否嵌入puml_url
        """
        cgrammar.__init__(self)
        # self.fname = name
        self.tvisio = tvisio("trace")
        self.puml = puml_drawer("puml")
        self.keyword_file = keyword_file
        self.flag_map = flag_map
        self.logs_kw = logs_kw
        for k, v in flag_map.items():
            self.flag_set(k, v)

        outputname = self.init_doc(outputname=output_fname)
        self.output = mddoc(output_fname, embedded=embedded)

        self.doc_reset()

    def reset_ply(self):
        self.lex = clex.clex(self.comment_map)
        if (self.keyword_file != ""):
            self.lex.load_keyword_from_file(self.keyword_file)
        self.parser = cyacc.cyacc(self.lex, self, self.flag_map.get('debug', False))
   
    def save(self, fname=''):
        self.output.save(fname)

    def doc_reset(self):
        self.puml_dict = {}
        self.output.reset()
        self.reset_ply()

    def init_doc(self, inputname='', outputname=''):
        # 如果指定输入，未指定输出，自动使用输入文件作为输出
        # 如果指定输入，指定输出，正常使用

        if outputname == '':
            self.curdir = os.path.dirname(os.path.abspath(inputname)) if inputname else os.getcwd()
            outputname = os.path.join(self.curdir, '__autodd__.md')
        else:
            self.curdir = os.path.dirname(os.path.abspath(outputname))
        self.image_dir = os.path.join(self.curdir, 'images')
        return outputname

    def extend_printer(self, name, header, exp, depth):
        # 获取忽略标志
        word_flag = 'ignore' not in header

        # 扩展
        if self.flag_get('verbose'):
            click.secho(f'-----Adding func:{name} @depth: {depth} Draw word={word_flag}', fg='green')
        if self.flag_get('trace'):
            self.tvisio.draw_fun(name, exp, 0, 0, depth)

        # 输出md文件
        self.output.insert_fun(name, header, nopic=True)
        puml_text = self.puml.draw_fun(name, exp, 0, 0, depth)
        self.output.draw_puml(name, puml_text)
        self.puml_dict[name] = puml_text
        if self.flag_get('verbose'):
            click.secho(puml_text, fg='yellow')

    def parse_file(self, filename):
        lines = open_file(filename)
        self.parser.parse(lines, debug=self.flag_get('debug'))

    def parse_files(self, files):
        """ 解析所有文件 """
        for fn in get_glob_files(files):
            self.parse_file(fn)
            self.reset()