uint16_t balise_parse_content(balise_buffer_t *pshift, void *dst, balise_item_t *table, uint16_t max_index)
{
	uint16_t i=0,j=0,k=0,iter1,iter2;
	uint8_t flag=0;
	uint8_t *buffer = dst;
	uint8_t *buffer1, *buffer2;
	uint8_t iter2flag;
	/** 总的原则是，按顺序解包，按结构体描述存包 */
	while(i<max_index)
	{
		/** 第一层次返回中，需要额外处理 */
		switch(parse_items(pshift, buffer, table, &i, max_index, flag))
		{
			case TYPE_ITER1_HEAD:
				/** 如果是*/
				buffer1 = &buffer[get_data(table, i)];
				_SET_ITER1(flag);
				iter1 = 0;
				j = i;
				/** 使用do...while结构进行ITER1结构的解析 
				 * ITER1的解析以ITER1作为一次解析的结束*/
				do{
					/** 进入ITER1之后，进行第二层的解析 */
//rest:
					iter2flag=1;
					while (iter2flag==1)
					{
						iter2flag=0;
					}
				}while(iter1--!=0);
				i = j+1;	/** label_iter1_end: 更新数值，此*/
				break;
			case 2: 
				/** 哈哈*/
				case2_do();
				break;
			default: 
				/** 嗯*/
				break;
		}
		/** i++*/
		gogo();
	}
	return 0;
}

