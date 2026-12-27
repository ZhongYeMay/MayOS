/* Test-only output device: real desktop backend and production 1080p scaler;
 * no X server, WM, guest boot, external launcher, or simulated X protocol. */
#define main mayos_desktop_entry
#include "../linux/desktop.c"
#undef main
#include <assert.h>
static unsigned int captured[1920*1080];
void classic_test_display(void) {
    display=(MaySurface){.data=(u8*)captured,.width=1920,.height=1080,.pitch=1920*4,.bpp=32,
                         .red=16,.red_bits=8,.green=8,.green_bits=8,.blue=0,.blue_bits=8};
    assert(surface_valid(&display,sizeof captured));
}
void classic_test_capture(const char *path) {
    FILE *f=fopen(path,"wb");assert(f);
    fprintf(f,"P6\n1920 1080\n255\n");
    unsigned char row[1920*3];
    for(int y=0;y<1080;y++){
      for(int x=0;x<1920;x++){
        unsigned c=captured[y*1920+x];row[3*x]=c>>16;row[3*x+1]=c>>8;row[3*x+2]=c;
      }
      assert(fwrite(row,1,sizeof row,f)==sizeof row);
    }
    assert(!fclose(f));
}
