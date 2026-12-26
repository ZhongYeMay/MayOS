/* Installed Linux64 preferences, drawn directly on the desktop's client surface.
 * Keep the legacy boot/MayKernel settings code independent of X11 and libc.
 * All coordinates below are desktop units, never framebuffer pixels. */
#ifndef MAYOS_INSTALLED_SETTINGS_H
#define MAYOS_INSTALLED_SETTINGS_H

#define S(zh,en) pointer_label((zh),(en))
#include "appearance_presets.h"
#include "../../kernel/appearance_thumb.h"
_Static_assert((int)APPEARANCE_COUNT==(int)MAY_THEME_PICTURE_SLOTS,"theme thumbnail slots");

typedef enum {
    PREF_SEARCH, PREF_PAGE, PREF_RENAME, PREF_SYNC, PREF_THEME, PREF_ACCENT,
    PREF_BACKGROUND, PREF_BRAND, PREF_CONTRAST, PREF_RESET, PREF_SCALE,
    PREF_PERSONAL_PAGE, PREF_THEME_APPLY, PREF_THEME_IMPORT,
    PREF_MODE, PREF_MODE_PAGE, PREF_MODE_SELECT, PREF_VOLUME, PREF_SLIDER, PREF_AUDIO_SCAN, PREF_AUDIO_MUTE, PREF_NET_REVEAL,
    PREF_NET_REFRESH, PREF_BROWSER, PREF_POINTER_STYLE, PREF_POINTER_SIZE,
    PREF_SOURCE, PREF_APPLY_CURSOR, PREF_LANGUAGE, PREF_CANCEL, PREF_APPLY,
    PREF_CHECK, PREF_DOWNLOAD, PREF_TIME_FORMAT, PREF_TIME_ZONE, PREF_TIME_SHIFT,
    PREF_HW_DEVICES, PREF_HW_SCAN, PREF_HW_SELECT, PREF_HW_NEXT, PREF_WIFI, PREF_WIFI_NET, PREF_WIFI_AUTO, PREF_DISC, PREF_ASSIST,
    PREF_FEATURE_PATCH_VERIFY, PREF_USER_BACKUP, PREF_INPUT_OPTIONS
} PrefAction;
typedef struct {
    int x, y, w, h;
    PrefAction action;
    int value;
} PrefTarget;
typedef struct {
    int x, y, w, h, extra;
} PrefPane;
static const int pref_order[] = {
    SETTINGS_GENERAL, SETTINGS_DISPLAY, SETTINGS_SOUND, SETTINGS_NETWORK,
    SETTINGS_PERSONAL, SETTINGS_POINTER, SETTINGS_LANGUAGE,
    SETTINGS_UPDATES, SETTINGS_ABOUT, SETTINGS_CREDITS, SETTINGS_DATETIME, SETTINGS_HARDWARE
};
_Static_assert(sizeof(pref_order) / sizeof(*pref_order) == SETTINGS_TAB_COUNT,
               "Missing settings category");
static PrefTarget pref_targets[48];
static int pref_count, pref_body, pref_result, pref_logo_x, pref_logo_y;
static int pref_network_ready;
static int pref_personal_page;
static u32 pref_network_time;
static MayNetworkSnapshot pref_network;
static void settings_browser_open(void);
int platform_input_options_ready(void);
int platform_input_options_open(int chinese);
int platform_feature_patch_ready(void);
int platform_feature_patch_open(void);
int platform_backup_ready(void);
int platform_backup_open(void);

static u32 pref_tint(void) {
    return accent_choice || high_contrast ? accent : dark ? 0x9cbdff : 0x245ba7;
}
static u32 pref_card_color(void) { return dark ? 0x1c1c20 : 0xf3f3f6; }
static u32 pref_selected(void) { return blend(panel, pref_tint(), dark ? 49 : 31); }
static void pref_card(int x, int y, int w, int h) {
    soft_roundrect(x,y,w,h,13,high_contrast ? line : blend(panel,line,144));
    soft_roundrect(x+1,y+1,w-2,h-2,12,pref_card_color());
}
static void pref_rule(int x, int y, int w) {
    rect(x+14,y,w-28,1,high_contrast ? line : blend(pref_card_color(),ink,25));
}
static void pref_fit(int x, int y, int w, const char *label, u32 color) {
    if (text_width(label) <= w) { text(x,y,label,color); return; }
    char shown[144];
    int width = 0;
    const char *at=label;
    while (*at) {
        const char *next=at;
        width += app_advance(may_utf8_next(&next));
        if (width + APP_CELL*3 > w || next-label > (int)sizeof(shown)-4) break;
        at=next;
    }
    memcpy(shown,label,(u32)(at-label));
    copy(shown+(at-label),"...",4);
    text(x,y,shown,color);
}
static void pref_right(int right, int y, int max, const char *value, u32 color) {
    int width=text_width(value);
    pref_fit(right-(width<max?width:max),y,max,value,color);
}
/* Register the actual painted hit area. Disabled and invisible controls never
 * enter keyboard traversal. A tab change invalidates the old order immediately. */
static int pref_target(int x, int y, int w, int h, PrefAction action, int value) {
    if (pref_count >= (int)(sizeof(pref_targets)/sizeof(*pref_targets))) return 0;
    int index=pref_count++;
    pref_targets[index]=(PrefTarget){x,y,w,h,action,value};
    return focus == 1 && !top_panel && !modal && !start_open && active_menu < 0 &&
           inside(mx,my,x,y,w,h);
}
static void pref_button(int x, int y, int w, const char *label, PrefAction action,
                        int value, int primary) {
    int hover=pref_target(x,y,w,28,action,value);
    u32 base=primary?pref_tint():blend(pref_card_color(),ink,dark?18:24);
    soft_roundrect(x,y,w,28,8,hover ? blend(base,primary?on_accent:ink,26) : base);
    if (text_width(label)<=w-10) center_text(x,w,y+5,label,primary?on_accent:ink);
    else pref_fit(x+6,y+5,w-12,label,primary?on_accent:ink);
}
static void pref_group(int x, int y, int w, int count, const char *const *labels,
                       int current, PrefAction action) {
    soft_roundrect(x,y,w,32,10,dark?0x111114:0xe4e4e9);
    for (int i=0;i<count;i++) {
        int left=x+w*i/count, size=x+w*(i+1)/count-left;
        int hover=pref_target(left,y,size,32,action,i);
        if (i==current || hover)
            soft_roundrect(left+2,y+2,size-4,28,8,i==current ?
                           (dark ? 0x414149 : 0xffffff) : selected_fill);
        center_text(left,size,y+7,labels[i],i==current || hover ? ink : muted);
    }
}
static void pref_check(int x, int y, u32 color) {
    stroke(x,y+4,x+4,y+8,2,color);
    stroke(x+4,y+8,x+11,y,2,color);
}
static void pref_toggle(int x, int y, int w, const char *name, int value, PrefAction action) {
    int hover=pref_target(x+4,y,w-8,36,action,0);
    text(x+16,y+9,name,hover ? pref_tint() : ink);
    int left=x+w-50;
    soft_roundrect(left,y+9,34,18,9,value ? pref_tint() : dark ? 0x55555c : 0x8a8a93);
    soft_roundrect(left+(value?18:2),y+11,14,14,7,value && dark ? 0x141418 : 0xffffff);
}
static void pref_info(int x, int y, int w, const char *name, const char *value) {
    text(x+16,y,name,muted);
    pref_right(x+w-16,y,w-48-text_width(name),value,ink);
}
static void pref_link(int x, int y, int w, int h, int icon, int page, const char *detail) {
    int over=pref_target(x+4,y+2,w-8,h-4,PREF_PAGE,page);
    if (over) soft_roundrect(x+4,y+2,w-8,h-4,9,selected_fill);
    int mid=y+h/2;
    symbol(x+16,mid-9,icon,18,pref_tint());
    text(x+45,mid-9,settings_label(page),ink);
    pref_right(x+w-36,mid-9,w-98-text_width(settings_label(page)),detail,muted);
    stroke(x+w-23,mid-4,x+w-19,mid,2,muted);
    stroke(x+w-19,mid,x+w-23,mid+4,2,muted);
}
/* An actual miniature of the desktop. Never show a wallpaper as loaded
 * unless the corresponding local decoder has produced a complete frame. */
