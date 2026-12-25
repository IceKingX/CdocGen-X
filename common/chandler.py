#!/usr/bin/python
# -*- coding: utf-8 -*-
#
# -----------------------------------------------------------------------------
# chandler.py
#
#
# -----------------------------------------------------------------------------

from .debug import *

from .cglobal import *

class fbasic():
    """
     @class function basic to supply a base for 
    """

    def __init__(self):
        self.flags = {'depth': DEFAULT_DEPTH, 'filter': '', 'silent': 0}
        self.semi_line = 0
        self.cur_line = 0
        self.def_lines = []  # 用于存储预定义的line
        self.code_lines = {}  # 找不到有效注释时，通过code lines存储语句
        self.declare_lines = []
        self.global_var_map = {}
        self.fcall_map = {}  # 用于存储所调用的函数
        self.token_list = []  # token的堆栈
        self.gvarin_map = {}  # 输入的全局变量的map
        self.expr = ""
        self.gvarout_map = {}  # 输出的全局变量的map
        self.param_map = {}  # 参数的map
        self.comment_map = {}  # 注释
        self.type_map = {}
        self.var_map = {}
        self.log_map = {}
        self.compound_update(0, 0)

    def reset(self):
        # 清零
        self.fcall_map.clear()
        self.gvarin_map.clear()
        self.expr = ""
        self.gvarout_map.clear()
        self.param_map.clear()
        self.declare_lines.clear()
        self.log_map.clear()
        self.comment_map.clear()
        self.def_lines.clear()
        self.type_map.clear()
        self.var_map.clear()
        self.code_lines.clear()
        del self.token_list[:]
        self.semi_line = 0
        self.compound_update(0, 0)

    def reset_param(self, pstr):
        # 获取参数
        raw_param = pstr.split(')')[0].split('(')[-1].strip()
        if raw_param:
            raw_plist = raw_param.split(',')
            try:
                plist = [p.split()[-1] for p in raw_plist]
            except Exception as e:
                print((e, pstr, raw_plist))
                plist = []
        else:
            plist = []
        self.param_map.clear()
        # 如果已有的列表中包含某个参数，而该参数不在原型中，说明是之前的声明留下的，改为全局变量
        for k, v in list(self.gvarout_map.items()):
            if v == VTYPE_PARAM:
                if not k in plist:
                    self.gvarout_map[k] = VTYPE_GLOBAL
        pass

    # 初始化
    def init(self):
        del self.token_list[:]

    # 获取栈顶
    def top(self, offset=0):
        return self.token_list[-1 - offset]

    # raw push
    def rpush(self, token):
        self.token_list.append(token)

    # raw pop
    def rpop(self):
        return self.token_list.pop()

    # 系统解析函数
    def parse(self):
        pass

    # 压入相关操作，并根据类型进行解析
    def push(self, token):
        self.token_list.append(token)
        if ENABLE_GENERIC_DEBUG == 1: print(('push', self.len(), token))
        self.parse()

    # 针对token list的pop操作
    def pop(self):
        pass

    def len(self):
        return len(self.token_list)

    def trace(self):
        if ENABLE_GENERIC_DEBUG == 1: print(('tklist', self.token_list))

    def flag_set(self, index, value):
        self.flags[index] = value

    def flag_get(self, index):
        return self.flags.get(index, 0)

    def semil_update(self, line):
        self.semi_line = line

    def semil_get(self):
        return self.semi_line
    
    def compound_update(self, begin, end):
        self.compound_begin = begin
        self.compound_end = end

    def var_update(self, kw, value):
        self.var_map[kw] = value

    def var_get(self, kw, df=None):
        return self.var_map.get(kw, df)

    # 更新当前行
    def curl_get(self):
        return self.cur_line

    def curl_update(self, p):
        sl = getattr(p, 'slice', None)
        if sl is not None:
            for i in range(len(sl) - 1, 0, -1):
                ln = getattr(sl[i], 'lineno', 0)
                if ln != 0:
                    self.cur_line = ln
                    return
            return
        for i in range(len(p) - 1, 0, -1):
            ln = p.lineno(i)
            if ln != 0:
                self.cur_line = ln
                return

    def func_def_update(self, line, code):
        #print "declaration update ", line, code
        self.reset_param(code)
        # 附加{}的开始和结束位置
        self.def_lines.append([line, code, self.compound_begin, self.compound_end])

    def func_def_get(self, off=0):
        return self.def_lines[-1 - off][1]

    #
    def code_push(self, line, code):
        self.code_lines[line] = code

    def declare_push(self, line, code, comment=False):
        if comment: code.append(self.comment_map.get(line, ''))
        if len(self.declare_lines):
            if code[DECLARE_LINE] == self.declare_lines[-1][DECLARE_LINE]:
                self.declare_lines[-1][DECLARE_CODE] = code[DECLARE_CODE]
            else:
                self.declare_lines.append(code)
        else:
            self.declare_lines.append(code)
        # declare_parts = code[DECLARE_CODE].split(';')[0].split('=')

    def code_pop(self, start, end):
        ret = ""
        # 此时需要注意range是一个开区间
        for i in range(start, end + 1):
            if i in self.code_lines:
                ret += self.code_lines[i]
                ret += ';'
        return ret[0:-1]

    def code_trace(self):
        for elem in self.code_lines.keys():
            if ENABLE_GENERIC_DEBUG == 1:
                print('#L', elem, self.code_lines[elem])

    # 更新当前的序列
    def update(self, p, trim=0, sep=' ', skip=()):
        """
        @param p 需要进行合并的表达式列表
        @trim 尾部需要跳过的元素数量
        """
        if USELIST == 1:
            p[0] = []
            for i in range(1, len(p) - trim):
                if i not in skip:
                    p[0].append(p[i])
        else:
            updatestr(p, trim, sep, skip=skip)

        sl = getattr(p, 'slice', None)
        if sl is not None:
            sl[0].lineno = getattr(sl[1], 'lineno', 0)
        else:
            p.set_lineno(0, p.lineno(1))

        self.curl_update(p)
        #print("curline", get_curline())

    # 判定指定的分支中是否需要额外压入语句 （用于更新lineno的数值）
    def extra_get(self, p, si):
        # 短串(如 "y;" 或空语句 ";")不能直接取 [-2], 否则 IndexError
        s = p[si]
        if (ENABLE_YTOOL_DEBUG == 1):
            print('===ex get', s, self.semil_get())
        if (not s or len(s) < 2 or s[-2] != '}') and s.count(';') <= 1:
            return 1
        return 0

    def sextra_push(self, p, si, start=0, end=0):
        s = p[si]
        if (ENABLE_YTOOL_DEBUG == 1): print('===sex', s, self.semil_get())
        semi = self.semil_get()
        if (not s or len(s) < 2 or s[-2] != '}') and s.count(';') <= 1:
            elem = ['SINGLE', p.lineno(si), semi, s]
            if (start != 0):
                elem[1] = start
            if (end != 0):
                elem[2] = end
            if (elem[1] == 0):
                elem[1] = semi
            #print elem
            self.push(elem)
            return elem[2]
        return 0

    # 如果需要，将额外的元素事先压入
    # 通过判断元素的第一个字符是不是'{'如果是，说明已经作为{}压入，不管
    # 通过判断元素的最后一个有效字符是不是'}'如果是，说明已经作为{}压入，不进行额外处理
    #    如果不是，再判断是否是其他的复合语句，
    #        如果是（;数量>1），也不压入
    #        如果不是复合语句，将statement压入
    #
    def extra_push(self, p, si, start=0):
        s = p[si]
        if (ENABLE_YTOOL_DEBUG == 1): print('===ex', s, self.semil_get())
        if (not s or len(s) < 2 or s[-2] != '}') and s.count(';') <= 1:
            start, end = p.linespan(si)
            self.push(['SINGLE', p.lineno(si), end, s])
            return end
        return 0

    def gvarout_push(self, name, value=VTYPE_GLOBAL):
        # 输出变量的操作
        #print("===gvarout", name, value)
        try:
            if (value > self.gvarout_map[name]):
                self.gvarout_map[name] = value
        except Exception as e:
            self.gvarout_map[name] = value

    def var_dump(self):
        # 打印辅助变量
        print('--- declare_lines')
        for line in self.declare_lines:
            print(line)
        results = {
            "code": self.code_lines,
            "comment": self.comment_map,
            "type": self.type_map,
            "logs": self.log_map,
            "gvarin": self.gvarin_map,
        }
        for key, result in results.items():
            print('===', key)
            for k, v in result.items():
                print(k, v)

    def gvarin_push(self, name, value=VTYPE_GLOBAL):
        # 压入读入的变量
        if '.' in name:
            # self.expr += name.split('.')[0]+' '
            self.expr += name.replace('[]', '').split('.')[0] + ' '
        else:
            self.expr += name
        #self.gvarin_map[name] = line
        if ENABLE_GENERIC_DEBUG == 1:
            print(('=====gvin', name, value, self.expr))

    def param_push(self, name, value=VTYPE_PARAM):
        # 压入参数
        #print("===P", name)
        self.param_map[name] = value

    def fun_push(self, line, name):
        # 在yacc中压入函数调用，使用map存储，自动合并相同调用
        #self.fun_list.append([line, name])
        # end_line = self.top()
        # print(self.top())
        self.fcall_map[name] = [line, self.compound_begin, self.compound_end]
        # for k, v in self.log_map.items():
        #     if v[CLOG_FUNC] == '':
        #         if k > self.compound_begin and k < self.compound_end:
        #             v[CLOG_FUNC] = name
        #print 'function calling', line, name

    def log_push(self, name, line, param_code):
        if name in 'KGLOG EGLOG'.split() or name.endswith('LOG'):
            if ENABLE_GENERIC_DEBUG == 1:
                print('===log', name, self.var_get('sconst'), self.var_get('fn'), line, param_code)
            fmt_str = self.var_get('sconst')
            if '%' in fmt_str:
                fmt_kw = fmt_str.split()[0]
                params = param_code.replace(' ', '').split(',')[1:]
                self.log_map[line] = [fmt_kw, fmt_str, 
                                    self.comment_map.get(line, '').strip(), params, ""]

    def type_push(self, name, start, end, fulltype, code):
        # 压入类型描述
        self.type_map[name] = [start, end, fulltype, code]

    # 获取注释
    def get_comment(self, start):
        comment = ''
        cm = self.comment_map
        if (start in cm):
            comment = cm[start]
        elif (start - 1 in cm):
            comment = cm[start - 1]
        return comment

    # 获取函数的注释深度
    def get_comment_depth(self, start):
        import re
        comment = self.get_comment(start)

        if comment != '':
            width_str = re.search('@depth\s+\d+', comment)
            try:
                # 确定模式匹配之后，获取后面的数值
                depth = int(width_str.group(0).split()[1])
                return depth
            except:
                return DEFAULT_DEPTH
        return DEFAULT_DEPTH