#include <stdio.h>
#include <math.h>
int main(void){
  double FX[2]={303.89886474609,303.917633066405};
  double FY=303.917633066405;
  int Ws[2]={320,240};
  for(int k=0;k<2;k++){
    int W = k==0?320:240;
    double f = k==0?303.89886474609:303.917633066405;
    double fov = 2.0*atan((double)W/(2.0*f));
    float tanf = (float)tan(fov*0.5);
    float focal = (float)W/(2.0f*tanf);
    float prod = focal*tanf*2;
    float ab = focal*tanf;
    double dprod = (double)focal*(double)tanf*2.0;
    printf("W=%d tanf=%.9g focal=%.9g prod_f32=%.9g int=%d prod_f64=%.12f int64=%d\n", W, tanf, focal, prod, (int)prod, dprod, (int)dprod);
  }
  return 0;
}
