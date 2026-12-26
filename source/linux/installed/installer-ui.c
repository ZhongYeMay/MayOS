/* Linux64 ISO installer view only. The controller owns validation, input and
 * device access. Nothing here enumerates, reads or writes target disks.
 * Use the same bitmap text renderer, icon atlas, colors, compact metrics,
 * antialiased rounded rects and framebuffer adapter as installed Settings. */
#include <stdint.h>
#include <string.h>
#include <limits.h>
#define MAYOS_INSTALLER_PAINTER
#ifdef MAYOS_HARDWARE_PREVIEW
enum { hardware_preview=1 };
#else
enum { hardware_preview=0 };
#endif
#include "../../kernel/gui.c"
#include "framebuffer.h"
#include "installer_icons.h"
#undef memcpy
#undef memset
#undef strlen
#undef strcmp
#define EXPORT __attribute__((visibility("default")))
#define GLYPH(name) (LINUX_ICON_DIRECT+LINUX_ICON_##name)
#define ART(name) (INSTALL_ICON_##name)
enum { IX=452, IY=165, IW=576, IB=511 };
/* Wire format: 41 UTF-8 strings; disk rows use four fields, at most four rows.
 * The two password strings are masked by the controller. The painter also
 * substitutes asterisks so this ABI can never display a password verbatim. */
enum {
    PAGE, FOCUS_KEY, ERR, CLOCK_HM, MODEL, DEVICE, IDENT, HOME_SIZE, FREE_SIZE,
    HOME_MAX, HOME_EDIT, PERCENT, STAGE, SECRET, REPEAT_SECRET, CONSENT,
    PHRASE, MEDIA_OK, DISK_OK, PAGE_NO, DRIVE_BASE,
    VERSION_LABEL=36, BAD_STAGE, RESOLUTION, CAN_CHOOSE, LOCK_NEXT, ARG_COUNT
};
static const char **ui;
static char hits[768];
static size_t used_hits;
static int frame_ready;
static int menu_row;
static int panel_y, panel_h, row_no;
static int hot_x, hot_y, hot_w, hot_h;

