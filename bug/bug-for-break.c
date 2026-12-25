
/**
 * @brief 通过区段获取道岔指针和区段类型索引
 * 
 * @param trc_idx       区段类型索引指针              范围:   cur_sw != NULL
 * @param cur_t_id      区段ID                        范围:   trc_id >= 0
 * @param if_sw_pre     是否需要包含岔前区段          范围：  （TRUE:是，FALSE:否）
 * @return 道岔指针（NULL：未找到，!NULL：找到）
 */
switch_info_t *get_sw_info_by_track(uint8_t *trc_idx, uint32_t cur_t_id, uint8_t if_sw_pre)
{
    /*- 定义变量并初始化 */
    uint16_t i = 0,k = 0 ;
    switch_info_t *ret = NULL;

    /*- 入参防护 */
    P_ASSERT(trc_idx);

    /*- i = 0; i < 道岔数量 ; i++ */
    for (i = 0; i < g_all_sw.sw_num; i++)
    {
        /*- k=0; k < 最大道岔所属区段数; k++ */
        for (k = 0u; k < MX_SWITCH_TRACK_NUM; k++)
        {
            /*- 区段ID为0 */
            if (0u == g_all_sw.sw_info[i].sw_track_list[k].trc_id)
            {
                /*- 退出循环 */
                break;
            }
            /*- 匹配区段 */
            else if (cur_t_id == g_all_sw.sw_info[i].sw_track_list[k].trc_id)
            {
                /*- 需要包含岔前区段 */
                if (TRUE == if_sw_pre)
                {
                    /*- 设置返回 */
                    ret = &g_all_sw.sw_info[i];
                    *trc_idx = k;
                }
                else
                {
                    /*- 岔前区段 */
                    if (SW_TRC_FRONT == g_all_sw.sw_info[i].sw_track_list[k].trc_type)
                    {
                        /*- do nothing */
                    }
                    else
                    {
                        /*- 设置返回 */
                        ret = &g_all_sw.sw_info[i];
                        *trc_idx = k;
                    }
                }

                /*- 设置内层、外层循环索引为最大值, 不再进行下一轮循环 */
                i = g_all_sw.sw_num;
                k = MX_SWITCH_TRACK_NUM;
            }
            else
            {
                /*- do nothing */
            }
        }
    }
    /*- 返回返回值*/
    return(ret);
}


/**
 * @brief 根据岔前区段获取道岔在位置上区段
 * 
 * @param out_trc      区段ID指针            范围:   out_trc != NULL
 * @param pre_trc      前一个区段ID          范围:   pre_trc >= 0
 * @param dir          方向                  范围:   dir >= 0
 * @param cur_sw       道岔指针              范围:   cur_sw != NULL
 * @return  查找到的区段数目
 */
uint16_t get_sw_pos_track_by_pre_trc(uint32_t *out_trc, uint32_t pre_trc, uint8_t dir,const switch_info_t *cur_sw)
{
    /*- 数据初始化 */
    uint16_t    i                         = 0u;
    uint32_t    cur_trc                   = pre_trc;
    uint32_t    ac_nex_trc                = 0u;
    uint8_t     cur_dir                   = dir;
    uint8_t     find                      = 0u;
    uint16_t    sw_trc_num                = 0u;
    uint16_t    check_sig_trc_nbr         = 8u;
    dcoor_idx_t dcoor_idx                 = {0};
    dcoor_idx_t cur_idx                   = {0};
    CONST       base_coords_t *dcoor_info = NULL;
    const       track_t* next_track       = NULL;
    int16_t     trc_idx                   = -E_ERR;

    /*- 入参防护 */
    P_ASSERT(out_trc);
    P_ASSERT(cur_sw);

    /*- 获取动态坐标系 */
    dcoor_info = coor_get_dcoor_index(&dcoor_idx, cur_trc, cur_dir);

    /*- 动态坐标系指针非空 */
    if (NULL != dcoor_info)
    {
        /*- 动态坐标系中下一个区段ID不为0 */
        do
        {
            /*- 当前区段是道岔位置区段 */
            if (E_OK == check_track_in_sw_exploc(cur_trc, cur_sw))
            {
                /*- 填写区段数据 */
                out_trc[sw_trc_num] = cur_trc;
                sw_trc_num += 1u;
            }
            else
            {
                /*- 已经找到过道岔 */
                if (0u < sw_trc_num)
                {
                    /*- 退出循环 */
                    break;
                }
                else
                {
                    /*- 获取道岔区段索引 */
                    trc_idx = get_sw_trc_idx_by_id(cur_trc, cur_sw);
                    /*- 获取成功 */
                    if (0 <= trc_idx)
                    {
                        /*- 填写区段数据 */
                        out_trc[sw_trc_num] = cur_trc;
                        sw_trc_num += 1u;
                    }
                }
            }

            /*- 循环区段链接最大道岔数目，还没找到道岔 */
            if ((check_sig_trc_nbr <= i) && (0 == sw_trc_num))
            {
                /*- 退出循环 */
                break;
            }
            /*- 更新索引信息 */
            usr_memcpy(&cur_idx, &dcoor_idx, sizeof(dcoor_idx_t));

			/*- 获取动态坐标系中下一个区段 */
            next_track = get_next_track_by_idx(&dcoor_idx, dcoor_info);

            /*- 下一区段为空 */
            if (NULL == next_track)
            {
                /*- 获取前方区段 */
                ac_nex_trc = get_emap_next_track(&cur_idx, dcoor_info);
                /*- 获取道岔区段索引 */
                trc_idx = get_sw_trc_idx_by_id(ac_nex_trc, cur_sw);
                /*- 获取成功 */
                if (0 <= trc_idx)
                {
                    /*- 填写区段数据 */
                    out_trc[sw_trc_num] = ac_nex_trc;
                    sw_trc_num += 1u;
                }
            }
            else
            {
                /*- do nothing */
            }
            
			/*- 累加循环次数 */
            i += 1u;
            cur_trc = (NULL != next_track)?next_track->nid_track:0u;
        } while (NULL != next_track);
    }
    else
    {
        /*- do nothing */
    }

    /*- 返回数据*/
    return(sw_trc_num);
}

