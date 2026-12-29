/* Win2000-era wizard surfaces for the MayOS graphical installer and first
 * run. Presentation only: no device access, user profile writes, or auth.
 * Geometry is kept in original logical desktop coordinates. */
#ifndef MAYOS_CLASSIC_SETUP_PAINT_H
#define MAYOS_CLASSIC_SETUP_PAINT_H
enum { SC_PANEL=0xd4d0c8, SC_SHADOW=0x808080, SC_DARK=0x404040,
       SC_HIGHLIGHT=0xffffff, SC_LIGHT=0xdfdfdf, SC_INK=0x141414,
       SC_DISABLED=0x67645e, SC_BLUE=0x0a246a, SC_BLUE_END=0xa6caf0,
       SC_DESKTOP=0x3a6ea5, SC_DANGER=0x8b1515 };
/* These sheets are fixed logical surfaces independent of the live Settings
 * window. Never mutate windows[1] merely to position a pre-session wizard. */
enum { SW_X=211, SW_Y=112, SW_W=851, SW_H=453, SW_HEAD_X=292,
       SW_HEAD_Y=153, SW_SUB_Y=192, SW_RAIL_X=222, SW_RAIL_Y=232,
       SW_RAIL_W=203, SW_RAIL_H=264, SW_STEP_H=23 };
#define SW_DIRECT(name) (LINUX_ICON_DIRECT+LINUX_ICON_##name)
#ifdef MAYOS_INSTALLED_X11
#define SW_ART(extra,fallback) (LINUX_ICON_EXTRA+CLASSIC_EXTRA_##extra)
#else
#define SW_ART(extra,fallback) SW_DIRECT(fallback)
#endif
enum { SW_INSTALLER=SW_ART(INSTALLER,TARGET_DISK), SW_DISK=SW_DIRECT(DRIVE),
       SW_DISPLAY=SW_DIRECT(DISPLAY), SW_ACCOUNT=SW_ART(ACCOUNT,PROFILE),
       SW_REGION=SW_ART(REGION,LANGUAGE), SW_NETWORK=SW_DIRECT(NETWORK),
       SW_APPEARANCE=SW_DIRECT(APPEARANCE), SW_PRIVACY=SW_ART(PRIVACY,LICENSE),
       SW_WARNING=SW_ART(WARNING,NOTIFICATIONS), SW_CLOCK=SW_DIRECT(CLOCK),
       SW_BACKUP=SW_ART(BACKUP,DOCUMENT), SW_COMPLETE=SW_DIRECT(COMPLETE) };
static inline void setup_icon(int x,int y,int kind,int side,u32 tint) {
    /* Keep semantic silhouettes for high contrast; the generic extra-atlas
     * monochrome fallback would turn every installer role into a display. */
    if(high_contrast) {
        if(kind==SW_WARNING) {
            int a=x+side/2,b=y+2,l=x+2,r=x+side-3,bot=y+side-4;
            stroke(l,bot,a,b,2,tint);stroke(a,b,r,bot,2,tint);
            stroke(l,bot,r,bot,2,tint);rect(a-1,y+side/3,2,side/4,tint);
            rect(a-1,bot-5,2,2,tint);return;
        }
        if(kind==SW_INSTALLER)kind=SW_DIRECT(TARGET_DISK);
        else if(kind==SW_ACCOUNT)kind=SW_DIRECT(PROFILE);
        else if(kind==SW_REGION)kind=SW_DIRECT(LANGUAGE);
        else if(kind==SW_PRIVACY)kind=SW_DIRECT(LICENSE);
        else if(kind==SW_BACKUP)kind=SW_DIRECT(DOCUMENT);
    }
    symbol(x,y,kind,side,tint);
}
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
    /* Recessed white ledger; the space outside each group stays warm grey. */
    setup_bevel(x,y,w,h,setup_fill(),1);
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
/* Fine, inset separators avoid cutting through either bevel or a focus box. */
static inline void setup_rule(int x,int y,int w) {
    rect(x+8,y,w-16,1,high_contrast?ink:0xd3d0cb);
}
static inline void setup_separator(int x,int y,int w) {
    rect(x,y,w,1,line);
    rect(x,y+1,w,1,high_contrast?line:SC_HIGHLIGHT);
}
static inline void setup_sidebar(const char *label,int current,int count) {
    int x=SW_RAIL_X,y=SW_RAIL_Y,w=SW_RAIL_W,h=SW_RAIL_H;
    setup_bevel(x,y,w,h,panel,1);
    for(int j=2;j<h-2;j++) {
        u32 c=high_contrast?panel:blend(0x0b295d,0x325e8e,255u*(u32)(j-2)/(u32)(h-5));
        rect(x+2,y+j,w-4,1,c);
    }
    u32 fg=high_contrast?ink:0xd5e3f3;
    text(x+12,y+6,label,fg);
    if(current>=0 && current<count) {
        char step[16];snprintf(step,sizeof(step),"%02d / %02d",current+1,count);
        pref_right(x+w-12,y+6,82,step,fg);
    }
}
static inline void setup_step(const char *label,int done,int selected,int index) {
    int x=SW_RAIL_X,y=SW_RAIL_Y+28+index*SW_STEP_H;
    u32 normal=high_contrast?ink:SC_HIGHLIGHT,selected_text=high_contrast?panel:SC_INK;
    if(selected) rect(x+7,y-2,SW_RAIL_W-14,22,high_contrast?ink:0xe5ebed);
    char number[8];snprintf(number,sizeof(number),"%02d",index+1);
    text(x+13,y,number,selected?(high_contrast?panel:SC_BLUE):(high_contrast?ink:0xd0e0f1));
    text(x+42,y,label,selected?selected_text:normal);
    if(done)pref_check(x+SW_RAIL_W-22,y+5,normal);
}
static inline void setup_frame(const char *label,int icon) {
    int x=SW_X,y=SW_Y,w=SW_W,h=SW_H;
    setup_bevel(x,y,w,h,panel,0);
    for(int j=0;j<w-6;j++) {
        int k=255*j/(w-7);
        u32 c=k<135?blend(0x0a2867,0x234c88,(u32)(255*k/135)):
                    blend(0x234c88,0x819ec1,(u32)(255*(k-135)/120));
        rect(x+3+j,y+3,1,22,high_contrast?ink:c);
    }
    u32 caption=high_contrast?panel:SC_HIGHLIGHT;
    setup_icon(x+7,y+5,icon,17,caption);text(x+30,y+4,label,caption);
    /* These are mandatory sessions, not ordinary movable app windows.
     * Do not draw fake title-bar '?' / close buttons with no input handler. */
    for(int j=0;j<w-10;j++){
        int k=255*j/(w-11);
        u32 c=k<166?blend(SC_HIGHLIGHT,0xf7f8f6,(u32)(255*k/166)):
                    blend(0xf7f8f6,0xd7dedf,(u32)(255*(k-166)/89));
        rect(x+5+j,y+28,1,80,high_contrast?panel:c);
    }
    setup_separator(x+4,y+108,w-8);
    setup_separator(x+10,502,w-20);
}
#endif
