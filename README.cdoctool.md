# 概述

cdoctool是一个可扩展的程序辅助助手，目前支持从注释中启动提取log信息，并形成log解析信息。

# 主要功能

自动扫描代码，解析代码中的结构体类型及其对应的注释信息，如果注释信息中包含使用反引号`包围的字符串时，将其识别为自定义类型。

相关约定：

1. 类型名称，参考docker的命名原则，ns/topic.subtopic:ver
2. 注释风格和cdocgen保持一致
3. 以LOG大写字符串结尾的函数调用会被视为日志语句
4. 日志解析信息包括：关键字、基本注释、格式化字符串、入参、入参注释、入参类型
   a. 格式化字符串的第一个word会被作为本日志的关键字，如 KGLOG("cmd_push %d %d %d", ...)中，cmd_push将作为日志解析关键字，"cmd_push %d %d %d"将被视为格式化字符串
5. 日志类型信息主要包括name，type，values，type主要支持枚举enum，位图bitmap，IO信息iomap三类，其中：
   a. 枚举值使用

基本用法：

```bash
Usage: cdoctool.py logger [OPTIONS] [FILELIST]...

  扫描源代码文件，辅助完成语法分析和相关工作

  By <kaikuo.zhuo@hotmail.com>, 2012-2015,2017,2022-2023 v0.1.0.2024.07

  [FILELIST] 文件名说明:

      支持 *.c, ??.c 通配符，支持通配符组合，如: "1.c module\*.c"等

Options:
  -o, --outlog TEXT    日志文件信息输出
  --outinfo TEXT       过程文件信息输出
  -r, --refinfo TEXT   过程文件信息输出
  --keyword TEXT       关键字文件
  --debug              调试标志
  -v, --verbose        详细输出
  --dump               输出调试结果
  -t, --typefile PATH  类型说明yaml文件
  -i, --interx         交互模式
  --help               Show this message and exit.
```

需求列表：

- 结构体扫描，含成员变量和类型标注
- 日志扫描，扫描
- 函数原型扫描
- 类型申明扫描
- 注释扫描
- 类型标注和推理
- 日志原型对比和格式化字符串版本管理
- 枚举值、bitmap、iomap对比


# 使用帮助

## 解析单个文件并生成log结构体

```bash
python cdoctool.py scan txt/struct.c -o project.json
```

生成的文件格式如下，其中key为LOG中format字符串的第一个子字符串，该字符串表示唯一的日志标识：

```json
{
    "kw1": [
        "kw1 %x %d %d %d %d", // 格式化字符串
        [   // 代码入参
            "temp",
            "tmode",
            "item.prop",
            "t.it.offset",
            "user_func_1(CDOC_CONST)"
        ],
        [   // 入参对应的注释
            "编号 ",
            "模式",
            "属性",
            "偏移量cm",
            ""
        ],
        [   // 入参对应注释中，使用``来标记的自定义类型
            "byd/rts.track",
            "byd/rts.vobc.mode",
            "byd/rts.track:0.1",
            "",
            ""
        ],
        "特殊说明",  // 本日志代码的总注释
        "txt/struct.c", // 本日志对应的文本
        31  // 本日志对应文本的行数
    ]
}
```

## 扫描多个文件

系统将先扫描.h文件，再扫描.c文件

```bash
python cdoctool.py scan txt/*.h txt/*.c -o project.json
```

## 引入自定义类型文件，并使用交互文本解析日志

```bash
> python cdoctool.py parse -r project.json -t txt/struct_type.yaml -i

Please enter log: help
[回复]特殊命令为help, info [keyword], type [type]
支持类型:['byd/rts.vobc.mode:latest', 'byd/rts.track:0.1', 'byd/ab01.sig.io:latest']
支持日志关键字:['kw1']

Please enter log: : info kw1
[回复]['kw1 %x %d %d %d %d',
 ['temp', 'tmode', 'item.prop', 't.it.offset', 'user_func_1(CDOC_CONST)'],
 ['编号 ', '模式', '属性', '偏移量cm', ''],
 ['byd/rts.track', 'byd/rts.vobc.mode', 'byd/rts.track:0.1', '', ''],
 '特殊说明',
 'txt/struct.c',
 31]

Please enter log: : type byd/rts.vobc.mode
[回复]{'name': 'byd/rts.vobc.mode',
 'type': 'enum',
 'values': {0: '待机',
            1: 'RM_UNPOS',
            2: 'RM_POS',
            3: 'CM',
            4: 'AM',
            5: 'CAM',
            6: 'FAM'}}

Please enter log: : kw1 1 2 3 4 5
[回复]特殊说明 kw1 %x %d %d %d %d
0 temp[编号 ]:  1
1 tmode[模式]:  RM_POS
2 item.prop[属性]:  上行 下行
3 t.it.offset[偏移量cm]:  4
4 user_func_1(CDOC_CONST)[]:  5

```

## 扫描指定目录

```bash
# 直接调用dscan
> python cdoctool.py dscan --help

Usage: cdoctool.py dscan [OPTIONS] [DIRLIST]...

  扫描目录列表，支持通配符

Options:
  -k, --keyword TEXT   关键字文件
  --debug              调试标志
  -v, --verbose        详细输出
  --header             只扫描头文件，并输出过程文件
  --ref TEXT           不扫描头文件，指定过程文件为ref, 只扫描源文件
  -o, --outlog TEXT    日志文件信息输出
  -O, --outinfo TEXT   过程文件信息输出
  -r, --ref TEXT       第二阶段的指定参考文件
  -d, --dump           输出调试结果
  --excludefiles TEXT  排除的文件，以;分隔
  --help               Show this message and exit.


> python cdoctool.py dscan txt/module
输出解析过程到 header.json
输出log解析文件到 project.json

> python cdoctool.py dscan --header txt/module
输出解析过程到 header.json

> python cdoctool.py dscan --ref header.json txt/module
输出log解析文件到 project.json

```

## 引入自定义类型文件，使用扫描结果文件交互解析

```bash
> python cdoctool.py parse -r output.json -t txt/struct_type.yaml

```

## 推荐使用方法

扫描相关头文件，形成过程info文件

```bash
> python cdoctool.py logger --outinfo project_header.json -v project/src/include/*.h
```

扫描具体模块文件，形成模块log文件

```bash
> python cdoctool.py logger -r project_header.json -v project/module1/src/main/*.c -o module.json
```

# 最佳注释实践

注释相关规则：

- 注释分为下一行注释、本行注释、类型注释，其中，下一行注释为`/*- */`， 本行注释为`/*-<  */`，类型注释为`\` \``
- 约定以`_t`结尾的标记符为系统类型
- 约定以`LOG`结尾的函数为日志函数
- 变量、成员变量的含义，由正常注释给出，变量的类型由类型注释给出
- 注释解析的优先级为：LOG函数>>函数入参=局部变量>全局变量>结构体定义
- 在日志语句或逗号表达式中或中，一行语句中存在多个变量，此时多个变量的注释由`;`分隔，如果注释中提供的`;`不够，系统自动用空白补齐
- 为加快扫描速度，目前在日志语句中，使用`,`进行参数的分隔，使用空格进行fmt字符串的分隔，避免在LOG的入参中使用多个参数，以便出现解析错误