static void pref_screen(int x, int y, int w, int h, int night, int style) {
    const u32 *image=NULL;
    /* Match the installed desktop: no invented image when Bing has no cache. */
    if (style==DESKTOP_BING) {
        image=high_contrast?NULL:wallpaper_date[0]?daily_wallpaper:factory_frame();
        if (!image) { rect(x,y,w,h,bg);return; }
    } else if (!high_contrast) {
        int slot=appearance_slot(style);
        if (style==DESKTOP_FACTORY || slot>=0)
            image=slot>=0 && local_slot==slot && local_picture_ready?local_wallpaper:factory_frame();
        else if (style==DESKTOP_MIKU && desktop_style==DESKTOP_MIKU && miku_wallpaper_ready)
            image=daily_wallpaper;
    }
    const u32 base=night?0x10111b:0xe8ebf4;
    u32 tone=style==DESKTOP_MIKU?MAY_MIKU_AQUA:night?0x879fe1:0x6f96cb;
    for (int j=0;j<h;j++) {
        if (image) {
            for (int i=0;i<w;i++)
                rect(x+i,y+j,1,1,image[(j*H/h)*W + i*W/w]);
        } else {
            u32 row=style==DESKTOP_SOLID ? (night?MAY_DARK_BACKGROUND:0xf5f5f6) :
                    blend(base,tone,(u32)((h-j)*58/h));
            rect(x,y+j,w,1,row);
        }
    }
    if (!image && style==DESKTOP_GRID) {
        for (int j=0;j<h;j+=8) rect(x,y+j,w,1,blend(base,tone,100));
        for (int i=0;i<w;i+=8) rect(x+i,y,1,h,blend(base,tone,100));
    } else if (!image && style!=DESKTOP_SOLID) {
        for (int i=0;i<w;i++) {
            int a=(w-i)*h/(w*3)+(i*i*h)/(w*w*3);
            rect(x+i,y+a,1,1,blend(base,tone,175));
            rect(x+i,y+h-h/5-a/2,1,1,blend(base,tone,118));
        }
    }
}
static void pref_monitor(int x, int y) {
    soft_roundrect(x+55,y+61,13,13,3,muted);
    soft_roundrect(x+40,y+72,43,3,1,muted);
    soft_roundrect(x,y,123,67,7,blend(ink,pref_card_color(),111));
    soft_roundrect(x+1,y+1,121,65,6,0x050509);
    pref_screen(x+4,y+4,115,59,dark,desktop_style);
    if (desktop_style!=DESKTOP_FACTORY && desktop_style!=DESKTOP_BING && appearance_slot(desktop_style)<0)
        linux_wordmark(x+39,y+26,46,dark?0xf3f3fb:0x101118);
}
static int pref_sidebar(const Window *w) {
    int left=w->x+1, top=w->y+SETTINGS_ORIGIN, h=w->h-SETTINGS_ORIGIN-1;
    int side=w->w>=1000 ? 236 : 200;
    int x=left+11, width=side-22;
    int row=(h-46-3*22-4)/SETTINGS_TAB_COUNT;
    if (row>37) row=37;
    rect(left,top,side,h,dark?0x161619:0xf6f6f8);
    rect(left+side-1,top,1,h,dark?0x29292e:line);
    int y=top+12;
    int hover=pref_target(x,y,width,30,PREF_SEARCH,0);
    soft_roundrect(x,y,width,30,9,settings_search_active ? pref_tint() : hover ? muted : line);
    soft_roundrect(x+1,y+1,width-2,28,8,dark?0x0e0e11:0xffffff);
    symbol(x+9,y+7,19,16,muted);
    if (settings_search_active || settings_search[0]) {
        text(x+32,y+6,settings_search,ink);
        if (settings_search_active)
            rect(x+33+text_width(settings_search),y+7,1,16,pref_tint());
        if (settings_search[0]) symbol(x+width-22,y+8,14,14,muted);
    } else pref_fit(x+32,y+6,width-39,L(SEARCH_SETTINGS),muted);
    y+=34;
    const int icons[]={1,23,24,8,25,26,27,28,5,0,LINUX_ICON_DIRECT+LINUX_ICON_CLOCK,11};
    _Static_assert(sizeof(icons)/sizeof(*icons)==SETTINGS_TAB_COUNT, "Missing settings icon");
    const char *headings[]={S("设备","Device"),S("个性化","Personal"),S("系统","System")};
    int count=0;
    for (int n=0;n<SETTINGS_TAB_COUNT;n++) {
        int i=pref_order[n];
        if (settings_search[0]) {
            if (!settings_match(i)) continue;
            if (!count) { text(x+7,y+4,S("搜索结果","Results"),muted); y+=26; }
        } else if (n==0 || n==4 || n==7) {
            text(x+7,y+4,headings[n==0?0:n==4?1:2],muted);
            y+=22;
        }
        int active=settings_search_active ? count==pref_result : i==settings_tab;
        int over=pref_target(x,y,width,row-1,PREF_PAGE,i);
        if (active || over)
            soft_roundrect(x,y,width,row-1,8,active?pref_selected():selected_fill);
        int mid=y+(row-1)/2;
        u32 tint=active?pref_tint():over?ink:muted;
        if (i==SETTINGS_POINTER) {
            /* Seven-segment outline arrow in the same scale as other glyphs. */
            int xx=x+11,yy=mid-7;
            int pts[][2]={{0,0},{12,6},{7,8},{10,14},{7,15},{4,9},{0,13},{0,0}};
            for (int k=0;k<7;k++)
                stroke(xx+pts[k][0],yy+pts[k][1],xx+pts[k+1][0],yy+pts[k+1][1],1,tint);
        } else symbol(x+9,mid-9,icons[i],18,tint);
        pref_fit(x+36,mid-9,width-42,settings_label(i),active?pref_tint():ink);
        y+=row;
        count++;
    }
    if (!count) text(x+7,y+12,S("没有匹配项目","No results"),muted);
    return side;
}
static void pref_general(PrefPane p) {
    int x=p.x,y=p.y,w=p.w, extra=p.extra;
    int card=105+extra/4;
    pref_card(x,y,w,card);
    pref_monitor(x+18,y+(card-75)/2);
    int ty=y+(card-76)/2;
    if (!strcmp(device,"MayOS Workstation")) reference_text(x+164,ty,device,ink,0);
    else pref_fit(x+164,ty+4,w-179,device,ink);
    char name[96];
    snprintf(name,sizeof(name),"%s  ·  MayOS %s",profile_name,MAYOS_VERSION);
    pref_fit(x+164,ty+28,w-182,name,muted);
    pref_button(x+164,ty+52,143,S("重命名会话设备","Rename for session"),PREF_RENAME,0,0);
    y+=card+12+extra/12;
    int row=40+extra/12;
    pref_card(x,y,w,row*3);
    MayDisplayInfo info;
    display_get_info(&info);
    char value[58];
    snprintf(value,sizeof(value),"%u × %u  ·  %u%%",info.width,info.height,info.scale_percent);
    pref_link(x,y,w,row,23,SETTINGS_DISPLAY,value);
    pref_rule(x,y+row,w);
    pref_link(x,y+row,w,row,25,SETTINGS_PERSONAL,dark?L(DARK):L(LIGHT));
    pref_rule(x,y+row*2,w);
    pref_link(x,y+row*2,w,row,28,SETTINGS_LANGUAGE,languages[display_language].name);
    y+=3*row+12+extra/12;
    int h=74+extra/6;
    pref_card(x,y,w,h);
    int label=y+(h-45)/2;
    text(x+16,label,S("设置与存储","Preferences & storage"),ink);
    text(x+16,label+25,disk_ready?S("配置保存在本机","Profile stored locally"):
         S("仅保留本次会话的设置，重启后还原。","Session only. Settings reset on restart."),muted);
    if (disk_ready)
        pref_button(x+w-225,y+(h-28)/2,104,S("同步磁盘","Sync disk"),PREF_SYNC,0,0);
    pref_button(x+w-113,y+(h-28)/2,99,S("关于本机","About"),PREF_PAGE,SETTINGS_ABOUT,0);
}
/* Tiles use only the real factory frame or a validated local picture.
 * The owner can override a prepared theme through Settings / Wallpaper. */
