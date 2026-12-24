/* Graphical Linux64 first run. No device, credential, download or privileged
 * actions here. Reuse the installed Settings painter and its persisted ABI. */
#ifndef MAYOS_INSTALLED_OOBE_H
#define MAYOS_INSTALLED_OOBE_H
#include "installer_icons.h"

enum OobePage {
    OB_START, OB_ACCOUNT, OB_LANGUAGE, OB_TIME, OB_NETWORK, OB_APPEARANCE,
    OB_POINTER, OB_UPDATES, OB_REVIEW, OB_SAVED, OB_COUNT
};
static const struct {
    const char *name, *title, *subtitle, *log;
    int icon;
} ob_steps[OB_COUNT] = {
    {"开始设置","欢迎使用 MayOS","这台电脑已安装 MayOS。接下来可以离线完成设置。","welcome",INSTALL_ICON_ACCOUNT},
    {"本地账户","确认本地账户","登录名和管理员口令沿用安装时的设置。","account",INSTALL_ICON_ACCOUNT},
    {"显示语言","选择桌面语言","从进入桌面开始生效。此向导仍使用简体中文。","language",INSTALL_ICON_REGION},
    {"日期与时间","日期与时间","选择顶部时钟的时区和显示格式。","time",INSTALL_ICON_REGION},
    {"网络与隐私","网络与隐私","只查看本机网卡状态，不会测试互联网连接。","network",INSTALL_ICON_NETWORK},
    {"桌面外观","桌面外观","试试不同的配色和背景，确认后再保存。","appearance",INSTALL_ICON_APPEARANCE},
    {"指针与窗口","指针与窗口","选择指针大小，或开启高对比度并减少动态效果。","pointer",INSTALL_ICON_DISPLAY},
    {"系统更新","系统更新","设置完成后，是否打开系统更新页面？","updates",INSTALL_ICON_PRIVACY},
    {"核对设置","核对首次设置","保存到这台电脑的个人目录。可返回修改。","review",INSTALL_ICON_ACCOUNT},
    {"完成设置","设置完成","下次开机将直接进入桌面。","saved",INSTALL_ICON_APPEARANCE}
};
enum { OB_X=452, OB_W=576, OB_Y=165, OB_FOOT=511, OB_NEXT=900, OB_PREV=802 };
typedef struct {
    int *selected, n, x, y, width;
} OobeField;
typedef struct {
    int page, row, quick, zone, twelve, updates, error, address;
    OobeField fields[5];
    int count;
} Oobe;
static const char *const ob_zones[]={"跟随系统","UTC","北京","东京"};
static const char *const ob_hours[]={"24 小时制","12 小时制"};
static const char *const ob_themes[]={"浅色","深色"};
static const char *const ob_sizes[]={"标准","中号","大号"};
static const char *const ob_switch[]={"关闭","开启"};
static const char *const ob_update[]={"稍后手动检查","打开系统更新"};
static const char *const ob_accents[]={"单色","青绿","海蓝","珊瑚","金黄","紫罗兰","Miku"};
_Static_assert(sizeof(pref_zones)/sizeof(*pref_zones)==sizeof(ob_zones)/sizeof(*ob_zones),
               "Keep first run and Settings clock choices aligned");

static void ob_defaults(Oobe *s) {
    dark=show_brand=1;
    high_contrast=pointer_size=accent_choice=0;
    desktop_style=DESKTOP_FACTORY;
    language_choice=MAY_ZH_HANS;
    s->zone=2;
    s->twelve=s->updates=0;
}

static void ob_refresh(Oobe *s) {
    MayNetworkSnapshot status={0};
    s->address=platform_network_snapshot(&status);
}

static void ob_button(int x,int y,int width,const char *label,int primary) {
    u32 base=primary ? pref_tint() : blend(pref_card_color(),ink,dark?18:24);
    int over=inside(mx,my,x,y,width,28);
    soft_roundrect(x,y,width,28,8,over?blend(base,primary?on_accent:ink,26):base);
    center_text(x,width,y+5,label,primary?on_accent:ink);
}

