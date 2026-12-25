#!/usr/bin/python
# -*- coding: utf-8 -*-
import logging
import sys
from .cvisio import *

TV_ID = 0
TV_X = 1
TV_Y = 2
TV_TYPE = 3
TV_TEXT = 4
TV_LINE = 5


def get_conn_text(node1):
    try:
        t1 = "[%2d]" % node1[TV_ID]
    except:
        if isinstance(node1, int):
            t1 = "%2d" % node1
        elif node1 is None:
            t1 = "nil"
    return t1


class StringBuff:

    def __init__(self):
        self._list = []
        self.raw_handler = sys.stdout
        sys.stdout = self

    def write(self, line):
        self._list.append(line)

    def pop(self):
        sys.stdout = self.raw_handler
        return ''.join(self._list)


class puml_drawer:

    def __init__(self, filename, autoquit=0):
        self.end_list = []
        self.count = 0

    def print_prefix(self, n, x):
        print(FUN_DELIM * x, end=' ')

    def print_blank(self):
        print('')

    def draw_fun(self, name, exp, x, y, max_depth=100, dirpath=''):
        buf = StringBuff()
        try:
            print('```plantuml')
            print('@startuml')
            print('title 函数%s流程图' % name)
            print(' start')
            self.print_func_exp(exp, x, y)
            print(' stop')
            print('@enduml')
            print('```')
        finally:
            ret = buf.pop()
        return ret

    def print_func_exp(self,
                       exp,
                       x=0,
                       y=0,
                       ext=None,
                       first_case=False,
                       in_loop=False,
                       break_stack=None):
        # break_stack: 最内层是 'loop' 还是 'switch'. C 的 break 只跳出最内层那一种;
        # 以前只用 in_loop, 循环里的 switch-case break 也会再输出 PlantUML 的 break,
        # 图上就被画成「跳出循环」.
        if break_stack is None:
            break_stack = []
        ttype = exp[TK_TYPE]
        label_case_list = []

        if (ttype[0:4] == 'DONE'):
            try:  # 打印alias
                node = exp[TK_EXPR][0]
                node_data = node
                comment = get_exp_head(node_data)

                idx = comment.index('@alias')
                text = comment[idx + 7:].rstrip()
                if text and text[-1] == '?':
                    text2 = text[0:-1]
                else:
                    text2 = text
                # self.draw_node(NODE_P, x, y+count, text2, node[TK_START])
                self.print_prefix(node[TK_START], x)
                print(':@%s@;' % text2)
                return 'DONENODE'
            except:
                pass

        # logging.debug(f'func_head {ttype} {in_loop}')
        if (ttype == 'DONENODE' or ttype == 'DONECODE'):
            # 兼容 code_pop 产生的扁平 DONENODE: ['DONENODE', line, line, 'stmt']
            if isinstance(exp[TK_EXPR], str):
                self.print_prefix(exp[TK_START], x)
                print(':%s;' % exp[TK_EXPR].strip())
                return ttype
            # 如果是最终节点，答应即可
            for node in (exp[TK_EXPR]):
                self.print_prefix(node[TK_START], x)
                print(':%s;' % node[TK_EXPR].strip())
        elif (ttype == 'DONEBREAK' or ttype == 'DONECONTINUE'
              or ttype == 'DONEGOTO'):
            op = ttype[4:len(ttype)].lower()
            # 如果是最终节点，答应即可
            for node in (exp[TK_EXPR]):
                self.print_prefix(node[TK_START], x)
                print(':%s;' % node[TK_EXPR].strip())
            if ttype == 'DONEBREAK':
                # 只有最内层是循环时才输出 PlantUML break(图上「跳出循环」);
                # 最内层是 switch 时只保留上面的 BRE 处理框, 由分支汇合结束 switch
                self.print_prefix(node[TK_START], x)
                target = break_stack[-1] if break_stack else (
                    'loop' if in_loop else None)
                logging.debug(f'break target={target} in_loop={in_loop}')
                if target == 'loop':
                    print('break')
            self.print_blank()
        elif (ttype == 'DOENRETURN'):
            op = ttype[4:len(ttype)].lower()
            # 如果是最终节点，答应即可
            for node in (exp[TK_EXPR]):
                self.print_prefix(node[TK_START], x)
                print(':%s;' % node[TK_EXPR].strip())
            print('stop')
        elif (ttype == 'DONEIFELSE'):
            # 获取if的第一个节点
            node = exp[TK_EXPR][0]

            self.print_prefix(node[TK_START], x)
            print('if (%s) then (Y)' % (node[TK_EXPR]))

            # 获取IF函数的节点
            self.print_func_exp(exp[TK_EXPR][1],
                                x + 1,
                                y + 1,
                                in_loop=in_loop,
                                break_stack=break_stack)

            # 获取ELSE
            self.print_prefix(node[TK_MID], x)
            print('else(N)')

            # 获取ELSE函数的节点
            self.print_func_exp(exp[TK_EXPR][2],
                                x + 1,
                                y + 1,
                                in_loop=in_loop,
                                break_stack=break_stack)

            self.print_prefix(node[TK_END], x)
            print('endif')

            self.print_blank()
        elif (ttype == 'DONEIF'):
            op = ttype[4:len(ttype)].lower()
            # 获取 第一个节点
            node = exp[TK_EXPR][0]

            self.print_prefix(node[TK_START], x)
            print(op + '(%s) then (Y)' % (node[TK_EXPR]))

            # 获取函数的节点，如果是while循环，增加in_loop参数调用
            self.print_func_exp(exp[TK_EXPR][1],
                                x + 1,
                                y + 1,
                                in_loop=in_loop,
                                break_stack=break_stack)

            self.print_prefix(node[TK_END], x)
            print('end%s' % (op))
            self.print_blank()
        elif (ttype == 'DONEWHILE'):
            op = ttype[4:len(ttype)].lower()
            # 获取 第一个节点
            node = exp[TK_EXPR][0]

            self.print_prefix(node[TK_START], x)
            print(op + '(%s) then (Y)' % (node[TK_EXPR]))

            # 获取函数的节点，如果是while循环，增加in_loop参数调用
            break_stack.append('loop')
            try:
                self.print_func_exp(exp[TK_EXPR][1],
                                    x + 1,
                                    y + 1,
                                    in_loop=True,
                                    break_stack=break_stack)
            finally:
                break_stack.pop()

            self.print_prefix(node[TK_END], x)
            print('end%s' % (op))
            self.print_blank()
        elif (ttype == 'DONECASE'):
            # 获取 第一个节点
            node = exp[TK_EXPR][0]

            self.print_prefix(node[TK_START], x)
            tk_expr = node[TK_EXPR]

            if first_case:
                print(f'if ({tk_expr}) then (Y)')
            else:
                print(f'elseif ({tk_expr}) then (Y)')
                # print('elseif (%s) then (%s)' % (ext or '', node[TK_EXPR]))

            # 获取函数的节点
            self.print_func_exp(exp[TK_EXPR][1],
                                x + 1,
                                y + 1,
                                in_loop=in_loop,
                                break_stack=break_stack)
        elif (ttype == 'DONELABELCASE'):
            # 获取 第一个节点
            node = exp[TK_EXPR][0]
            label_case_list.append(node)
        elif (ttype == 'DONEDEFAULT'):
            # 获取 第一个节点
            node = exp[TK_EXPR][0]

            self.print_prefix(node[TK_START], x)
            print('else (%s)' % (node[TK_EXPR]))

            # 获取函数的节点(须传入 break_stack, 否则 default 里的 break 语义会丢)
            self.print_func_exp(exp[TK_EXPR][1],
                                x + 1,
                                y + 1,
                                in_loop=in_loop,
                                break_stack=break_stack)

        elif (ttype == 'DONEDO'):
            op = ttype[4:len(ttype)].lower()
            # 获取if的第一个节点
            node = exp[TK_EXPR][0]
            self.print_prefix(node[TK_START], x)
            print('repeat')

            # 获取函数的节点
            logging.debug('do in_loop')
            break_stack.append('loop')
            try:
                self.print_func_exp(exp[TK_EXPR][1],
                                    x + 1,
                                    y + 1,
                                    in_loop=True,
                                    break_stack=break_stack)
            finally:
                break_stack.pop()

            self.print_prefix(node[TK_END], x)
            print('repeat while (%s)' % (node[TK_EXPR]))
            self.print_blank()
        elif (ttype == 'DONEFOR'):
            op = ttype[4:len(ttype)].lower()
            # 获取if的第一个节点
            node = exp[TK_EXPR][0]

            self.print_prefix(node[TK_START], x)
            print(':%s;' % (node[TK_EXPR0].strip()))

            self.print_prefix(node[TK_START], x)
            print('while (%s) is (Y)' % (node[TK_EXPR]))

            # 获取函数的节点
            logging.debug('for in_loop')
            break_stack.append('loop')
            try:
                self.print_func_exp(exp[TK_EXPR][1],
                                    x + 1,
                                    y + 1,
                                    in_loop=True,
                                    break_stack=break_stack)
            finally:
                break_stack.pop()

            self.print_prefix(node[TK_END], x)
            print(':%s;' % (node[TK_EXPR2].strip()))
            self.print_prefix(node[TK_END], x)
            print('endwhile (N)')
            self.print_blank()
        elif (ttype == 'DONESWITCH'):
            op = ttype[4:len(ttype)].lower()
            # 获取 第一个节点
            node = exp[TK_EXPR][0]

            self.print_prefix(node[TK_START], x)
            print(':switch %s;' % (node[TK_EXPR]))
            cases = exp[TK_EXPR][1][TK_EXPR]
            # default 写在所有 case 的前面时也排到最后输出: PlantUML 的 else 必须放在所有 elseif 之后.
            # default 后面跟着的节点(它的 break 等)要一起挪过去
            if (cases and cases[0][TK_TYPE] == 'DONEDEFAULT'):
                cut = 1
                while (cut < len(cases) and cases[cut][TK_TYPE] != 'DONECASE'
                       and cases[cut][TK_TYPE] != 'DONEDEFAULT'):
                    cut += 1
                cases = cases[cut:] + cases[:cut]
            j = 0
            break_stack.append('switch')
            try:
                for idx, node2 in enumerate(cases):
                    # 遍历switch里面的分支判断
                    if (node2[TK_TYPE] == 'DONECASE'
                            or node2[TK_TYPE] == 'DONEDEFAULT'):
                        j += 1
                    self.print_func_exp(node2,
                                        x + j,
                                        y + 1,
                                        node[-1],
                                        first_case=True if (idx == 0) else False,
                                        in_loop=in_loop,
                                        break_stack=break_stack)
            finally:
                break_stack.pop()
            self.print_prefix(node[TK_END], x)
            print('endif ')

            self.print_blank()
        elif (ttype == 'NODE'):
            # 说明需要解析
            for node in exp[TK_EXPR]:
                self.print_func_exp(node,
                                    x,
                                    y,
                                    in_loop=in_loop,
                                    break_stack=break_stack)

        return ttype