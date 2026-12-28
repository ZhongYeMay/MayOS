#include <assert.h>
#include "../linux/native_classic_palette.h"
int main(void){
    assert(native_classic_color(MAY_DARK_PANEL,0)==0xd4d0c8);
    assert(native_classic_color(MAY_DARK_BACKGROUND,0)==0xffffff);
    assert(native_classic_color(MAY_DARK_INK,0)==0x141414);
    assert(native_classic_color(MAY_DARK_SELECTION,0)==0x0a246a);
    assert(native_classic_color(MAY_DARK_ON_ACTION,0)==0xffffff);
    assert(native_classic_color(MAY_DARK_PANEL,1)==0);
    assert(native_classic_color(MAY_DARK_INK,1)==0xffffff);
    assert(native_classic_color(MAY_DARK_SELECTION,1)==0xffff00);
    assert(native_classic_color(MAY_DARK_ON_ACTION,1)==0);
    assert(native_classic_color(0x078ace,0)==0x078ace);
    assert(native_classic_color(0x078ace,1)==0x078ace);
    return 0;
}
