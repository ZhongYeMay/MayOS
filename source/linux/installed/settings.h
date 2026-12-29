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
    PREF_SEARCH, PREF_PAGE, PREF_RENAME, PREF_SYNC,
    PREF_BACKGROUND, PREF_BRAND, PREF_CONTRAST, PREF_RESET, PREF_SCALE,
    PREF_PERSONAL_PAGE, PREF_THEME_APPLY, PREF_THEME_IMPORT,
    PREF_MODE, PREF_MODE_PAGE, PREF_MODE_SELECT, PREF_VOLUME, PREF_SLIDER, PREF_AUDIO_SCAN, PREF_AUDIO_MUTE, PREF_NET_REVEAL,
    PREF_NET_REFRESH, PREF_BROWSER, PREF_POINTER_STYLE, PREF_POINTER_SIZE,
    PREF_SOURCE, PREF_APPLY_CURSOR, PREF_LANGUAGE, PREF_CANCEL, PREF_APPLY,
    PREF_CHECK, PREF_DOWNLOAD, PREF_TIME_FORMAT, PREF_TIME_ZONE, PREF_TIME_SHIFT,
    PREF_HW_DEVICES, PREF_HW_SCAN, PREF_HW_SELECT, PREF_HW_NEXT, PREF_WIFI, PREF_WIFI_NET, PREF_WIFI_AUTO, PREF_DISC, PREF_ASSIST,
    PREF_FEATURE_PATCH_VERIFY, PREF_USER_BACKUP, PREF_INPUT_OPTIONS, PREF_NATIVE_POWER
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
/* The classic control panel adds eleven categories and one optional Power shortcut. */
static PrefTarget pref_targets[64];
static int pref_count, pref_body, pref_result, pref_logo_x, pref_logo_y;
static int pref_network_ready;
static int pref_personal_page;
static u32 pref_network_time;
static MayNetworkSnapshot pref_network;
static void settings_browser_open(void);
int platform_native_power_visible(void);
int platform_native_power_open(void);
int platform_input_options_ready(void);
int platform_input_options_open(int chinese);
int platform_feature_patch_ready(void);
int platform_feature_patch_open(void);
int platform_backup_ready(void);
int platform_backup_open(void);

static u32 pref_tint(void) {
    return classic_ui() || accent_choice || high_contrast ? accent : dark ? 0x9cbdff : 0x245ba7;
}
static u32 pref_card_color(void) { return panel; }
static u32 pref_selected(void) { return hover_fill(); }
/* The same palette as the real installed desktop, including high contrast.
 * Do not infer colors from the selected wallpaper or introduce a second skin. */
static u32 pref_whiteface(void) { return classic_ui() ? bg : panel; }
static void pref_dotted(int x,int y,int w,int h,u32 color) {
    if(w<3 || h<3) return;
    for(int i=0;i<w;i+=2) { rect(x+i,y,1,1,color);rect(x+i,y+h-1,1,1,color); }
    for(int j=0;j<h;j+=2) { rect(x,y+j,1,1,color);rect(x+w-1,y+j,1,1,color); }
}
static void pref_selection(int x,int y,int w,int h,int selected,int hover) {
    if (selected) rect(x,y,w,h,selected_fill);
    else if(hover) pref_dotted(x,y,w,h,ink);
}
static void pref_card(int x, int y, int w, int h) {
    /* Etched group box, not a floating rounded modern card. */
    rect(x,y,w,h,panel);
    rect(x,y,w,1,line);rect(x,y,1,h,line);
    rect(x,y+h-1,w,1,high_contrast?ink:MAY_CLASSIC_HIGHLIGHT);
    rect(x+w-1,y,1,h,high_contrast?ink:MAY_CLASSIC_HIGHLIGHT);
    if(w>4&&h>4){rect(x+1,y+1,w-2,1,high_contrast?ink:MAY_CLASSIC_HIGHLIGHT);
                 rect(x+1,y+1,1,h-2,high_contrast?ink:MAY_CLASSIC_HIGHLIGHT);}
}
static void pref_rule(int x,int y,int w) {
    if(classic_ui()&&w<=20)return;
    rect(x+10,y,w-20,1,line);
    if(classic_ui())rect(x+10,y+1,w-20,1,high_contrast?ink:MAY_CLASSIC_HIGHLIGHT);
}
static void pref_fit(int x, int y, int w, const char *label, u32 color) {
    if (classic_ui() && w<=0) return;
    if (text_width(label) <= w) { text(x,y,label,color); return; }
    if(classic_ui() && w<APP_CELL*3)return;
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
    if(classic_ui() && max<=0)return;
    int width=text_width(value);
    pref_fit(right-(width<max?width:max),y,max,value,color);
}
/* An actual etched group label: the text interrupts the top bevel, as in
 * classic property sheets; no floating white card or promotional hero. */
