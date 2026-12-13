/* Installed Linux64 preferences, drawn directly on the desktop's client surface.
 * Keep the legacy boot/MayKernel settings code independent of X11 and libc.
 * All coordinates below are desktop units, never framebuffer pixels. */
#ifndef MAYOS_INSTALLED_SETTINGS_H
#define MAYOS_INSTALLED_SETTINGS_H

#define S(zh,en) pointer_label((zh),(en))

typedef enum {
    PREF_SEARCH, PREF_PAGE, PREF_RENAME, PREF_SYNC, PREF_THEME, PREF_ACCENT,
    PREF_BACKGROUND, PREF_BRAND, PREF_CONTRAST, PREF_RESET, PREF_SCALE,
    PREF_MODE, PREF_VOLUME, PREF_SLIDER, PREF_AUDIO_SCAN, PREF_NET_REVEAL,
    PREF_NET_REFRESH, PREF_BROWSER, PREF_POINTER_STYLE, PREF_POINTER_SIZE,
    PREF_SOURCE, PREF_APPLY_CURSOR, PREF_LANGUAGE, PREF_CANCEL, PREF_APPLY,
    PREF_CHECK, PREF_DOWNLOAD, PREF_TIME_FORMAT, PREF_TIME_ZONE, PREF_TIME_SHIFT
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
    SETTINGS_UPDATES, SETTINGS_ABOUT, SETTINGS_CREDITS, SETTINGS_DATETIME
};
_Static_assert(sizeof(pref_order) / sizeof(*pref_order) == SETTINGS_TAB_COUNT,
               "Missing settings category");
