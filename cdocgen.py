#!/usr/bin/env python3

import logging
import click

from app.cmarkdown import CMarddownDoc

# __version__     = "0.3.10.2020.4.25"  # 修复全局变量识别中首字母大写的bug
# __version__     = "0.3.11.2020.9.16"  # 增加STATIC容忍,修复参数成员变量误识别为输入gvar
# __version__     = "0.3.12.2022.3.25"  # 增加plantuml
# __version__     = "0.3.13.2023.3.26"  # plantuml增加break;
# __version__ = "0.4.0a"  # 支持python3
# __version__ = "0.4.0b"  # 使用click库，增加gui程序
# __version__ = "0.4.1.2023.11.13"  # 优化多重label case，解决bug1-5
__version__ = "0.4.1.2023.11.19"  # 优化命令行提示

main_version = __version__


def usage():
    usagestr = """
从C语言中的doxygen注释(/*- */)生成详细设计文件。支持自动绘制plantuml流程图，并生成函数说明表，支持全局变量说明。\n
By <kaikuo.zhuo@hotmail.com>, 2012-2015,2017,2022-2023 v%s

[FILELIST] 文件名说明:\n
    支持 *.c, ??.c 通配符，支持通配符组合，如: "1.c module\*.c"等
""" % main_version
    return usagestr


@click.command(help=usage())
@click.option('-o', '--output', default='auto_output.md', help='输出的md文件')
@click.option('--keyword', default='', help='关键字文件')
@click.option('--debug', is_flag=True, help='调试标志')
@click.option('--verbose', '-v', is_flag=True, help='详细输出')
@click.option('-e', '--embedded', is_flag=True, help='puml内容作为url嵌入到md文件中')
@click.option('--dump', is_flag=True, help='输出调试结果')
@click.argument(
    'filelist',
    nargs=-1,
)
def draw(output, keyword, debug, verbose, embedded, filelist, dump):
    amap = {'verbose': verbose, 'debug': debug}
    if verbose:
        logging.basicConfig(format='[%(levelname)s] %(message)s',
                            level=logging.DEBUG)

    if filelist:
        click.secho(f"+++ Program flags: {amap}", fg='green')
        click.secho(f'+++ Output file: {output}', fg='green')
        doc = CMarddownDoc(amap,
                           keyword_file=keyword,
                           output_fname=output,
                           embedded=embedded)
        doc.parse_files(filelist)
        if dump:
            doc.var_dump()
        doc.save(output)
    else:
        click.secho("未指定输入文件, 使用--help选项查看帮助.", fg="red")


if __name__ == "__main__":
    draw()