static void pref_theme_thumbnail(int x,int y,int w,int h,const u32 *picture,int iw,int ih) {
    soft_roundrect(x,y,w+2,h+2,5,blend(pref_card_color(),line,195));
    if (!picture) {
        soft_roundrect(x+1,y+1,w,h,4,dark?0x141417:0xe7e7ea);
        center_text(x+1,w,y+(h-APP_GLYPH_HEIGHT)/2+1,
                    high_contrast?S("预览已隐藏","Preview hidden"):S("未设置壁纸","No local wallpaper"),muted);
        return;
    }
    for (int row=0;row<h;row++) {
        const u32 *line_pixels=picture+((2*row+1)*ih/(2*h))*iw;
        for (int col=0;col<w;col++)
            rect(x+1+col,y+1+row,1,1,line_pixels[(2*col+1)*iw/(2*w)]);
    }
}
static const char *appearance_preset_name(int slot) {
    return S(appearance_presets[slot].zh,appearance_presets[slot].en);
}
static void pref_theme_catalog(int x,int y,int w) {
    text(x+2,y,S("出厂主题","Factory theme"),muted);
    y+=21;
    int over=pref_target(x,y,w,66,PREF_THEME_APPLY,0);
    pref_card(x,y,w,66);
    pref_theme_thumbnail(x+9,y+5,96,54,high_contrast?NULL:factory_frame(),W,H);
    pref_fit(x+118,y+12,w-223,appearance_preset_name(0),over?pref_tint():ink);
    pref_fit(x+118,y+34,w-133,S("黑色背景，白色 MayOS 字标","Black background and white MayOS wordmark"),muted);
    if (!appearance_theme) pref_right(x+w-13,y+12,100,S("使用中","Active"),pref_tint());
    y+=77;
    text(x+2,y,S("动漫主题","Anime themes"),muted);
    pref_right(x+w-2,y,w-117,S("点击切换 · 可替换壁纸","Select a theme · wallpaper can be replaced"),muted);
    y+=22;
    enum { COLS=4,GAP=8,CARD_H=80,THUMB_W=96,THUMB_H=54 };
    for (int i=1;i<APPEARANCE_COUNT;i++) {
        int col=(i-1)%COLS;
        int available=w-(COLS-1)*GAP;
        int tx=x+available*col/COLS+GAP*col;
        int tw=available*(col+1)/COLS-available*col/COLS;
        int top=y+(CARD_H+GAP)*((i-1)/COLS);
        int active=appearance_theme==i;
        int hover=pref_target(tx,top,tw,CARD_H,PREF_THEME_APPLY,i);
        pref_card(tx,top,tw,CARD_H);
        if (active || hover)
            soft_roundrect(tx+1,top+1,tw-2,CARD_H-2,12,active?pref_selected():selected_fill);
        pref_theme_thumbnail(tx+(tw-THUMB_W-2)/2,top+3,THUMB_W,THUMB_H,
                             high_contrast?NULL:platform_appearance_preview(i),MAY_THEME_THUMB_W,MAY_THEME_THUMB_H);
        if (active) {
            soft_roundrect(tx+tw-18,top+5,14,14,7,pref_tint());
            pref_check(tx+tw-17,top+7,on_accent);
        }
        const char *name=appearance_preset_name(i);
        int name_width=text_width(name);
        pref_fit(tx+(name_width<tw-10?(tw-name_width)/2:5),top+60,tw-10,name,
                 active?pref_tint():ink);
    }
}
static void pref_wallpaper_sources(int x,int y,int w) {
    char saved[86];
    const char *state;
    if (high_contrast) state=S("高对比度下暂停图片壁纸","Image wallpapers paused in high contrast");
    else if (!platform_bing_is_enabled()) state=S("点选 Bing 启用","Select Bing to enable");
    else if (!wallpaper_date[0]) {
        if (desktop_style!=DESKTOP_BING) state=S("本次会话未载入照片","No photo loaded this session");
        else state=factory_frame()?S("暂无缓存，使用出厂壁纸","No cached photo · using factory wallpaper")
                                  :S("暂无照片，使用纯色背景","No photo available · using solid background");
    }
    else {
        snprintf(saved,sizeof(saved),"%s %.4s-%.2s-%.2s",S("本机缓存","Cached photo"),
                 wallpaper_date,wallpaper_date+4,wallpaper_date+6);
        state=saved;
    }
    pref_card(x,y,w,50);
    pref_fit(x+14,y+8,w-150,S("MayOS 黑底白字","MayOS factory wallpaper"),ink);
    pref_fit(x+14,y+28,w-150,S("内置本地图片，无需联网","Built-in local image · no network"),muted);
    pref_button(x+w-118,y+11,103,desktop_style==DESKTOP_FACTORY?S("使用中","Active"):S("使用","Use"),
                PREF_BACKGROUND,DESKTOP_FACTORY,desktop_style==DESKTOP_FACTORY);
    y+=59;
    pref_card(x,y,w,50);
    text(x+14,y+8,S("Bing 每日","Bing daily"),ink);
    pref_fit(x+14,y+28,w-150,state,muted);
    pref_button(x+w-118,y+11,103,desktop_style==DESKTOP_BING && platform_bing_is_enabled()
                ?S("使用中","Active"):S("使用","Use"),PREF_BACKGROUND,DESKTOP_BING,
                desktop_style==DESKTOP_BING && platform_bing_is_enabled());
    y+=59;
    int slot=appearance_theme;
    int style=slot?DESKTOP_ANIME_FIRST+slot-1:DESKTOP_LOCAL;
    int available=platform_appearance_picture_available(slot);
    const char *local=desktop_style==style && local_picture_ready?S("本地图片正在使用","Local image active"):
                      available?S("本地图片可直接使用","Local wallpaper ready"):S("未设置壁纸，使用出厂图片","No local image · using factory wallpaper");
    pref_card(x,y,w,54);
    pref_fit(x+14,y+8,w-250,slot?appearance_preset_name(slot):S("我的本地图片","My local image"),ink);
    pref_fit(x+14,y+30,w-34,local,muted);
    pref_button(x+w-224,y+5,105,S("导入／预览","Import / preview"),PREF_THEME_IMPORT,slot,0);
    if (available) pref_button(x+w-115,y+5,100,S("使用","Use"),PREF_BACKGROUND,style,desktop_style==style);
    y+=63;
    if (platform_appearance_legacy_available()) {
        pref_card(x,y,w,47);
        pref_fit(x+13,y+9,w-140,S("以前导入的本地图片","Previously imported local image"),ink);
        pref_fit(x+13,y+27,w-140,S("切换与复原不会删除它","Switching and reset do not delete it"),muted);
        pref_button(x+w-115,y+9,100,desktop_style==DESKTOP_MIKU?S("使用中","Active"):S("使用","Use"),
                    PREF_BACKGROUND,DESKTOP_MIKU,desktop_style==DESKTOP_MIKU);
    }
}
static void pref_theme_accessibility(int x,int y,int w) {
    pref_card(x,y,w,72);
    pref_toggle(x,y,w,S("高对比度并减少动态效果","High contrast and reduced motion"),high_contrast,PREF_CONTRAST);
    pref_rule(x,y+36,w);
    pref_toggle(x,y+36,w,S("显示 MayOS 标识","Show MayOS logo"),show_brand,PREF_BRAND);
    y+=82;
    pref_card(x,y,w,44);
    const char *modes[]={L(LIGHT),L(DARK)};
    text(x+13,y+14,S("窗口明暗","Window appearance"),ink);
    pref_group(x+w-199,y+6,185,2,modes,dark,PREF_THEME);
    y+=54;
    pref_card(x,y,w,46);
    text(x+15,y+14,S("强调色","Accent"),ink);
    for (int i=0;i<7;i++) {
        int left=x+w-14-(7-i)*36;
        int hover=pref_target(left,y+5,35,36,PREF_ACCENT,i);
        if (i==accent_choice || hover) {
            soft_roundrect(left+2,y+8,30,30,15,i==accent_choice?ink:muted);
            soft_roundrect(left+4,y+10,26,26,13,pref_card_color());
        }
        soft_roundrect(left+6,y+12,22,22,11,theme_accent(dark,i));
        if (i==accent_choice) pref_check(left+12,y+19,on_accent);
    }
}
static void pref_appearance(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    const char *tabs[]={S("主题","Themes"),S("壁纸","Wallpaper"),S("无障碍","Accessibility")};
    pref_group(x,y,w,3,tabs,pref_personal_page,PREF_PERSONAL_PAGE);
    y+=43;
    if (pref_personal_page==0) pref_theme_catalog(x,y,w);
    else if (pref_personal_page==1) pref_wallpaper_sources(x,y,w);
    else pref_theme_accessibility(x,y,w);
}
/* The preview belongs to the shell, not the Settings window: the same
 * protection applies to View > Use automatic scaling and in fullscreen.
 * Keep it centred in the 1280×720 logical canvas when changing scale. */
enum { PREVIEW_LEFT = 478, PREVIEW_STEP = 170, PREVIEW_TOP = 386,
       PREVIEW_WIDTH = 154, PREVIEW_HEIGHT = 34 };
static int preview_keep;
static void pref_save(void);

static void display_preview_arm(void) {
    active_menu = menu_row = drag = dock_popup = -1;
    start_open = top_panel = context_open = editor_dragging = 0;
    gui_cancel_title_press();
    preview_keep = 0;
    display_trial_deadline = ticks + 1500u;
    if (!display_trial_deadline) display_trial_deadline = 1;
    display_trial_seconds = 15;
    dirty = 1;
}

static void display_preview_scale(int scale) {
    MayDisplayInfo info;
    display_get_info(&info);
    if (display_trial_deadline || scale == info.scale_mode) return;
    if (!platform_scale_fits(info.width, info.height, scale)) {
        notify(S("此比例会遮挡界面，请使用适合模式","This scale would clip the display. Use Fit."));
        return;
    }
    trial_old_scale = info.scale_mode;
    display_set_scale_mode(scale);
    display_preview_arm();
    serial("MayOS: scale preview started (15 s)\n");
}

static void display_trial_finish(int keep) {
    if (!display_trial_deadline) return;
    if ((i32)(display_trial_deadline - ticks) <= 0) keep = 0;
    display_trial_deadline = 0;
    dirty = 1;
    if (trial_old_scale >= 0) {
        int before = trial_old_scale;
        trial_old_scale = -1;
        if (!keep) display_set_scale_mode(before);
        else pref_save();
    } else {
        int result = platform_display_finish(keep);
        if (result < 0) {
            notify(S("无法确认当前显示模式，请检查显示器","Display mode not confirmed. Check the monitor."));
            serial("MayOS: display preview verification failed\n");
            return;
        }
        keep = result;
    }
    serial(keep ? "MayOS: display preview accepted\n" : "MayOS: display preview reverted\n");
}
static int display_preview_hit(int i) {
    return inside(mx,my,PREVIEW_LEFT+i*PREVIEW_STEP,PREVIEW_TOP,PREVIEW_WIDTH,PREVIEW_HEIGHT);
}
static void display_preview_click(void) {
    if (display_preview_hit(0)) display_trial_finish(0);
    else if (display_preview_hit(1)) display_trial_finish(1);
}
static void display_preview_key(int key) {
    if (key==27) display_trial_finish(0);
    else if (key=='\t') preview_keep=!preview_keep;
    else if (key==MAYOS_KEY_LEFT) preview_keep=0;
    else if (key==MAYOS_KEY_RIGHT) preview_keep=1;
    else if (key=='\n' || key==' ') display_trial_finish(preview_keep);
}
static void display_preview_draw(void) {
    MayDisplayInfo info;
    display_get_info(&info);
    for (int i = 0; i < W*H; ++i) pixels[i]=blend(pixels[i],0,118);
    pref_card(424,272,432,176);
    center_text(424,432,292,S("保留新的显示设置？","Keep these display settings?"),ink);
    char status[144];
    snprintf(status,sizeof(status),"%u × %u   ·   %u%%",info.width,info.height,info.scale_percent);
    center_text(424,432,318,status,muted);
    snprintf(status,sizeof(status),S("%u 秒后自动恢复，按 Esc 立即恢复","Reverting in %u s. Esc to revert now."),display_trial_seconds);
    center_text(424,432,347,status,pref_tint());
    for (int i=0; i<2; ++i) {
        int x=PREVIEW_LEFT+PREVIEW_STEP*i;
        int selected=preview_keep==i;
        u32 base=selected?pref_tint():blend(pref_card_color(),ink,28);
        u32 label=selected?on_accent:ink;
        soft_roundrect(x,PREVIEW_TOP,PREVIEW_WIDTH,PREVIEW_HEIGHT,9,
                       display_preview_hit(i)?blend(base,label,28):base);
        center_text(x,PREVIEW_WIDTH,PREVIEW_TOP+8,i?S("保留更改","Keep changes"):S("恢复原设置","Revert"),label);
    }
}

static int pref_mode_page, pref_mode_pages;
static PrefTarget pref_mode_area;
static u32 pref_mode_revision;

static void pref_mode_turn(int step) {
    int page = pref_mode_page + step;
    if (page >= 0 && page < pref_mode_pages) {
        pref_mode_page = page;
        settings_focus = -1;
        dirty = 1;
    }
}

