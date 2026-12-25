/**
 * @brief 检查道岔在道岔预期位置（不查岔前）
 * 
 * @param trc_id       道岔区段ID            范围:   trc_id >= 0  
 * @param cur_sw       道岔指针              范围:   cur_sw != NULL 
 * 
 * @return -E_ERR(不在预期位置/岔前/非道岔区段)/E_OK(在预期)
 */
int16_t check_track_in_sw_exploc(uint32_t trc_id,const switch_info_t *cur_sw)
{
    /*- 数据初始化 */
    int16_t ret = -E_ERR;
    int16_t trc_idx = -E_ERR;

    /*- 入参防护 */
    P_ASSERT(cur_sw);

    /*- 获取道岔区段索引 */
    trc_idx = get_sw_trc_idx_by_id(trc_id, cur_sw);

    /*- 获取成功 */
    if (0 <= trc_idx)
    {
        /*- 匹配道岔类型 */
        if (cur_sw->sw_track_list[trc_idx].trc_type == get_sw_pos_trc_type(cur_sw->w_location))
        {
            /*- 匹配到区段与类型 */
            ret = E_OK;
        }
        else
        {
            /*- 未在预期位置或是岔前区段 */
            ret = -E_ERR;
        }
    }
    else
    {
        /*- 设置返回值为-E_ERR */
        ret = -E_ERR;
    }

    /*- 返回返回值*/
    return(ret);
}