static void pref_box_label(int x,int y,int w,int h,const char *title) {
    pref_card(x,y,w,h);
    if(classic_ui() && w>48){
        int tw=text_width(title);
        if(tw>w-30)tw=w-30;
        rect(x+8,y-7,tw+9,16,panel);
        pref_fit(x+12,y-9,tw,title,ink);
    }
}
static const int pref_icons[]={1,23,24,8,25,26,27,28,5,0,LINUX_ICON_DIRECT+LINUX_ICON_CLOCK,11};
_Static_assert(sizeof(pref_icons)/sizeof(*pref_icons)==SETTINGS_TAB_COUNT,"Missing settings icon");
static void pref_category_icon(int x,int y,int size,int tab,u32 tint) {
    if(tab==SETTINGS_POINTER) {
        /* Original arrow outline; the actual pointer in this panel is not recolored. */
        int points[][2]={{0,0},{12,6},{7,8},{10,14},{7,15},{4,9},{0,13},{0,0}};
        int xx=x+size/6, yy=y+size/12;
        for(int k=0;k<7;k++)
            stroke(xx+points[k][0]*size/18,yy+points[k][1]*size/18,
                   xx+points[k+1][0]*size/18,yy+points[k+1][1]*size/18,1,tint);
    } else symbol(x,y,pref_icons[tab],size,tint);
}
static int pref_matches(int tab) {
    if(classic_ui() && tab==SETTINGS_GENERAL && platform_native_power_visible() && settings_search[0] &&
       (contains("power energy battery sleep suspend wake dianyuan dianchi shuimian",settings_search) ||
        contains(S("电源 电池 睡眠","Power Battery Sleep"),settings_search)))return 1;
    return settings_match(tab);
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
    ui_bevel(x,y,w,28,classic_ui()?panel:hover?hover_fill():panel,0);
    if(classic_ui() && w>12){
        if(primary)border(x,y,w,28,ink);
        if(hover)pref_dotted(x+4,y+4,w-8,20,ink);
    } else if(primary)rect(x+3,y+24,w-6,1,pref_tint());
    if(text_width(label)<=w-10)center_text(x,w,y+5,label,ink);
    else pref_fit(x+6,y+5,w-12,label,ink);
}
static void pref_group(int x,int y,int w,int count,const char *const *labels,int current,PrefAction action) {
    int tabs=action==PREF_PERSONAL_PAGE;
    if(tabs || !classic_ui())rect(x,y+31,w,1,line);
    for(int i=0;i<count;i++){
        int left=x+w*i/count,size=x+w*(i+1)/count-left,selected=i==current;
        int hover=pref_target(left,y,size,32,action,i);
        if(classic_ui()&&!tabs){
            /* Independent, mutually exclusive radio choices; selected item
             * is not confused with keyboard/hover focus. */
            int cx=left+12,cy=y+15;
            for(int dy=-7;dy<=7;dy++)for(int dx=-7;dx<=7;dx++){
                int squared=dx*dx+dy*dy;
                if(squared>49)continue;
                u32 pixel=squared>=36?((dx+dy)<0?line:
                    high_contrast?ink:MAY_CLASSIC_HIGHLIGHT):bg;
                if(selected&&squared<=9)pixel=ink;
                rect(cx+dx,cy+dy,1,1,pixel);
            }
            pref_fit(left+24,y+7,size-28,labels[i],ink);
            if(hover)pref_dotted(left+2,y+3,size-4,26,ink);
        } else {
            ui_bevel(left,y+(selected?0:3),size-1,selected?32:29,classic_ui()?panel:hover?hover_fill():panel,0);
            if(classic_ui()){
                if(selected)rect(left+2,y+29,size-5,3,panel);
                if(hover&&!selected)pref_dotted(left+4,y+7,size-9,19,ink);
                if(text_width(labels[i])<=size-6)center_text(left,size,y+7,labels[i],ink);
                else pref_fit(left+4,y+7,size-8,labels[i],ink);
            }else{
                if(selected)rect(left+2,y+30,size-5,2,panel);
                center_text(left,size,y+7,labels[i],ink);
            }
        }
    }
}
static void pref_check(int x, int y, u32 color) {
    stroke(x,y+4,x+4,y+8,2,color);
    stroke(x+4,y+8,x+11,y,2,color);
}
static void pref_toggle(int x,int y,int w,const char *name,int value,PrefAction action) {
    int hover=pref_target(x+4,y,w-8,36,action,0);
    if(classic_ui()){
        int left=x+15,label=x+43;
        pref_fit(label,y+9,w-58,name,ink);
        ui_bevel(left,y+9,16,16,bg,1);
        if(value)pref_check(left+2,y+12,ink);
        if(hover)pref_dotted(label-2,y+5,w-48,24,ink);
    }else{
        text(x+16,y+9,name,hover?pref_tint():ink);
        int left=x+w-36;
        ui_bevel(left,y+8,18,18,bg,1);
        if(value)pref_check(left+3,y+12,ink);
    }
}
static void pref_info(int x, int y, int w, const char *name, const char *value) {
    if(classic_ui()){
        int split=w*2/5;
        pref_fit(x+16,y,split-24,name,ink);
        pref_fit(x+split+8,y,w-split-24,value,ink);
    } else {
        text(x+16,y,name,muted);
        pref_right(x+w-16,y,w-48-text_width(name),value,ink);
    }
}
/* Only Settings value rows use alternating surfaces. The shared pref_info()
 * keeps its exact width/clipping for classic setup and the installer. */
