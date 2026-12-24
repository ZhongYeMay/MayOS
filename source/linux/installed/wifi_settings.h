/* Hardware Preview only. Shares the Network pane, theme and keyboard targets.
 * A visit reads status; RF scans and changes require an explicit action. */
#ifndef MAYOS_WIFI_SETTINGS_H
#define MAYOS_WIFI_SETTINGS_H
enum { WF_IP_INFO=WF_ACTIONS, WF_SHOW_LIST, WF_PREV_PAGE, WF_NEXT_PAGE,
       WF_BACK, WF_FIELD, WF_ASK_FORGET, WF_CANCEL_FORGET };
enum { WF_LIST, WF_DETAIL, WF_CONFIRM };
enum { WF_ASSISTANT=1, WF_DOWNLOAD };
enum { WA_OPEN, WA_FROM_HARDWARE, WA_BACK, WA_REFRESH, WA_NEXT, WA_GUIDE, WA_DISC };
static int wf_help;
static WifiSnapshot wf_snapshot;
static WifiClient wf_child;
static int wf_view,wf_ip,wf_visited,wf_index=-1,wf_page,wf_rows,wf_invalid;
static char wf_secret[65];
static u32 wf_touched,wf_updated;
static int wf_checks;

static const WifiNetwork *wf_net(void) {
    return wf_index>=0 && wf_index<wf_snapshot.count ? &wf_snapshot.items[wf_index] : NULL;
}
static void wf_repaint(void) {
    pref_body=pref_count=0;
    settings_focus=-1;
    dirty=1;
}
static void wf_cancel(void) {
    hw_wipe(wf_secret,sizeof(wf_secret));
    wf_invalid=0;
    wf_index=-1;
    if (wf_view!=WF_LIST) { wf_view=WF_LIST; wf_repaint(); }
}
static void wf_leave(void) {
    wf_cancel();
    wf_help=wf_ip=wf_visited=wf_page=0;
}
static void wf_run(int action) {
    const WifiNetwork *n=wf_net();
    if (wf_child.pid || !wifi_allowed(&wf_snapshot,action,n)) return;
    if (action==WF_CONNECT && (wf_invalid==2 || !wifi_password(n,wf_secret))) {
        if (wf_invalid!=2) wf_invalid=1;
        settings_focus=0;
        dirty=1;
        return;
    }
    if (!wifi_begin(&wf_child,&wf_snapshot,action,n,wf_secret)) {
        wf_snapshot=(WifiSnapshot){0};
        strcpy(wf_child.error,"service");
    }
    wf_cancel();
    wf_repaint();
}
static void wf_tick(void) {
    int showing=settings_tab==SETTINGS_NETWORK && windows[1].open && !windows[1].min &&
                !wf_ip && hw_build();
    if (wf_view && (!showing || focus!=1 || settings_search_active || active_menu>=0 ||
        start_open || context_open || modal || top_panel || (u32)(ticks-wf_touched)>9000)) wf_cancel();
    int result=wifi_poll(&wf_child);
    if (result) {
        wf_snapshot=result==1?wf_child.next:(WifiSnapshot){0};
        wf_updated=ticks;
        wf_page=0;
        if (wf_child.action!=WF_STATUS) wf_checks=0;
        if (showing && wf_help) dirty=1;
        else if (showing) wf_repaint();
        if (settings_tab==SETTINGS_NETWORK) pref_snapshot_valid=0;
    }
    if (!showing) { wf_visited=0; return; }
    if (!wf_visited) {
        wf_visited=1;
        wf_checks=0;
        if (!wf_child.pid && !result) wf_run(WF_STATUS);
    } else if (wf_snapshot.state==WF_CONNECTING && !wf_child.pid &&
               !wf_view && wf_checks<10 && (u32)(ticks-wf_updated)>=300) {
        /* Never resend a password or repeat a change. */
        wf_checks++;
        wf_run(WF_STATUS);
    }
}
static const char *wf_error(const char *e) {
    if (!strcmp(e,"no_adapter")) return S("没有可用无线接口，请查看兼容助手。","No Wi-Fi interface. Check compatibility.");
    if (!strcmp(e,"unsupported")) return S("此系统不支持 Wi-Fi 管理。","Wi-Fi management is unavailable on this build.");
    if (!strcmp(e,"service")) return S("无线网络服务不可用。请检查系统组件。","Wi-Fi service unavailable. Check installed components.");
    if (!strcmp(e,"busy")) return S("另一项网络操作仍在进行，请稍后刷新。","Another network task is running. Refresh shortly.");
    if (!strcmp(e,"request") || !strcmp(e,"protocol")) return S("未能核实网络状态，请刷新后重试。","Invalid network response. Refresh to retry.");
    if (!strcmp(e,"stale")) return S("网络信息已改变。请重新扫描并选择网络。","Network changed. Scan and select the network again.");
    if (!strcmp(e,"security")) return S("不支持此安全类型。可连接开放和个人加密网络。","Unsupported security. Choose an open or personal network.");
    if (!strcmp(e,"password")) return S("密码格式无效。请核对长度和字符。","Invalid password format. Check length and characters.");
    if (!strcmp(e,"auth")) return S("身份验证失败。核对密码；已保存的网络可先忘记。","Authentication failed. Check the password or forget the saved network.");
    if (!strcmp(e,"timeout")) return S("连接超时，请靠近接入点并刷新状态。","Timed out. Move closer and refresh the connection state.");
    if (!strcmp(e,"blocked")) return S("无线信号已被阻止。请检查无线开关或飞行模式。","Radio blocked. Check your wireless switch or airplane mode.");
    if (!strcmp(e,"disabled")) return S("Wi-Fi 尚未开启。请刷新状态后开启。","Wi-Fi is off. Refresh to enable the radio.");
    if (!strcmp(e,"unmanaged")) return S("无线网卡未由网络服务管理，请检查配置。","Adapter unmanaged. Check the network service configuration.");
    if (!strcmp(e,"storage")) return S("无法保存网络设置。请检查存储空间和权限。","Cannot save settings. Check storage and permissions.");
    return S("网络操作未完成，请刷新后查看连接状态。","Action failed. Refresh to check your connection.");
}
static const char *wf_phase(void) {
    switch (wf_child.action) {
    case WF_SCAN: return S("正在扫描附近的网络","Scanning nearby networks");
    case WF_ENABLE: return S("正在开启 Wi-Fi","Enabling Wi-Fi");
    case WF_CONNECT: return S("正在连接","Connecting");
    case WF_DISCONNECT: return S("正在断开连接","Disconnecting");
    case WF_FORGET: return S("正在移除已保存的网络","Removing saved network");
    case WF_AUTO_ON: case WF_AUTO_OFF: return S("正在更改自动加入设置","Changing auto-join");
    default: return S("正在读取 Wi-Fi 状态","Reading Wi-Fi status");
    }
}
static const char *wf_security(int kind) {
    return kind==WF_WPA2?"WPA2":kind==WF_WPA3?"WPA3":
           kind==WF_OPEN?S("开放","Open"):S("其他","Other");
}
static const char *wf_title(void) {
    if (wf_child.pid) return wf_phase();
    switch (wf_snapshot.state) {
    case WF_ABSENT: return S("未发现可用的无线接口","No Wi-Fi interface available");
    case WF_BLOCKED: return S("无线信号被阻止","Wireless radio blocked");
    case WF_DISABLED: return S("Wi-Fi 已关闭","Wi-Fi is off");
    case WF_UNMANAGED: return S("无线网卡未受管理","Wi-Fi adapter unmanaged");
    case WF_IDLE: return S("Wi-Fi 未连接","Wi-Fi disconnected");
    case WF_CONNECTING: return S("Wi-Fi 正在连接","Wi-Fi connecting");
    case WF_CONNECTED: return S("Wi-Fi 已连接","Wi-Fi connected");
    default: return S("Wi-Fi 操作未完成","Wi-Fi action not completed");
    }
}
static const char *wf_subtitle(void) {
    if (wf_child.pid) return S("可继续使用其他应用。","You can keep using other apps.");
    switch (wf_snapshot.state) {
    case WF_ABSENT: return S("可继续使用有线网络，或检查无线网卡驱动。","Use Ethernet or check your wireless driver.");
    case WF_BLOCKED: return wf_error("blocked");
    case WF_DISABLED: return S("开启后即可查找附近的网络。","Enable the radio to find nearby networks.");
    case WF_UNMANAGED: return wf_error("unmanaged");
    case WF_CONNECTING: return S("正在等待连接结果。","Waiting for the connection.");
    case WF_CONNECTED:
        for (int i=0;i<wf_snapshot.count;i++)
            if (wf_snapshot.items[i].active) return wf_snapshot.items[i].name;
        return S("已连接到无线网络，未检测互联网。","Connected locally. Internet not tested.");
    case WF_IDLE: return S("选择网络以连接，或管理已保存的网络。","Choose a network to connect or manage saved networks.");
    default: return wf_error(wf_child.error);
    }
}
static void wf_bar(int x,int y,int signal) {
    for (int i=0;i<4;i++) {
        int h=5+i*4;
        soft_roundrect(x+i*5,y+17-h,3,h,1,signal>=i*25?(signal>=0?pref_tint():muted):line);
    }
}
static int wf_needs_password(const WifiNetwork *n) {
    return n && !n->saved && (n->security==WF_WPA2 || n->security==WF_WPA3) &&
           wifi_allowed(&wf_snapshot,WF_CONNECT,n);
}
static void wf_field(int x,int y,int w) {
    int hover=pref_target(x,y,w,36,PREF_WIFI,WF_FIELD);
    soft_roundrect(x,y,w,36,8,!settings_focus?pref_tint():hover?muted:line);
    soft_roundrect(x+1,y+1,w-2,34,7,dark?0x101014:0xffffff);
    char mask[65]={0};
    int chars=(int)strlen(wf_secret),max=(w-26)/APP_CELL;
    if (chars>max) chars=max;
    if (chars>0) {
        memset(mask,'*',chars);
        text(x+12,y+9,mask,ink);
    } else pref_fit(x+12,y+9,w-24,S("输入 Wi-Fi 密码","Enter the Wi-Fi password"),muted);
    if (!settings_focus) rect(x+12+text_width(mask),y+9,1,17,pref_tint());
}
static void wf_detail(PrefPane p,const WifiNetwork *n) {
    int x=p.x,y=p.y,w=p.w,extra=p.extra/3;
    int confirm=wf_view==WF_CONFIRM,secret=wf_needs_password(n);
    int join=wifi_allowed(&wf_snapshot,WF_CONNECT,n);
    int leave=wifi_allowed(&wf_snapshot,WF_DISCONNECT,n);
    int managed=n->saved && n->security!=WF_OTHER && wf_snapshot.state!=WF_CONNECTING;
    pref_card(x,y,w,217+extra);
    symbol(x+16,y+16,8,22,pref_tint());
    pref_fit(x+48,y+19,w-64,n->name,ink);
    pref_rule(x,y+52,w);
    if (confirm) {
        text(x+16,y+76,S("忘记此网络？","Forget this network?"),ink);
        pref_fit(x+16,y+110,w-32,n->active?
                 S("将断开当前连接，并移除此网络的保存信息。","Disconnect now and remove this saved network.") :
                 S("将移除此网络的保存信息，不再自动加入。","Remove this saved network and stop auto-joining."),muted);
        if (n->security!=WF_OPEN)
            pref_fit(x+16,y+144,w-32,S("下次连接需要重新输入密码。","The password will be required next time."),muted);
        pref_button(x+w-254,y+234+extra,116,S("取消","Cancel"),PREF_WIFI,WF_CANCEL_FORGET,0);
        pref_button(x+w-126,y+234+extra,126,S("确认忘记","Forget"),PREF_WIFI,WF_FORGET,1);
        return;
    }
    char details[112];
    const char *status=n->active?S("已连接","Connected"):n->signal<0?S("不在范围内","Out of range"):
        n->saved?S("已保存","Saved"):S("可用","Available");
    if (n->signal<0) snprintf(details,sizeof(details),"%s   ·   %s",wf_security(n->security),status);
    else snprintf(details,sizeof(details),"%s   ·   %s   ·   %d%%",wf_security(n->security),status,n->signal);
    pref_fit(x+16,y+66,w-32,details,muted);
    if (secret) {
        wf_field(x+16,y+101,w-32);
        const char *hint=wf_invalid==2?S("密码过长，请按退格键修正。","Too long. Use Backspace to correct it.") :
            n->security==WF_WPA2?S("8 至 63 个可打印 ASCII 字符，或 64 位十六进制密钥。","8–63 printable ASCII characters or a 64-digit hex key.") :
            S("8 至 63 个可打印 ASCII 字符。","8–63 printable ASCII characters.");
        pref_fit(x+16,y+149,w-32,hint,wf_invalid?pref_tint():muted);
        pref_fit(x+16,y+178,w-32,S("连接成功后将保存网络并自动加入。","A successful connection saves the network with auto-join."),muted);
    } else if (managed) {
        pref_toggle(x,y+101,w,S("自动加入此网络","Auto-join this network"),n->automatic,PREF_WIFI_AUTO);
        pref_rule(x,y+150,w);
        pref_fit(x+16,y+168,w-32,n->signal<0?
                 S("网络不在范围内，仍可管理已保存的设置。","Out of range. You can still manage this saved network.") :
                 n->security==WF_OPEN?S("这是开放网络，连接不加密。","Traffic on this open network is not encrypted.") :
                 S("如需更换密码，请先忘记此网络。","To change the password, forget this network first."),muted);
    } else {
        const char *hint=n->active?S("此连接由其他配置管理，仅可断开。","Managed by another profile. You can only disconnect.") :
            n->security==WF_OTHER?S("不支持此安全类型。仅支持开放、WPA2 或 WPA3 个人网络。","Unsupported security. Use open, WPA2 or WPA3 Personal.") :
            wf_snapshot.state==WF_CONNECTING?S("请等待当前连接完成后再试。","Wait for the current connection to finish.") :
            S("此网络不加密。连接前请确认它来自可信来源。","This network is not encrypted. Connect only if you trust it.");
        pref_fit(x+16,y+111,w-32,hint,ink);
        if (join && n->security==WF_OPEN)
            pref_fit(x+16,y+151,w-32,S("连接后将保存网络，默认不自动加入。","This network will be saved with auto-join off."),muted);
    }
    int yy=y+234+extra;
    if (leave || join) {
        const char *label=leave?S("断开连接","Disconnect"):S("连接","Connect");
        if (!secret || (!wf_invalid && wifi_password(n,wf_secret)))
            pref_button(x+w-136,yy,136,label,PREF_WIFI,leave?WF_DISCONNECT:WF_CONNECT,1);
        else center_text(x+w-136,136,yy+5,label,muted);
    }
    if (managed) pref_button(x+102,yy,150,S("忘记此网络","Forget network"),PREF_WIFI,WF_ASK_FORGET,0);
    pref_button(x,yy,92,S("返回","Back"),PREF_WIFI,WF_BACK,0);
    pref_fit(x,y+286+extra,w,S("Esc 返回   ·   Tab 切换   ·   Enter 确认","Esc back   ·   Tab move   ·   Enter select"),muted);
}
static void wf_render(PrefPane p) {
    int x=p.x,y=p.y,w=p.w,top=y-42-p.extra/16;
    const WifiNetwork *selected=wf_net();
    if (wf_view && selected) { wf_detail(p,selected); return; }
    int state=wf_snapshot.state;
    int diagnostics=state==WF_ABSENT || state==WF_BLOCKED || state==WF_UNMANAGED;
    if (!wf_child.pid) {
        int action=state==WF_DISABLED?WF_ENABLE:diagnostics || !state || state==WF_CONNECTING?WF_STATUS:WF_SCAN;
        const char *label=action==WF_ENABLE?S("开启 Wi-Fi","Enable Wi-Fi"):
                          action==WF_SCAN?S("扫描网络","Scan"):S("刷新","Refresh");
        pref_button(x+w-116,top,116,label,PREF_WIFI,action,action==WF_ENABLE);
    }
    pref_button(x+w-(wf_child.pid?126:252),top,126,S("IP 信息","IP details"),PREF_WIFI,WF_IP_INFO,0);
    int h=74+p.extra/8;
    pref_card(x,y,w,h);
    int cy=y+h/2;
    soft_roundrect(x+15,cy-22,44,44,12,pref_selected());
    symbol(x+24,cy-13,8,26,pref_tint());
    int button=!wf_child.pid && !diagnostics;
    pref_fit(x+74,cy-23,w-(button?226:90),wf_title(),ink);
    pref_fit(x+74,cy+3,w-(button?226:90),wf_subtitle(),muted);
    y+=h+11;
    if (wf_child.pid) return;
    if (!state) {
        pref_fit(x+3,y+7,w-6,S("请刷新状态后再试。不会自动重试密码。","Refresh before retrying. Passwords are never retried automatically."),muted);
        return;
    }
    if (diagnostics) pref_button(x+w-142,y,142,S("Wi-Fi 兼容助手","Wi-Fi assistant"),PREF_ASSIST,WA_OPEN,0);
    int count=wf_snapshot.count;
    if (!count) {
        if (!diagnostics && state!=WF_DISABLED)
            pref_fit(x+4,y+7,w-8,S("暂无网络。请点击“扫描网络”查找附近的接入点。","No networks yet. Select Scan to find nearby access points."),muted);
        return;
    }
    int rows=4+p.extra/54;
    if (rows>7) rows=7;
    wf_rows=rows;
    int pages=(count+rows-1)/rows;
    if (wf_page>=pages) wf_page=pages-1;
    char title[128];
    snprintf(title,sizeof(title),"%s  ·  %d",S("可用及已保存的网络","Available and saved networks"),count);
    pref_fit(x+3,y+6,w-143,title,muted);
    y+=36;
    int row=43;
    int first=wf_page*rows, shown=count-first<rows?count-first:rows;
    pref_card(x,y,w,row*shown+8);
    for (int i=0;i<shown;i++) {
        const WifiNetwork *n=&wf_snapshot.items[first+i];
        int yy=y+4+i*row,mid=yy+row/2;
        int over=pref_target(x+4,yy,w-8,row-1,PREF_WIFI_NET,first+i);
        if (over) soft_roundrect(x+4,yy,w-8,row-1,9,selected_fill);
        if (i) pref_rule(x,yy,w);
        wf_bar(x+16,mid-9,n->signal);
        pref_fit(x+49,mid-9,w-269,n->name,n->active?pref_tint():ink);
        const char *badge=n->active?S("已连接","Connected"):n->signal<0?S("范围外","Offline"):
                          n->saved?S("已保存","Saved"):"";
        char info[88];
        snprintf(info,sizeof(info),"%s%s%s",badge,*badge?"   ·   ":"",wf_security(n->security));
        pref_right(x+w-40,mid-9,202,info,n->active?pref_tint():muted);
        text(x+w-24,mid-9,">",muted);
    }
    y+=row*shown+20;
    if (pages>1) {
        snprintf(title,sizeof(title),"%d / %d",wf_page+1,pages);
        pref_fit(x+3,y+5,w-214,title,muted);
        if (wf_page) pref_button(x+w-206,y,98,S("上一页","Previous"),PREF_WIFI,WF_PREV_PAGE,0);
        if (wf_page+1<pages) pref_button(x+w-98,y,98,S("下一页","Next"),PREF_WIFI,WF_NEXT_PAGE,0);
    } else pref_fit(x+3,y+5,w-6,S("Tab 切换   ·   Enter 查看网络","Tab to move   ·   Enter for details"),muted);
}
static void wf_action(PrefTarget t) {
    wf_touched=ticks;
    if (t.action==PREF_WIFI_NET) {
        if (wf_child.pid || t.value<0 || t.value>=wf_snapshot.count) return;
        wf_cancel();
        wf_index=t.value;
        wf_view=WF_DETAIL;
        wf_repaint();
        if (wf_needs_password(wf_net())) settings_focus=0;
        return;
    }
    const WifiNetwork *n=wf_net();
    if (t.action==PREF_WIFI_AUTO) {
        if (n && wf_view==WF_DETAIL) wf_run(n->automatic?WF_AUTO_OFF:WF_AUTO_ON);
        return;
    }
    switch (t.value) {
    case WF_IP_INFO: case WF_SHOW_LIST:
        wf_cancel();
        wf_ip=t.value==WF_IP_INFO;
        pref_snapshot_valid=wf_visited=settings_reveal=0;
        wf_repaint();
        break;
    case WF_BACK: wf_cancel(); break;
    case WF_FIELD: settings_focus=0; break;
    case WF_ASK_FORGET:
        if (n && n->saved && wf_view==WF_DETAIL) {
            hw_wipe(wf_secret,sizeof(wf_secret));
            wf_view=WF_CONFIRM;
            wf_repaint();
            settings_focus=0;
        }
        break;
    case WF_CANCEL_FORGET: wf_view=WF_DETAIL; wf_repaint(); break;
    case WF_PREV_PAGE: if (wf_page>0) wf_page--; wf_repaint(); break;
    case WF_NEXT_PAGE: wf_page++; wf_repaint(); break;
    case WF_FORGET: if (wf_view==WF_CONFIRM) wf_run(WF_FORGET); break;
    default: wf_run(t.value); break;
    }
}
static int wf_key(int k) {
    if (!wf_view) return 0;
    wf_touched=ticks;
    if (k==27) {
        if (wf_view==WF_CONFIRM) { wf_view=WF_DETAIL; wf_repaint(); }
        else wf_cancel();
        return 1;
    }
    if (k=='\t') {
        if (pref_count>pref_body) settings_focus=(settings_focus+1)%(pref_count-pref_body);
        return 1;
    }
    const WifiNetwork *n=wf_net();
    if (wf_view==WF_DETAIL && wf_needs_password(n) && settings_focus<=0) {
        settings_focus=0;
        if (k=='\n') { wf_run(WF_CONNECT); return 1; }
        unsigned length=strlen(wf_secret);
        if (k=='\b' && length) { wf_secret[length-1]=0; wf_invalid=0; }
        else if (k>=32 && k<127) {
            if (length>=64) wf_invalid=2;
            else { wf_secret[length]=(char)k; wf_secret[length+1]=0; wf_invalid=0; }
        }
        return 1;
    }
    /* Do not let text intended for a dialog enter the global settings search. */
    if (k=='/') return 1;
    return 0;
}
#endif
