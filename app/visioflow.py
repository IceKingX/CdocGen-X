#!/usr/bin/python
# -*- coding: utf-8 -*-
#
#    提供使用visio进行流程图绘制的相关工作
#

import os, sys
import re

# 节点的类型
NODE_P       =0
NODE_IF      =1
NODE_END     =2
NODE_NONE    =3

_node_table=[
"NODE ",#P        
"IF   ",#IF        
"RET  ",#RET
"NONE ",#NONE    
        ]


# P 表示procedure
# D 表示decision
# E 表示east
# W 表示west
# N 表示north
# S 表示south
CONN_P2P = 0    # 
CONN_P2D = 1    #
CONN_D2P = 2
CONN_P2E = 3
CONN_E2E = 4
CONN_E2P = 5
CONN_D2U = 6
CONN_P2N = 7
CONN_D2N = 8
CONN_W2W = 9

# 获取偏移量
OFFSET_INDEX    =0
OFFSET_COMMENT    =1
OFFSET_PROP        =2
OFFSET_X        =3
OFFSET_Y        =4
OFFSET_LINK        =5
OFFSET_LINK2    =6
OFFSET_N        =7

MAP_SHAPE=0
MAP_DATA=1

N=0
S=1
W=2
E=3

_node_dir_map = [   #N  S  W  E
    [3, 2, 0, 1],   #NODE_P
    [2, 3, 0, 1],   #NODE_IF
    [1, 0, 2, 3],   #NODE_END
]

ELEM_TYPE=0

#
# 使用visio进行绘图的类
class visiodraw:
    def __init__(self, filename, autoquit=0):
        self.filename=filename
        self.autoquit=autoquit
        self.pgcount = 0
        self.ver = 0
        self.elem_map = {}

    def push_elem(self, id, type, x=0, y=0):
        self.elem_map[id] = [type, x, y]

# 获取完整文件名
def get_full_name(name):
    if (len(name.split(':')) == 1):
        filename = os.path.dirname(sys.argv[0])+"\\"+name
    else:
        filename = name
    return filename

def get_node_name(n):
    return _node_table[n]

#OFFSET_INDEX=0 OFFSET_COMMENT=1 OFFSET_PROP=2 OFFSET_X=3 OFFSET_Y=4 OFFSET_LINK=5 OFFSET_LINK2=6
test_sample=[
        [0, "开始一个十分长的函数功能模块", NODE_P, 0, 0, 1],
        [1, "干活"  , NODE_P, 0, 1, 2],
        [2, "判断"  , NODE_IF,0, 2, 3, 4],
        [3, "OK"    , NODE_P, 0, 3, 5],
        [4, "Not OK", NODE_P, 1, 3, 5],
        [5, "清理"  , NODE_P, 0, 4, -1],
        ]

def print_chart_data(chart):
    for node in chart:
        print((node[OFFSET_INDEX], node[OFFSET_X:OFFSET_LINK2+1],
                get_node_name(node[OFFSET_PROP]), node[OFFSET_COMMENT], 
                ))

if __name__ == "__main__":
    name = "sample2.vsd"
    if (len(sys.argv) > 1):
        name = sys.argv[1]

    filename = get_full_name(name)
    print("Testing sample", filename)

    obj = visiodraw(filename)
    #obj.draw(test_sample)
    obj.open()
    obj.new_page('Haha')

    obj.new_page('Haha2')
    obj.draw_table(test_sample)