static int pref_mode_list(int x, int y, int w, int bottom, const MayDisplayInfo *info,
                          const MayDisplayMode *choices, int count, u32 revision) {
    int rows = (bottom-y-34)/32;
    if (rows < 1) return 0;
    if (rows > 2) rows = 2;
    int span = rows*3;
    pref_mode_pages = (count + span-1)/span;
    if (pref_mode_revision != revision || pref_mode_page >= pref_mode_pages) {
        pref_mode_revision = revision;
        pref_mode_page = 0;
        settings_focus = -1;
    }
    pref_mode_area = (PrefTarget){x,y,w,28+rows*32,PREF_MODE_PAGE,0};
    const char *heading = S("分辨率 · 仅本次会话","Resolution · This session");
    pref_fit(x,y+3,w-(pref_mode_pages > 1 ? 125 : 0),heading,muted);
    if (pref_mode_pages > 1) {
        char page[32];
        snprintf(page,sizeof(page),"%d / %d",pref_mode_page+1,pref_mode_pages);
        center_text(x+w-88,56,y+5,page,muted);
        for (int i=0; i<2; ++i) {
            int left = x+w-(i ? 28 : 120), step = i ? 1 : -1;
            const char *arrow = i ? ">" : "<";
            if (pref_mode_page+step >= 0 && pref_mode_page+step < pref_mode_pages)
                pref_button(left,y,28,arrow,PREF_MODE_PAGE,step,0);
            else center_text(left,28,y+5,arrow,muted);
        }
    }
    for (int cell=0; cell<span; ++cell) {
        int i=pref_mode_page*span+cell;
        if (i >= count) break;
        int col=cell%3, xx=x+(w+8)*col/3, yy=y+32+(cell/3)*32;
        int ww=x+(w+8)*(col+1)/3-8-xx;
        MayDisplayMode d=choices[i];
        char name[64];
        int is_current=d.width==info->width && d.height==info->height;
        snprintf(name,sizeof(name),"%u × %u%s",d.width,d.height,
                 is_current ? S(" · 当前"," · Current") : "");
        if (is_current) {
            soft_roundrect(xx,yy,ww,28,8,pref_selected());
            pref_fit(xx+8,yy+5,ww-16,name,pref_tint());
        } else pref_button(xx,yy,ww,name,PREF_MODE_SELECT,i,0);
    }
    return 1;
}

static void pref_display(PrefPane p, int bottom) {
    MayDisplayInfo info;
    display_get_info(&info);
    int x=p.x,y=p.y,w=p.w,gap=13+p.extra/10,h=106+p.extra/6;
    char value[64];
    pref_card(x,y,w,h);
    pref_monitor(x+18,y+(h-75)/2);
    int ty=y+(h-76)/2;
    text(x+166,ty,S("当前显示器","Current display"),muted);
    snprintf(value,sizeof(value),"%u × %u",info.width,info.height);
    heading_text(x+166,ty+20,value,ink);
    snprintf(value,sizeof(value),"%u-bit",info.bpp);
    text(x+166,ty+54,value,muted);
    if (info.refresh_known) snprintf(value,sizeof(value),"%u Hz",info.refresh_hz);
    else copy(value,S("未报告刷新率","Refresh rate unavailable"),sizeof(value));
    pref_right(x+w-18,ty+54,w-300,value,muted);
    y+=h+gap;
    pref_card(x,y,w,113);
    snprintf(value,sizeof(value),"%u%%",info.scale_percent);
    pref_info(x,y+12,w,S("实际缩放","Effective scale"),value);
    const char *modes[]={S("自动","Auto"),"100%",S("适合","Fit"),S("填满","Fill")};
    pref_group(x+16,y+40,w-32,4,modes,info.scale_mode,PREF_SCALE);
    pref_fit(x+16,y+81,w-32,S("只改变桌面显示比例，不修改输出分辨率。","Scaling does not change the output resolution."),muted);
    y+=113+gap;
    MayDisplayMode choices[MAY_DISPLAY_OPTION_LIMIT];
    u32 revision = 0;
    int count = display_trial_deadline ? 0 : platform_display_options(choices,&revision);
    if (count > 0 && pref_mode_list(x,y,w,bottom,&info,choices,count,revision)) return;
    if (count < 0 && platform_display_has_modes()) {
        text(x,y,S("输出分辨率 · 仅本次会话","Output resolution · This session"),muted);
        pref_button(x,y+28,150,S("上一显示模式","Previous mode"),PREF_MODE,0,0);
        pref_button(x+161,y+28,150,S("下一显示模式","Next mode"),PREF_MODE,1,0);
    } else {
        pref_card(x,y,w,62);
        text(x+16,y+9,S("输出分辨率","Output resolution"),ink);
        pref_fit(x+16,y+34,w-32,display_trial_deadline ?
            S("正在预览显示设置。","Previewing display settings.") :
            count > 0 ? S("请展开窗口以查看分辨率。","Expand the window to see resolutions.") :
            S("当前会话无可切换的单屏模式。","No other single-display mode is available."),muted);
    }
}
static void pref_pointer(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    pref_card(x,y,w,113);
    const char *styles[]={S("黑色","Black"),S("白色","White")};
    const char *sizes[]={S("小","Small"),S("标准","Standard"),S("大","Large")};
    text(x+16,y+18,S("指针样式","Pointer style"),ink);
    pref_group(x+w-305,y+11,290,2,styles,cursor_style,PREF_POINTER_STYLE);
    pref_rule(x,y+56,w);
    text(x+16,y+75,S("指针大小","Pointer size"),ink);
    pref_group(x+w-305,y+68,290,3,sizes,pointer_size,PREF_POINTER_SIZE);
    y+=126+p.extra/8;
    int h=161+p.extra/5;
    pref_card(x,y,w,h);
    int ty=y+(h-138)/2;
    text(x+16,ty,S("自定义指针","Custom pointer"),ink);
    const char *sources[]={"Cursor.ppm","Cursor.cur","Cursor.ani",S("镜像导入","ISO import")};
    for (int i=0;i<POINTER_SOURCES;i++)
        pref_button(x+16+i%2*143,ty+34+i/2*36,135,sources[i],PREF_SOURCE,i,i==cursor_choice);
    const char *status=!preview_cursor.count ? S("找不到文件，或格式不支持。","File missing or unsupported.") :
         cursor_style==POINTER_CUSTOM && cursor_choice==cursor_active_source ?
         S("正在使用此自定义指针","Using this custom pointer") :
         preview_cursor.steps>1?S("动画指针预览","Animated preview"):S("静态指针预览","Static preview");
    pref_fit(x+16,ty+115,w-200,status,muted);
    int px=x+w-166, py=ty+6;
    soft_roundrect(px-5,py-5,150,94,8,panel);
    for (int row=0;row<6;row++)
        for (int col=0;col<10;col++)
            rect(px+col*14,py+row*14,14,14,(row+col)%2 ? surface_high : selected_fill);
    if (preview_cursor.count) {
        u32 frame=may_cursor_frame(&preview_cursor,ticks-cursor_preview_start);
        draw_pointer_frame(&preview_cursor.frames[frame],px+60,py+28,36);
        pref_button(px,ty+107,140,S("应用指针","Apply pointer"),PREF_APPLY_CURSOR,0,1);
    } else center_text(px,140,py+32,S("没有预览","No preview"),muted);
    pref_button(x,y+h+12,153,S("还原默认指针","Default pointer"),PREF_POINTER_STYLE,-1,0);
}
static int pref_hw_kind, pref_hw_index;
#include "wifi_settings.h"
#include "driver_disc_settings.h"
#include "wifi_assistant.h"
static void pref_network_page(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    if (hw_build()) {
        if (wf_help) { wa_render(p); return; }
        if (!wf_ip) {
            wf_render(p);
            int state=wf_snapshot.state;
            if (!wf_view && !wf_child.pid && state!=WF_ABSENT && state!=WF_BLOCKED && state!=WF_UNMANAGED)
                pref_button(x+w-147,y+(74+p.extra/8)/2-14,132,S("兼容助手","Assistant"),PREF_ASSIST,WA_OPEN,0);
            return;
        }
        pref_button(x+w-110,y-42-p.extra/16,110,"Wi-Fi",PREF_WIFI,WF_SHOW_LIST,0);
    }
    if (!pref_snapshot_valid || (u32)(ticks-pref_network_time)>=300) {
        pref_network_ready=platform_network_snapshot(&pref_network);
        pref_network_time=ticks;
        pref_snapshot_valid=1;
    }
    int ready=pref_network_ready;
    pref_card(x,y,w,82);
    soft_roundrect(x+16,y+17,48,48,13,pref_selected());
    symbol(x+26,y+27,ready?4:13,28,pref_tint());
    text(x+79,y+17,ready?S("已分配 IP 地址","IP address assigned"):S("未分配 IP 地址","Waiting for an IP address"),ink);
    text(x+79,y+44,S("仅显示本机网卡状态，未测试互联网连接。","Local interfaces only; internet not tested."),muted);
    pref_button(x+w-110,y+26,94,S("刷新","Refresh"),PREF_NET_REFRESH,0,0);
    y+=95+p.extra/10;
    int row=36+p.extra/12;
    pref_card(x,y,w,row*5);
    const char *labels[]={S("网络接口","Interface"),"IPv4","IPv6",S("IPv4 网关","IPv4 gateway"),"DNS"};
    const char *values[]={pref_network.device,pref_network.ipv4,pref_network.ipv6,pref_network.gateway,pref_network.dns};
    for (int i=0;i<5;i++) {
        int yy=y+row*i;
        const char *value=values[i];
        int unset=!value[0] || !strcmp(value,"none") || !strcmp(value,"unassigned");
        if (unset) value=S("未检测到","Not detected");
        else if (i && !settings_reveal) value=S("已隐藏","Hidden");
        pref_info(x,yy+row/2-9,w,labels[i],value);
        if (i<4) pref_rule(x,yy+row,w);
    }
    y+=row*5+14;
    pref_button(x,y,174,settings_reveal?S("隐藏地址","Hide addresses"):S("显示地址","Show addresses"),PREF_NET_REVEAL,0,0);
    pref_button(x+w-158,y,158,browser_button(),PREF_BROWSER,0,0);
}
/* A new visit or an explicit refresh takes one snapshot. Rendering a hover,
 * focus ring or animation never polls hardware or the kernel log again. */
static MayHardware pref_hw;

