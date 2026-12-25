#include <include.h>

int func(int b)
{
	/** step1*/
	a=2;
	a=2;
	a=2;
	/** judge a */
	if (a==2){	
		/** do left */
		a=4;
		if (a==4){
			/** do left */
			a++;
		}
	}else if(a==3)	/**< judge b */
	{
		/** do right */
		a=4;
	}else{
		a=4;
	}

	/** en?*/
	if(a==1)
		haha();	/**< ljk*/

	gogo();
}
