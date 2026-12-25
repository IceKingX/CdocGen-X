from io import BytesIO
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from pywebio.input import file_upload
from pywebio.output import *
from pywebio.pin import *
from pywebio.session import download, local
from pywebio import start_server

CUISEP = '@'
NS0 = 'main'
NSITEMS = ('ui', 'layout')


#################################################
#
#   通用基础类，提供图元构建和基础IO
#
#################################################
class CUIMetaF(object):

    def reset_ns(self):
        self.ns_list = []
        self.ns_items = {}
        self.create_ns()

    def create_ns(self, ns=NS0):
        if ns not in self.ns_items:
            self.ns_list.append(ns)
            self.ns_items[ns] = {}
            for n in NSITEMS:
                self.ns_items[ns][n] = {}

    def add_nsui_kv(self, ns, k, v):
        """将元素增加到ns的ui空间中
        
        Arguments:
            ns {str} -- 命名空间
            k {str} -- 索引
            v {object} -- 数据
        """
        if k in self.ns_items[ns]['ui']: logging.warning("duplicated id %s", k)
        self.ns_items[ns]['ui'][k] = v

    def make_uimeta_default(self, etypeo, etype, ename, evalue, etip, ns):
        return put_text('error')

    def make_uimeta(self, etypeo, etype, ename, evalue, etip, ns):
        ename = ename if ns == NS0 else f"{ns}_{ename}"  # 如果ns不等于main，需要叠加
        hdl = getattr(self, 'make_uimeta_' + etype, self.make_uimeta_default)
        ret = hdl(etypeo, etype, ename, evalue, etip, ns)
        return ret

    def get_uielem(self, text):
        """获取UI图元内容
        
        Arguments:
            text {[str]} -- [description]
        
        Returns:
            [list] -- [etypeo, ename, evalue, etip, etype]
        """
        ets = text.split(CUISEP)
        ets.extend(['', '', '', '', ''])
        ets[5] = ets[1].upper()
        assert (ets[2])
        return ets[1:6]

    def make_uielem_from_text(self, text, ns=NS0):
        """
         @brief 从已知的描述中创建UI元素
         @param text 描述文本，用@分隔的内容，格式如上
        """
        if text.startswith(CUISEP):
            etypeo, ename, evalue, etip, etype = self.get_uielem(text)
            ret = self.make_uimeta(etypeo, etype, ename, evalue, etip, ns)
        else:
            ret = put_text(text)
        return ret

    def get_handler(self, ename, ns, prefix='valueE'):
        """内部函数 获取指定名称的句柄
        
        Arguments:
            ename {[type]} -- [description]
            ns {[type]} -- [description]
        
        Keyword Arguments:
            prefix {str} -- [description] (default: {'valueE'})
        
        Returns:
            [type] -- [description]
        """
        handler_name = '%s_%s' % (
            prefix, ename) if ns == NS0 else '%s_%s_%s' % (prefix, ns, ename)
        return getattr(self, handler_name)

    def default_btnE(self):
        """默认的句柄，该函数可被重载
        """
        # sender = self.sender()
        self.btnED_default('default')

    def btnED_default(self, name):
        print('default elem "%s" pressed!' % name)

    def get_etext(self, ename, ns=NS0):
        name = ename if ns == NS0 else f"{ns}_{ename}"  # 如果ns不等于main，需要叠加
        ret = pin[name]
        if isinstance(ret, list) and len(ret) > 0:
            return ret[0]
        else:
            return ret

    def set_etext(self, ename, value, ns=NS0):
        name = ename if ns == NS0 else f"{ns}_{ename}"  # 如果ns不等于main，需要叠加
        pin_update(name, value=value)

    def set_etable_head(self, name, headers, ns=NS0, horizon=True):
        pass

    def set_etable(self, name, text_list, ns=NS0):
        self.set_etext(name, text_list, ns)
        # put_table(text_list)

    def get_etable(self, name, ns=NS0):
        return self.get_etext(name, ns)

    def get_text_map(self, ns=NS0, toint=False, exclude='_'):
        """获取所有的文件的文本，返回一个dict或json
        
        Keyword Arguments:
            ns {str} -- 命名空间 (default: {NS0})
            toint {bool} -- 是否转int (default: {False})
        
        Returns:
            dict -- [description]
        """
        ret = {}
        for key in self.ns_items[ns]['ui']:
            if ns != NS0: key = key[len(ns) + 1:]  # 跳过ns信息
            if exclude and key.startswith(exclude):  # 如果以_开头，跳过
                continue
            if toint:
                ret[key] = self.get_eint(key, ns)
            else:
                ret[key] = self.get_etext(key, ns)
        return ret

    def set_text_map(self, m, ns=NS0):
        """批量设置图元
        
        Arguments:
            m {dict} -- 图元文件
        
        Keyword Arguments:
            ns {[type]} -- [description] (default: {NS0})
        """
        for k, v in m.items():
            self.set_etext(k, str(v), ns)