static void ob_group(Oobe *s,int y,const char *key,int *selected,
                     const char *const names[],int n) {
    int x=OB_X+136, w=OB_W-152;
    if (s->count >= (int)(sizeof(s->fields)/sizeof(*s->fields))) return;
    int active=s->row==s->count;
    s->fields[s->count++]=(OobeField){selected,n,x,y,w};
    text(OB_X+16,y+7,key,active?pref_tint():ink);
    if (active) soft_roundrect(OB_X+6,y+9,3,14,1,pref_tint());
    /* Same segmented controls as Settings, with local drafts instead of
     * Settings' immediately-applied preference actions. */
    pref_group(x,y,w,n,names,*selected,PREF_PAGE);
}

static void ob_info(int i,int y,int h,const char *key,const char *value) {
    int top=y+i*h;
    if (i) pref_rule(OB_X,top,OB_W);
    pref_info(OB_X,top+(h-18)/2,OB_W,key,value);
}
static void ob_note(int y,const char *label) {
    pref_fit(OB_X,y,OB_W,label,muted);
}

static void ob_contents(Oobe *s,const ClockFace *now) {
    const int x=OB_X, w=OB_W, y=OB_Y+74;
    char value[120];
    switch (s->page) {
    case OB_START: {
        for (int i=0;i<2;i++) {
            int top=y+83*i, active=i==s->quick;
            int over=inside(mx,my,x,top,w,73);
            soft_roundrect(x,top,w,73,13,active?pref_tint():over?muted:line);
            soft_roundrect(x+2,top+2,w-4,69,11,active?pref_selected():pref_card_color());
            symbol(x+17,top+23,LINUX_ICON_DIRECT+(i?LINUX_ICON_COMPLETE:LINUX_ICON_SETTINGS),
                   26,active?pref_tint():muted);
            text(x+59,top+13,i?"使用推荐设置":"逐项设置",ink);
            text(x+59,top+40,i?"简体中文、北京时间、深色桌面，不自动检查更新。":
                 "选择桌面语言、时区、外观、指针和更新偏好。",muted);
            if (active) pref_check(x+w-30,top+32,pref_tint());
        }
        ob_note(417,"推荐设置只需确认本地账户，再核对设置。");
        break;
    }
    case OB_ACCOUNT:
        pref_card(x,y,w,4*44);
        ob_info(0,y,44,"登录名","mayos");
        ob_info(1,y,44,"账户类型","本地管理员");
        ob_info(2,y,44,"个人目录","/home/mayos");
        ob_info(3,y,44,"在线账户","无需登录");
        ob_note(432,"桌面会自动登录。执行需要管理员权限的操作时使用安装口令。");
        break;
    case OB_LANGUAGE:
        language_grid(x,y,w,language_choice,ink,muted);
        ob_note(455,"语言设置只影响支持翻译的界面，不会更改键盘布局。");
        break;
    case OB_TIME:
        pref_card(x,y,w,80);
        symbol(x+18,y+18,LINUX_ICON_DIRECT+LINUX_ICON_CLOCK,44,pref_tint());
        reference_text(x+79,y+6,now->watch,ink,1);
        text(x+80,y+51,now->date,muted);
        pref_right(x+w-17,y+30,150,now->zone,ink);
        pref_card(x,334,w,102);
        ob_group(s,344,"顶栏时区",&s->zone,ob_zones,4);
        pref_rule(x,385,w);
        ob_group(s,395,"时钟格式",&s->twelve,ob_hours,2);
        ob_note(454,"仅改变桌面时间的显示方式，不会修改系统时钟。");
        break;
    case OB_NETWORK:
        pref_card(x,y,w,83);
        symbol(x+17,y+22,LINUX_ICON_DIRECT+
               (s->address?LINUX_ICON_NETWORK:LINUX_ICON_OFFLINE),38,pref_tint());
        text(x+73,y+17,s->address?"已分配 IP 地址":"尚未检测到 IP 地址",ink);
        text(x+73,y+45,"没有网络也可以继续。",muted);
        ob_button(x+w-114,y+27,98,"重新检测",0);
        pref_card(x,337,w,88);
        ob_info(0,337,44,"网络详情中的地址","默认隐藏");
        ob_info(1,337,44,"壁纸来源","仅使用本地背景");
        ob_note(443,"可稍后在「系统设置」中查看网络详情或启用每日壁纸。");
        break;
    case OB_APPEARANCE:
        pref_card(x,y,w,4*49);
        ob_group(s,248,"界面外观",&dark,ob_themes,2);
        pref_rule(x,288,w);
        ob_group(s,297,"强调色",&accent_choice,ob_accents,7);
        pref_rule(x,337,w);
        pref_info(x+16,352,w-32,"桌面背景","MayOS 黑底白字");
        pref_rule(x,386,w);
        ob_group(s,395,"MayOS 标识",&show_brand,ob_switch,2);
        ob_note(452,"切换选项即可预览，桌面缩放保持不变。");
        break;
    case OB_POINTER:
        pref_card(x,y,w,98);
        ob_group(s,248,"指针大小",&pointer_size,ob_sizes,3);
        pref_rule(x,288,w);
        ob_group(s,297,"高对比度",&high_contrast,ob_switch,2);
        pref_card(x,351,w,3*39);
        ob_info(0,351,39,"应用全屏时","隐藏 Dock，保留顶部状态栏");
        ob_info(1,351,39,"左上角菜单","跟随当前焦点应用");
        ob_info(2,351,39,"窗口动画",high_contrast?"减少动态效果":"标准");
        break;
    case OB_UPDATES:
        pref_card(x,y,w,106);
        ob_group(s,258,"完成设置后",&s->updates,ob_update,2);
        text(x+16,307,s->updates?"进入桌面时打开更新页面，由你决定是否检查。":
             "进入桌面后，在「系统设置」中选择「系统更新」。",muted);
        pref_card(x,360,w,88);
        ob_info(0,360,44,"当前版本","MayOS Linux64  " MAYOS_VERSION);
        ob_info(1,360,44,"自动检查","本次设置不会检查或下载更新");
        ob_note(463,"手动检查时才会访问 GitHub。");
        break;
    case OB_REVIEW:
        pref_card(x,235,w,6*37);
        ob_info(0,235,37,"本地账户","mayos");
        ob_info(1,235,37,"显示语言",languages[language_choice].name);
        snprintf(value,sizeof(value),"%s  ·  %s",ob_zones[s->zone],ob_hours[s->twelve]);
        ob_info(2,235,37,"日期与时间",value);
        snprintf(value,sizeof(value),"%s  ·  %s  ·  %s  ·  标识%s",ob_themes[dark],
                 ob_accents[accent_choice],"黑底白字",ob_switch[show_brand]);
        ob_info(3,235,37,"桌面外观",value);
        snprintf(value,sizeof(value),"%s指针  ·  高对比度%s",ob_sizes[pointer_size],ob_switch[high_contrast]);
        ob_info(4,235,37,"指针与窗口",value);
        ob_info(5,235,37,"系统更新",ob_update[s->updates]);
        if (s->error) text(x,467,"未能保存。请检查个人目录的可用空间，再重试。",ink);
        else ob_note(467,"完成后仍可在「系统设置」中更改偏好。");
        break;
    case OB_SAVED:
        pref_card(x,y,w,3*52);
        ob_info(0,y,52,"系统","MayOS Linux64  " MAYOS_VERSION);
        ob_info(1,y,52,"个人目录","/home/mayos");
        ob_info(2,y,52,"偏好设置","已保存到本机");
        ob_note(417,s->updates?"即将打开「系统更新」，不会自动联网。":"从 Dock 打开「系统设置」即可调整偏好。");
        break;
    }
}

