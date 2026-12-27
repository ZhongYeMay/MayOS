/* Win2000-era wizard surfaces for the MayOS graphical installer and first
 * run. Presentation only: no device access, user profile writes, or auth.
 * Geometry is kept in original logical desktop coordinates. */
#ifndef MAYOS_CLASSIC_SETUP_PAINT_H
#define MAYOS_CLASSIC_SETUP_PAINT_H
enum { SC_PANEL=0xd4d0c8, SC_SHADOW=0x808080, SC_DARK=0x404040,
       SC_HIGHLIGHT=0xffffff, SC_LIGHT=0xdfdfdf, SC_INK=0x141414,
       SC_DISABLED=0x67645e, SC_BLUE=0x0a246a, SC_BLUE_END=0xa6caf0,
       SC_DESKTOP=0x3a6ea5, SC_DANGER=0x8b1515 };
static inline void setup_classic_colors(void) {
#ifndef MAYOS_CLASSIC_CHROME_FIXED
    classic_windows=1; /* Old renderer: ephemeral presentation only. */
#endif
    int saved_dark=dark;
    palette();
    dark=saved_dark;  /* preserve the legacy preference field during preview */
    /* Pre-session sheets share the fixed theme, not old wallpaper accents.
     * Keep visual globals temporary; the real desktop runs palette again. */
    bg=panel=surface_high=high_contrast?0x000000:SC_PANEL;
    ink=high_contrast?0xffffff:SC_INK; muted=high_contrast?0xffffff:0x444444;
    line=high_contrast?0xffffff:SC_SHADOW;
    accent=high_contrast?0xffff00:SC_BLUE; on_accent=high_contrast?0x000000:0xffffff;
    selected_fill=accent;
}
static inline u32 setup_fill(void){return high_contrast?panel:SC_HIGHLIGHT;}
static inline u32 setup_sel(void){return high_contrast?0xffff00:SC_BLUE;}
static inline u32 setup_sel_ink(void){return high_contrast?0x000000:0xffffff;}
static inline u32 setup_warning(void){return high_contrast?0xffff00:SC_DANGER;}
static inline void setup_bevel(int x,int y,int w,int h,u32 fill,int inset) {
    if(w<5||h<5){rect(x,y,w,h,fill);return;}
    if(high_contrast){rect(x,y,w,h,ink);rect(x+1,y+1,w-2,h-2,fill);return;}
    u32 top=inset?SC_DARK:SC_HIGHLIGHT, bottom=inset?SC_HIGHLIGHT:SC_DARK;
    u32 inner=inset?SC_SHADOW:SC_LIGHT, edge=inset?SC_LIGHT:SC_SHADOW;
    rect(x,y,w,h,bottom);rect(x,y,w-1,1,top);rect(x,y,1,h-1,top);
    rect(x+1,y+1,w-2,h-2,edge);rect(x+1,y+1,w-3,1,inner);rect(x+1,y+1,1,h-3,inner);
    rect(x+2,y+2,w-4,h-4,fill);
}
static inline void setup_dotted(int x,int y,int w,int h,u32 c) {
    for(int i=0;i<w;i+=2){rect(x+i,y,1,1,c);rect(x+i,y+h-1,1,1,c);}
    for(int i=0;i<h;i+=2){rect(x,y+i,1,1,c);rect(x+w-1,y+i,1,1,c);}
}
static inline void setup_button(int x,int y,int w,int h,int primary,int pressed) {
    if(primary&&!high_contrast){rect(x,y,w,h,SC_INK);setup_bevel(x+1,y+1,w-2,h-2,panel,pressed);}
    else setup_bevel(x,y,w,h,panel,pressed);
    if(primary)setup_dotted(x+4,y+4,w-8,h-8,high_contrast?0xffff00:SC_INK);
}
static inline void setup_card(int x,int y,int w,int h) {
    /* Traditional inset group outline, retaining existing table geometry. */
    setup_bevel(x,y,w,h,panel,1);
}
static inline void setup_list(int x,int y,int w,int h) {setup_bevel(x,y,w,h,setup_fill(),1);}
static inline void setup_radio(int x,int y,int on) {
    soft_roundrect(x,y,14,14,7,high_contrast?ink:SC_SHADOW);
    soft_roundrect(x+1,y+1,12,12,6,setup_fill());
    if(on)soft_roundrect(x+4,y+4,6,6,3,high_contrast?ink:SC_INK);
}
static inline void setup_segment(int x,int y,int w,int n,const char *const *names,int current,int keyboard) {
    for(int i=0;i<n;i++){
        int a=x+w*i/n,b=x+w*(i+1)/n;
        if(high_contrast&&i==current){
            setup_bevel(a,y,b-a,32,setup_sel(),1);
            if(keyboard)setup_dotted(a+4,y+4,b-a-8,24,setup_sel_ink());
            center_text(a,b-a,y+7,names[i],setup_sel_ink());
        }else{
            setup_button(a,y,b-a,32,keyboard&&i==current,i==current);
            center_text(a,b-a,y+7,names[i],ink);
        }
    }
}
static inline void setup_sidebar(int left,int label_y,int bottom,const char *label) {
    text(left+12,label_y,label,ink);
    setup_list(left+10,label_y+23,178,bottom-label_y-23);
}
static inline void setup_step(int x,int y,const char *label,int done,int selected,int index) {
    char number[8];snprintf(number,sizeof(number),"%02d.",index+1);
    if(selected)rect(x,y,170,23,setup_sel());
    u32 fg=selected?setup_sel_ink():done?ink:high_contrast?ink:SC_DISABLED;
    text(x+5,y+2,number,fg);
    text(x+35,y+2,label,fg);
    if(done)pref_check(x+155,y+8,fg);
}
static inline void setup_frame(const Window *w,const char *label) {
    int title=22; /* Fixed compact wizard strip; no desktop resize handles. */
    setup_bevel(w->x,w->y,w->w,w->h,panel,0);
    int x=w->x+2,y=w->y+2,ww=w->w-4,h=title-2;
    for(int i=0;i<ww;i++)rect(x+i,y,1,h,high_contrast?ink:blend(SC_BLUE,SC_BLUE_END,255u*(u32)i/(u32)(ww-1)));
    u32 fg=high_contrast?panel:0xffffff;
    text(x+6,y,label,fg);
    /* White heading across the entire wizard. Right content starts below. */
    rect(x,w->y+title,ww,229-w->y-title,setup_fill());
    rect(x,229,ww,1,line);rect(x,230,ww,1,high_contrast?line:SC_HIGHLIGHT);
}
#endif