class CUIMeta(CUIMetaF):

    def make_uimeta_M(self, etypeo, etype, ename, evalue, etip, ns):
        evalue = evalue or ename
        return put_markdown(evalue)

    def make_uimeta_E(self, etypeo, etype, ename, evalue, etip, ns):
        # 对于输入
        if etype == 'E':
            ret = put_input(ename, value=evalue, label=etip)
        elif etype == 'T':
            rows = int(etip) if etip else 10
            ret = put_textarea(ename, value=evalue, label=etip, rows=rows)
        elif etype == 'CODE':
            ret = put_code(ename, value=evalue, label=etip)
        elif etype == 'P':
            pass
        self.add_nsui_kv(ns, ename, ret)
        return ret

    def make_uimeta_CMB(self, etypeo, etype, ename, evalue, etip, ns):
        # 组合框
        # ret = QComboBox()
        if evalue:
            items = evalue.split('|')
            value = items[0]
            if etip and etip.isdigit():  # 如果是数字，变为索引
                idx = int(etip)
                value = items[idx]
            ret = put_select(ename, items, value=value)
            self.add_nsui_kv(ns, ename, ret)
            return ret

    def make_uimeta_C(self, etypeo, etype, ename, evalue, etip, ns):
        # Checkbox
        if evalue == '':
            evalue = ename
        ret = put_checkbox(ename, [[evalue, '1']], value=[etip], label='-')
        self.add_nsui_kv(ns, ename, ret)
        return ret

    def register_btn(self, text, func, tip=''):
        """生成并注册按钮
        
        Arguments:
            text {[type]} -- [按钮文本]
            func {[type]} -- [按钮响应函数]
        
        Keyword Arguments:
            tip {str} -- [提示文本] (default: {''})
        
        Returns:
            [QPushButton] -- [按钮]
        """
        btn = put_button(text, func)
        return btn

    def make_uimeta_T(self, etypeo, etype, ename, evalue, etip, ns):
        return self.make_uimeta_E(etypeo, etype, ename, evalue, etip, ns)

    def make_uimeta_B(self, etypeo, etype, ename, evalue, etip, ns):
        # button 使用 evalue作为event的关键字
        if evalue == '':
            evalue = ename
        # 如果是主界面，使用默认名称，否则需要添加ns
        handler_name = 'btnE_' + ename
        ecb = getattr(self, handler_name, self.default_btnE)
        ret = self.register_btn(evalue, ecb, etip)
        return ret

    def make_uimeta_TABLE(self, etypeo, etype, ename, evalue, etip, ns):
        return self.make_uimeta_E(etypeo, 'T', ename, evalue, etip, ns)

    def make_uimeta_BAR(self, etypeo, etype, ename, evalue, etip, ns):
        ret = put_progressbar(ename, value=0, label=etip)
        self.add_nsui_kv(ns, ename, ret)
        return ret

    def make_uimeta_SCOPE(self, etypeo, etype, ename, evalue, etip, ns):
        return put_scope(ename)

    def make_uimeta_U(self, etypeo, etype, ename, evalue, etip, ns):
        return self.make_uimeta_SCOPE(etypeo, etype, ename, evalue, etip, ns)


#################################################
#
#   通用布局类
#
#################################################
class CUIElem(CUIMeta):

    def make_table_cell(self, tdata, thead=None):
        ret = []
        if thead:
            ret.append(thead)
        for i, row in enumerate(tdata):
            ret.append([
                put_input(f'cell_{i}_{j}', value=v) for j, v in enumerate(row)
            ])
        self.last_table['size'] = [len(ret), len(ret[0])]
        return ret

    def _save_table(self):
        x, y = self.last_table['size']
        ret = []
        for i in range(x):
            ret.append([pin[f'cell_{i}_{j}'] for j in range(y)])
        self.last_table['data'] = ret
        close_popup()

    def popup_dialog(self, title, *texts):
        with popup(title):
            for t in texts:
                put_text(t)

    def edit_table(self, tdata, thead=None):
        with popup('编辑表格'):
            self.last_table = {}
            put_scrollable(put_table(self.make_table_cell(tdata, thead)),
                           height=400,
                           keep_bottom=True)
            put_button('更新', self._save_table)

    def split_none(self, w):
        """
            @brief 将以none为分解的list，变为二维分组的list，通用
            @param w 原始输入
        """
        allw = []  # 所有的widget
        r = []
        for i in w:
            if i is None:
                if r:
                    allw.append(r[0:-1])  # 表示一行的结束，添加并新建一个list
                    r = []
            else:
                r.append(i)
                r.append(None)  # 用于增加间隔
        if len(r) > 0:  # 如果r是一个有效的list，说明是没有以None结尾的widget列表
            allw.append(r[0:-1])
        return allw

    def make_mix_layout(self, allw=None):
        allw = allw or self.ui
        assert (len(allw) > 0)
        maxw = 0
        # 统计最大的宽度
        for row in allw:
            maxw = max(len(row), maxw)
        for row in allw:
            if len(row) < maxw:
                row[-1] = span(row[-1], col=maxw - len(row) + 1, row=1)
        mainLO = put_grid(allw)
        # # 遍历allw, 并针对每行返回hlayout
        # subl = [put_row(row) for row in allw]

        # # 原本区分一行和多行，现在统一按照VBox作为顶层layout
        # mainLO = put_column(subl)
        return mainLO

    def create_layout_from_desclist(self, uidesc, ns=NS0):
        """
        @brief 将ui的元素加载到合适的layout中，允许@G, @TAW采用组合方式
        @param tlist 
        @return 返回一个混合布局的layout列表
        """
        nret = []
        tabw = None
        last_e = ''
        for e in uidesc:
            if isinstance(e, str):
                nret.append(self.make_uielem_from_text(e, ns))
            elif isinstance(e, dict):  # 直接采用dict方式
                for k, v in e.items():
                    etypeo, ename, evalue, etip, etype = self.get_uielem(k)
                    if etype == 'G':
                        l = self.create_layout_from_desclist(v, ns)  # 返回grid布局
                        grp = put_collapse(ename,
                                           self.make_mix_layout(l),
                                           open=True)
                        nret.append(grp)
                    elif etype == 'TABW':
                        if tabw is None:  # 如果是None，说明是第一次添加tabw
                            tabw = []
                        self.create_ns(ename)
                        w = self.create_layout_from_desclist(v, ename)
                        tabw.append({
                            'title': evalue,
                            'content': self.make_mix_layout(w)
                        })
                if tabw:
                    nret.append(put_tabs(tabw))
                    tabw = []
            else:
                nret.append(e)
        if nret:
            lo = self.split_none(nret)
            return lo

    def update_statusbar(self, text):
        toast(text)