例如：

```c
/*- 条目 */
item_t g_item;
int8_t mode, prop; /*-< 模式;属性 `rts.ci.mode;rts.ci.prop` */

KGLOG("ci_mode %d %d %x", mode, prop, g_item.track_id)

/*- `;rts.ci.new_prop:v0.1;;` */
KGLOG("ci_mode2 %d %d %x", mode, prop, g_item.track_id)
```

上述代码含义解释如下：
- g_item 的释义为 `条目`
- mode, prop的释义为`模式`, `属性`，类型为`rts.ci.mode:latest`, `rts.ci.prop:latest`
- 第一个KGLOG语句中，没有添加额外的注释信息，系统将自动推导变量类型，以便实现说明
- 第二个KGLOG语句中，对入参2进行了类型注释，系统将使用rts.ci.new_prop:v0.1作为注释信息，并不再继续查找局部变量和全局变量进行解释

## 头文件

```c
typedef struct _item {
    uint16_t id; /*-< 编号 */
    uint16_t mode;  /*-< 模式 `byd/rts.vobc.mode` */
    uint32_t prop; /*-< 属性 `byd/rts.track:0.1` */
    uint16_t offset; /*-< 偏移量cm */
}item_t;

typedef struct _ctrl {
    item_t it;  /*-< 条目 */
    uint16_t ext;   /*-< 扩展 `rts.ext` */
}ctrl_t;
```

## 全局变量或全局变量

```c
uint16_t temp = item.id*10; /*-<编号 `byd/rts.track` */
uint16_t a,b=3; /*-< 字段1;字段2 `rts.vara;rts.varb` */
```

## 日志语句

```c
/*- ;;;;自定义 `;;byd/rts.track:v0.2;;rts.user.func1` */
KGLOG("kw2 %x %d %d %d %d", temp, tmode, item.prop, t.it.offset, user_func_1(1));
```

# 设计说明

为了达到比较好的解析效果，需要在cyacc中提前对关键的代码和注释信息进行处理

相关的新增函数基本体现在app/clogger处

# 版本更新说明

