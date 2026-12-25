/**
 * @brief 根据道岔位置获取道岔区段类型
 * 
 * @param sw_pos     道岔位置            范围:   sw_pos >= 0 
 * 
 * @return 区段类型 
 */
uint8_t get_sw_pos_trc_type(uint8_t sw_pos)
{
    /*- 数据初始化 */
    uint8_t ret = U8_DEFAULT;

    /*- 道岔位置 */
    switch (sw_pos)
    {
    /*- 定位 */
    case SWITCH_NORMAL:
        /*- 获取定位区段类型 */
        ret = SW_TRC_NORMAL;
        /*- 跳出*/
        break;
    /*- 反位 */    
    case SWITCH_ANTI:
    /*- 左1位 */
    case SWITCH_LEFT1:
        /*- 获取反位区段类型 */
        ret = SW_TRC_LEFT1;
        /*- 跳出*/
        break;
    /*- 右1位 */    
    case SWITCH_RIGHT1:
        /*- 获取右1位区段类型 */
        ret = SW_TRC_RIGHT1;
        /*- 跳出*/
        break;
    /*- 左2位 */    
    case SWITCH_LEFT2:
        /*- 获取左2位区段类型 */
        ret = SW_TRC_LEFT2;
        /*- 跳出*/
        break;
    /*- 右2位 */     
    case SWITCH_RIGHT2:
        /*- 获取右2位区段类型 */
        ret = SW_TRC_RIGHT2;
        /*- 跳出*/
        break;
    /*- 非法道岔位置 */    
    default:
        /*- 跳出*/
        break;
    }

    /*- 返回数据*/
    return(ret);
}

/**
 * @brief 获取道岔类型通过区段类型
 * 
 * @param track_type 区段类型
 * @param sw_type 道岔类型
 * @return uint8_t 
 */
uint8_t get_sw_pos_by_trc_type(uint8_t track_type, uint8_t sw_type)
{
    /*- 数据初始化 */
    uint8_t ret = U8_DEFAULT;

    /*- 道岔类型 */
    switch (track_type)
    {
    /*- 定位区段类型 */
    case SW_TRC_NORMAL:
        /*- 定位 */
        ret = SWITCH_NORMAL;
        /*- 跳出*/
        break;
    /*- 左一区段类型 */    
    case SW_TRC_LEFT1:
        /*- 反位、左一 */
        ret = (SW_TYPE_TWO == sw_type)?SWITCH_ANTI:SWITCH_LEFT1;
        /*- 跳出*/
        break;
    /*- 右一区段类型 */
    case SW_TRC_RIGHT1:
        /*- 右一 */
        ret = SWITCH_RIGHT1;
        /*- 跳出*/
        break;
    /*- 左二区段类型 */
    case SW_TRC_LEFT2:
        /*- 左二 */
        ret = SW_TRC_LEFT2;
        /*- 跳出*/
        break;
    /*- 右二区段类型 */    
    case SW_TRC_RIGHT2:
        /*- 右二 */
        ret = SWITCH_RIGHT2;
        /*- 跳出*/
        break;
    default:
        /*- 跳出*/
        break;
    }
    /*- 返回数据*/
    return(ret);
}


/**
 * @brief 获取道岔区段索引
 * 
 * @param trc_id      道岔区段ID            范围:   trc_id >= 0 
 * @param cur_sw      道岔指针              范围:   cur_sw != NULL 
 
 * @return 道岔区段索引
 */
int16_t get_sw_trc_idx_by_id(uint32_t trc_id,const switch_info_t *cur_sw)
{
    /*- 数据初始化 */
    uint16_t i = 0u;
    int16_t ret = -E_ERR;

    /*- 入参防护 */
    P_ASSERT(cur_sw);

    /*- i=0u; i < 最大道岔所属区段数; i++ */
    for(i = 0u; i < MX_SWITCH_TRACK_NUM; i++)
    {
        /*- 当前区段ID为0 */
        if (0u == cur_sw->sw_track_list[i].trc_id)
        {
            /*- 退出循环 */
            break;
        }
        /*- 当前区段ID与目标区段ID相等 */
        else if(trc_id == cur_sw->sw_track_list[i].trc_id)
        {
            /*- 设置返回值为i */
            ret = i;
            /*- 退出循环 */
            i = MX_SWITCH_TRACK_NUM;
        }
        else
        {
            /*- do nothing */
        }
    }

    /*- 返回返回值*/
    return(ret);
}