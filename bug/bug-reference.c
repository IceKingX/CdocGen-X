
/**
 * @brief 发送ATS道岔站场信息
 * 
 * @param all_sw     道岔初始信息指针            范围: all_sw != NULL 
 * 
 * @return   无
 */
void send_oc2ats_sw_sta(const all_switch_t *all_sw)
{
    /*- 数据初始化 */
    uint16_t i,j = 0u;
    sw_status_t sw[MX_SWITCH_NUM] = {0};
    uint16_t sw_nbr = 0u;

    /*- 入参防护 */
    P_ASSERT(all_sw);

    /*- i=0u; i < 道岔数量; i++ */
    for (i = 0u; i < all_sw->sw_num; i++)
    {
        /*- 更新位置信息 */
        trans_oc2ats_sw_location(&sw[i], all_sw->sw_info[i].w_location);

        /*- 更新其他状态 */
        sw[i].sw_default = all_sw->sw_info[i].w_error_status;
        sw[i].lock_sta = all_sw->sw_info[i].w_lock_status;
        sw[i].block_sta = all_sw->sw_info[i].w_block_status;
        sw[i].ctr_sta = (SW2OC_SCENE_CTRL == all_sw->sw_info[i].sw_ctr_mode)?(OC2ATS_SW_SCENE_CTRL):(OC2ATS_SW_CEN_CTRL);
        sw_nbr += 1u;
    }

    /*- 设置发送协议 */
    pro_set_sw_info(sw_nbr, &sw[0]);
}

/**
 * @brief 发送vobc道岔信息
 * 
 * @param all_sw      道岔初始信息指针            范围: all_sw != NULL 
 * 
 * @return   无
 */
void send_oc2vobc_sw_sta(const all_switch_t *all_sw)
{
    /*- 数据初始化 */
    uint16_t i,j = 0u;
    sw_info_t send_sw[MX_SWITCH_NUM] = {0}; 
    uint16_t sw_nbr = 0u;
    CONST vobc_position_t *vobc_info = NULL;
    uint16_t t_id = 0u;

    /*- 入参防护 */
    P_ASSERT(all_sw);

    /*- i=0u; i < 道岔数量; i++ */
    for(i = 0u; i < all_sw->sw_num; i++)
    {
        /*- 道岔ID更新 */
        send_sw[i].sw_id = all_sw->sw_info[i].sw_id;
        sw_nbr += 1u;

        /*- 道岔失表 */
        if (SW_LOSE_STA == all_sw->sw_info[i].w_error_status)
        {
            /*- 道岔位置为四开 */
            send_sw[i].sw_location = SWITCH_NONE;
        }
        else
        {
            /*- 更新道岔位置 */
            send_sw[i].sw_location = all_sw->sw_info[i].w_location;
        }
    }

    /*- j=0u; j < 最大列车数目; j++ */
    for(j = 0u; j < MX_TRAIN_NUM; j++)
    {
        /*- 获取列车位置信息 */
        vobc_info = pro_get_vobc_position_by_index(&t_id, j); 

        /*- 列车ID不为0 */
        if (0u != t_id)
        {
            /*- 发送VOBC道岔 */
            pro_set_sw(t_id, sw_nbr, send_sw);
        }
        else
        {
            /*- do nothing */
        }
    }
}