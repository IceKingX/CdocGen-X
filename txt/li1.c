/**
 * @brief 检查道岔区段没有任何通信列车
 * 
 * @param cur_sw  道岔指针   范围: cur_sw != NULL  
 * 
 * @return E_OK(有车)/-E_ERR(无车) 
 */
int16_t check_sw_all_train(switch_info_t *cur_sw)
{
    /*- 定义变量并初始化 */
    uint16_t i   = 0;
    int16_t  ret = E_OK;
    CONST switch_info_t *cur_sw1 = NULL;

    /*- 入参防护 */
    P_ASSERT(cur_sw);

    /*- i = 0; i < 最大道岔所属区段数; i++ */
    for (i = 0; i < MX_SWITCH_TRACK_NUM; i++)
    {
        /*- 区段为0 */
        if (0u == cur_sw->sw_track_list[i].trc_id)
        {
            /*- 退出循环 */
            break;
        }
        else
        {
            /*- 检查道岔所在区段是否有车 */
            if (E_OK == tools_check_ltrack_train(cur_sw->sw_track_list[i].trc_id))
            {
                /*- 设置返回值为E_OK */
                ret = E_OK;
                i = MX_SWITCH_TRACK_NUM;
            }
            else
            {
                /*- 设置无车 */
                ret = -E_ERR;
            }
        }
    }

    /*- 返回返回值*/
    return(ret);
}