static PrefTarget pref_targets[48];
static int pref_count, pref_body, pref_result, pref_logo_x, pref_logo_y;
static int pref_network_ready;
static u32 pref_network_time;
static MayNetworkSnapshot pref_network;
static void settings_browser_open(void);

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
    int image=!high_contrast && ((style==DESKTOP_MIKU && miku_wallpaper_ready) ||
              (style==DESKTOP_BING && wallpaper_date[0]));
    const u32 base=night?0x10111b:0xe8ebf4;
    u32 tone=style==DESKTOP_MIKU?MAY_MIKU_AQUA:night?0x879fe1:0x6f96cb;
    for (int j=0;j<h;j++) {
        if (image) {
            for (int i=0;i<w;i++)
                rect(x+i,y+j,1,1,daily_wallpaper[(j*H/h)*W + i*W/w]);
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
    const int icons[]={1,23,24,8,25,26,27,28,5,0,LINUX_ICON_DIRECT+LINUX_ICON_CLOCK};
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
static void pref_appearance(PrefPane p) {
    int x=p.x,y=p.y,w=p.w,gap=10+p.extra/12;
    int tile=(w-12)/2, h=76+p.extra/6;
    for (int i=0;i<2;i++) {
        int xx=x+i*(tile+12), yy=y+(h-50)/2;
        int hover=pref_target(xx,y,tile,h,PREF_THEME,i);
        soft_roundrect(xx,y,tile,h,13,dark==i?pref_tint():hover?muted:line);
        soft_roundrect(xx+2,y+2,tile-4,h-4,11,dark==i?pref_selected():pref_card_color());
        int left=xx+13;
        soft_roundrect(left,yy,88,50,5,i?0x11121a:0xebeef2);
        pref_screen(left+2,yy+2,84,46,i,DESKTOP_GRADIENT);
        soft_roundrect(left+12,yy+9,53,30,4,i?0x272735:0xffffff);
        rect(left+17,yy+15,17,3,i?0x9a9ab0:0x737688);
        rect(left+17,yy+23,39,2,i?0x606172:0xd0d2da);
        rect(left+17,yy+28,30,2,i?0x54576b:0xd0d2da);
        soft_roundrect(left+53,yy+33,8,3,1,theme_accent(i,accent_choice));
        pref_fit(xx+116,yy+16,tile-154,i?L(DARK):L(LIGHT),ink);
        if (dark==i) {
            soft_roundrect(xx+tile-32,yy+16,19,19,9,pref_tint());
            pref_check(xx+tile-28,yy+21,on_accent);
        }
    }
    y+=h+gap;
    pref_card(x,y,w,46);
    text(x+15,y+14,S("强调色","Accent"),ink);
    const char *colors[]={S("单色","Neutral"),S("青绿","Teal"),S("海蓝","Blue"),
        S("珊瑚","Coral"),S("金黄","Gold"),S("紫罗兰","Violet"),"Miku"};
    text(x+104,y+14,colors[accent_choice],muted);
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
    y+=46+gap;
    int bh=92+p.extra/7;
    pref_card(x,y,w,bh);
    text(x+15,y+9,S("桌面背景","Wallpaper"),ink);
    const char *names[]={S("柔和渐变","Gradient"),S("纯色","Solid"),S("网格","Grid"),S("Bing 每日","Bing daily"),"Miku"};
    const char *state=names[desktop_style];
    if (desktop_style==DESKTOP_MIKU && !miku_wallpaper_ready)
        state=S("未导入 Miku 壁纸","Import a Miku wallpaper first");
    else if (desktop_style==DESKTOP_BING)
        state=wallpaper_date[0]?wallpaper_date:S("等待 Bing，暂用渐变","Waiting for Bing · using gradient");
    if (high_contrast && desktop_style>=DESKTOP_BING)
        state=S("高对比度下暂停图片壁纸","Image wallpapers paused in high contrast");
    pref_right(x+w-15,y+9,w-152,state,muted);
    int width=(w-22)/5;
    for (int i=0;i<5;i++) {
        int xx=x+11+i*width;
        int over=pref_target(xx,y+32,width,bh-36,PREF_BACKGROUND,i);
        int bh2=bh-58;
        soft_roundrect(xx+3,y+32,width-6,bh2,7,i==desktop_style?pref_tint():over?muted:line);
        pref_screen(xx+6,y+35,width-12,bh2-6,dark,i);
        if (i==DESKTOP_BING && !wallpaper_date[0]) symbol(xx+width/2-7,y+32+bh2/2-7,4,14,ink);
        if (i==DESKTOP_MIKU && !miku_wallpaper_ready)
            linux_wordmark(xx+(width-38)/2,y+32+(bh2-11)/2,38,dark?MAY_MIKU_AQUA:MAY_MIKU_LIGHT_ACCENT);
        center_text(xx,width,y+bh-23,names[i],i==desktop_style?pref_tint():muted);
    }
    y+=bh+gap;
    pref_card(x,y,w,72);
    pref_toggle(x,y,w,S("显示 MayOS 标识","Show MayOS logo"),show_brand,PREF_BRAND);
    pref_rule(x,y+36,w);
    pref_toggle(x,y+36,w,S("高对比度并减少动态效果","High contrast and reduced motion"),high_contrast,PREF_CONTRAST);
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

static void pref_display(PrefPane p) {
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
    if ((display_trial_deadline && trial_old_scale<0) || platform_display_has_modes()) {
        text(x,y,S("输出分辨率 · 仅本次会话","Output resolution · This session"),muted);
        pref_button(x,y+28,150,S("上一显示模式","Previous mode"),PREF_MODE,0,0);
        pref_button(x+161,y+28,150,S("下一显示模式","Next mode"),PREF_MODE,1,0);
    } else {
        pref_card(x,y,w,62);
        text(x+16,y+9,S("输出分辨率","Output resolution"),ink);
        text(x+16,y+34,S("当前会话无可切换的单屏模式。","No other single-display mode is available."),muted);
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
static void pref_network_page(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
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
static void pref_sound(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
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
static void pref_updates(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    int busy=remote_loading || media_state==1 || media_state==3;
    pref_card(x,y,w,83);
    linux_wordmark(x+15,y+16,94,ink);
    text(x+127,y+20,MAYOS_VERSION,ink);
    pref_fit(x+16,y+51,w-32,platform_kernel(),muted);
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
    heading_text(left,y,settings_label(settings_tab),ink);
    if (settings_tab==SETTINGS_PERSONAL)
        pref_button(left+width-165,y,165,pref_reset_armed?S("再次点击确认重置","Confirm reset"):
                    S("还原默认外观","Reset appearance"),PREF_RESET,0,pref_reset_armed);
    else if (settings_tab==SETTINGS_GENERAL) {
        const char *status=disk_ready?S("本地配置","Local profile"):S("临时会话","Temporary session");
        pref_right(left+width,y+5,222,status,muted);
        soft_roundrect(left+width-text_width(status)-14,y+11,7,7,3,
                       disk_ready ? (dark?0x81d1af:0x277757) : muted);
    }
    PrefPane pane={left,y+42+extra/16,width,w->h-SETTINGS_ORIGIN-54,extra};
    switch (settings_tab) {
        case SETTINGS_GENERAL: pref_general(pane); break;
        case SETTINGS_DISPLAY: pref_display(pane); break;
        case SETTINGS_PERSONAL: pref_appearance(pane); break;
        case SETTINGS_SOUND: pref_sound(pane); break;
        case SETTINGS_NETWORK: pref_network_page(pane); break;
        case SETTINGS_ABOUT: pref_about(pane); break;
        case SETTINGS_UPDATES: pref_updates(pane); break;
        case SETTINGS_LANGUAGE: pref_languages(pane); break;
        case SETTINGS_CREDITS: pref_credits(pane); break;
        case SETTINGS_POINTER: pref_pointer(pane); break;
        case SETTINGS_DATETIME: pref_datetime(pane); break;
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
    settings_search_active=0;
    settings_search[0]=0;
    pref_result=pref_reset_armed=0;
    select_settings(tab);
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
        if (px>=t.x+t.w-26 && settings_search[0]) settings_search[0]=0;
        settings_search_active=1;
        settings_focus=-1;
        pref_result=0;
        break;
    case PREF_PAGE: pref_open(i); break;
    case PREF_RENAME: begin_modal(4,-1); break;
    case PREF_SYNC: notify(sync_workspace()?S("同步完成","Synced"):L(SAVE_ERROR)); break;
    case PREF_THEME: dark=i; pref_save(); break;
    case PREF_ACCENT:
        accent_choice=i;
        if (i==6) serial("MayOS: Miku accent toggled\n");
        pref_save();
        break;
    case PREF_BACKGROUND:
        desktop_style=i;
        if (i==DESKTOP_MIKU) {
            accent_choice=6;
            miku_wallpaper_ready=0;
            miku_wallpaper_retry=ticks;
            wallpaper_date[0]=0;
        }
        pref_save();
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
    case PREF_AUDIO_SCAN:
        sound_level=platform_audio_rescan();
        settings_focus=-1;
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
        if (t.action!=PREF_SEARCH) settings_search[0]=0;
        pref_action(t,px);
        return;
    }
    settings_search[0]=0;
    pref_reset_armed=0;
}
static int settings_key(int k) {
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
            settings_search[len-1]=0;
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
    int actions=pref_count-pref_body;
    if (k==27) {
        pref_reset_armed=settings_grid=settings_reveal=settings_search[0]=0;
        settings_focus=-1;
        language_choice=display_language;
        language_save_failed=0;
        return 0;
    }
    if (k=='\t') {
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