void *mayos_memset(void *d,int v,u32 n){return memset(d,v,n);}
void *mayos_memcpy(void *d,const void *s,u32 n){return memmove(d,s,n);}
u32 mayos_strlen(const char *s){return (u32)strlen(s);}
int mayos_strcmp(const char *a,const char *b){return strcmp(a,b);}
void copy(char *out,const char *in,int capacity) {
    if(capacity<=0)return;
    int n=0;
    while(n<capacity-1&&in[n]){out[n]=in[n];n++;}
    out[n]=0;
}
void display_get_info(MayDisplayInfo *d) {
    *d=(MayDisplayInfo){.width=1920,.height=1080,.bpp=32,.scale_percent=150};
}
static const char *val(int index) {return ui[index]?ui[index]:"";}
static int yes(int index) {return !strcmp(val(index),"1");}
static int is_page(const char *p){return !strcmp(val(PAGE),p);}
static unsigned long long amount(int index) {
    const char *p=val(index);
    if(!*p||strspn(p,"0123456789")!=strlen(p))return 0;
    unsigned long long r=strtoull(p,NULL,10);
    return r>0xfffffffffffULL?0:r;
}
static const char *leaf(void) {
    const char *sep=strrchr(val(DEVICE),'/');
    return sep?sep+1:val(DEVICE);
}
static void add_hit(const char *cmd,int x,int y,int w,int h) {
    if(!cmd||!*cmd||used_hits>=sizeof(hits)-1)return;
    int n=snprintf(hits+used_hits,sizeof(hits)-used_hits,"%s\t%d\t%d\t%d\t%d\n",cmd,x,y,w,h);
    if(n<0||(size_t)n>=sizeof(hits)-used_hits){hits[used_hits]=0;return;}
    used_hits+=(size_t)n;
    if(!strcmp(cmd,val(FOCUS_KEY))){hot_x=x;hot_y=y;hot_w=w;hot_h=h;}
}
static void focus_mark(void) {
    if(hot_w<=0)return;
    /* Draw just the outline, leaving the control and its label untouched. */
    int x=hot_x-2,y=hot_y-2,w=hot_w+4,h=hot_h+4;
    u32 color=pref_tint();
    rect(x+5,y,w-10,1,color);rect(x+5,y+h-1,w-10,1,color);
    rect(x,y+5,1,h-10,color);rect(x+w-1,y+5,1,h-10,color);
    for(int j=0;j<2;j++)for(int i=0;i<2;i++){
        int px=x+(i?w-1:0),py=y+(j?h-1:0),dx=i?-1:1,dy=j?-1:1;
        stroke(px+dx,py+4*dy,px+4*dx,py+dy,1,color);
    }
}
static void draw_titlebar(Window *w) {
    WindowBar bar=window_bar(1);
    soft_roundrect(w->x,w->y,w->w,w->h,WINDOW_RADIUS,0x5b5c64);
    soft_roundrect(w->x+1,w->y+1,w->w-2,w->h-2,WINDOW_RADIUS-1,panel);
    const int inset=title_px(CHROME_INSET,bar.scale);
    rect(w->x+inset,w->y+bar.height-1,w->w-inset*2,1,line);
    installer_icon(w->x+inset,w->y+(bar.height-bar.icon)/2,ART(DISK),bar.icon);
    int x=w->x+title_px(CHROME_TEXT,bar.scale);
    const char *title="安装程序";
    while(*title){
        int cp=may_utf8_next(&title),src=glyph_width(cp);
        int advance=src/8*title_px(8,bar.scale),h=title_px(19,bar.scale);
        app_glyph(x,w->y+(bar.height-h)/2,glyph_pixels(cp,display_language),
                  16,src,20,advance,h,ink);x+=advance;
    }
}
static void shell_bar(void) {
    rect(0,0,W,H,MAY_DARK_BACKGROUND);rect(0,31,W,1,0x171719);
    linux_wordmark(17,7,62,ink);text(103,6,"安装程序",ink);
    text(193,6,hardware_preview?"MayOS Linux64 · 硬件兼容预览版":"MayOS Linux64",muted);
    pref_right(W-154,6,170,val(RESOLUTION),muted);
    symbol(W-126,7,GLYPH(OFFLINE),18,muted);
    text(W-99,6,"UTC",muted);
    pref_right(W-18,6,49,val(CLOCK_HM),muted);
}
static void sidebar(Window w) {
    int left=w.x+1,top=w.y+SETTINGS_ORIGIN,h=w.h-SETTINGS_ORIGIN-1;
    int x=left+11,y=top+10;
    rect(left,top,200,h,0x161619);rect(left+199,top,1,h,0x29292e);
    text(x+7,y+4,"全新安装",muted);y+=23;
    const char *names[]={"安装方式","安装偏好","检查安装介质","选择磁盘","高级分区",
                         "管理员账户","安装方案","确认写入","安装与校验","安装完成"};
    const int icons[]={-GLYPH(START),ART(REGION),-GLYPH(SEARCH),ART(DISK),-GLYPH(TARGET_DISK),
                       ART(ACCOUNT),-GLYPH(DOCUMENT),ART(PRIVACY),-GLYPH(UPDATES),-GLYPH(COMPLETE)};
    for(int i=0;i<10;i++,y+=28){
        int on=menu_row==i;
        if(on)soft_roundrect(x,y,178,27,8,pref_selected());
        if(icons[i]<0)symbol(x+9,y+4,-icons[i],18,on?pref_tint():muted);
        else installer_icon(x+9,y+4,icons[i],18);
        text(x+36,y+4,names[i],on?pref_tint():i>menu_row?muted:ink);
    }
    rect(x+7,top+h-74,161,1,line);
    pref_fit(x+7,top+h-62,166,"MayOS Linux64",ink);
    pref_fit(x+7,top+h-37,166,val(VERSION_LABEL),muted);
}
static void heading(const char *title,const char *hint,int icon) {
    int x=IX;
    if(icon>=0){installer_icon(x,IY+2,icon,52);x+=68;}
    heading_text(x,IY,title,ink);pref_fit(x,IY+37,IX+IW-x,hint,muted);
}
static void card(int top,int count,int height) {
    panel_y=top;panel_h=height;row_no=0;
    pref_card(IX,top,IW,count*height);
}
static int midrow(void) {
    int y=panel_y+row_no*panel_h;
    if(row_no++)pref_rule(IX,y,IW);
    return y+panel_h/2;
}
static void kv(const char *label,const char *value) {
    pref_info(IX,midrow()-9,IW,label,value);
}
static void choose_row(const char *name,const char *subtitle,int icon,const char *cmd) {
    int y=midrow();
    if(icon<0)symbol(IX+18,y-11,-icon,22,muted);
    else installer_icon(IX+14,y-16,icon,33);
    text(IX+61,y-22,name,ink);pref_fit(IX+61,y+3,IW-102,subtitle,muted);
    stroke(IX+IW-23,y-4,IX+IW-19,y,2,muted);
    stroke(IX+IW-19,y,IX+IW-23,y+4,2,muted);
    add_hit(cmd,IX+5,y-panel_h/2+3,IW-10,panel_h-6);
}
static void control(int x,int y,int w,const char *label,const char *cmd,int enabled,int danger) {
    u32 bgc=!enabled?0x232327:danger?0xc74e4a:blend(pref_card_color(),ink,18);
    soft_roundrect(x,y,w,28,8,bgc);
    center_text(x,w,y+5,label,enabled?ink:0x888891);
    if(enabled)add_hit(cmd,x,y,w,28);
}
static void footer(const char *left,const char *action,int back,const char *name,const char *cmd) {
    rect(IX,IB-15,IW,1,line);
    int width=name?text_width(name)+34:0;
    if(width<104)width=104;
    if(left)control(IX,IB,text_width(left)+36,left,action,1,0);
    if(back)control(IX+IW-width-97,IB,87,"返回","back",1,0);
    if(name){
        int enabled=strcmp(cmd,"next")||!yes(LOCK_NEXT);
        control(IX+IW-width,IB,width,name,cmd,enabled,is_page("permission"));
    }
}
static void forward(const char *label){footer(NULL,NULL,1,label,"next");}
static void helper(int y,const char *copytext){pref_fit(IX,y,IW,copytext,muted);}
static void field_box(int x,int y,int w,int h,const char *cmd,const char *value,int secret) {
    int active=!strcmp(val(FOCUS_KEY),cmd);
    soft_roundrect(x,y,w,h,8,line);soft_roundrect(x+1,y+1,w-2,h-2,7,0x0e0e11);
    char hidden[82];
    if(secret){
        size_t n=strnlen(value,sizeof(hidden)-1);
        memset(hidden,'*',n);hidden[n]=0;value=hidden;
    }
    while(*value&&text_width(value)>w-28)may_utf8_next(&value);
    text(x+11,y+h/2-9,value,ink);
    if(active)rect(x+12+text_width(value),y+(h-16)/2,1,16,pref_tint());
    add_hit(cmd,x,y,w,h);
}
static void idline(char *out,size_t n) {
    snprintf(out,n,"%.64s · %.56s · 尾号 %.16s",val(MODEL),val(DEVICE),val(IDENT));
}
static void welcome_screen(void) {
    menu_row=0;
    if(hardware_preview)
        heading("安装 MayOS","硬件兼容预览版。仅限空白整盘，不支持升级。",-1);
    else heading("安装 MayOS","选择安装方式。安装和升级都可以离线完成。",-1);
    card(IY+80,hardware_preview?2:4,hardware_preview?71:57);
    choose_row("全新安装","将 MayOS 安装到一块独立的空白磁盘。",ART(DISK),"next");
    if(!hardware_preview)choose_row("升级已有系统","使用文本升级程序将新版写入备用系统槽。",-GLYPH(UPDATES),"upgrade");
    choose_row("文本安装器","切换至键盘操作的文本安装程序。",-GLYPH(TERMINAL),"text");
    if(!hardware_preview)choose_row("如何恢复用户备份","在独立 Linux 桌面从备份导出文件，不执行安装。",-GLYPH(DOCUMENT),"recoveryhelp");
    footer("退出安装","quit",0,NULL,NULL);
    pref_right(IX+IW,IB+5,320,"x86_64  ·  离线安装",muted);
}
static void recovery_help_screen(void) {
    menu_row=0;
    heading("离线恢复用户备份","本页仅说明操作，不会挂载或更改磁盘。",ART(DISK));
    card(IY+76,4,45);
    kv("运行环境","独立 Linux 桌面 · 普通用户");
    kv("介质内目录","recovery/");
    kv("离线程序","MayOS-Recovery.pyz");
    kv("使用说明","README-zh.txt");
    helper(424,"请在独立桌面先校验备份，再导出到另一块可移动介质。");
    footer(NULL,NULL,1,NULL,NULL);
}
static void preferences_screen(void) {
    menu_row=1;
    heading("安装偏好","这是当前安装介质使用的默认设置。",ART(DISPLAY));
    card(IY+73,5,39);
    kv("界面语言","简体中文");kv("键盘布局","美式 QWERTY");
    kv("显示分辨率",val(RESOLUTION));kv("安装组件",hardware_preview?"硬件兼容版 · 离线镜像":"标准安装 · 离线镜像");
    kv("分区方案","默认 /home 1024 MiB · 验盘后可调整");
    helper(450,"只支持完全空白的整盘。EFI 引导分区和 A/B 系统槽大小固定。");
    forward("检查安装介质");
}
static void disks_screen(void) {
    menu_row=3;
    heading("选择安装磁盘","仅可选择独立的空白整盘。将先只读扫描，不写入。",ART(DISK));
    int y=IY+73,head=34,row=38;
    int pos[]={41,191,289,412,488,564};
    const char *names[]={"型号","容量","设备路径","指纹尾号","状态"};
    pref_card(IX,y,IW,head+4*row);
    for(int j=0;j<5;j++)text(IX+pos[j],y+8,names[j],muted);
    y+=head;
    int shown=0;
    for(int i=0;i<4;i++,y+=row){
        int start=DRIVE_BASE+i*4;
        const char *path=val(start+1);
        if(!*path)continue;
        shown++;
        int usable=!*val(start+3),picked=usable&&!strcmp(path,val(DEVICE));
        pref_rule(IX,y,IW);
        if(picked)soft_roundrect(IX+4,y+2,IW-8,row-4,7,pref_selected());
        if(usable){
            soft_roundrect(IX+16,y+12,14,14,7,picked?pref_tint():muted);
            soft_roundrect(IX+17,y+13,12,12,6,picked?pref_selected():pref_card_color());
            if(picked)soft_roundrect(IX+20,y+16,6,6,3,pref_tint());
            const char *cmds[]={"drive0","drive1","drive2","drive3"};
            add_hit(cmds[i],IX+5,y+3,IW-10,row-6);
        }else rect(IX+19,y+19,9,1,muted);
        /* label() sanitizes the model to ASCII. Keep the capacity visible
         * even when a long model is ellipsized. Never clip off the unit. */
        char model[120];copy(model,val(start),sizeof(model));
        char *sep=strstr(model,"  ·  ");
        const char *size=sep?sep+strlen("  ·  "):"";
        if(sep)*sep=0;
        const char *columns[]={model,size,path,val(start+2),
            usable?(picked?"已选择":"待扫描"):val(start+3)};
        for(int j=0;j<5;j++)
            pref_fit(IX+pos[j],y+10,pos[j+1]-pos[j]-5,columns[j],usable?ink:muted);
    }
    if(!shown)center_text(IX,IW,IY+177,"尚未检测到可用的整盘",muted);
    int num=1,last=1;
    if(sscanf(val(PAGE_NO),"%d / %d",&num,&last)!=2)num=last=1;
    if(last>1){
        control(IX,y+10,88,"上一页","prevpage",num>1,0);
        center_text(IX+93,84,y+15,val(PAGE_NO),ink);
        control(IX+182,y+10,88,"下一页","nextpage",num<last,0);
    }else helper(y+14,"要求：可写整盘，至少约 4.1 GiB，逻辑扇区为 512 字节。");
    footer("重新检测","refresh",1,"扫描所选磁盘","next");
}
static void busy_screen(void) {
    int media=is_page("media"),check=is_page("check");
    menu_row=media?2:check?3:8;
    int ready=(media&&yes(MEDIA_OK))||(check&&yes(DISK_OK));
    char target[168],caption[48],bar[24];idline(target,sizeof(target));
    copy(caption,media?"检查安装介质":check?"检查目标磁盘":"正在安装 MayOS",sizeof(caption));
    heading(caption,media?"比对系统镜像的 SHA-256。":target,ART(DISK));
    int pct=atoi(val(PERCENT));
    pct=ready||pct>100?100:pct<0?0:pct;
    snprintf(bar,sizeof(bar),"%d%%",pct);
    pref_fit(IX,IY+83,IW-84,ready?"检查完成":*val(STAGE)?val(STAGE):"处理中",ink);
    pref_right(IX+IW,IY+83,72,bar,ink);
    soft_roundrect(IX,IY+112,IW,5,2,line);
    if(pct>0)soft_roundrect(IX,IY+112,IW*pct/100,5,2,pref_tint());
    card(IY+139,3,38);
    if(media){
        kv("安装介质","MayOS Linux64 · 只读");kv("镜像完整性",ready?"校验通过":"正在校验");
        kv("目标磁盘","尚未选择");
    }else{
        char home[40];snprintf(home,sizeof(home),"%.16s MiB",val(HOME_SIZE));
        kv("目标设备",val(DEVICE));kv("设备指纹尾号",val(IDENT));
        kv(check?"空白检查":"个人文件分区",check?(ready?"检查通过":"只读扫描中"):home);
    }
    if(ready)forward(media?"选择磁盘":"分区设置");
    else helper(445,media||check?"请等待检查完成，不要拔出安装介质或磁盘。":"请保持电源和安装介质连接，不要强制关机。");
}
static void partition_screen(void) {
    menu_row=4;
    char title[180],size[64],hint[192];idline(title,sizeof(title));
    heading("高级分区",title,ART(DISK));
    pref_right(IX+IW,IY+5,170,"空盘检查通过",muted);
    unsigned long long max=amount(HOME_MAX),edit=amount(HOME_EDIT);
    int ok=edit>=1024&&edit<=max;
    unsigned long long home=ok?edit:amount(HOME_SIZE);
    if(home>max)home=max;
    unsigned long long units[]={64,1536,1536,home,max-home};
    const u32 colors[]={0xd9b777,0x838bb4,0x687aa0,0x9cbdff,0x3c3d44};
    const char *names[]={"EFI 引导分区","系统槽 A","备用槽 B","个人文件 /home","未分配"};
    unsigned long long at=0;
    for(int i=0;i<5;i++){
        int left=(int)(at*IW/(max+3136));at+=units[i];
        int right=(int)(at*IW/(max+3136));
        if(right>left)rect(IX+left,235,right-left,14,colors[i]);
    }
    card(263,5,32);
    for(int i=0;i<5;i++){
        int mid=midrow();
        soft_roundrect(IX+16,mid-5,10,10,3,colors[i]);text(IX+37,mid-9,names[i],ink);
        if(i==3){
            field_box(IX+216,mid-13,100,26,"home",val(HOME_EDIT),0);
            text(IX+326,mid-9,"MiB",muted);
            control(IX+IW-131,mid-14,115,"用完剩余空间","maxhome",1,0);
        }else{
            snprintf(size,sizeof(size),"%llu MiB",units[i]);text(IX+228,mid-9,i==4&&!ok?"—":size,ink);
            pref_right(IX+IW-16,mid-9,190,i==4?"随容量调整":"固定",muted);
        }
    }
    snprintf(hint,sizeof(hint),"/home 可设 1024–%llu MiB。盘首预留 1 MiB，盘尾预留 2 MiB。",max);
    helper(434,hint);
    if(!*val(ERR))helper(461,"保留默认容量也可以继续。应用方案后仍需核对并确认写入。");
    footer("恢复默认","reset",1,"应用方案","next");
}
static void account_screen(void) {
    menu_row=5;
    heading("本地管理员","保管好管理密码。首次开机将沿用此账户。",ART(ACCOUNT));
    card(IY+72,1,42);kv("登录名","mayos");
    text(IX,298,"管理密码",ink);field_box(IX,324,IW,33,"password",val(SECRET),1);
    text(IX,367,"再次确认密码",ink);field_box(IX,393,IW,33,"verify",val(REPEAT_SECRET),1);
    if(!*val(ERR))helper(450,"至少 10 个字符，最多 255 个 UTF-8 字节。请确保两次输入一致。");
    forward("核对安装方案");
}
static void summary_screen(void) {
    menu_row=6;
    char target[168],layout[125],remain[104];idline(target,sizeof(target));
    heading("核对安装方案","请检查设备和分区。下一步还需明确确认写入。",ART(DISK));
    card(IY+70,5,39);
    kv("目标磁盘",target);
    kv("语言和键盘","简体中文 · 美式 QWERTY");
    kv("安装组件",hardware_preview?"硬件兼容版 · MayOS Linux64":"标准安装 · MayOS Linux64");
    snprintf(layout,sizeof(layout),"EFI 64 · A/B 各 1536 · /home %.16s",val(HOME_SIZE));
    snprintf(remain,sizeof(remain),"%.16s MiB · 另预留 3 MiB",val(FREE_SIZE));
    kv("分区布局（MiB）",layout);kv("未分配空间",remain);
    helper(447,"只会写入所选的空白整盘。未分配空间不会自动扩容。");
    forward("继续核对");
}
static void permission_screen(void) {
    menu_row=7;
    char msg[180];
    heading("确认写入磁盘","安装程序会给这块空白盘重新分区。",ART(DISK));
    text(IX+68+text_width("安装程序会给这块空白盘重新分区。"),IY+37,"写入后无法撤销。",0xff9996);
    card(IY+73,3,37);
    kv("目标磁盘",val(MODEL));
    snprintf(msg,sizeof(msg),"%.72s · %.16s",val(DEVICE),val(IDENT));kv("设备路径与尾号",msg);
    snprintf(msg,sizeof(msg),"/home %.16s MiB · 未分配 %.16s MiB",val(HOME_SIZE),val(FREE_SIZE));
    kv("分区方案",msg);
    int y=368;
    soft_roundrect(IX+1,y+2,15,15,4,yes(CONSENT)?pref_tint():muted);
    if(yes(CONSENT))pref_check(IX+3,y+5,on_accent);
    else soft_roundrect(IX+2,y+3,13,13,3,0x0e0e11);
    text(IX+26,y,"我已核对目标磁盘，确认使用整块盘。",ink);
    add_hit("consent",IX,y,311,20);
    snprintf(msg,sizeof(msg),"请输入 INSTALL %.64s 以确认安装。",leaf());pref_fit(IX,402,IW,msg,ink);
    field_box(IX,428,IW,32,"phrase",val(PHRASE),0);
    footer("重新选盘","choose",1,"开始安装","next");
}
static void end_screen(void) {
    if(is_page("done")){
        menu_row=9;
        char label[168];idline(label,sizeof(label));
        heading("安装完成","目标磁盘已通过写入校验。",ART(DISK));
        card(IY+74,3,52);kv("目标磁盘",label);kv("启动系统","MayOS Linux64 · A 槽");kv("本地管理员","mayos");
        helper(436,"建议先关机，再移除安装介质。下次请从目标盘启动。");
        footer("重新启动","restart",0,"关机","poweroff");
    }else if(is_page("error")){
        menu_row=-1;
        heading("安装未完成","请先检查错误原因，再决定下一步操作。",ART(DISK));
        card(IY+74,2,57);kv("所在阶段",val(BAD_STAGE));
        int mid=midrow();pref_fit(IX+16,mid-9,IW-32,val(ERR),0xffaaa7);
        helper(381,yes(CAN_CHOOSE)?"可重新选择并检查另一块空白整盘。":"若已开始写入，目标磁盘可能已被部分修改。");
        helper(414,"请勿从未完成安装的磁盘启动。");
        if(yes(CAN_CHOOSE))footer("退出安装","quit",0,"重新选盘","choose");
        else footer(NULL,NULL,0,"退出安装","quit");
    }else{
        menu_row=-1;
        heading("退出安装程序？","关机后，请拔出安装介质。",ART(DISK));
        card(IY+74,2,55);kv("尚未应用的设置","退出后清除");kv("下次启动","请检查启动顺序");
        footer(NULL,NULL,1,"关机","poweroff");
    }
}
/* Hotspots stay valid until the next call. Only enabled actions are emitted.
 * The single-threaded controller can omit the logical BGRA copy by passing
 * NULL, then call mayos_present() for fbdev output after successful paint. */
