#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "syna_touch_decode.h"
int main(void)
{
    uint8_t config[128]={0x10,8,0x1b,48,0x18,8,1,6,4,7,4,8,16,9,16,10,16,11,8,12,8,3,0};
    assert(syna_touch_config_supported(config,128));
    config[127]=1; assert(!syna_touch_config_supported(config,128)); config[127]=0;
    assert(!syna_touch_config_supported(config,127));
    uint8_t p[98]={0,0,0,0,0,0,0,1,0x10,0x8e,1,0x9f,7,16,0,6,6};
    struct syna_touch_frame f,unchanged;
    memset(&f,0x5c,sizeof(f)); unchanged=f;
    assert(!syna_touch_decode(p,16,&f) && !memcmp(&f,&unchanged,sizeof(f)));
    assert(!syna_touch_decode(p,18,&f));
    assert(syna_touch_decode(p,17,&f));
    assert(f.mask==1 && f.points[0].x==398 && f.points[0].y==1951 && f.points[0].z==16);
    struct syna_touch_state s={0}; struct syna_touch_event e[10]; uint32_t n=99;
    assert(!syna_touch_step(&s,&f,e,9,&n) && s.last.mask==0 && n==99);
    assert(syna_touch_step(&s,&f,e,10,&n) && n==1 && e[0].type==SYNA_TOUCH_DOWN);
    uint32_t lastx=e[0].x,lasty=e[0].y;
    assert(syna_touch_step(&s,&f,e,10,&n) && e[0].type==SYNA_TOUCH_MOVE);
    struct syna_touch_frame empty={0};
    assert(syna_touch_step(&s,&empty,e,10,&n) && n==1 && e[0].type==SYNA_TOUCH_UP && e[0].x==lastx && e[0].y==lasty);
    assert(syna_touch_step(&s,&empty,e,10,&n) && n==0);
    p[7]=2; memcpy(p+17,p+8,9);p[17]=0x21;
    assert(syna_touch_decode(p,26,&f) && f.mask==3);
    assert(syna_touch_step(&s,&f,e,10,&n) && n==2 && e[0].type==1 && e[1].type==1);
    p[17]=0x20;assert(!syna_touch_decode(p,26,&f)); /* duplicate */
    p[17]=0x1a;assert(!syna_touch_decode(p,26,&f)); /* object 10 */
    p[17]=0x31;assert(!syna_touch_decode(p,26,&f)); /* unsupported class */
    p[17]=0x11;p[18]=0xff;p[19]=0xff;assert(!syna_touch_decode(p,26,&f));
    p[7]=11;assert(!syna_touch_decode(p,98,&f));
    p[7]=0;assert(syna_touch_decode(p,8,&f) && f.mask==0);
    /* Every length < maximum is checked under ASan; malformed frames preserve output. */
    for (uint32_t length=0;length<98;length++) {
        memset(p,0xff,sizeof(p));unchanged=f;
        assert(!syna_touch_decode(p,length,&f) && !memcmp(&f,&unchanged,sizeof(f)));
    }
    /* Ten simultaneous fingers fit exactly; endpoints scale without overflow. */
    memset(p,0,sizeof(p));p[7]=10;
    for (uint32_t i=0;i<10;i++) { uint8_t *v=p+8+i*9;v[0]=(uint8_t)(0x10|i);v[1]=0x9f;v[2]=5;v[3]=0x7f;v[4]=12; }
    assert(syna_touch_decode(p,98,&f) && f.mask==1023);
    memset(&s,0,sizeof(s));assert(syna_touch_step(&s,&f,e,10,&n) && n==10);
    for (uint32_t i=0;i<n;i++) assert(e[i].x==65535 && e[i].y==65535);
    assert(syna_touch_step(&s,&empty,e,10,&n) && n==10);
    puts("PASS exact config, captured coordinate, atomic malformed rejection, index/count/bounds, DOWN/MOVE/UP, retained UP coordinate, 10-finger capacity, scaling endpoints");
}
