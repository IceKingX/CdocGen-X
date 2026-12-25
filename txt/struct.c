
typedef struct _item {
    uint16_t id; /*-< 编号 */
    uint16_t mode;  /*-< 模式 `byd/rts.vobc.mode` */
    uint32_t prop; /*-< 属性 `byd/rts.track:0.1` */
    uint16_t offset; /*-< 偏移量cm */
}item_t;

typedef struct _ctrl {
    item_t it;  /*-< 条目 */
    uint16_t ext;   /*-< 扩展 */
}ctrl_t;

item_t g_item;
extern item_t g_item2;

uint16_t user_func_1(uint16_t id);

void func(item_t item)
{
    uint16_t temp = item.id*10; /*-<编号 `byd/rts.track` */
    uint16_t tmode = item.mode;
    ctrl_t t;

    item_t *temp2;
    /*- 打印不自动开门原因 */
    EGLOG("opm_judge_door_handle-ret:%d-[%x %x %d]\r\n",ret,
            opm_data->man_door_cmd,opm_data->guest_service_cmd, auto_open_flag);
    /*- 判断 */
    if (item.prop & 0x01) {
        gofunc();
    }
    /** 特殊说明 */
    KGLOG("kw1 %x %d %d %d %d", temp, tmode, item.prop, t.it.offset, user_func_1(1));
    /*- ;;;;自定义 `;;byd/rts.track:v0.2;;rts.user.func1` */
    KGLOG("kw2 %x %d %d %d %d", temp, tmode, item.prop, t.it.offset, user_func_1(1));
}

void func2(int16_t mode)
{
    if (mode){
        printf("we are mode");
    }else{
        printf("we are not");
    }
}