EXPORT const char *mayos_hotspots(void) {return hits;}
EXPORT int mayos_render(uint32_t *destination,const char **state) {
    used_hits=0;hits[0]=0;hot_w=0;frame_ready=0;draw_clip_active=0;
    if(!state||!state[0])return -1;
    ui=state;palette();focus=1;active_menu=-1;mx=my=-1;
    shell_bar();
    Window *bounds=&windows[1];bounds->open=1;
    draw_titlebar(bounds);
    Window body=client_window(1);
    u32 corners[2][WINDOW_INNER_RADIUS][WINDOW_INNER_RADIUS];
    window_bottom_corners(bounds,corners,0);
    draw_clip_left=bounds->x+1;draw_clip_top=body.y+SETTINGS_ORIGIN;
    draw_clip_right=bounds->x+bounds->w-1;draw_clip_bottom=bounds->y+bounds->h-1;
    draw_clip_active=1;
    if(is_page("welcome"))welcome_screen();
    else if(is_page("recoveryhelp")&&!hardware_preview)recovery_help_screen();
    else if(is_page("preferences"))preferences_screen();
    else if(is_page("disks"))disks_screen();
    else if(is_page("media")||is_page("check")||is_page("writing"))busy_screen();
    else if(is_page("partition"))partition_screen();
    else if(is_page("account"))account_screen();
    else if(is_page("summary"))summary_screen();
    else if(is_page("permission"))permission_screen();
    else if(is_page("done")||is_page("error")||is_page("quit"))end_screen();
    else {draw_clip_active=0;ui=NULL;return -1;}
    sidebar(body);focus_mark();
    if(*val(ERR)&&!is_page("error"))pref_fit(IX,467,IW,val(ERR),0xffaaa7);
    draw_clip_active=0;window_bottom_corners(bounds,corners,1);
    if(destination)memcpy(destination,pixels,sizeof(pixels));
    frame_ready=1;ui=NULL;return 0;
}
EXPORT int mayos_present(uint32_t *dest,int width,int height,int stride_bytes) {
    if(!dest||!frame_ready||width<640||height<480||width>16384||height>16384||
       stride_bytes<width*4||(stride_bytes&3)||stride_bytes>INT_MAX/height)return -1;
    MaySurface s={.data=(u8*)dest,.width=(u32)width,.height=(u32)height,
      .pitch=(u32)stride_bytes,.bpp=32,.red=16,.red_bits=8,.green=8,.green_bits=8,
      .blue=0,.blue_bits=8};
    if(!surface_valid(&s,(u64)stride_bytes*height))return -1;
    surface_present(&s,pixels,0);return 0;
}
