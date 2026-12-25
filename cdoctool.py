#!/usr/bin/env python3

import logging
import click
import json
from pprint import pprint

from app.clogger import CLogger, write_file, get_glob_files, get_walk_files

__version__ = "0.1.0.2024.07"  # 优化命令行提示

main_version = __version__

def usage():
    usagestr = """
扫描源代码文件，辅助完成语法分析和相关工作\n
By <kaikuo.zhuo@hotmail.com>, 2024 v%s

[FILELIST] 文件名说明:\n
    支持 *.c, ??.c 通配符，支持通配符组合，如: "1.c module\*.c"等
""" % main_version
    return usagestr

@click.group(help=usage())
def cli():
    pass


@cli.command(help='扫描具体的文件列表，支持通配符')
@click.option('-k', '--keyword', default='', help='关键字文件')
@click.option('--debug', is_flag=True, help='调试标志')
@click.option('-v', '--verbose', is_flag=True, help='详细输出')
@click.option('-o', '--outlog', default='', help='日志文件信息输出')
@click.option('-O', '--outinfo', default='', help='过程文件信息输出')
@click.option('-r', '--ref', default='', help='参考文件')
@click.option('-d', '--dump', is_flag=True, help='输出调试结果')
@click.option('-i', '--interx', is_flag=True, help='交互模式')
@click.argument(
    'filelist',
    nargs=-1,
)
def scan(keyword, debug, verbose, outlog, outinfo, ref, filelist, dump, interx):
    if verbose:
        logging.basicConfig(format='[%(levelname)s] %(message)s', level=logging.DEBUG)

    doc = CLogger({'verbose': verbose, 'debug': debug},
                  keyword_file=keyword,)

    if filelist:
        ref_json = doc.load_json(ref)
        logdata, projectdata = doc.parse_loginfo_from_files(get_glob_files(filelist), dump=dump, init=ref_json)
        if outinfo:
            click.secho(f"输出解析过程到 {outinfo}", fg="green")
            write_file(outinfo, json.dumps(projectdata, indent=4, ensure_ascii=False))
        if outlog:
            click.secho(f"输出log解析文件到 {outlog}", fg="green")
            write_file(outlog, json.dumps(logdata, indent=4, ensure_ascii=False))
        if interx:
            doc.parse_log_loop(logdata, {})
    else:
        click.secho('请指定扫描文件', fg='red')

@cli.command(help='扫描目录列表, 获取.c和.h文件，先扫描所有的.h文件，再扫描所有的.c文件')
@click.option('-k', '--keyword', default='', help='关键字文件')
@click.option('--debug', is_flag=True, help='调试标志')
@click.option('-v', '--verbose', is_flag=True, help='详细输出')
@click.option('--header', is_flag=True, help='只扫描头文件，并输出过程文件')
@click.option('--ref', default='', help='不扫描头文件，指定过程文件为ref, 只扫描源文件')
@click.option('-o', '--outlog', default='project.json', help='日志文件信息输出')
@click.option('-O', '--outinfo', default='header.json', help='过程文件信息输出')
@click.option('-r', '--ref', default='', help='第二阶段的指定参考文件')
@click.option('-d', '--dump', is_flag=True, help='输出调试结果')
@click.option('--excludefiles', default='', help='排除的文件，以;分隔')
@click.argument('dirlist', nargs=-1)
def dscan(keyword, debug, verbose, header, outlog, outinfo, ref, dirlist, dump, excludefiles):
    if verbose: 
        logging.basicConfig(format='[%(levelname)s] %(message)s', level=logging.DEBUG)

    doc = CLogger({'verbose': verbose, 'debug': debug},
                  keyword_file=keyword)

    if len(dirlist)>0:
        # 分两步扫描，第一步扫描头文件，第二步扫描源文件
        walk_map = get_walk_files(dirlist, excludes=['.git', 'test'], excludefiles=excludefiles.split(';'))
        if ref == '':   # 第一步
            _, projectdata = doc.parse_loginfo_from_files(walk_map['.h'], dump=dump)
            if outinfo:
                click.secho(f"输出解析过程到 {outinfo}", fg="green")
                write_file(outinfo, json.dumps(projectdata, indent=4, ensure_ascii=False))
        if not header:  # 第二步
            if ref:  # 如果指定了ref，跳过第一步，直接进入第二步
                projectdata = doc.load_json(ref)
            logdata, _ = doc.parse_loginfo_from_files(walk_map['.c'], dump=dump, init=projectdata)
            if outlog:
                click.secho(f"输出log解析文件到 {outlog}", fg="green")
                write_file(outlog, json.dumps(logdata, indent=4, ensure_ascii=False))
    else:
        click.secho('请指定扫描目录', fg='red')

@cli.command(help='使用项目json文件和类型yaml文件解析日志')
@click.option('-r', '--ref', type=click.Path(exists=True), help='日志信息json文件')
@click.option('-t', '--typefile', type=click.Path(exists=True), help="类型说明yaml文件")
def parse(ref, typefile):
    if ref:
        CLogger.parse_log_loop(CLogger.load_json(ref), CLogger.parse_type_info(typefile))
    else:
        click.secho('请指定日志信息json文件', fg='red')

if __name__ == "__main__":
    cli()