/**
 * @brief 处理ATS控制命令数据
 * 
 * @param sw_info    道岔初始信息指针            范围: sw_info != NULL 
 * 
 * @return   无
 */
void handle_ats_ctrl_info(all_switch_t *sw_info)
{
    /*- 定义变量并初始化 */
    uint16_t i = 0u;
    int16_t ret1 = -E_ERR, ret2 = -E_ERR;
    uint8_t ctrl_cmd_nbr = 0u;
    uint8_t safe_cmd_nbr = 0u;
    uint8_t falg = 0u;
    CONST cmd_info_t *ctrl_cmd = pro_ats2oc_all_ctrl_cmd(&ctrl_cmd_nbr);
    CONST cmd_verify_t *safe_cmd = NULL;

    /*- 入参防护 */
    P_ASSERT(sw_info);

    /*- i=0u; i < 命令数量; i++ */
    for (i = 0u; i < ctrl_cmd_nbr; i++)
    {
        /*- 控制命令类型 */
        switch (ctrl_cmd[i].cmd_type)
        {
        /*- 道岔封锁 */
        case NORCMD_SW_BLOCK:
            /*- 道岔封锁相关处理 */
            set_switch_block(sw_info, &ctrl_cmd[i]);
            /*- 跳出 */
            break;
        /*- 道岔总定锁闭 */
        case NORCMD_SW_DLOCK:
        /*- 道岔总反左1锁闭 */
        case NORCMD_SW_LEFT1_LOCK:
        /*- 道岔总反左2锁闭 */
        case NORCMD_SW_LEFT2_LOCK:
        /*- 道岔总反右1锁闭 */
        case NORCMD_SW_RIGHT1_LOCK:
        /*- 道岔总反右2锁闭 */
        case NORCMD_SW_RIGHT2_LOCK:
            /*- ATS道岔总反右2锁闭相关处理 */
            set_ats_lock(sw_info, &ctrl_cmd[i]);
            /*- 跳出 */
            break;
        /*- 非法道岔类型 */
        default:
            /*- 跳出 */
            break;
        }
    }

    /*- 获取ats解封锁安全命令 */
    safe_cmd = pro_get_ats_imp_cmd_ext(&safe_cmd_nbr, TWOCMD_SW_CANCEL_BLOCK);

    /*- @alias 设置道岔解封 */
    for(i = 0u; i < safe_cmd_nbr; i++)
    {
        /*- 设置道岔解封锁 */
        set_switch_unblock(sw_info, &safe_cmd[i]);
    }

    /*- 获取ats取消引导锁安全命令 */
    safe_cmd = pro_get_ats_imp_cmd_ext(&safe_cmd_nbr, TWOCMD_SW_CANCEL_GUIDE_LOCK);

    /*- @alias 设置道岔解引导锁 */
    for(i = 0u; i < safe_cmd_nbr; i++)
    {
        /*- 设置道岔解引导锁 */
        cancel_switch_guide_lock(sw_info, &safe_cmd[i]);
    }

}

/**
 * @brief 获取ATS道岔交权命令信息
 * 
 * @param  cur_sw        道岔指针   范围: cur_sw != NULL  
 * 
 * @return   无
 */
void get_ats_sw_trans_permiss(switch_info_t *cur_sw)
{
    /*- 定义变量并初始化 */
    uint16_t i                    = 0u;
    uint8_t  ctrl_cmd_nbr         = 0u;
    CONST    cmd_info_t *ctrl_cmd = pro_ats2oc_all_ctrl_cmd(&ctrl_cmd_nbr);

    /*- 入参防护 */
    P_ASSERT(cur_sw);

    /*- i=0u; i < 控制命令数量; i++ */
    for (i = 0u; i < ctrl_cmd_nbr; i++)
    {
        /*- 匹配命令为道岔交权命令 */
        if (NORCMD_SW_CVERT_RIGHT == ctrl_cmd[i].cmd_type)
        {
            /*- 匹配道岔ID */
            if (cur_sw->sw_id == ctrl_cmd[i].object_id)
            {
                /*- 设置获取到交权信息 */
                cur_sw->sw_scene.ats2oc_agree = ctrl_cmd[i].ob_para;
                cur_sw->sw_scene.client_id    = ctrl_cmd[i].client_id;
                /*- 退出循环 */
                break;
            }
            else
            {
                /*- do nothing */
            }
        }
        else
        {
            /*- do nothing */
        }
    }

}