static const MayHardwareDevice *pref_hw_device(int kind, int selected, int *total) {
    const MayHardwareDevice *found=NULL;
    *total=0;
    for (int i=0;i<pref_hw.count;i++) {
        const MayHardwareDevice *d=&pref_hw.devices[i];
        if (d->kind==kind && (*total)++==selected) found=d;
    }
    return found;
}
static const char *pref_hw_state(const MayHardwareDevice *d, int kind) {
    int issues=pref_hw.issues[kind];
    if (!d) {
        if (issues&MAY_HW_DENIED) return S("读取权限不足","Access denied");
        if (issues) return S("检测受限","Scan limited");
        return S("未检测到","Not detected");
    }
    if (d->missing_firmware) return S("缺少适用的固件","Firmware missing");
    if (d->binding==MAY_HW_UNBOUND) return S("未绑定驱动","No driver bound");
    if (!d->interfaces) return issues?S("接口状态未知","Interface unknown"):
                                     S("未发现接口","No interface");
    if (kind==MAY_HW_GPU) return S("已发现图形接口","DRM present");
    if (kind==MAY_HW_AUDIO) return S("已发现声卡","ALSA present");
    if (d->link==MAY_HW_LINK_UP) return S("链路已连接","Link up");
    if (d->link==MAY_HW_LINK_DOWN) return S("链路未连接","Link down");
    return S("链路状态未知","Link unknown");
}
static const char *pref_hw_hint(const MayHardwareDevice *d, int kind) {
    int issues=pref_hw.issues[kind];
    if (d && d->missing_firmware)
        return S("请核对硬件兼容版中的 Intel 无线固件。","Check Intel wireless firmware in the hardware build.");
    if (issues&MAY_HW_DENIED)
        return S("部分设备信息无权读取，不能据此判断硬件缺失。","Restricted access. Device presence may be incomplete.");
    if (pref_hw.edition==MAY_HW_BUILTIN && (!d || !d->interfaces))
        return S("精简版仅内置部分驱动，可用硬件兼容版复测。","Limited built-in drivers. Retest with the hardware build.");
    if (issues)
        return S("部分系统接口不可用，检测结果可能不完整。","Some system data is unavailable. Results may be incomplete.");
    if (!d) {
        if (kind==MAY_HW_WIFI) return S("请查看网络控制器。未绑定驱动时可能无法识别无线网卡。",
                                       "Check Network. Unbound adapters may not identify as Wi-Fi.");
        return S("检查设备连接和固件设置，或确认虚拟机已添加该设备。",
                 "Check device connections, firmware settings or VM hardware.");
    }
    if (d->binding==MAY_HW_UNBOUND)
        return S("按设备型号核对内核驱动。未绑定不代表缺少固件。","Check kernel support for this model. Firmware may not be at fault.");
    if (!d->interfaces)
        return S("驱动绑定不等于设备可用，请核对设备初始化状态。","A bound driver alone does not confirm initialization.");
    if (kind==MAY_HW_GPU)
        return S("已发现 DRM 接口，尚未测试 3D 加速。","DRM detected. 3D acceleration has not been tested.");
    if (kind==MAY_HW_AUDIO)
        return S("已发现 ALSA 声卡，请在声音设置中检查输出。","ALSA card found. Check output in Sound settings.");
    if (d->link==MAY_HW_LINK_DOWN)
        return kind==MAY_HW_WIFI?S("检查无线开关和接入点连接。","Check your radio and access point."):
                                  S("检查网线和接口的启用状态。","Check cable and interface state.");
    return S("链路状态不代表可以访问互联网。","Link state does not verify internet access.");
}
static void pref_hardware(PrefPane p) {
    if (hw_build()) {
        if (disc_page) { disc_render(p); return; }
        pref_button(p.x+p.w-136,p.y-42-p.extra/16,136,S("驱动光盘","Driver disc"),PREF_DISC,DISC_SHOW,
                    disc_snapshot.state==DISC_INSERTED || disc_snapshot.state==DISC_READY);
    }
    if (!pref_snapshot_valid) {
        may_hardware_probe(&pref_hw,"");
        pref_snapshot_valid=1;
        pref_hw_index=0;
    }
    int x=p.x,y=p.y,w=p.w, row=40+p.extra/10;
    const char *edition=pref_hw.edition==MAY_HW_COMPAT?S("硬件兼容版","Hardware build"):
        pref_hw.edition==MAY_HW_BUILTIN?S("精简版 · 内置驱动","Built-in drivers only"):
        S("未识别镜像版本","Unknown image edition");
    char info[164];
    snprintf(info,sizeof(info),"%s  ·  %s",edition,S("只读检测","Read-only scan"));
    int devices_available=platform_system_app_ready(SYSTEM_APP_DEVICES);
    pref_fit(x,y+5,w-(devices_available?270:132),info,muted);
    if (devices_available)
        pref_button(x+w-252,y,130,S("设备管理器","Device Manager"),PREF_HW_DEVICES,0,0);
    pref_button(x+w-112,y,112,S("重新检测","Scan again"),PREF_HW_SCAN,0,0);
    y+=38+p.extra/10;
    const int icons[]={4,8,23,24};
    const char *names[]={S("网络控制器","Network"),"Wi-Fi",S("显卡","Graphics"),S("音频控制器","Audio")};
    pref_card(x,y,w,row*MAY_HW_KINDS);
    int n=0;
    const MayHardwareDevice *active=NULL;
    for (int i=0;i<MAY_HW_KINDS;i++) {
        int yy=y+i*row, mid=yy+row/2, selected=i==pref_hw_kind, count;
        const MayHardwareDevice *d=pref_hw_device(i,selected?pref_hw_index:0,&count);
        if (selected) { active=d; n=count; }
        int hover=pref_target(x+4,yy+2,w-8,row-4,PREF_HW_SELECT,i);
        if (selected || hover)
            soft_roundrect(x+4,yy+2,w-8,row-4,9,selected?pref_selected():selected_fill);
        if (i) pref_rule(x,yy,w);
        symbol(x+16,mid-9,icons[i],18,selected?pref_tint():muted);
        text(x+46,mid-9,names[i],selected?pref_tint():ink);
        const char *driver=d && d->binding==MAY_HW_BOUND ? d->driver : "";
        if (count>1) snprintf(info,sizeof(info),"%d / %d   %s",selected?pref_hw_index+1:1,count,driver);
        else snprintf(info,sizeof(info),"%s",driver);
        pref_fit(x+160,mid-9,w-350,info,muted);
        pref_right(x+w-18,mid-9,160,pref_hw_state(d,i),selected?pref_tint():ink);
    }
    y+=row*MAY_HW_KINDS+12+p.extra/16;
    int kind=pref_hw_kind, h=117+p.extra/6;
    pref_card(x,y,w,h);
    if (active && active->vendor)
        snprintf(info,sizeof(info),"%s   ·   %s %04x:%04x",names[kind],hw_bus_name(active->bus),active->vendor,active->product);
    else snprintf(info,sizeof(info),"%s",names[kind]);
    pref_fit(x+16,y+13,w-253,info,ink);
    if (n>1) pref_button(x+w-221,y+9,98,S("下一设备","Next"),PREF_HW_NEXT,0,0);
    if (hw_build() && kind==MAY_HW_WIFI)
        pref_button(x+w-115,y+9,102,S("兼容助手","Assistant"),PREF_ASSIST,WA_FROM_HARDWARE,0);
    else {
        int page=kind==MAY_HW_GPU?SETTINGS_DISPLAY:kind==MAY_HW_AUDIO?SETTINGS_SOUND:SETTINGS_NETWORK;
        pref_button(x+w-115,y+9,102,kind==MAY_HW_GPU?S("显示设置","Display"):
                    kind==MAY_HW_AUDIO?S("声音设置","Sound"):S("网络设置","Network"),PREF_PAGE,page,0);
    }
    pref_rule(x,y+46,w);
    if (!active) {
        const char *text_value=pref_hw.issues[kind]?S("无法完整读取设备列表","Device list incomplete"):
            S("未找到匹配的控制器或接口","No matching controller or interface");
        snprintf(info,sizeof(info),"%s",text_value);
    } else {
        const char *driver=active->binding==MAY_HW_BOUND?active->driver:
            active->binding==MAY_HW_UNBOUND?S("未绑定","Unbound"):S("未知","Unknown");
        const char *fw=active->missing_firmware?S("缺失","Missing"):
            pref_hw.firmware_issue==MAY_HW_DENIED && !active->interfaces && kind<=MAY_HW_WIFI?
                S("权限不足","Restricted"):S("未确认","Unverified");
        const char *binding=active->binding==MAY_HW_BOUND?S("已绑定","Bound"):S("驱动","Driver");
        if (kind==MAY_HW_GPU && !strcmp(driver,"virtio-pci"))
            binding=S("总线驱动","Bus driver");
        char amount[16];
        if (!active->interfaces && pref_hw.issues[kind])
            snprintf(amount,sizeof(amount),"%s",S("未知","Unknown"));
        else snprintf(amount,sizeof(amount),"%d",active->interfaces);
        snprintf(info,sizeof(info),"%s %s   ·   %s %s   ·   %s %s",binding,driver,
                 S("接口","Interfaces"),amount,S("固件","Firmware"),fw);
    }
    pref_fit(x+16,y+56+p.extra/18,w-32,info,ink);
    pref_fit(x+16,y+84+p.extra/11,w-32,pref_hw_hint(active,kind),muted);
}
static void pref_sound(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    int bottom=p.y+p.h;
    if ((u32)(ticks-sound_mute_checked)>=100) sound_mute_refresh();
    pref_card(x,y,w,105);
    soft_roundrect(x+16,y+24,56,56,14,pref_selected());
    symbol(x+28,y+36,24,32,pref_tint());
    text(x+91,y+27,S("声音输出","Sound output"),ink);
    text(x+91,y+56,sound_level>=0 ? S("已检测到可调节的输出设备","Output volume control detected") :
         S("未检测到可调节的输出设备","No adjustable output detected"),muted);
    pref_button(x+w-134,y+38,118,S("重新检测","Scan again"),PREF_AUDIO_SCAN,0,0);
    y+=121+p.extra/8;
    pref_card(x,y,w,111);
    text(x+16,y+16,S("输出音量","Output volume"),ink);
    if (sound_level>=0) {
        char value[24];
        snprintf(value,sizeof(value),"%d%%",sound_level);
        pref_right(x+w-16,y+16,112,value,pref_tint());
        int span=w-136, fill=span*sound_level/100;
        pref_button(x+16,y+55,36,"-",PREF_VOLUME,-10,0);
        pref_target(x+68,y+55,span+1,28,PREF_SLIDER,0);
        soft_roundrect(x+68,y+66,span,6,3,line);
        soft_roundrect(x+68,y+66,fill,6,3,pref_tint());
        soft_roundrect(x+60+fill,y+61,16,16,8,ink);
        pref_button(x+w-52,y+55,36,"+",PREF_VOLUME,10,0);
    } else {
        text(x+16,y+49,S("暂不可用。请确认声卡驱动和设备访问权限。","Unavailable. Check the audio driver and device permissions."),muted);
    }
    y+=126;
    if (y+62<=bottom) {
        pref_card(x,y,w,62);
        text(x+16,y+10,S("输出静音","Output mute"),ink);
        if (sound_mute>=0) {
            pref_fit(x+16,y+35,w-170,sound_mute ?
                S("已静音，保留音量","Muted, volume preserved") :
                S("未静音","Not muted"),muted);
            pref_button(x+w-134,y+17,118,sound_mute ?
                S("取消静音","Unmute") : S("静音","Mute"),PREF_AUDIO_MUTE,sound_mute,0);
        } else {
            pref_fit(x+16,y+35,w-32,S("此输出无法单独静音","Independent mute unavailable for this output"),muted);
        }
    }
}
static void pref_about(PrefPane p) {
    int x=p.x,y=p.y,w=p.w, h=80+p.extra/7;
    pref_card(x,y,w,h);
    pref_logo_x=x+18;
    pref_logo_y=y+(h-35)/2;
    linux_wordmark(pref_logo_x,pref_logo_y,122,ink);
    reference_right_label(x+w-18,y+(h-27)/2,MAYOS_VERSION,muted);
    y+=h+12+p.extra/10;
    char memory[48];
    snprintf(memory,sizeof(memory),"%u MiB",memory_mb);
    const char *names[]={S("处理器","Processor"),S("内存","Memory"),S("内核","Kernel"),
                         S("架构","Architecture"),S("图形会话","Session")};
    const char *values[]={cpu_name,memory,platform_kernel(),"x86_64","X11"};
    int row=36+p.extra/11;
    pref_card(x,y,w,row*5);
    for (int i=0;i<5;i++) {
        pref_info(x,y+i*row+row/2-9,w,names[i],values[i]);
        if (i<4) pref_rule(x,y+(i+1)*row,w);
    }
    y+=row*5+13;
    pref_button(x,y,159,settings_label(SETTINGS_CREDITS),PREF_PAGE,SETTINGS_CREDITS,0);
    pref_button(x+w-159,y,159,L(UPDATES),PREF_PAGE,SETTINGS_UPDATES,0);
}
/* A read-only local package inspector, independent of the ISO update worker. */
static void pref_feature_patch_header(int x, int y, int width) {
    if (settings_tab==SETTINGS_UPDATES && width>=300 && platform_feature_patch_ready())
        pref_button(x+width-182,y,182,S("校验功能补丁","Verify feature patch"),PREF_FEATURE_PATCH_VERIFY,0,0);
}
static void pref_input_header(int x,int y,int width) {
    if (settings_tab==SETTINGS_LANGUAGE && width>=292 && platform_input_options_ready())
        pref_button(x+width-140,y,140,S("输入法…","Input method…"),PREF_INPUT_OPTIONS,0,0);
}
static void pref_feature_patch_action(void) {
    if (settings_tab!=SETTINGS_UPDATES) return;
    if (!platform_feature_patch_open())
        notify(S("无法打开功能补丁校验器","Could not open feature patch verifier"));
}
static void pref_backup_row(int x,int y,int w) {
    int backup=w>=340 && platform_backup_ready();
    pref_fit(x+16,y+51,w-(backup?202:32),platform_kernel(),muted);
    if (backup)
        pref_button(x+w-186,y+44,170,S("备份与恢复","Backup & recovery"),PREF_USER_BACKUP,0,0);
}
static void pref_updates(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    int busy=remote_loading || media_state==1 || media_state==3;
    pref_card(x,y,w,83);
    linux_wordmark(x+15,y+16,94,ink);
    text(x+127,y+20,MAYOS_VERSION,ink);
    pref_backup_row(x,y,w);
    if (!busy) pref_button(x+w-186,y+14,170,S("从 GitHub 检查","Check GitHub"),PREF_CHECK,0,1);
    else if (remote_loading) pref_right(x+w-16,y+19,w-250,S("正在检查…","Checking…"),muted);
    y+=95+p.extra/9;
    if (remote_loading) return;
    const char *status=remote_result==-2?S("尚未检查","Not checked") :
        remote_result<0?S("无法验证 GitHub 更新列表","Could not verify the GitHub release feed") :
        remote_result==0?S("没有更新版本","No newer version") :
        install_available?S("可安装的 MayKernel 版本","MayKernel release for selected disk"):S("发现新版本","New release available");
    if (remote_result!=1) {
        pref_card(x,y,w,104);
        text(x+16,y+14,status,ink);
        if (remote_result==-1 && remote_response[0])
            pref_fit(x+16,y+49,w-32,remote_response,muted);
        else {
            pref_fit(x+16,y+41,w-32,L(UPDATE_IMAGE),muted);
            pref_fit(x+16,y+65,w-32,L(UPDATE_CONFIRM),muted);
        }
        return;
    }
    pref_card(x,y,w,162);
    text(x+16,y+10,status,ink);
    pref_right(x+w-16,y+10,w-text_width(status)-49,remote_release.tag,muted);
    pref_fit(x+16,y+36,w-32,remote_release.name,ink);
    char meta[168];
    unsigned size=(u32)(((u64)remote_release.bytes*10u+524288u)/1048576u);
    snprintf(meta,sizeof(meta),"%s   ·   x86_64   ·   %u.%u MiB   ·   %s",
             remote_release.date,size/10,size%10,remote_release.kernel);
    pref_fit(x+16,y+60,w-32,meta,muted);
    pref_rule(x,y+87,w);
    update_notes(x+16,y+96,w-32,remote_release.summary);
    pref_fit(x+16,y+136,w-32,S("安装预计数分钟，另计重启时间","Installation takes several minutes, plus restarts."),muted);
    y+=177;
    if (media_state==1 || media_state==3) {
        char progress[64];
        snprintf(progress,sizeof(progress),"%s  %d%%",media_state==3 ? S("正在写入备用槽","Installing to spare slot") :
                 S("正在下载并校验","Downloading and verifying"),media_percent);
        text(x,y,progress,ink);
        soft_roundrect(x,y+25,w,7,3,line);
        soft_roundrect(x,y+25,w*media_percent/100,7,3,pref_tint());
    } else if (media_state==4) {
        text(x,y,S("安装完成，重启后试用新版","Installed. Restart to try the new version."),ink);
    } else if (media_state==2) {
        text(x,y,S("已校验并保存 /tmp/MayOS-update.iso","Verified and saved /tmp/MayOS-update.iso"),ink);
    } else if (remote_release.url[0]) {
        pref_button(x,y,246,install_available ? S("下载并安装 MayKernel","Download and install MayKernel") :
                    S("下载 ISO","Download ISO"),PREF_DOWNLOAD,0,1);
        if (install_available) text(x+255,y+6,update_target,muted);
        if (media_state<0) pref_right(x+w,y+6,115,S("更新失败","Update failed"),muted);
    }
}
static void pref_languages(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    text(x,y+4,L(DISPLAY_LANGUAGE),muted);
    const char *name=languages[display_language].name;
    text_face(x+w-text_width(name),y+4,name,ink,display_language);
    y+=40+p.extra/8;
    language_grid(x,y,w,language_choice,ink,muted);
    int cell=(w-LANGUAGE_GAP)/2;
    for (int i=0;i<MAY_LOCALE_COUNT;i++) {
        int xx=x+i%2*(cell+LANGUAGE_GAP),yy=y+i/2*LANGUAGE_ROW_H;
        pref_target(xx,yy,cell,LANGUAGE_CELL_H,PREF_LANGUAGE,i);
    }
    y+=4*LANGUAGE_ROW_H+10;
    if (settings_grid && settings_focus<0)
        text(x,y+5,S("Esc 返回分类","Esc to return to sidebar"),muted);
    if (display_language!=language_choice) {
        pref_button(x+w-250,y,118,L(CANCEL),PREF_CANCEL,0,0);
        pref_button(x+w-122,y,122,L(APPLY),PREF_APPLY,0,1);
    }
    pref_fit(x,y+39,w,language_save_failed ? L(SAVE_ERROR) : disk_ready ? L(CHOOSE_HINT) : L(SESSION_ONLY),
             language_save_failed ? ink : muted);
}
static const int pref_zones[]={CLOCK_SYSTEM,0,480,540};
static void pref_datetime(PrefPane p) {
    int x=p.x,y=p.y,w=p.w,gap=12+p.extra/12;
    int hero=80+p.extra/5;
    pref_card(x,y,w,hero);
    int mid=y+hero/2;
    symbol(x+17,mid-22,LINUX_ICON_DIRECT+LINUX_ICON_CLOCK,44,pref_tint());
    reference_text(x+78,mid-34,desktop_time.watch,ink,1);
    text(x+79,mid+10,desktop_time.date,muted);
    const char *formats[]={S("24 小时","24-hour"),S("12 小时","12-hour")};
    pref_group(x+w-202,mid-16,186,2,formats,clock_prefs.twelve,PREF_TIME_FORMAT);
    y+=hero+gap;
    int card=132+p.extra/7;
    pref_card(x,y,w,card);
    pref_info(x,y+10,w,S("顶栏时区","Menu bar time zone"),desktop_time.zone);
    const char *zones[]={S("跟随系统","System"),"UTC",S("北京","Beijing"),S("东京","Tokyo")};
    int selected=-1;
    for (int i=0;i<4;i++) if (clock_prefs.offset==pref_zones[i]) selected=i;
    pref_group(x+16,y+39,w-32,4,zones,selected,PREF_TIME_ZONE);
    int bottom=y+card-46;
    pref_rule(x,(y+71+bottom)/2,w);
    text(x+16,bottom+5,S("固定偏移","Fixed offset"),muted);
    const char *steps[]={"-1 h","-15 min","+15 min","+1 h"};
    const int delta[]={-60,-15,15,60};
    for (int i=0;i<4;i++) {
        int at=x+w-16-(4-i)*72;
        int next=desktop_time.offset+delta[i];
        if (desktop_time.offset_known && next>=CLOCK_MIN && next<=CLOCK_MAX)
            pref_button(at,bottom,67,steps[i],PREF_TIME_SHIFT,delta[i],0);
        else center_text(at,67,bottom+5,steps[i],muted);
    }
    y+=card+gap;
    pref_card(x,y,w,82);
    pref_info(x,y+11,w,S("自动校时","Time sync"),clock_synced_this_boot() ?
        S("本次开机后有同步记录","Sync recorded this boot") : S("未获得同步记录","No sync report available"));
    pref_rule(x,y+38,w);
    pref_fit(x+16,y+50,w-32,disk_ready ?
        S("仅调整桌面显示，不修改系统时间。","Desktop display only. System time is unchanged.") :
        S("仅对此次会话有效，不修改系统时间。","Session only. System time is unchanged."),muted);
}
static void pref_credits(PrefPane p) {
    const char *names[]={"GNU GRUB","Linux","BusyBox","musl","Fastfetch","QEMU / OVMF","Noto CJK / DejaVu"};
    const char *licenses[]={"GPL-3.0-or-later","GPL-2.0-only","GPL-2.0-only","MIT","MIT",
                           "GPL-2.0 / BSD-2-Clause-Patent","OFL / Bitstream Vera"};
    int row=40+p.extra/10;
    pref_card(p.x,p.y,p.w,row*7);
    for (int i=0;i<7;i++) {
        pref_info(p.x,p.y+i*row+row/2-9,p.w,names[i],licenses[i]);
        if (i<6) pref_rule(p.x,p.y+(i+1)*row,p.w);
    }
}
static void settings(Window *w) {
    pref_count=0;
    pref_mode_pages=0;
    int side=pref_sidebar(w);
    int top=w->y+SETTINGS_ORIGIN;
    int inner=w->w-side-2;
    int width=inner-46;
    if (width>764) width=764;
    int extra=w->h-SETTINGS_ORIGIN-400;
    extra=extra<0 ? 0 : extra>240 ? 240 : extra;
    int left=w->x+side+1+(inner-width)/2;
    int y=top+12+extra/9;
    pref_body=pref_count;
    heading_text(left,y,settings_tab==SETTINGS_NETWORK && wf_help==WF_DOWNLOAD ?
                 S("下载驱动光盘","Driver download") : settings_tab==SETTINGS_NETWORK && wf_help ?
                 S("Wi-Fi 兼容助手","Wi-Fi assistant") : settings_tab==SETTINGS_HARDWARE && disc_page ?
                 S("驱动光盘","Driver disc") : settings_tab==SETTINGS_HARDWARE ?
                 S("硬件兼容性中心","Hardware compatibility") : settings_label(settings_tab),ink);
    if (settings_tab==SETTINGS_PERSONAL)
        pref_button(left+width-165,y,165,pref_reset_armed?S("再次点击确认重置","Confirm reset"):
                    S("还原默认外观","Reset appearance"),PREF_RESET,0,pref_reset_armed);
    else if (settings_tab==SETTINGS_LANGUAGE) pref_input_header(left,y,width);
    else if (settings_tab==SETTINGS_UPDATES) pref_feature_patch_header(left,y,width);
    else if (settings_tab==SETTINGS_GENERAL) {
        const char *status=disk_ready?S("本地配置","Local profile"):S("临时会话","Temporary session");
        pref_right(left+width,y+5,222,status,muted);
        soft_roundrect(left+width-text_width(status)-14,y+11,7,7,3,
                       disk_ready ? (dark?0x81d1af:0x277757) : muted);
    }
    PrefPane pane={left,y+42+extra/16,width,w->h-SETTINGS_ORIGIN-54,extra};
    switch (settings_tab) {
        case SETTINGS_GENERAL: pref_general(pane); break;
        case SETTINGS_DISPLAY: pref_display(pane,w->y+w->h-8); break;
        case SETTINGS_PERSONAL: pref_appearance(pane); break;
        case SETTINGS_SOUND: pref_sound(pane); break;
        case SETTINGS_NETWORK: pref_network_page(pane); break;
        case SETTINGS_ABOUT: pref_about(pane); break;
        case SETTINGS_UPDATES: pref_updates(pane); break;
        case SETTINGS_LANGUAGE: pref_languages(pane); break;
        case SETTINGS_CREDITS: pref_credits(pane); break;
        case SETTINGS_POINTER: pref_pointer(pane); break;
        case SETTINGS_DATETIME: pref_datetime(pane); break;
        case SETTINGS_HARDWARE: pref_hardware(pane); break;
    }
    if (settings_focus>=pref_count-pref_body) settings_focus=-1;
    if (focus==1 && !settings_search_active && settings_focus>=0) {
        PrefTarget t=pref_targets[pref_body+settings_focus];
        rect(t.x+6,t.y+t.h-1,t.w-12,2,pref_tint());
    }
}