static void ob_draw(Oobe *s) {
    s->count=0;
    pref_count=0;
    palette();
    desktop_wallpaper();
    const char *days[]={"周日","周一","周二","周三","周四","周五","周六"};
    ClockFace now;
    clock_face(&now,(ClockPrefs){pref_zones[s->zone],s->twelve},time(NULL),days);
    rect(0,0,W,32,dark?0x050506:0xf9f9fb);
    rect(0,31,W,1,dark?0x171719:line);
    if (show_brand) linux_wordmark(17,7,62,ink); else text(17,6,"MayOS",ink);
    text(103,6,"首次设置",ink);
    text(W-18-text_width(now.bar),6,now.bar,muted);

    /* Same logical geometry as Settings. This sheet isn't a regular app:
     * don't show fake minimize/maximize/close buttons or desktop menus. */
    const Window *w=&windows[1];
    int left=w->x+1, top=w->y+window_bar(1).height;
    soft_roundrect(w->x,w->y,w->w,w->h,WINDOW_RADIUS,dark?0x5b5c64:0xa6a8b0);
    soft_roundrect(left,w->y+1,w->w-2,w->h-2,WINDOW_INNER_RADIUS,panel);
    rect(left+10,top-1,w->w-22,1,line);
    symbol(left+11,w->y+(top-w->y-14)/2,LINUX_ICON_DIRECT+LINUX_ICON_SETTINGS,14,muted);
    text(left+33,w->y+(top-w->y-20)/2,"首次设置",ink);
    u32 corners[2][WINDOW_INNER_RADIUS][WINDOW_INNER_RADIUS];
    window_bottom_corners(w,corners,0);
    draw_clip_left=left; draw_clip_top=top; draw_clip_right=w->x+w->w-1;
    draw_clip_bottom=w->y+w->h-1; draw_clip_active=1;
    int old_focus=focus;
    focus=1;
    rect(left,top,200,draw_clip_bottom-top,dark?0x161619:0xf5f5f8);
    rect(left+199,top,1,draw_clip_bottom-top,line);
    text(left+18,top+14,"首次开机",muted);
    for (int i=0;i<OB_COUNT;i++) {
        int y=top+43+31*i, selected=i==s->page;
        int skipped=s->quick && i>OB_ACCOUNT && i<OB_REVIEW;
        if (selected) soft_roundrect(left+11,y,178,28,8,pref_selected());
        installer_icon(left+20,y+5,ob_steps[i].icon,18);
        text(left+47,y+5,ob_steps[i].name,selected?pref_tint():i<s->page&&!skipped?ink:muted);
        if (i<s->page && !skipped) pref_check(left+164,y+10,muted);
    }
    installer_icon(OB_X,OB_Y+2,ob_steps[s->page].icon,52);
    heading_text(OB_X+68,OB_Y,ob_steps[s->page].title,ink);
    text(OB_X+68,OB_Y+37,ob_steps[s->page].subtitle,muted);
    ob_contents(s,&now);
    rect(OB_X,OB_FOOT-15,OB_W,1,line);
    if (s->page!=OB_START && s->page!=OB_SAVED) ob_button(OB_PREV,OB_FOOT,87,"返回",0);
    const char *next=s->page==OB_NETWORK?"跳过联网":s->page==OB_REVIEW?
        (s->error?"重试保存":"完成设置"):s->page==OB_SAVED?"进入桌面":"下一步";
    ob_button(OB_NEXT,OB_FOOT,128,next,1);
    if (s->page==OB_START) ob_note(OB_FOOT+5,"上下选择，回车继续");
    else if (s->page==OB_LANGUAGE) ob_note(OB_FOOT+5,"方向键选择，回车继续");
    else if (s->count) ob_note(OB_FOOT+5,"上下切换，左右选择");
    else if (s->page==OB_NETWORK) ob_note(OB_FOOT+5,"按 R 重新检测");
    focus=old_focus;
    draw_clip_active=0;
    window_bottom_corners(w,corners,1);
    cursor();
    present(pixels);
}

