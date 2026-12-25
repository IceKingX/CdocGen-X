/**
 * @brief 查询使用列表中是否有使用目标位置的列车
 * 
 * @param dev_id 资源ID（>=0）
 * @param loc 位置（>=0）
 * @return E_OK(有车)；-E_ERR(无车)  
 */
int16_t resource_check_use_list_loc_train(uint32_t dev_id, uint8_t loc)
{
    /*- 数据初始化 */
    uint16_t i,j = 0u;
    int16_t ret = -E_ERR;

    /*- i=0u; i < 资源数量; i++ */
    for(i = 0u; i < g_all_resource.resource_max_nbr; i++)
    {
        /*- 匹配ID */
        if ((0u != g_all_resource.resource_mana[i].source_id) && (dev_id == g_all_resource.resource_mana[i].source_id))
        {
            /*- j=0u; j < 使用列车数量; j++ */
            for (j = 0u; j < g_all_resource.resource_mana[i].use_nbr; j++)
            {
                /*- 匹配位置 */
                if (loc == g_all_resource.resource_mana[i].use_list[j].location)
                {
                    /*- 设置目标位置有车 */
                    ret = E_OK;
                    /*- 退出循环 */
                    break;
                }
                else
                {
                    /*- do nothing */
                }
            }
            /*- 退出循环 */
            break;
        }
        else
        {
            /*- do nothing */
        }
    }
    /*- 返回数据*/
    return(ret);
}