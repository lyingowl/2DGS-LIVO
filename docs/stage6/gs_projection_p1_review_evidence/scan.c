#include <stdio.h>
#include <math.h>
#include <stdlib.h>
int main(void){
  long n=0,bad32=0,bad64=0; srand(1);
  for(int W=16;W<=2048;W++) for(int r=0;r<40;r++){
    double ratio = 0.5 + (double)rand()/RAND_MAX*1.5;
    double f = W*ratio;
    double fov = 2.0*atan((double)W/(2.0*f));
    float tanf=(float)tan(fov*0.5);
    float focal=(float)W/(2.0f*tanf);
    float prod=focal*tanf*2;
    double dprod=(double)focal*(double)tanf*2.0;
    n++; if((int)prod!=W) bad32++; if((int)dprod!=W) bad64++;
  }
  printf("cases=%ld float32_trunc=%ld float64_trunc=%ld\n",n,bad32,bad64);
  return 0;
}
