/**
* @brief 设置道岔封锁
* 
* @param all_sw     道岔指针首地址   范围：all_sw != NULL
* @param cmd        ATS命令指针      范围：cmd != NULL
* 
* @return  无
*/

void set_switch_block(all_switch_t *all_sw,const cmd_info_t *cmd)
{
    /*- 定义变量并初始化 */
    uint16_t i,b,c = 0;
    cmd_info_t ats_cmd[20] = {0};
    all_switch_t *sw_info = NULL;

    /*- 入参有效性检查 */
    P_ASSERT(all_sw);
    P_ASSERT(cmd);

    /*- i=0;i< 道岔数量;i++ */
    for (i = 0; i < all_sw->sw_num; i++)
    {
        /*- 匹配道岔ID */
        if (cmd->object_id == all_sw->sw_info[i].sw_id)
        {
            /*- 道岔未封锁*/
            if (SW_BLOCK != all_sw->sw_info[i].w_block_status)
            {
                /*- 设置道岔封锁*/
                all_sw->sw_info[i].w_block_status = SW_BLOCK;
                set_ats_ctrl_feedback(cmd, RESULT_NORCMD_SUCCESS, FEED_TIME_DEF, FEED_DEF);
            }
            else
            {
                /*- 反馈道岔封锁失败*/
                set_ats_ctrl_feedback(cmd, RESULT_NORCMD_FAILURE, FEED_TIME_DEF, FEED_SW_BLOCK);
                g_loga.inf("[inf][switch]:block fail, already block,0x%x\n", all_sw->sw_info[i].sw_id);

            }
        }
    }
    /*- 计算长度 */
    b = sizeof(all_switch_t);

}