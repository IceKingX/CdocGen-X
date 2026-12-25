#!/usr/bin/env python
# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------

comment_translate_table={
    # 对文件而言
    'file'	 : '文    件', 
    'author' : '作    者', 
    'date'	 : '日    期', 
    # 对函数 而言
    'proto'	 : '原    型', 
    'brief'	 : '概    述', 
    'param'	 : '参    数', 
    'return' : '返 回 值', 
    'fcall'  : '引    用',
    'gvarin' : '输入全局',
    'gvarout': '输出全局',
    'details': '说    明',
    'depth'	 : '深    度', 
    # 其他
    'alias'	 : '别    名',
}

# 头部为空时的默认内容
comment_null_table={
    'brief'	 : '函数%s的说明', 
    'param'	 : '无', 
    'return' : '无', 
    'fcall'  : '无',
    'gvarin' : '无',
    'gvarout': '无',
    'details': '无特别说明',
    'ignore' : 'y',
}

