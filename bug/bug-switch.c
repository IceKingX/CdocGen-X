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