static void pref_value_row(int x,int y,int w,int height,int index,const char *name,const char *value){
    if(classic_ui() && !high_contrast && (index&1))
        rect(x+3,y+2,w-6,height-4,blend(panel,surface_high,98));
    pref_info(x,y+height/2-9,w,name,value);
}
static void pref_link(int x, int y, int w, int h, int icon, int page, const char *detail) {
    int over=pref_target(x+4,y+2,w-8,h-4,PREF_PAGE,page);
    if (over) ui_rect(x+4,y+2,w-8,h-4,9,hover_fill());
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
    if(classic_ui()){
        /* W2K-style CRT with sunken screen and raised plastic surround. */
        ui_bevel(x+51,y+62,20,11,panel,0);
        ui_bevel(x+34,y+71,55,5,panel,0);
        ui_bevel(x,y,123,67,panel,0);
        ui_bevel(x+8,y+7,107,52,high_contrast?bg:0x303030,1);
        pref_screen(x+10,y+9,103,48,dark,desktop_style);
        rect(x+102,y+61,8,2,pref_tint());
        return;
    }
    ui_rect(x+55,y+61,13,13,3,muted);
    ui_rect(x+40,y+72,43,3,1,muted);
    ui_rect(x,y,123,67,7,blend(ink,pref_card_color(),111));
    ui_rect(x+1,y+1,121,65,6,0x050509);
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
    rect(left,top,side,h,ui_surface(dark?0x161619:0xf6f6f8,MAY_CLASSIC_SIDEBAR));
    rect(left+side-1,top,1,h,ui_surface(dark?0x29292e:line,line));
    /* Preserve gui_ime_target()'s existing search anchor at top+42.
     * The classic heading sits below the 30px search box, not above it. */
    int y=top+12;
    if(classic_ui()){
        row=(h-100)/SETTINGS_TAB_COUNT;
        if(row<19)row=19;
        if(row>33)row=33;
    }
    int hover=pref_target(x,y,width,30,PREF_SEARCH,0);
    ui_bevel(x,y,width,30,bg,1);
    if(hover||settings_search_active){
        if(classic_ui())pref_dotted(x+3,y+3,width-6,24,ink);
        else rect(x+2,y+27,width-4,1,pref_tint());
    }
    symbol(x+9,y+7,19,16,muted);
    if (settings_search_active || settings_search[0]) {
        if(classic_ui())pref_fit(x+32,y+6,width-55,settings_search,ink);
        else text(x+32,y+6,settings_search,ink);
        if (settings_search_active) {
            int cursor=text_width(settings_search);
            if(classic_ui()&&cursor>width-57)cursor=width-57;
            rect(x+33+cursor,y+7,1,16,pref_tint());
        }
        if (settings_search[0]) symbol(x+width-22,y+8,14,14,muted);
    } else pref_fit(x+32,y+6,width-39,L(SEARCH_SETTINGS),muted);
    y+=34;
    if(classic_ui()){
        text(x+3,y+1,settings_search[0]?S("搜索结果","Results"):S("控制面板","Control Panel"),ink);
        y+=22;
        ui_bevel(x,y-3,width,top+h-y-4,pref_whiteface(),1);
    }
    const char *headings[]={S("设备","Device"),S("个性化","Personal"),S("系统","System")};
    int count=0;
    for (int n=0;n<SETTINGS_TAB_COUNT;n++) {
        int i=pref_order[n];
        if (settings_search[0]) {
            if (!pref_matches(i)) continue;
            if (!count && !classic_ui()) { text(x+7,y+4,S("搜索结果","Results"),muted); y+=26; }
        } else if (!classic_ui() && (n==0 || n==4 || n==7)) {
            text(x+7,y+4,headings[n==0?0:n==4?1:2],muted);
            y+=22;
        }
        int active=settings_search_active ? count==pref_result : i==settings_tab;
        int over=pref_target(x,y,width,row-1,PREF_PAGE,i);
        int mid=y+(row-1)/2;
        if(classic_ui()){
            pref_selection(x+4,y+1,width-8,row-3,active,over);
            u32 tint=active?selection_ink():ink;
            pref_category_icon(x+9,mid-9,18,i,tint);
            pref_fit(x+34,mid-9,width-42,settings_label(i),tint);
        } else{
            if(active||over)ui_rect(x,y,width,row-1,8,active?selected_fill:hover_fill());
            u32 tint=active?selection_ink():over?ink:muted;
            if(i==SETTINGS_POINTER){
                int xx=x+11,yy=mid-7;
                int pts[][2]={{0,0},{12,6},{7,8},{10,14},{7,15},{4,9},{0,13},{0,0}};
                for(int k=0;k<7;k++)
                    stroke(xx+pts[k][0],yy+pts[k][1],xx+pts[k+1][0],yy+pts[k+1][1],1,tint);
            } else symbol(x+9,mid-9,pref_icons[i],18,tint);
            pref_fit(x+36,mid-9,width-42,settings_label(i),active?selection_ink():ink);
        }
        y+=row;
        count++;
    }
    if (!count) text(x+7,y+12,S("没有匹配项目","No results"),muted);
    return side;
}
static void pref_general_legacy(PrefPane p) {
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
    pref_link(x,y+row,w,row,25,SETTINGS_PERSONAL,S("经典","Classic"));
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
/* Control Panel icon view. All names are real settings applets with existing
 * PREF_PAGE routes, not new features or decorative tiles. The navigation list
 * remains visible for keyboard/search access, including the original pages. */
static void pref_general(PrefPane p) {
    if(!classic_ui()){pref_general_legacy(p);return;}
    int x=p.x,y=p.y,w=p.w;
    int info_h=76+p.extra/12;
    pref_box_label(x,y,w,info_h,S("计算机","Computer"));
    symbol(x+21,y+(info_h-48)/2,23,48,ink);
    pref_fit(x+83,y+12,w-240,device,ink);
    char account[96];
    snprintf(account,sizeof(account),"%s  /  MayOS %s",profile_name,MAYOS_VERSION);
    pref_fit(x+83,y+35,w-240,account,muted);
    pref_button(x+w-151,y+(info_h-28)/2,140,S("重命名…","Rename…"),PREF_RENAME,0,0);
    y+=info_h+12;
    int columns=3,rows=4,cell_h=31+p.extra/12, list_h=rows*cell_h+8;
    pref_box_label(x,y,w,list_h+2,S("控制面板项目","Control Panel items"));
    ui_bevel(x+7,y+10,w-14,list_h-10,pref_whiteface(),1);
    int item=0;
    for(int j=0;j<SETTINGS_TAB_COUNT;j++){
        int tab=pref_order[j];
        if(tab==SETTINGS_GENERAL)continue;
        int ix=item%columns,iy=item/columns;
        int gx=x+10+(w-20)*ix/columns, gw=(w-20)*(ix+1)/columns-(w-20)*ix/columns;
        int gy=y+13+iy*(cell_h-2), gh=cell_h-3;
        int hover=pref_target(gx,gy,gw-2,gh,PREF_PAGE,tab);
        pref_selection(gx,gy,gw-2,gh,0,hover);
        pref_category_icon(gx+4,gy+(gh-20)/2,20,tab,ink);
        pref_fit(gx+30,gy+(gh-18)/2,gw-34,settings_label(tab),ink);
        item++;
    }
    if(platform_native_power_visible()){
        int ix=item%columns,iy=item/columns;
        int gx=x+10+(w-20)*ix/columns,gw=(w-20)*(ix+1)/columns-(w-20)*ix/columns;
        int gy=y+13+iy*(cell_h-2),gh=cell_h-3;
        int hover=pref_target(gx,gy,gw-2,gh,PREF_NATIVE_POWER,0);
        pref_selection(gx,gy,gw-2,gh,0,hover);
        symbol(gx+4,gy+(gh-20)/2,LINUX_ICON_DIRECT+LINUX_ICON_POWER,20,ink);
        pref_fit(gx+30,gy+(gh-18)/2,gw-34,S("电源管理","Power Options"),ink);
    }
    y+=list_h+15;
    pref_box_label(x,y,w,60+p.extra/16,S("用户配置","User profile"));
    pref_fit(x+12,y+12,w-132,disk_ready?S("配置保存在本机","Profile stored locally"):
             S("仅在当前会话保留设置","Settings retained for this session"),ink);
    MayDisplayInfo info;display_get_info(&info);
    snprintf(account,sizeof(account),"%u × %u · %u%%",info.width,info.height,info.scale_percent);
    pref_fit(x+12,y+35,w-132,account,muted);
    if(disk_ready)pref_button(x+w-117,y+15,105,S("同步磁盘","Sync disk"),PREF_SYNC,0,0);
}
/* Tiles use only the real factory frame or a validated local picture.
 * The owner can override a prepared theme through Settings / Wallpaper. */
static void pref_theme_thumbnail(int x,int y,int w,int h,const u32 *picture,int iw,int ih) {
    ui_rect(x,y,w+2,h+2,5,blend(pref_card_color(),line,195));
    if (!picture) {
        ui_rect(x+1,y+1,w,h,4,ui_surface(dark?0x141417:0xe7e7ea,MAY_CLASSIC_SURFACE));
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
    text(x+2,y,S("桌面主题 · 界面统一经典","Desktop themes · shared Classic"),ink);
    y+=25;
    /* Compact details-style list with real decoded backgrounds. No generated stand-ins. */
    ui_bevel(x,y,w,232,bg,1);
    for(int i=0;i<APPEARANCE_COUNT;i++){
        int col=i%2,row=i/2, left=x+3+col*(w-6)/2, ww=(w-6)/2, top=y+3+row*56;
        int active=appearance_theme==i,hover=pref_target(left,top,ww,55,PREF_THEME_APPLY,i);
        rect(left,top,ww-1,54,active?selected_fill:hover?hover_fill():bg);
        const u32 *pic=high_contrast?NULL:i==0?factory_frame():platform_appearance_preview(i);
        int iw=i==0?W:MAY_THEME_THUMB_W,ih=i==0?H:MAY_THEME_THUMB_H;
        if(pic)pref_theme_thumbnail(left+5,top+5,76,43,pic,iw,ih);
        else {ui_bevel(left+5,top+5,78,45,panel,1);symbol(left+32,top+15,0,22,ink);}
        u32 fg=active?selection_ink():ink;
        pref_fit(left+92,top+8,ww-102,appearance_preset_name(i),fg);
        pref_fit(left+92,top+30,ww-102,high_contrast?S("预览已隐藏","Preview hidden"):pic?S("本地图片","Wallpaper"):S("未设置壁纸","No local wallpaper"),fg);
    }
    y+=243;
    pref_button(x+2,y,w/2-4,S("导入壁纸","Import wallpaper"),PREF_THEME_IMPORT,appearance_theme,0);
    pref_button(x+w/2+2,y,w/2-4,S("壁纸来源","Wallpaper sources"),PREF_PERSONAL_PAGE,1,0);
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
    pref_card(x,y,w,64);
    text(x+13,y+11,S("经典主题","Classic theme"),ink);
    pref_fit(x+13,y+35,w-26,S("所有桌面主题使用相同的经典界面。","One classic interface for every wallpaper theme."),muted);
}
static void pref_window_styles(int x,int y,int w) {
    text(x+4,y,S("系统界面风格","System interface style"),ink);
    pref_fit(x+4,y+25,w-8,S("经典外观 · 更换壁纸不改变任何控件","Classic appearance · independent of wallpaper"),muted);
    y+=59;
    ui_bevel(x+12,y,w-24,109,panel,0);
    classic_strip(x+15,y+3,w-30,20,1);
    text(x+22,y+5,S("经典蓝","Classic"),high_contrast?panel:0xffffff);
    ui_bevel(x+42,y+42,160,32,panel,0);
    center_text(x+42,160,y+48,S("确定","OK"),ink);
    ui_bevel(x+220,y+42,w-270,32,bg,1);
    pref_fit(x+228,y+49,w-286,S("所有主题","All themes"),ink);
    pref_fit(x+12,y+125,w-24,S("不可切换回旧版界面；高对比度可在无障碍设置中启用。","The old style is disabled. High contrast remains available in Accessibility."),muted);
}
static void pref_appearance(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    const char *tabs[]={S("主题","Themes"),S("壁纸","Wallpaper"),S("无障碍","Accessibility"),S("界面","Interface")};
    pref_group(x,y,w,4,tabs,pref_personal_page,PREF_PERSONAL_PAGE);
    y+=43;
    if (pref_personal_page==0) pref_theme_catalog(x,y,w);
    else if (pref_personal_page==1) pref_wallpaper_sources(x,y,w);
    else if (pref_personal_page==2) pref_theme_accessibility(x,y,w);
    else pref_window_styles(x,y,w);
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
        if(classic_ui()){
            ui_bevel(x,PREVIEW_TOP,PREVIEW_WIDTH,PREVIEW_HEIGHT,panel,0);
            if(selected)border(x,PREVIEW_TOP,PREVIEW_WIDTH,PREVIEW_HEIGHT,ink);
            if(display_preview_hit(i))pref_dotted(x+4,PREVIEW_TOP+4,PREVIEW_WIDTH-8,PREVIEW_HEIGHT-8,ink);
            center_text(x,PREVIEW_WIDTH,PREVIEW_TOP+8,i?S("保留更改","Keep changes"):S("恢复原设置","Revert"),ink);
        }else{
            ui_rect(x,PREVIEW_TOP,PREVIEW_WIDTH,PREVIEW_HEIGHT,9,display_preview_hit(i)?blend(base,label,28):base);
            center_text(x,PREVIEW_WIDTH,PREVIEW_TOP+8,i?S("保留更改","Keep changes"):S("恢复原设置","Revert"),label);
        }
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
            if(classic_ui()){
                ui_bevel(xx,yy,ww,28,selected_fill,1);
                pref_fit(xx+8,yy+5,ww-16,name,selection_ink());
            }else{
                ui_rect(xx,yy,ww,28,8,pref_selected());
                pref_fit(xx+8,yy+5,ww-16,name,pref_tint());
            }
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
    if(classic_ui())text(x+166,ty+24,value,ink);
    else heading_text(x+166,ty+20,value,ink);
    snprintf(value,sizeof(value),"%u-bit",info.bpp);
    text(x+166,ty+54,value,muted);
    if (info.refresh_known) snprintf(value,sizeof(value),"%u Hz",info.refresh_hz);
    else copy(value,S("未报告刷新率","Refresh rate unavailable"),sizeof(value));
    pref_right(x+w-18,ty+54,w-300,value,muted);
    y+=h+gap;
    pref_box_label(x,y,w,113,S("显示属性","Display properties"));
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
    ui_rect(px-5,py-5,150,94,8,panel);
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
        pref_button(x+w-110,y-(classic_ui()?66:42)-p.extra/16,110,"Wi-Fi",PREF_WIFI,WF_SHOW_LIST,0);
    }
    if (!pref_snapshot_valid || (u32)(ticks-pref_network_time)>=300) {
        pref_network_ready=platform_network_snapshot(&pref_network);
        pref_network_time=ticks;
        pref_snapshot_valid=1;
    }
    int ready=pref_network_ready;
    pref_card(x,y,w,82);
    ui_rect(x+16,y+17,48,48,13,pref_selected());
    symbol(x+26,y+27,ready?4:13,28,pref_tint());
    text(x+79,y+17,ready?S("已分配 IP 地址","IP address assigned"):S("未分配 IP 地址","Waiting for an IP address"),ink);
    text(x+79,y+44,S("仅显示本机网卡状态，未测试互联网连接。","Local interfaces only; internet not tested."),muted);
    pref_button(x+w-110,y+26,94,S("刷新","Refresh"),PREF_NET_REFRESH,0,0);
    y+=95+p.extra/10;
    int row=36+p.extra/12;
    pref_box_label(x,y,w,row*5,S("连接详细信息","Connection details"));
    const char *labels[]={S("网络接口","Interface"),"IPv4","IPv6",S("IPv4 网关","IPv4 gateway"),"DNS"};
    const char *values[]={pref_network.device,pref_network.ipv4,pref_network.ipv6,pref_network.gateway,pref_network.dns};
    for (int i=0;i<5;i++) {
        int yy=y+row*i;
        const char *value=values[i];
        int unset=!value[0] || !strcmp(value,"none") || !strcmp(value,"unassigned");
        if (unset) value=S("未检测到","Not detected");
        else if (i && !settings_reveal) value=S("已隐藏","Hidden");
        pref_value_row(x,yy,w,row,i,labels[i],value);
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
        pref_button(p.x+p.w-136,p.y-(classic_ui()?66:42)-p.extra/16,136,S("驱动光盘","Driver disc"),PREF_DISC,DISC_SHOW,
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
        if(classic_ui()){
            if(i)pref_rule(x,yy,w);
            pref_selection(x+4,yy+2,w-8,row-4,selected,hover);
        }else{
            if(selected||hover)ui_rect(x+4,yy+2,w-8,row-4,9,hover_fill());
            if(i)pref_rule(x,yy,w);
        }
        u32 fg=selected?(classic_ui()?selection_ink():pref_tint()):ink;
        symbol(x+16,mid-9,icons[i],18,classic_ui()?fg:selected?pref_tint():muted);
        text(x+46,mid-9,names[i],fg);
        const char *driver=d && d->binding==MAY_HW_BOUND ? d->driver : "";
        if (count>1) snprintf(info,sizeof(info),"%d / %d   %s",selected?pref_hw_index+1:1,count,driver);
        else snprintf(info,sizeof(info),"%s",driver);
        pref_fit(x+160,mid-9,w-350,info,selected&&classic_ui()?fg:muted);
        pref_right(x+w-18,mid-9,160,pref_hw_state(d,i),fg);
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
    ui_rect(x+16,y+24,56,56,14,pref_selected());
    symbol(x+28,y+36,24,32,pref_tint());
    text(x+91,y+27,S("声音输出","Sound output"),ink);
    text(x+91,y+56,sound_level>=0 ? S("已检测到可调节的输出设备","Output volume control detected") :
         S("未检测到可调节的输出设备","No adjustable output detected"),muted);
    pref_button(x+w-134,y+38,118,S("重新检测","Scan again"),PREF_AUDIO_SCAN,0,0);
    y+=121+p.extra/8;
    pref_box_label(x,y,w,111,S("音量控制","Volume control"));
    text(x+16,y+16,S("输出音量","Output volume"),ink);
    if (sound_level>=0) {
        char value[24];
        snprintf(value,sizeof(value),"%d%%",sound_level);
        pref_right(x+w-16,y+16,112,value,pref_tint());
        int span=w-136, fill=span*sound_level/100;
        pref_button(x+16,y+55,36,"-",PREF_VOLUME,-10,0);
        pref_target(x+68,y+55,span+1,28,PREF_SLIDER,0);
        if(classic_ui()){
            ui_bevel(x+68,y+66,span,6,bg,1);
            for(int t=0;t<=10;t++)rect(x+68+t*span/10,y+77,1,t%5?3:5,line);
            ui_bevel(x+60+fill,y+57,16,23,panel,0);
        }else{
            ui_rect(x+68,y+66,span,6,3,line);
            ui_rect(x+68,y+66,fill,6,3,pref_tint());
            ui_rect(x+60+fill,y+61,16,16,8,ink);
        }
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
    pref_box_label(x,y,w,row*5,S("系统信息","System information"));
    for (int i=0;i<5;i++) {
        pref_value_row(x,y+i*row,w,row,i,names[i],values[i]);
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
        ui_rect(x,y+25,w,7,3,line);
        ui_rect(x,y+25,w*media_percent/100,7,3,pref_tint());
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
    int cell=(w-LANGUAGE_GAP)/2;
    if(classic_ui())ui_bevel(x,y-2,w,4*LANGUAGE_ROW_H-1,pref_whiteface(),1);
    else language_grid(x,y,w,language_choice,ink,muted);
    for (int i=0;i<MAY_LOCALE_COUNT;i++) {
        int xx=x+i%2*(cell+LANGUAGE_GAP),yy=y+i/2*LANGUAGE_ROW_H;
        int selected=i==(int)language_choice;
        if(classic_ui()){
            int hover=pref_target(xx+2,yy+2,cell-4,LANGUAGE_CELL_H-4,PREF_LANGUAGE,i);
            pref_selection(xx+3,yy+3,cell-6,LANGUAGE_CELL_H-6,selected,hover);
            u32 fg=selected?selection_ink():ink;
            text_face(xx+12,yy+6,languages[i].name,fg,(enum MayLocale)i);
            text(xx+12,yy+26,languages[i].tag,fg);
            if(selected)pref_check(xx+cell-29,yy+17,fg);
        }else pref_target(xx,yy,cell,LANGUAGE_CELL_H,PREF_LANGUAGE,i);
    }
    y+=4*LANGUAGE_ROW_H+10;
    if (settings_grid && settings_focus<0)
        text(x,y+5,S("Esc 返回控制面板","Esc: Control Panel"),muted);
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
    if(classic_ui())text(x+79,mid-15,desktop_time.watch,ink);
    else reference_text(x+78,mid-34,desktop_time.watch,ink,1);
    text(x+79,mid+10,desktop_time.date,muted);
    const char *formats[]={S("24 小时","24-hour"),S("12 小时","12-hour")};
    pref_group(x+w-202,mid-16,186,2,formats,clock_prefs.twelve,PREF_TIME_FORMAT);
    y+=hero+gap;
    int card=132+p.extra/7;
    pref_card(x,y,w,card);
    pref_info(x,y+10,w,classic_ui()?S("任务栏时区","Taskbar time zone"):
              S("顶栏时区","Menu bar time zone"),desktop_time.zone);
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
        pref_value_row(p.x,p.y+i*row,p.w,row,i,names[i],licenses[i]);
        if (i<6) pref_rule(p.x,p.y+(i+1)*row,p.w);
    }
}
static void settings_legacy_layout(Window *w) {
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
    const char *title=settings_tab==SETTINGS_NETWORK && wf_help==WF_DOWNLOAD ?
                 S("下载驱动光盘","Driver download") : settings_tab==SETTINGS_NETWORK && wf_help ?
                 S("Wi-Fi 兼容助手","Wi-Fi assistant") : settings_tab==SETTINGS_HARDWARE && disc_page ?
                 S("驱动光盘","Driver disc") : settings_tab==SETTINGS_HARDWARE ?
                 S("硬件兼容性中心","Hardware compatibility") : settings_label(settings_tab);
    if(classic_ui()){
        int h=w->y+w->h-y-37;
        ui_bevel(left-6,y+29,width+12,h,panel,0);
        int tw=text_width(title)+24;
        if(tw>width-195)tw=width-195;
        if(tw<95)tw=95;
        ui_bevel(left,y,tw,32,panel,0);
        rect(left+2,y+29,tw-4,3,panel); /* tab open into raised property sheet */
        pref_fit(left+11,y+7,tw-22,title,ink);
    } else heading_text(left,y,title,ink);
    if (settings_tab==SETTINGS_PERSONAL)
        pref_button(left+width-165,y,165,pref_reset_armed?S("再次点击确认重置","Confirm reset"):
                    S("还原默认外观","Reset appearance"),PREF_RESET,0,pref_reset_armed);
    else if (settings_tab==SETTINGS_LANGUAGE) pref_input_header(left,y,width);
    else if (settings_tab==SETTINGS_UPDATES) pref_feature_patch_header(left,y,width);
    else if (settings_tab==SETTINGS_GENERAL) {
        const char *status=disk_ready?S("本地配置","Local profile"):S("临时会话","Temporary session");
        int show_power=platform_native_power_visible(), right=left+width;
        if (show_power) {
            pref_button(right-126,y,126,S("电源管理","Power settings"),PREF_NATIVE_POWER,0,0);
            right-=138;
        }
        if (!classic_ui() && (!show_power || width>=510)) {
            pref_right(right,y+5,222,status,muted);
            ui_rect(right-text_width(status)-14,y+11,7,7,3,
                           disk_ready ? (dark?0x81d1af:0x277757) : muted);
        }
    }
    int pane_y=y+42+extra/16;
    PrefPane pane={left,pane_y,width,classic_ui()?w->y+w->h-pane_y-5:w->h-SETTINGS_ORIGIN-54,extra};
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
        if(classic_ui())pref_dotted(t.x+3,t.y+3,t.w-6,t.h-6,ink);
        else border(t.x+2,t.y+2,t.w-4,t.h-4,pref_tint());
    }
}


static void pref_open(int tab);
static void close_window(int id);
/* Standalone MayOS Control Panel client. Its hit geometry and query state are
 * independent of Settings property targets: either window may be raised,
 * moved, maximized, minimized or closed while the other remains alive. */
#ifndef MAYOS_CLASSIC_CONTROL_PANEL_H
#define MAYOS_CLASSIC_CONTROL_PANEL_H
enum { CP_COLS=4 };
typedef struct { int x,y,w,h; } CpBox;
typedef struct { CpBox find,grid,power,foot; } CpLayout;
static int cp_choice=SETTINGS_GENERAL, cp_power_focus;
static void cp_mark(int tab) { cp_choice=tab;cp_power_focus=0; }
static const char *cp_description(int tab) {
    switch(tab) {
    case SETTINGS_GENERAL: return S("本机名称、用户配置与存储","Computer name, user profile and storage");
    case SETTINGS_DISPLAY: return S("查看输出模式，调整桌面缩放","Output modes and desktop scaling");
    case SETTINGS_SOUND: return S("检测声音输出设备，调整音量","Output devices, volume and mute");
    case SETTINGS_NETWORK: return S("检查本机接口与无线网络","Local interfaces and wireless networks");
    case SETTINGS_PERSONAL: return S("桌面主题、壁纸与辅助功能","Themes, wallpaper and accessibility");
    case SETTINGS_POINTER: return S("选择指针样式、大小与来源","Pointer shape, size and source");
    case SETTINGS_LANGUAGE: return S("选择显示语言，管理输入法","Display language and input methods");
    case SETTINGS_UPDATES: return S("检查发布信息，核验功能补丁","Check releases and verify feature patches");
    case SETTINGS_ABOUT: return S("查看当前 MayOS 系统信息","Information about this MayOS system");
    case SETTINGS_CREDITS: return S("查看所用组件及许可","Included components and their licenses");
    case SETTINGS_DATETIME: return S("时区、时间格式与校时状态","Time zone, clock format and sync status");
    case SETTINGS_HARDWARE: return S("检查硬件、驱动与固件状态","Hardware, drivers and firmware");
    default: return "";
    }
}
static const char *cp_title(void) { return S("MayOS 控制面板","MayOS Control Panel"); }
static CpLayout cp_layout(const Window *w) {
    int x=w->x+1,y=w->y+APP_ORIGIN,end=w->y+w->h-1,width=w->w-2;
    int find_left=width>470?144:111;
    return (CpLayout){ {x+find_left,y+8,width-find_left-12,28},
        {x+7,y+45,width-14,end-y-99}, {x+9,end-50,148,25}, {x+6,end-22,width-12,18} };
}
static int cp_match(int out[SETTINGS_TAB_COUNT]) {
    int n=0;
    for(int j=0;j<SETTINGS_TAB_COUNT;j++)
        if(!settings_search[0] || pref_matches(pref_order[j]))out[n++]=pref_order[j];
    return n;
}
static CpBox cp_cell(CpLayout l,int j) {
    int col=j%CP_COLS,row=j/CP_COLS,inner=l.grid.w-8,height=l.grid.h-8;
    return (CpBox){l.grid.x+4+inner*col/CP_COLS,l.grid.y+4+height*row/3,
        inner*(col+1)/CP_COLS-inner*col/CP_COLS,height*(row+1)/3-height*row/3};
}
static int cp_inside(CpBox b,int px,int py) { return inside(px,py,b.x,b.y,b.w,b.h); }
static void cp_ime_anchor(int *x,int *y) {
    Window w=client_window(CONTROL_PANEL_WINDOW);
    CpBox b=cp_layout(&w).find;
    int dx=text_width(settings_search); if(dx>b.w-49)dx=b.w-49;
    *x=b.x+28+dx; *y=b.y+b.h;
}
static int cp_current(const int *tabs,int count) {
    if(!count)return -1;
    if(settings_search_active || settings_search[0])
        return pref_result>=0&&pref_result<count?pref_result:0;
    for(int j=0;j<count;j++)if(tabs[j]==cp_choice)return j;
    return 0;
}
static void cp_paint(Window *w) {
    CpLayout l=cp_layout(w);CpBox b=l.find;
    int x=w->x+1,y=w->y+APP_ORIGIN,active=focus==CONTROL_PANEL_WINDOW;
    rect(x,y,w->w-2,w->h-APP_ORIGIN-1,panel);
    pref_category_icon(x+11,y+12,19,SETTINGS_GENERAL,ink);
    pref_fit(x+37,y+13,b.x-x-44,S("控制面板","Control Panel"),ink);
    ui_bevel(b.x,b.y,b.w,b.h,pref_whiteface(),1);
    symbol(b.x+6,b.y+6,19,15,muted);
    pref_fit(b.x+27,b.y+5,b.w-48,settings_search[0]?settings_search:L(SEARCH_SETTINGS),
             settings_search[0]?ink:muted);
    if(active&&settings_search_active) {
        int xx,yy;cp_ime_anchor(&xx,&yy);
        if(!settings_search[0])rect(b.x+25,b.y+3,b.w-31,b.h-6,pref_whiteface());
        rect(xx,b.y+5,1,b.h-10,pref_tint());
    }
    if(settings_search[0])symbol(b.x+b.w-19,b.y+6,14,14,muted);
    ui_bevel(l.grid.x,l.grid.y,l.grid.w,l.grid.h,pref_whiteface(),1);
    int tabs[SETTINGS_TAB_COUNT],n=cp_match(tabs),current=cp_current(tabs,n),hot=-1;
    for(int j=0;j<n;j++){
        int tab=tabs[j];CpBox c=cp_cell(l,j);
        if(active&&cp_inside(c,mx,my)&&!start_open&&!top_panel&&!modal&&active_menu<0)hot=j;
        int icon=c.h>87?36:26,iy=c.y+(c.h-icon-25)/2;
        pref_category_icon(c.x+(c.w-icon)/2,iy,icon,tab,ink);
        const char *label=settings_label(tab);int tw=text_width(label);
        if(tw>c.w-10)tw=c.w-10;
        int lx=c.x+(c.w-tw)/2,ly=iy+icon+4;
        int marked=j==current && (!cp_power_focus || !active);
        if(marked)rect(lx-3,ly-2,tw+6,APP_GLYPH_HEIGHT+4,
                       active?selected_fill:high_contrast?panel:surface_high);
        pref_fit(lx,ly,tw,label,marked&&active?selection_ink():ink);
        if((marked&&active&&!settings_search_active)||j==hot)
            pref_dotted(lx-3,ly-2,tw+6,APP_GLYPH_HEIGHT+4,marked&&active?selection_ink():ink);
    }
    if(!n)pref_fit(l.grid.x+15,l.grid.y+18,l.grid.w-30,S("没有匹配的设置","No matching settings"),muted);
    if(platform_native_power_visible()) {
        b=l.power;int focused=active&&cp_power_focus;
        ui_bevel(b.x,b.y,b.w,b.h,panel,0);
        symbol(b.x+7,b.y+4,LINUX_ICON_DIRECT+LINUX_ICON_POWER,16,ink);
        pref_fit(b.x+31,b.y+3,b.w-38,S("电源管理","Power Options"),ink);
        if(focused)pref_dotted(b.x+3,b.y+3,b.w-6,b.h-6,ink);
    }
    b=l.foot;ui_bevel(b.x,b.y,b.w,b.h,panel,1);
    char count[48];snprintf(count,sizeof(count),S("%d 个设置分类","%d categories"),n);
    pref_fit(b.x+7,b.y+1,116,count,muted);
    if(hot>=0||current>=0)
        pref_right(b.x+b.w-6,b.y+1,b.w-130,cp_description(tabs[hot>=0?hot:current]),muted);
}
static void cp_power(void) {
    if(platform_native_power_visible()&&!platform_native_power_open())
        notify(S("未能打开电源管理","Could not open Power Options"));
}
static void cp_enter(int page) {
    if(page<0||page>=SETTINGS_TAB_COUNT)return;
    if(page==SETTINGS_GENERAL&&settings_search[0]&&platform_native_power_visible()&&
       (contains(settings_search,"power")||contains(settings_search,"battery")||contains(settings_search,"sleep")||
        contains(settings_search,"电源")||contains(settings_search,"电池")||contains(settings_search,"睡眠"))){
        settings_search_active=0;settings_search[0]=0;cp_power_focus=1;cp_power();return;
    }
    cp_choice=page;cp_power_focus=0;
    /* Capture search-specific shortcuts in pref_open BEFORE changing focus:
     * set_focus() intentionally drops field text and network/driver secrets. */
    cp_pair();
    pref_open(page);
    raise_window(1);
    settings_grid=page==SETTINGS_LANGUAGE;
}
static void cp_click(Window *w,int px,int py) {
    CpLayout l=cp_layout(w);
    if(cp_inside(l.find,px,py)){
        if(px>=l.find.x+l.find.w-23)settings_search[0]=0;
        settings_search_active=1;cp_power_focus=0;pref_result=0;return;
    }
    int tabs[SETTINGS_TAB_COUNT],n=cp_match(tabs);
    if(cp_inside(l.power,px,py)&&platform_native_power_visible()){
        cp_power_focus=1;settings_search_active=0;cp_power();return;
    }
    for(int j=0;j<n;j++)if(cp_inside(cp_cell(l,j),px,py)){cp_enter(tabs[j]);return;}
    settings_search_active=0;
}
static void cp_find(void) {
    raise_window(CONTROL_PANEL_WINDOW);
    settings_search_active=1;cp_power_focus=0;pref_result=0;
}
static int cp_key(int k) {
    int tabs[SETTINGS_TAB_COUNT],n=cp_match(tabs),cur=cp_current(tabs,n);
    if(k=='/'&&!settings_search_active){cp_find();return 1;}
    if(settings_search_active){
        unsigned bytes=strlen(settings_search);
        if(k==27){settings_search_active=0;settings_search[0]=0;pref_result=0;return 1;}
        if(k=='\b'){if(bytes)may_utf8_backspace(settings_search);pref_result=0;return 1;}
        if(k>=32&&k<127&&bytes<16&&bytes+1<sizeof(settings_search)){
            settings_search[bytes]=(char)k;settings_search[bytes+1]=0;pref_result=0;return 1;}
    }
    if(k=='\t'||k==MAYOS_KEY_SETTINGS_BACKTAB){
        int have_power=platform_native_power_visible();
        /* Search -> grid -> optional Power -> Search; reverse is symmetric. */
        int at=settings_search_active?0:cp_power_focus?2:1,total=2+!!have_power;
        at=(at+(k=='\t'?1:total-1))%total;
        settings_search_active=at==0;cp_power_focus=at==2;return 1;
    }
    if((k=='\n'||(!settings_search_active&&k==' '))){
        if(cp_power_focus)cp_power();else if(cur>=0)cp_enter(tabs[cur]);
        return 1;
    }
    if(!cp_power_focus&&n&&(k==MAYOS_KEY_LEFT||k==MAYOS_KEY_RIGHT||k==0x101||k==0x102||
                             k==MAYOS_KEY_HOME||k==MAYOS_KEY_END)){
        int j=k==MAYOS_KEY_HOME?0:k==MAYOS_KEY_END?n-1:cur+
              (k==MAYOS_KEY_LEFT?-1:k==MAYOS_KEY_RIGHT?1:k==0x101?-CP_COLS:CP_COLS);
        if(j>=0&&j<n){pref_result=j;cp_choice=tabs[j];}return 1;
    }
    return !!settings_search_active;
}
#endif
static const char *pref_property_title(void) {
    if(settings_tab==SETTINGS_NETWORK && wf_help==WF_DOWNLOAD)return S("下载驱动光盘","Driver download");
    if(settings_tab==SETTINGS_NETWORK && wf_help)return S("Wi-Fi 兼容助手","Wi-Fi Assistant");
    if(settings_tab==SETTINGS_HARDWARE && disc_page)return S("驱动光盘","Driver Disc");
    return settings_label(settings_tab);
}
static const char *pref_sheet_caption(void) {
    static char name[144];
    snprintf(name,sizeof(name),S("%s 属性","%s Properties"),pref_property_title());return name;
}
static void pref_computer_properties(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    pref_box_label(x,y,w,96,S("计算机","Computer"));
    symbol(x+20,y+21,23,48,ink);
    pref_fit(x+85,y+17,w-250,device,ink);
    char description[128];snprintf(description,sizeof(description),"MayOS %s",MAYOS_VERSION);
    pref_fit(x+85,y+48,w-240,description,muted);
    pref_button(x+w-141,y+34,127,S("重命名…","Rename…"),PREF_RENAME,0,0);
    y+=121;
    MayDisplayInfo info;display_get_info(&info);
    char geometry[68];snprintf(geometry,sizeof(geometry),"%u × %u · %u%%",info.width,info.height,info.scale_percent);
    pref_box_label(x,y,w,126,S("用户配置","User profile"));
    pref_info(x,y+17,w,S("当前用户","User"),profile_name);pref_rule(x,y+44,w);
    pref_info(x,y+57,w,S("分辨率与缩放","Resolution / scale"),geometry);pref_rule(x,y+84,w);
    pref_info(x,y+96,w,S("配置保存状态","Preferences"),disk_ready?S("保存在本机","Stored locally"):S("仅当前会话","Session only"));
    if(disk_ready)pref_button(x+w-127,y+144,127,S("同步磁盘","Sync disk"),PREF_SYNC,0,0);
}
static void settings(Window *w) {
    if(!classic_ui()){settings_legacy_layout(w);return;}
    pref_count=pref_body=pref_mode_pages=0;
    int x=w->x+6,top=w->y+SETTINGS_ORIGIN+3,inner=w->w-12,end=w->y+w->h-1;
    int left=x+13,width=inner-26;
    if(width>896){left+=(width-896)/2;width=896;}
    int extra=end-top-505;extra=extra<0?0:extra>95?95:extra;
    int tools=0;
    switch(settings_tab){
        case SETTINGS_PERSONAL: tools=182;break;
        case SETTINGS_LANGUAGE:tools=platform_input_options_ready()?150:0;break;
        case SETTINGS_NETWORK:tools=hw_build()?265:0;break;
        case SETTINGS_HARDWARE:tools=disc_page?148:0;break;
        case SETTINGS_UPDATES:tools=platform_feature_patch_ready()?190:0;break;
        case SETTINGS_GENERAL:tools=platform_native_power_visible()?135:0;break;
    }
    CpBox head={x,top,inner,58};
    rect(head.x,head.y,head.w,head.h,high_contrast?panel:surface_high);
    pref_category_icon(left,top+11,34,settings_tab,ink);
    pref_fit(left+49,top+5,width-51-tools,pref_property_title(),ink);
    pref_fit(left+49,top+32,width-51-tools,cp_description(settings_tab),muted);
    rect(x,top+58,inner,1,line);rect(x,top+59,inner,1,high_contrast?ink:MAY_CLASSIC_HIGHLIGHT);
    if(settings_tab==SETTINGS_PERSONAL)
        pref_button(left+width-166,top+13,166,pref_reset_armed?S("再次点击确认重置","Confirm reset"):
                    S("还原默认外观","Reset appearance"),PREF_RESET,0,pref_reset_armed);
    else if(settings_tab==SETTINGS_LANGUAGE)pref_input_header(left,top+13,width);
    else if(settings_tab==SETTINGS_UPDATES)pref_feature_patch_header(left,top+13,width);
    else if(settings_tab==SETTINGS_GENERAL&&tools)
        pref_button(left+width-129,top+13,129,S("电源管理","Power Options"),PREF_NATIVE_POWER,0,0);
    int foot=end-24, y=top+80+extra/16;
    PrefPane pane={left,y,width,foot-y-7,extra};
    switch(settings_tab){
    case SETTINGS_GENERAL:pref_computer_properties(pane);break;
    case SETTINGS_DISPLAY:pref_display(pane,foot-7);break;
    case SETTINGS_SOUND:pref_sound(pane);break;
    case SETTINGS_NETWORK:pref_network_page(pane);break;
    case SETTINGS_PERSONAL:pref_appearance(pane);break;
    case SETTINGS_POINTER:pref_pointer(pane);break;
    case SETTINGS_LANGUAGE:pref_languages(pane);break;
    case SETTINGS_UPDATES:pref_updates(pane);break;
    case SETTINGS_ABOUT:pref_about(pane);break;
    case SETTINGS_CREDITS:pref_credits(pane);break;
    case SETTINGS_DATETIME:pref_datetime(pane);break;
    case SETTINGS_HARDWARE:pref_hardware(pane);break;
    }
    ui_bevel(x,foot,inner,20,panel,1);
    char path[160];snprintf(path,sizeof(path),S("控制面板   /   %s","Control Panel   /   %s"),pref_property_title());
    pref_fit(x+8,foot+2,inner-20,path,muted);
    if(settings_focus>=pref_count)settings_focus=-1;
    if(focus==1&&settings_focus>=0){
        PrefTarget t=pref_targets[settings_focus];pref_dotted(t.x+3,t.y+3,t.w-6,t.h-6,ink);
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
        if (i>=0 && i<=3) { pref_personal_page=i;settings_focus=-1; }
        break;
    case PREF_THEME_APPLY:
        if (i<0 || i>=APPEARANCE_COUNT) break;
        appearance_theme=i;
        /* An explicit theme selection switches its wallpaper. The Bing
         * preference/cache and any manual imports still belong to the owner. */
        desktop_style=i?DESKTOP_ANIME_FIRST+i-1:DESKTOP_FACTORY;
        local_slot=-1;
        pref_save();
        break;
    case PREF_THEME_IMPORT:
        if (!platform_appearance_import_open(i)) notify(S("无法打开本地图片选择器","Could not open local image picker"));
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
    case PREF_NATIVE_POWER:
        if (settings_tab==SETTINGS_GENERAL && !platform_native_power_open())
            notify(S("无法打开电源管理","Could not open power settings"));
        break;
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
        if (!pref_matches(tab)) continue;
        if (tab==settings_tab) index=count;
        matches[count++]=tab;
    }
    if (k!='\n' && k!=' ') pref_reset_armed=0;
    if (!settings_search_active && k=='/') {
        if(classic_ui()){cp_find();return 1;}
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
        if(classic_ui()){
            if(!windows[CONTROL_PANEL_WINDOW].open)cp_pair();
            close_window(1);
            raise_window(CONTROL_PANEL_WINDOW);
            return 1;
        }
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