static int ob_save(Oobe *s) {
    /* The first committed preferences block is the completion receipt. An
     * interrupted wizard only has the initial, unconfigured MayFS snapshot.
     * Clock, locale and appearance become durable in one CRC-checked A/B save. */
    LocaleEdit edit={0};
    if (!disk_ready || !locale_stage(language_choice,&edit)) return 0;
    ClockPrefs time_pref={pref_zones[s->zone],s->twelve};
    if (!clock_commit(time_pref,preferences_save)) {
        locale_unstage(&edit);
        return 0;
    }
    return 1;
}

static void ob_select(Oobe *s,int key,int click) {
    if (s->page==OB_START) {
        if (key==0x101 || key==0x102 || key=='\t' || key==' ') s->quick^=1;
        if (click) for (int i=0;i<2;i++)
            if (inside(mx,my,OB_X,OB_Y+74+83*i,OB_W,73)) s->quick=i;
    } else if (s->page==OB_LANGUAGE) {
        language_choice=language_move(language_choice,key);
        int cell=(OB_W-LANGUAGE_GAP)/2;
        if (click) for (int i=0;i<MAY_LOCALE_COUNT;i++) {
            int x=OB_X+(i%2)*(cell+LANGUAGE_GAP),y=OB_Y+74+(i/2)*LANGUAGE_ROW_H;
            if (inside(mx,my,x,y,cell,LANGUAGE_CELL_H)) language_choice=(enum MayLocale)i;
        }
    } else if (s->page==OB_NETWORK) {
        if (key=='r' || key=='R' || (click && inside(mx,my,OB_X+OB_W-114,OB_Y+101,98,28)))
            ob_refresh(s);
    } else if (s->count) {
        if (key==0x101) s->row=(s->row+s->count-1)%s->count;
        if (key==0x102 || key=='\t') s->row=(s->row+1)%s->count;
        OobeField f=s->fields[s->row];
        if (key==MAYOS_KEY_LEFT) *f.selected=(*f.selected+f.n-1)%f.n;
        if (key==MAYOS_KEY_RIGHT || key==' ') *f.selected=(*f.selected+1)%f.n;
        if (click) for (int i=0;i<s->count;i++) {
            f=s->fields[i];
            if (!inside(mx,my,f.x,f.y,f.width,32)) continue;
            s->row=i;
            for (int j=0;j<f.n;j++) if (mx<f.x+f.width*(j+1)/f.n) {
                *f.selected=j;
                break;
            }
        }
    }
}