static void pref_save(void) {
    if (!preferences_save() && disk_ready) notify(L(SAVE_ERROR));
}
static void pref_open(int tab) {
    int assistant=tab==SETTINGS_NETWORK && hw_build() &&
        (contains(settings_search,"wififix") || contains(settings_search,"zhushou"));
    int ip=tab==SETTINGS_NETWORK && settings_search[0] &&
           (contains(settings_search,"ethernet") || contains(settings_search,"ip") ||
            contains(settings_search,"dns") || contains(settings_search,"gateway"));
    int disc=tab==SETTINGS_HARDWARE && hw_build() && settings_search[0] &&
        (contains(settings_search,"disc") || contains(settings_search,"guangpan") ||
         contains(settings_search,"iso"));
    if (tab==SETTINGS_HARDWARE && settings_search[0]) {
        if (contains(settings_search,"wifi") || contains(settings_search,"wi-fi") ||
            contains(settings_search,"wlan")) pref_hw_kind=MAY_HW_WIFI;
        else if (contains(settings_search,"gpu") || contains(settings_search,"xianka"))
            pref_hw_kind=MAY_HW_GPU;
        else if (contains(settings_search,"audio")) pref_hw_kind=MAY_HW_AUDIO;
        else pref_hw_kind=MAY_HW_NET;
    }
    settings_search_active=0;
    settings_search[0]=0;
    pref_result=pref_reset_armed=0;
    pref_mode_page=0;
    select_settings(tab);
    if (assistant) wa_action(WA_OPEN);
    if (ip) wf_ip=1;
    if (disc) disc_enter();
}
static void pref_action(PrefTarget t, int px) {
    if (t.action!=PREF_RESET) pref_reset_armed=0;
    int i=t.value;
    switch (t.action) {
    case PREF_TIME_FORMAT:
    case PREF_TIME_ZONE:
    case PREF_TIME_SHIFT: {
        ClockPrefs next=clock_prefs;
        if (t.action==PREF_TIME_FORMAT) next.twelve=i;
        else if (t.action==PREF_TIME_ZONE) next.offset=pref_zones[i];
        else if (desktop_time.offset_known) next.offset=desktop_time.offset+i;
        if (!clock_apply(next)) notify(L(SAVE_ERROR));
        break;
    }
    case PREF_SEARCH:
        wf_cancel();
        disc_cancel();
        if (px>=t.x+t.w-26 && settings_search[0]) settings_search[0]=0;
        settings_search_active=1;
        settings_focus=-1;
        pref_result=0;
        break;
    case PREF_PAGE: pref_open(i); break;
    case PREF_RENAME: begin_modal(4,-1); break;
    case PREF_SYNC: notify(sync_workspace()?S("同步完成","Synced"):L(SAVE_ERROR)); break;
    case PREF_PERSONAL_PAGE:
        if (i>=0 && i<=2) { pref_personal_page=i;settings_focus=-1; }
        break;
    case PREF_THEME_APPLY:
        if (i<0 || i>=APPEARANCE_COUNT) break;
        appearance_theme=i;
        dark=appearance_presets[i].dark;
        accent_choice=appearance_presets[i].accent;
        /* An explicit theme selection switches its wallpaper. The Bing
         * preference/cache and any manual imports still belong to the owner. */
        desktop_style=i?DESKTOP_ANIME_FIRST+i-1:DESKTOP_FACTORY;
        local_slot=-1;
        pref_save();
        break;
    case PREF_THEME_IMPORT:
        if (!platform_appearance_import_open(i)) notify(S("无法打开本地图片选择器","Could not open local image picker"));
        break;
    case PREF_THEME: dark=i; pref_save(); break;
    case PREF_ACCENT:
        accent_choice=i;
        if (i==6) serial("MayOS: Miku accent toggled\n");
        pref_save();
        break;
    case PREF_BACKGROUND:
        if (i==DESKTOP_FACTORY || i==DESKTOP_BING || appearance_slot(i)>=0 ||
            (i==DESKTOP_MIKU && platform_appearance_legacy_available())) {
            int slot=appearance_slot(i);
            if (slot>=0 && !platform_appearance_picture_available(slot)) break;
            desktop_style=i;
            local_slot=-1;
            if (i==DESKTOP_MIKU) {
                miku_wallpaper_ready=0;miku_wallpaper_retry=ticks;
                wallpaper_date[0]=0;
            }
            if (i==DESKTOP_BING && !platform_bing_is_enabled()) platform_bing_enable();
            pref_save();
        }
        break;
    case PREF_BRAND: show_brand=!show_brand; pref_save(); break;
    case PREF_CONTRAST: high_contrast=!high_contrast; pref_save(); break;
    case PREF_RESET:
        if (!pref_reset_armed) { pref_reset_armed=1; break; }
        pref_reset_armed=0;
        preferences_reset();
        notify(S("外观已恢复默认","Appearance restored"));
        break;
    case PREF_SCALE:
        display_preview_scale(i);
        break;
    case PREF_MODE_PAGE:
        if (!display_trial_deadline && settings_tab==SETTINGS_DISPLAY && (i==-1 || i==1))
            pref_mode_turn(i);
        break;
    case PREF_MODE_SELECT:
        if (!display_trial_deadline && settings_tab==SETTINGS_DISPLAY) {
            if (platform_display_select(i)) {
                display_preview_arm();
                serial("MayOS: resolution preview started (15 s)\n");
            } else notify(S("显示模式已变化或无法使用，请重新选择。",
                            "Display modes changed or are unavailable. Choose again."));
        }
        break;
    case PREF_MODE:
        if (!display_trial_deadline && platform_display_has_modes()) {
            if (platform_display_cycle(i?1:-1)) {
                display_preview_arm();
                serial("MayOS: resolution preview started (15 s)\n");
            } else notify(S("设备未接受此显示模式","The display rejected this mode"));
        }
        break;
    case PREF_SLIDER:
    case PREF_VOLUME: {
        int value=t.action==PREF_SLIDER?(px-t.x)*100/(t.w-1):sound_level+i;
        if (value<0) value=0;
        if (value>100) value=100;
        if (sound_level>=0 && value!=sound_level) {
            if (platform_audio_set_volume(value)) sound_level=platform_audio_volume();
            else notify(S("无法设置该设备的音量","Could not set output volume"));
        }
        break;
    }
    case PREF_WIFI: case PREF_WIFI_NET: case PREF_WIFI_AUTO:
        wf_action(t);
        break;
    case PREF_DISC: disc_action(t.value); break;
    case PREF_ASSIST: wa_action(i); break;
    case PREF_HW_DEVICES:
        if (!platform_system_app_open(SYSTEM_APP_DEVICES))
            notify(S("无法打开设备管理器","Could not open Device Manager"));
        break;
    case PREF_HW_SCAN:
        pref_snapshot_valid=0;
        notify(S("硬件信息已刷新","Hardware information refreshed"));
        break;
    case PREF_HW_SELECT:
        pref_hw_kind=i;
        pref_hw_index=0;
        break;
    case PREF_HW_NEXT: {
        int count;
        pref_hw_device(pref_hw_kind,0,&count);
        if (count) pref_hw_index=(pref_hw_index+1)%count;
        break;
    }
    case PREF_AUDIO_SCAN:
        sound_level=platform_audio_rescan();
        sound_mute_refresh();
        settings_focus=-1;
        break;
    case PREF_AUDIO_MUTE:
        if (settings_tab==SETTINGS_SOUND && sound_level>=0 && (i==0 || i==1)) {
            sound_mute=platform_audio_set_mute(i,!i);
            sound_mute_checked=ticks;
            if (sound_mute!=!i)
                notify(S("无法确认输出静音状态，未更改音量","Mute change could not be verified; volume not changed"));
        }
        break;
    case PREF_NET_REVEAL: settings_reveal=!settings_reveal; break;
    case PREF_NET_REFRESH: pref_snapshot_valid=0; break;
    case PREF_BROWSER: settings_reveal=0; settings_browser_open(); break;
    case PREF_POINTER_STYLE:
        cursor_style=i<0 ? POINTER_LIGHT : i;
        if (i<0) pointer_size=0;
        pref_save();
        break;
    case PREF_POINTER_SIZE: pointer_size=i; pref_save(); break;
    case PREF_SOURCE: cursor_select(i,i==POINTER_PPM); break;
    case PREF_APPLY_CURSOR:
        if (preview_cursor.count) {
            int remember=cursor_source_save(cursor_choice);
            memcpy(&custom_cursor,&preview_cursor,sizeof(custom_cursor));
            cursor_style=POINTER_CUSTOM;
            cursor_active_source=cursor_choice;
            cursor_started=ticks;
            if (remember) pref_save();
            notify(remember ? S("自定义指针已应用","Custom pointer applied") :
                   S("指针仅用于本次会话","Pointer active for this session only"));
            serial("MayOS: custom pointer applied: ");
            serial(cursor_source_names[cursor_active_source]);
            serial("\n");
        }
        break;
    case PREF_LANGUAGE:
        settings_grid=1;
        language_choice=(enum MayLocale)i;
        language_save_failed=0;
        break;
    case PREF_CANCEL: language_choice=display_language; language_save_failed=0; break;
    case PREF_APPLY: locale_apply(); break;
    case PREF_FEATURE_PATCH_VERIFY: pref_feature_patch_action(); break;
    case PREF_INPUT_OPTIONS:
        if (settings_tab==SETTINGS_LANGUAGE && !platform_input_options_open(
                display_language==MAY_ZH_HANS || display_language==MAY_ZH_HANT))
            notify(S("无法打开输入法设置","Could not open input preferences"));
        break;
    case PREF_USER_BACKUP:
        if (settings_tab==SETTINGS_UPDATES && !platform_backup_open())
            notify(S("无法打开用户数据备份","Could not open user data backup"));
        break;
    case PREF_CHECK:
        if (!remote_loading && media_state!=1 && media_state!=3) {
            if (media_state!=4) media_state=0;
            remote_update_start();
        }
        break;
    case PREF_DOWNLOAD:
        if (!remote_loading && remote_result==1 && media_state<=0 && remote_release.url[0]) {
            int started=install_available ?
                platform_install_start(remote_release.url,remote_release.sha256,remote_release.bytes,remote_release.tag):
                platform_media_start(remote_release.url,remote_release.sha256,remote_release.bytes);
            media_state=started?1:-1;
            media_percent=0;
        }
        break;
    }
}
static void settings_click(int px, int py) {
    settings_focus=-1;
    for (int i=0;i<pref_count;i++) {
        PrefTarget t=pref_targets[i];
        if (!inside(px,py,t.x,t.y,t.w,t.h)) continue;
        if (t.action!=PREF_SEARCH && t.action!=PREF_PAGE) settings_search[0]=0;
        pref_action(t,px);
        return;
    }
    settings_search[0]=0;
    pref_reset_armed=0;
}
static int settings_key(int k) {
    int backwards = k==MAYOS_KEY_SETTINGS_BACKTAB;
    if (backwards) k='\t';
    if (disc_key(k) || wf_key(k)) return 1;
    if (k==27 && wf_help && !settings_search_active) { wa_action(WA_BACK); return 1; }
    int matches[SETTINGS_TAB_COUNT], count=0, index=0;
    for (int n=0;n<SETTINGS_TAB_COUNT;n++) {
        int tab=pref_order[n];
        if (!settings_match(tab)) continue;
        if (tab==settings_tab) index=count;
        matches[count++]=tab;
    }
    if (k!='\n' && k!=' ') pref_reset_armed=0;
    if (!settings_search_active && k=='/') {
        pref_result=index;
        settings_focus=-1;
        settings_search_active=1;
        return 1;
    }
    if (settings_search_active) {
        unsigned len=strlen(settings_search);
        if (k==27 || k=='\t') {
            settings_search[0]=0;
            settings_search_active=0;
        } else if (k=='\b' && len) {
            may_utf8_backspace(settings_search);
            pref_result=0;
        } else if (k=='\n' && pref_result<count) pref_open(matches[pref_result]);
        else if (count && (k==0x101 || k==0x102))
            pref_result=(pref_result+(k==0x101?count-1:1))%count;
        else if (k>=32 && k<127 && len<16 && len+1<sizeof(settings_search)) {
            settings_search[len]=(char)k;
            settings_search[len+1]=0;
            pref_result=0;
        }
        return 1;
    }
    if (settings_tab==SETTINGS_DISPLAY && settings_focus<0 && pref_mode_pages>1 &&
        (k==0x101 || k==0x102) &&
        inside(mx,my,pref_mode_area.x,pref_mode_area.y,pref_mode_area.w,pref_mode_area.h)) {
        pref_mode_turn(k==0x101 ? -1 : 1);
        return 1;
    }
    int actions=pref_count-pref_body;
    if (k==27) {
        pref_reset_armed=settings_grid=settings_reveal=settings_search[0]=0;
        settings_focus=-1;
        language_choice=display_language;
        language_save_failed=0;
        return 0;
    }
    if (k=='\t') {
        if (backwards)
            settings_focus=settings_focus<0 || settings_focus>=actions ? actions-1 : settings_focus-1;
        else
            settings_focus=settings_focus+1>=actions ? -1 : settings_focus+1;
        return 1;
    }
    if (settings_focus>=0 && settings_focus<actions) {
        PrefTarget t=pref_targets[pref_body+settings_focus];
        if (t.action==PREF_SLIDER && (k==MAYOS_KEY_LEFT || k==MAYOS_KEY_RIGHT)) {
            t.action=PREF_VOLUME;
            t.value=k==MAYOS_KEY_LEFT?-5:5;
            pref_action(t,0);
            return 1;
        }
        if (k=='\n' || k==' ') {
            if (t.action!=PREF_SLIDER) pref_action(t,0);
            return 1;
        }
        if (k==0x101 || k==0x102 || k==MAYOS_KEY_LEFT || k==MAYOS_KEY_RIGHT) {
            int prev=k==0x101 || k==MAYOS_KEY_LEFT;
            settings_focus=(settings_focus+(prev?actions-1:1))%actions;
            return 1;
        }
    }
    if (settings_tab==SETTINGS_LANGUAGE) {
        if (k=='\n') {
            if (settings_grid) locale_apply();
            settings_grid=1;
            return 1;
        }
        if (k==MAYOS_KEY_LEFT || k==MAYOS_KEY_RIGHT || (settings_grid && (k==0x101 || k==0x102))) {
            settings_grid=1;
            language_choice=language_move(language_choice,k);
            language_save_failed=0;
            return 1;
        }
    }
    if (count && (k==0x101 || k==0x102 || k==MAYOS_KEY_HOME || k==MAYOS_KEY_END)) {
        int next=k==MAYOS_KEY_HOME?0:k==MAYOS_KEY_END?count-1:(index+(k==0x101?count-1:1))%count;
        pref_open(matches[next]);
        /* Arrowing through the sidebar must not trap focus in the language grid. */
        settings_grid=0;
        return 1;
    }
    return 0;
}
#undef S
#endif
