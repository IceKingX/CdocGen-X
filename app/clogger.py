import click
import json
import yaml
import copy
from pprint import pprint

from common.cglobal import *

from .cmarkdown import CMarddownDoc, open_file, write_file

class CLogger(CMarddownDoc):

    def parse_types(self, fn, type_map, comment_map, code_lines):
        """ 解析所有类型信息 """
        if self.flag_get('verbose'): print(f'=== parse types of {fn}')
        ret = {}
        for k, v in type_map.items():
            item = {}
            begin, end = v[TYPE_BEGIN], v[TYPE_END]
            for line, code in code_lines.items():
                if line >= begin and line < end:
                    code_parts = code.split()
                    comment = comment_map.get(line, '')
                    main_comment = comment.split('`')[0].strip()
                    ltype = ''
                    for elem in code_parts[0:-1]:
                        if elem.endswith('_t'): # 说明是一个类型
                            ltype = elem
                            break
                    # 使用反引号声明类型
                    if '`' in comment:
                        item[code_parts[-2]] = {"code": code, "comment": main_comment, "line": line, "ltype": ltype,
                                                "type":  comment.split('`')[1].strip()}
                    else:
                        item[code_parts[-2]] = {"code": code, "comment": comment, "line": line, "ltype": ltype}
                    ret[k] = item
        return ret
    
    def get_log_params(self, line):
        # 从fmt中获取参数，查找在()之间的内容，并跳过fmt字符串
        text = self.code_lines.get(line, "")
        begin = text.find('(')
        end = text.rfind(')')
        return text[begin+1: end].replace(' ', '').split(',')[1:]

    def update_log_func(self, allret, fn):
        " 更新日志中的目标函数 "
        for func_def in self.def_lines:
            line, proto, body_begin, body_end = func_def
            name = proto.split('(')[0].split()[-1]
            # 截取
            codes = []
            idxs = []
            for i, item in enumerate(self.declare_lines):
                tline = item[DECLARE_LINE]
                if tline < line:
                    continue
                if tline > body_end:
                    break
                codes.append(item)
                idxs.append(i)
            # 删除已经加入到函数中的实例
            idxs.reverse()
            for i in idxs:
                del self.declare_lines[i]
            allret['func'][fn][name] = [line, body_end, proto, codes]
            # 更新日志中的目标函数
            for k, v in self.log_map.items():
                if v[CLOG_FUNC] == '' and k <= body_end and k >= line:
                    v[CLOG_FUNC] = name

    def parse_lvalue_ltype_rvalue(self, code, update_rvalue=True):
        # 输入格式: code
        # 输出格式: var, 声明类型, rvalues
        if '=' in code:
            parts = code.split('=')
        else:
            parts = code.split(';')
        main_parts = parts[0].split()
        lvalue = main_parts[-1]
        ltype = main_parts[0]
        for elem in main_parts[1:-1]:
            if elem.endswith('_t'): # 说明是一个类型
                ltype = elem
                break
        rvalue = []
        if update_rvalue and len(parts) > 1:
            for elem in parts[1].split():
                if elem[0].isalpha():
                    rvalue.append(elem)
            
        return lvalue, ltype, rvalue
    
    def infer_struct_var_type(self, parts, vmap, tmap):
        # parts的格式是所有的结构体
        itype = vmap[parts[0]][VM_TYPE]
        root = tmap.get(itype, {})  # 获取根成员
        # obj = tmap.get(itype, {}).get(parts[1], {})
        for p in parts[1:]:
            obj = root.get(p, {})
            root = tmap.get(obj.get('ltype', 'uint16_t'), {})
        # print('+', parts, obj)
        return obj.get('type', ''), obj.get('comment', '')        

    def get_id_type(self, id, var_map, gvar_map, type_map):
        ## 目前只支持两层id
        # var_map的格式是 {id: [comment, ltype, rvalue]}
        # type_map的格式是 {/}
        if '.' in id:
            parts = id.split('.')
            # assert(len(parts) <= 2)
            if parts[0] in var_map:
                return self.infer_struct_var_type(parts, var_map, type_map)
            elif parts[0] in gvar_map:
                return self.infer_struct_var_type(parts, gvar_map, type_map)
            else:
                return '', ''
        else:
            if id in var_map:
                return var_map[id][VM_TYPE_COMMENT], var_map[id][VM_COMMENT]   # 最后一个
            else:
                return '', ''
    
    def build_type_map(self, func_declares, typedata):
        # 根据语句列表，构建类型map，lvalue as key, 【】
        # key-map variable as key, []；采用
        # 注释类型和rvalue作为信息
        midret = []
        final = {}
        # 第一步，汇总变量声明
        for line in func_declares:
            comments, comment_types = self.get_comment_types(line[DECLARE_COMMENT])
            if ',' in line[DECLARE_CODE]:
                for i, sub_line in enumerate(line[DECLARE_CODE].split(',')):
                    if i < len(comment_types):
                        midret.append([sub_line, comment_types[i], comments[i]])
                    else:
                        midret.append([sub_line, '', ''])
            else:
                midret.append([line[DECLARE_CODE], comment_types[0], comments[0]])
        # print('===')
        # pprint(midret)
        # 第二步，根据注释，或复合type推导类型
        for line, type_comment, comment in midret:
            lvalue, ltype, rvalue = self.parse_lvalue_ltype_rvalue(line)
            if lvalue == ')':
                continue
            # print('---', lvalue, ltype, rvalue, comment)
            # 注释是第一优先级
            if type_comment:
                final[lvalue] = [type_comment, ltype, [], comment]
            elif ltype in typedata: # 说明是自定义结构体
                final[lvalue] = ['', ltype, rvalue, comment]
            else:
                final[lvalue] = ['', ltype, rvalue, comment]
        # print('===')
        # pprint(final)
        # 第三步，根据rvalues推导类型
        for k, v in final.items():
            if len(v[2]):
                for rv in v[2]:
                    tmp, comment = self.get_id_type(rv, final, {}, typedata)
                    if tmp:
                        final[k][VM_TYPE_COMMENT] = tmp
                        final[k][VM_COMMENT] = comment
        # print('===')
        # pprint(final)
        return final

    def update_log_info(self, logdata):
        # 类型推断的优先级； LOG行注释>局部变量注释>类型注释>变量类型推断
        # 原则上不做全局变量的类型推断，只做入参和局部变量推断
        # 构建全局变量的类型信息map
        gvar_type_map = {}  # 全局变量的类型说明表
        for fn, ditem in logdata['gvar'].items():
            ret = self.build_type_map(ditem, logdata['type'])
            gvar_type_map.update(ret)
        # print("~~~", gvar_type_map)
        # 遍历每个函数，更新函数级信息
        ret = {}
        for fn, logitem in logdata['log'].items():
            func_type_map = {}
            for line, logelem in logitem.items():
                kw, fmt, comment, params, func= logelem
                # 从注释中解析描述注释和类型注释
                param_comments, param_types = self.get_comment_types(comment)
                # 将描述注释和类型注释的长度和params对齐
                param_comments.extend(['']*(len(params)-len(param_comments)))
                param_types.extend(['']*(len(params)-len(param_types)))
                # 构建函数级的类型map
                if func not in func_type_map:
                    func_type_map[func] = self.build_type_map(logdata['func'][fn].get(func)[FUNC_DECLARE], logdata['type'])
                # print("update_log_info", func_type_map[func])
                # 遍历日志的参数的类型类型和描述注释，任何一个为空，则进行更新
                for i, rtype in enumerate(param_types):
                    rtype = rtype.strip()
                    rcomment = param_comments[i].strip()
                    # 类型为空，需要推断
                    if rtype == '' or rcomment == '' :
                        # 在函数入参、局部变量和全局变量中寻找 类型注释 和 描述注释
                        ttype, tcomment = self.get_id_type(params[i], func_type_map[func], gvar_type_map, logdata['type'])
                        if rtype == '':
                            param_types[i] = ttype
                        if rcomment == '':
                            param_comments[i] = tcomment

                # print("param_types", param_types)
                ret[kw] = [fmt, params, param_comments, param_types, comment, fn, line]
        return ret

    @classmethod
    def get_comment_types(self, comment):
        parts = comment.split('`')
        if '`' in comment:
            return parts[0].split(';'), parts[1].split(';')
        else:
            return parts[0].split(';'), ['']
        
    @classmethod
    def load_json(self, json_file):
        return json.load(open(json_file, encoding='utf-8')) if json_file else {}

    def parse_loginfo_from_files(self, files, dump=False, init={}):
        if init:
            allret = init
        else:
            allret = {
                'type': {},
                'log': {},
                'func': {},
                'gvar': {},
            }
        self.var_update('cmd_type', "TOOL")
        # 遍历解析所有文件
        for fn in files:
            self.var_update('fn', fn)
            self.parse_file(fn)
            ret = self.parse_types(fn, self.type_map, self.comment_map, self.code_lines)
            allret['type'].update(ret)
            allret['func'][fn] = {}
            self.update_log_func(allret, fn)
            allret['log'][fn] = copy.copy(self.log_map)
            allret['gvar'][fn] = copy.copy(self.declare_lines)
            # for elem in self.declare_lines:
            #     if not elem[DECLARE_CODE].endswith(')'):
            #         allret['func'][fn][elem[DECLARE_CODE]] = elem
            if dump:
                self.var_dump()
            self.doc_reset()
            self.reset()
        log_parser_data = self.update_log_info(allret)
        # pprint(log_parser_data)
        return log_parser_data, allret

    @classmethod        
    def parse_fmt(cls, fmt, v):
        fmt = fmt.lower()
        if fmt == '%x':
            return int(v, 16)
        elif fmt == '%s':
            return v
        elif fmt == '%f':
            return float(v)
        else:
            return int(v)
    
    @classmethod        
    def parse_type_info(self, typefile):
        " 解析类型信息 "
        if typefile:
            type_list = yaml.load(open_file(typefile), Loader=yaml.SafeLoader)
        else:
            type_list = []
        ret = {}
        for e in type_list:
            name = e['name'] if ':' in e['name'] else e['name']+':latest'   # 默认类型，添加latest标签
            ret[name] = e
        return ret

    @classmethod    
    def parse_type(self, value, vtype, typeinfo):
        " 解析类型 "
        name = vtype if ':' in vtype else vtype+':latest'
        obj = typeinfo.get(name, {'type': 'unknown'})
        ptype = obj['type']
        # print("++", name, value, vtype, ptype)
        if isinstance(value, int):
            if ptype == 'enum':
                return obj['values'].get(value, value)
            elif ptype == 'bitmap':
                ret = []
                for k, v in obj['values'].items():
                    if value & k:
                        ret.append(v)
                return ' '.join(ret)
            elif ptype == 'iomap':
                ret = []
                for k, v in obj['values'].items():
                    if value & k:
                        ret.append(f"{v}[1]")
                    else:
                        ret.append(f"{v}[0]")
                return ' '.join(ret)
            else:
                return value
        else:
            return value

    @classmethod
    def parse_log_loop(self, parser, type_info):
        " 解析日志的循环 "
        value = click.prompt('Please enter log')
        parts = value.split()
        while value != 'quit':
            print('[回复]', end='')
            if value == 'help':
                print('特殊命令为help, info [keyword], type [type]')
                print(f'支持类型:{list(type_info.keys())} \n支持日志关键字:{list(parser.keys())}')
            elif parts[0] == 'info':
                if len(parts) == 1:
                    click.secho('未输入查询关键字', fg='yellow')
                else:
                    pprint(parser.get(parts[1], {}))
            elif parts[0] == 'type':
                if len(parts) == 1:
                    click.secho('未输入查询关键字', fg='yellow')
                else:
                    vtype = parts[1]
                    name = vtype if ':' in vtype else vtype+':latest'
                    pprint(type_info.get(name, {}))
            else:
                if parts[0] in parser:
                    p = parser[parts[0]]
                    print(p[FLOG_TIP], p[FLOG_FMT])
                    fmt_parts = p[FLOG_FMT].split()
                    if len(parts) == len(fmt_parts):
                        idx = 0
                        for i, id in enumerate(p[FLOG_ID]):
                            # 需要跳过非%开始的fmt字符串
                            if fmt_parts[i+1].startswith('%'):
                                idx = idx+1
                            value = self.parse_fmt(fmt_parts[idx], parts[idx])
                            print(f"{i} {id}[{p[FLOG_COMMENT][i]}]: ", 
                                self.parse_type(value, p[FLOG_TYPE][i], type_info))
            value = click.prompt('\nPlease enter log: ')
            parts = value.split()