static int linux_first_boot(void) {
    const char *request=getenv("MAYOS_FIRST_RUN");
    u8 prefs[32];
    if (!request || strcmp(request,"MayOS-OOBE-v1") || !disk_ready) return 0;
    copy(profile_name,"mayos",sizeof(profile_name));
    if (fs_prefs_read(prefs,sizeof(prefs))) return 0;
    Oobe s={0};
    ob_defaults(&s);
    int previous=-1, redraw=1, announced=-1;
    u32 last=ticks;
    for (;;) {
        if (s.page!=previous) {
            s.row=s.error=0;
            if (s.page==OB_NETWORK) ob_refresh(&s);
            previous=s.page;
            redraw=1;
        }
        if (redraw || (u32)(ticks-last)>=100) {
            ob_draw(&s);
            if (announced!=s.page) {
                char event[80];
                snprintf(event,sizeof(event),"MayOS OOBE: %s\n",ob_steps[s.page].log);
                serial(event);
                announced=s.page;
            }
            last=ticks;
            redraw=0;
        }
        int key=0;
        if (input_poll(&mx,&my,&buttons,&key)) {
            int click=(buttons&1) && !(oldbuttons&1);
            oldbuttons=buttons;
            redraw=1;
            if (key=='\n' || (click && inside(mx,my,OB_NEXT,OB_FOOT,128,28))) {
                if (s.page==OB_SAVED) {
                    display_language=language_choice;
                    pref_count=0;
                    dirty=1;
                    return s.updates;
                }
                if (s.page==OB_START && s.quick) ob_defaults(&s);
                if (s.page==OB_REVIEW && !ob_save(&s)) {
                    serial("MayOS OOBE: save failed\n");
                    s.error=1;
                } else s.page=(s.quick && s.page==OB_ACCOUNT)?OB_REVIEW:s.page+1;
            } else if (s.page!=OB_START && s.page!=OB_SAVED &&
                       (key==27 || key=='\b' || (click && inside(mx,my,OB_PREV,OB_FOOT,87,28)))) {
                s.page=(s.quick && s.page==OB_REVIEW)?OB_ACCOUNT:s.page-1;
            } else ob_select(&s,key,click);
        }
        platform_idle();
    }
}
#endif
