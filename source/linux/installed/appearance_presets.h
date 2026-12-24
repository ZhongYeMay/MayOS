/* Works' names identify the appearance slots, not licensed/affiliated content.
 * No work artwork is part of this table or the base system image. */
#ifndef MAYOS_APPEARANCE_PRESETS_H
#define MAYOS_APPEARANCE_PRESETS_H
static const struct { const char *zh,*en; int dark, accent; } appearance_presets[]={
    {"MayOS 黑底白字","MayOS Black & White",1,0},
    {"中二病也要谈恋爱","Love, Chunibyo",1,5},
    {"尼古喵喵","Yanineko",0,1},
    {"租借女友","Rent-a-Girlfriend",0,3},
    {"五等分的新娘","The Quintuplets",0,4},
    {"言叶之庭","The Garden of Words",1,2},
    {"FX战士久留美","FX Fighter Kurumi",1,1},
    {"初音未来","Hatsune Miku",1,6},
};
enum { APPEARANCE_COUNT=sizeof(appearance_presets)/sizeof(*appearance_presets) };
_Static_assert(APPEARANCE_COUNT==8,"theme preference bits");
#endif
