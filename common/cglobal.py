#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# condraw.py
#
# 

import sys

# log分析增加，2024

DECLARE_LINE, DECLARE_CODE, DECLARE_COMMENT=range(3)
CLOG_KW,CLOG_FMT,CLOG_COMMENT,CLOG_PARAMS,CLOG_FUNC,CLOG_PARAM_CODE=range(6)
TYPE_BEGIN, TYPE_END, TYPE_STRUCT, TYPE_CODE=range(4)
FUNC_BEGIN, FUNC_END, FUNC_CODE, FUNC_DECLARE=range(4)
FLOG_FMT,FLOG_ID,FLOG_COMMENT,FLOG_TYPE,FLOG_TIP,FLOG_FN,FLOG_LINE=range(7)
VM_TYPE_COMMENT,VM_TYPE,VM_RVALUE,VM_COMMENT=range(4)

# 用于存储中间数据的MAP的索引
MAP_CODE =0
MAP_CM	 =1
MAP_IDEN =2

VTYPE_GLOBAL=0
VTYPE_PARAM=1
VTYPE_LOCAL=2
VTYPE_FUN=3

# C for chart, 用于生成流程图的相关文件
CHART_LINE=0
CHART_TYPE=1	#
CHART_TOKEN=2
CHART_NUM=3

# 数据还是类型
TOKENDATA_TYPE=0
TOKENDATA_LINK=1

# VNODE定义
VNODE_WIDTH=0
VNODE_HEIGHT=1
VNODE_ENTRY=2
VNODE_EXIT=3
VNODE_TYPE=4
VNODE_DATA=5

VNODE_PAIR_TYPE=0
VNODE_PAIR_NODE=1

#all_map=[{},{},{},{}]
#comment_map=all_map[MAP_CM]
##cpcomment_map=all_map[MAP_CP]
#key_map=all_map[MAP_CODE]
#ident_map=all_map[MAP_IDEN]

# 需要在具有选择时，需要考虑同一行的多种属性
# 定义TOKEN中，不同位置所存储的内容
TK_TYPE	=0;
TK_COUNT=1;
TK_START=1;
TK_END	=2;
TK_EXPR	=3;
TK_EXPR0=4;	# FOR
TK_EXPR2=5;	# FOR
TK_MID	=4;	# else

TK_EXPRS=4	# 对于单行，且不包含{}的statement

DEFAULT_DEPTH=10

USELIST=0    # 使用string还是list进行整合

# 打印的格式化字符
CM_FMTSTR=' %-10s|  '
CM_SEP='-'*70

FUN_SEP='#'*70
FUN_BLANK='-'*4
FUN_LFMT='%04d'
FUN_DELIM='  '

FUN_STR_WIDTH=28    # 用于调整标识符
FUN_STR_FMT='%-27s '    # 用于注释换行

from .config import *

# 用于轮询函数头部的列表
comment_seq_list = ['proto', 'brief', 'param', 'return', 'fcall', 'gvarin', 'gvarout', 'details']

def get_rcur_info():
	"""Return the frame object for the caller's stack frame."""
	try:
		raise Exception
	except:
		f = sys.exc_info()[2].tb_frame.f_back
	print(('########### ', f.f_code.co_name, f.f_lineno, '#####'))

DEBUG=0

def get_cur_info():
    if DEBUG==1:
        return "fun"
    else:
        """Return the frame object for the caller's stack frame."""
        try:
            raise Exception
        except:
            f = sys.exc_info()[2].tb_frame.f_back
        return (f.f_code.co_name, f.f_lineno)

# 更新
def updatestr(p, trim=0, sep=' ', skip=()):
    sl = getattr(p, 'slice', None)
    if sl is not None:
        end = len(sl) - trim
        buf = []
        if not skip:
            for i in range(1, end):
                s = sl[i].value
                if s:
                    buf.append(s)
                    if s[-1] != ' ':
                        buf.append(sep)
        else:
            for i in range(1, end):
                if i not in skip:
                    s = sl[i].value
                    if s:
                        buf.append(s)
                        if s[-1] != ' ':
                            buf.append(sep)
        sl[0].value = ''.join(buf)
        return
    buf = []
    for i in range(1, len(p) - trim):
        if p[i] and i not in skip:
            buf.append(p[i])
            if p[i][-1] != ' ':
                buf.append(sep)
    p[0] = ''.join(buf)

def print_com_err(err, lineinfo=""):
    print("com err %s"%lineinfo, end=' ')
    print(err)

import os
import glob

# 获取完整文件名
def get_full_name(name):
    if (name.find(':') == -1):
        #filename = os.path.dirname(sys.argv[0])+"\\"+name
        # 获取当前路径
        #filename = os.getcwd()+"\\"+name
        filename = os.getcwd().decode('gbk')+"\\"+name.decode('gbk')
        #print filename
    else:
        filename = name
    return filename

def get_short_doc_name(name):
    fslice = name.split('\\')
    if (len(fslice) >= 2):
        return '_CDOC_'+fslice[-2]+'_'+fslice[-1]
    else:
        return '_CDOC_'+fslice[0]

def get_glob_files(filelist):
    files = []
    for f in filelist:
        if '*' in f or '?' in f:
            files.extend(glob.glob(f))
        else:
            files.append(f)
    for i in range(len(files)):
        files[i] = files[i].replace('\\', '/')
    return files

def get_walk_files(dirlist, exts=['.h', '.c'], excludes=['.git', 'test'], excludefiles=[]):
    # 使用os.walk遍历目录，分别获取exts数组中字符串结尾的文件，并将其存储到dict中，dict的key为exts的元素
    # 遍历过程中排除excludes中的目录
    ret = {}
    for ext in exts:
        ret[ext] = []

    for dir in dirlist:
        for root, dirs, files in os.walk(dir):
            # 移除需要排除的目录
            if os.path.split(root)[-1] in excludes:
                continue
            
            for file in files:
                if file in excludefiles:
                    continue
                for ext in exts:
                    if file.endswith(ext):
                        ret[ext].append(os.path.join(root, file))
    return ret

##############
data = '''
#include <include.h>
int b;
int a=1;
int b=(a);
/** abcd */
/** abcd */
int func(int b)
{
	/** step1*/
	a=2;
	/** judge a */
	if (a==2){	
		/** do left */
	}else
	{
		/** do right */
	}
}
'''