#################################################
#
#   主要设计类
#
#################################################
class CUIWindow(CUIElem):

    def __init__(self, uidesc):
        self.reset_ns()
        self.ui = self.create_layout_from_desclist(uidesc)
        self.uploads = {}
        self.multi_uploads = {}
        self.last_table = {}

    def load_file(self, label, accept, placeholder, etip='', multiple=False):
        ret = file_upload(label,
                          accept,
                          placeholder=placeholder,
                          multiple=multiple,
                          help_text=etip)
        self.uploads[label] = ret['content']
        return ret['content']

    def load_files(self, label, accept, placeholder, etip=''):
        ret = file_upload(label,
                          accept,
                          placeholder=placeholder,
                          multiple=True,
                          help_text=etip)
        for item in ret:
            self.multi_uploads[item['filename']] = item['content']

    def download_file(self, fn, content, ascii=True):
        if ascii:
            return download(fn, content.encode('utf-8'))
        else:
            return download(fn, content)

    def download_df(self, df, fn: str):
        try:
            bio = BytesIO()
            writer = pd.ExcelWriter(bio)
            df.to_excel(writer, index=False)
            writer.save()
            bio.seek(0)
            self.download_file(fn, bio.read(), False)
        except Exception as e:
            self.update_statusbar('Export Warning ' + str(e))

    def put_table(self, tdata, tcol=[]):
        # put_table(*argv, **kw)
        if tcol:
            put_row([put_table(tcol), put_table(tdata)])
        else:
            put_table(tdata)

    def put_html(self, *argv, **kw):
        put_html(*argv, **kw)

    def set_scope_image(self, ns, scope, *argv, **kw):
        if ns != NS0: scope = f"{ns}_{scope}"
        with use_scope(scope, True):
            put_image(*argv, **kw)

    def put_image(self, *argv, **kw):
        put_image(*argv, **kw)

    def get_scope(self, scope, ns, *argv, **kw):
        if ns != NS0: scope = f"{ns}_{scope}"
        return use_scope(scope, *argv, **kw)

    def get_df_plotly(self, df, *argv, **kw):
        """ x="year", y="lifeExp", title="xxx" """
        fig = px.line(df, *argv, **kw)
        html = fig.to_html(include_plotlyjs=True, full_html=True)
        return html

    def get_df_multi_plotly(self, df, x: str, y: list, *argv, **kw):
        """ x="year", y="lifeExp", title="xxx" """
        curves = [go.Scatter(x=df[x], y=df[col], name=col) for col in y]
        fig = go.Figure(curves, *argv)
        fig.update_layout(**kw)
        html = fig.to_html(include_plotlyjs=True, full_html=True)
        return html

    def get_df_matplot(self, df, *argv, **kw):
        from matplotlib.figure import Figure
        fig = Figure()
        ax = fig.subplots()
        df.plot(*argv, ax=ax, **kw)
        bio = BytesIO()
        fig.savefig(bio)
        bio.seek(0)
        return bio.read()


import platform


def mkmain(cls, uidesc, **kw):

    def app_():
        obj = cls(uidesc)
        return obj.make_mix_layout()

    if platform.system() == 'Linux':
        start_server(app_, cdn=False, **kw)
    else:
        start_server(app_, cdn=False, auto_open_webbrowser=True, **kw)
