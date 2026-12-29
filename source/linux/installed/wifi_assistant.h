/* Native Settings, Hardware Preview only. No radio scan, connection, download,
 * installation, child command or URL is constructed from a device identifier.
 * Hardware, NetworkManager and disc status are independent evidence. */
#ifndef MAYOS_WIFI_ASSISTANT_H
#define MAYOS_WIFI_ASSISTANT_H
#include "hardware/wifi_qr.h"


static MayHardware wa_hw;
static int wa_index,wa_from_hardware;

static const MayHardwareDevice *wa_device(int *count) {
    const MayHardwareDevice *device=NULL;
    *count=0;
    /* A known wireless function comes before ambiguous class 02:80. */
    for (int pass=0;pass<2;pass++) for (int i=0;i<wa_hw.count;i++) {
        const MayHardwareDevice *d=&wa_hw.devices[i];
        if (pass ? !d->ambiguous : d->kind!=MAY_HW_WIFI) continue;
        if ((*count)++==wa_index) device=d;
    }
    return device;
}
static int wa_target(void) {
    return wa_hw.wifi_base && wa_hw.wifi_abi;
}
static int wa_disc_match(void) {
    return wa_target() && !disc_job.pid &&
        !strcmp(disc_snapshot.kernel,MAY_WIFI_ABI) &&
        !strcmp(disc_snapshot.error,"none") &&
        (disc_snapshot.state<DISC_READY || !strcmp(disc_snapshot.sha256,MAY_WIFI_DISC));
}
static int wa_installed(void) {
    return wa_disc_match() && (disc_snapshot.state==DISC_INSTALLED || disc_snapshot.state==DISC_RESTART);
}
static void wa_refresh(void) {
    may_hardware_probe(&wa_hw,"");
    wa_index=0;
    wf_visited=0; /* wf_tick uses only the existing read-only status action. */
    if (wa_target() && !disc_job.pid) disc_run(DISC_STATUS);
    wf_repaint();
}
static void wa_action(int action) {
    if (!hw_build()) return;
    if (action==WA_OPEN || action==WA_FROM_HARDWARE) {
        wa_from_hardware=action==WA_FROM_HARDWARE;
        select_settings(SETTINGS_NETWORK);
        wf_help=WF_ASSISTANT;
        wa_refresh();
        return;
    }
    if (!wf_help || settings_tab!=SETTINGS_NETWORK) return;
    switch (action) {
    case WA_BACK:
        if (wf_help==WF_DOWNLOAD) wf_help=WF_ASSISTANT;
        else select_settings(wa_from_hardware?SETTINGS_HARDWARE:SETTINGS_NETWORK);
        break;
    case WA_REFRESH: wa_refresh(); break;
    case WA_NEXT: {
        int count;
        wa_device(&count);
        if (count) wa_index=(wa_index+1)%count;
        break;
    }
    case WA_GUIDE: if (wa_target()) wf_help=WF_DOWNLOAD; break;
    case WA_DISC:
        if (!wa_target()) break;
        pref_hw_kind=MAY_HW_WIFI;
        select_settings(SETTINGS_HARDWARE);
        disc_enter(); /* Always re-read. No verify/install without a separate action. */
        break;
    }
    wf_repaint();
}
static const char *wa_title(const MayHardwareDevice *d) {
    if (!d) {
        if (wa_hw.issues[MAY_HW_WIFI] || !wf_visited || wf_child.pid ||
            wf_snapshot.state!=WF_ABSENT || !wa_hw.wifi_base)
            return S("无法确认无线设备","Wi-Fi device not confirmed");
        return S("未发现无线设备","No Wi-Fi device detected");
    }
    if (d->ambiguous) return S("网络控制器用途未确认","Unidentified network controller");
    if (d->missing_firmware) return S("缺少适用的无线固件","Compatible firmware missing");
    if (d->interfaces) {
        if (d->link==MAY_HW_LINK_UP) return S("无线链路已建立","Wireless link up");
        if (d->link==MAY_HW_LINK_DOWN) return S("无线接口未连接","Wireless link down");
        return S("已发现无线接口","Wireless interface detected");
    }
    if (d->binding==MAY_HW_BOUND)
        return wa_hw.issues[MAY_HW_WIFI]?S("驱动已绑定，接口状态未知","Driver bound, interface unknown"):
                                     S("驱动已绑定，未发现接口","Driver bound, no interface");
    if (d->binding==MAY_HW_DRIVER_UNKNOWN)
        return S("驱动绑定状态未知","Driver binding unknown");
    if (d->candidate[0] && wa_target() && !wa_installed())
        return S("驱动盘有匹配模块，尚未绑定","Disc module matched, not bound");
    return S("无线设备未绑定驱动","Wireless driver not bound");
}
static const char *wa_hint(const MayHardwareDevice *d) {
    if (!wa_hw.wifi_base) return S("仅支持硬件预览版 5 配套基础盘。","Requires the Preview 5 companion base.");
    if (!wa_hw.wifi_abi) return S("内核或架构不匹配，不要安装此驱动盘。","Kernel or architecture mismatch. Do not install.");
    if (d && d->ambiguous) return S("不能仅凭 PCI 类别判断为 Wi-Fi，请核对型号。","PCI class alone cannot identify Wi-Fi. Check the model.");
    if (!d) {
        if (wa_hw.issues[MAY_HW_WIFI]) return S("设备列表读取受限，不能据此判断硬件缺失。","Incomplete system data. Device presence is unknown.");
        if (!wf_visited || wf_child.pid) return S("正在核对本机网络状态。","Checking local Wi-Fi status.");
        if (wf_snapshot.state!=WF_ABSENT)
            return S("状态不完整，请重新检测或查看网络设置。","Check Network settings or refresh the status.");
        return S("虚拟机需接入无线网卡。仅装驱动不会增加设备。","A VM needs a Wi-Fi device. Drivers cannot add one.");
    }
    if (wa_installed() && disc_snapshot.state==DISC_RESTART)
        return S("驱动包已写入，请重启后重新检测。","Pack installed. Restart and check again.");
    if (d->missing_firmware) return S("内核找不到适用固件。请核对型号与固件支持。","Kernel found no usable firmware. Check model support.");
    if (d->interfaces) return S("请在网络设置中管理连接。此处不测试外网。","Manage Wi-Fi in Network. Internet access not tested.");
    if (d->binding==MAY_HW_BOUND || wa_installed())
        return S("请检查设备初始化。安装驱动包不代表设备可用。","Check device startup. Installation does not prove support.");
    if (d->candidate[0])
        return S("仅匹配了设备标识，尚未验证固件和实机兼容性。","ID match only. Firmware and hardware are unverified.");
    return S("核对设备型号。未绑定不能证明缺少固件。","Check the model. An unbound device may not lack firmware.");
}
static const char *wa_connection(void) {
    if (!wf_visited || wf_child.pid) return S("正在读取","Checking");
    if (wf_snapshot.state==WF_CONNECTED) {
        int active=0;
        for (int i=0;i<wf_snapshot.count;i++) active+=wf_snapshot.items[i].active;
        if (active==1) return S("已连接 · 未测试外网","Connected · Internet not tested");
        return S("连接尚未确认","Connection unknown");
    }
    if (wf_snapshot.state==WF_ABSENT) return S("没有可用的无线接口","No Wi-Fi interface reported");
    if (wf_snapshot.state==WF_UNAVAILABLE) return S("网络服务状态未知","Service status unknown");
    return wf_title();
}
static const char *wa_disc(void) {
    if (!wa_target()) return S("此系统不适用","Not for this system");
    if (disc_job.pid) return disc_title();
    if (disc_snapshot.state==DISC_UNAVAILABLE) {
        if (!strcmp(disc_snapshot.error,"wrong_media")) return S("光盘不匹配","Wrong disc");
        if (!strcmp(disc_snapshot.error,"integrity")) return S("完整性校验失败","Integrity check failed");
        return S("状态未知，请重新检测","Unknown. Refresh to retry.");
    }
    if (!wa_disc_match()) return S("版本或摘要不匹配","Version or digest mismatch");
    if (disc_snapshot.state==DISC_INSERTED) return S("已插入 · 尚未整盘校验","Inserted · Full check pending");
    return disc_title();
}
static void wa_guide(PrefPane p) {
    const int x=p.x,w=p.w,step=3,n=(int)(sizeof(wifi_qr)/sizeof(*wifi_qr)),size=(n+8)*step;
    int y=p.y;
    pref_button(x+w-136,y-(classic_ui()?66:42)-p.extra/16,136,S("返回助手","Back"),PREF_ASSIST,WA_BACK,0);
    int h=151+p.extra/6;
    pref_card(x,y,w,h);
    int qx=x+14,qy=y+(h-size)/2;
    rect(qx,qy,size,size,0xffffff);
    for (int i=0;i<n;i++) for (int j=0;j<n;j++)
        if (wifi_qr[i][j]=='1') rect(qx+(j+4)*step,qy+(i+4)*step,step,step,0x000000);
    int tx=qx+size+15,tw=x+w-tx-12,ty=y+(h-116)/2;
    pref_fit(tx,ty,tw,S("用联网设备扫码打开官网下载页","Scan on a device with internet access"),ink);
    pref_fit(tx,ty+30,tw,S("硬件预览版 5 · 可选驱动与固件","Hardware Preview 5 · Optional drivers"),ink);
    pref_fit(tx,ty+58,tw,"x86_64   /   " MAY_WIFI_ABI,muted);
    pref_fit(tx,ty+86,tw,S("约 308 MiB · 不含系统基础盘","308 MiB · Driver disc only"),muted);
    y+=h+10;
    pref_card(x,y,w,105);
    pref_fit(x+13,y+10,w-26,MAY_WIFI_PAGE,ink);
    pref_rule(x,y+38,w);
    text(x+14,y+60,"SHA-256",muted);
    char first[33];
    snprintf(first,sizeof(first),"%.32s",MAY_WIFI_DISC);
    pref_right(x+w-14,y+47,w-100,first,ink);
    pref_right(x+w-14,y+72,w-100,MAY_WIFI_DISC+32,ink);
    y+=118;
    pref_fit(x,y,w,S("把驱动 ISO 挂载到虚拟光驱，不要从它启动。","Attach the ISO to the virtual optical drive. Do not boot it."),ink);
    pref_fit(x,y+29,w,S("在“驱动光盘”校验整盘，管理员确认后才安装。","Verify the disc first. Installation needs admin approval."),muted);
}
static void wa_render(PrefPane p) {
    if (wf_help==WF_DOWNLOAD) { wa_guide(p); return; }
    int x=p.x,y=p.y,w=p.w,top=y-(classic_ui()?66:42)-p.extra/16,count;
    const MayHardwareDevice *d=wa_device(&count);
    pref_button(x+w-212,top,98,S("返回","Back"),PREF_ASSIST,WA_BACK,0);
    pref_button(x+w-105,top,105,S("重新检测","Refresh"),PREF_ASSIST,WA_REFRESH,0);
    int h=68+p.extra/10,cy=y+h/2;
    pref_card(x,y,w,h);
    ui_rect(x+13,cy-20,40,40,11,pref_selected());
    symbol(x+21,cy-12,8,24,pref_tint());
    pref_fit(x+65,cy-22,w-76,wa_title(d),ink);
    pref_fit(x+65,cy+3,w-76,wa_hint(d),muted);
    y+=h+10;
    int row=30+p.extra/12;
    pref_card(x,y,w,7*row+4);
    char label[160];
    if (d && d->vendor)
        snprintf(label,sizeof(label),"%s %04x:%04x",hw_bus_name(d->bus),d->vendor,d->product);
    else snprintf(label,sizeof(label),"%s",S("未识别","Not identified"));
    char device[80];
    if (count>1) snprintf(device,sizeof(device),"%s  %d / %d",S("设备","Device"),wa_index+1,count);
    else snprintf(device,sizeof(device),"%s",S("设备","Device"));
    const char *driver=!d?"-":d->binding==MAY_HW_BOUND?d->driver:
        d->binding==MAY_HW_UNBOUND?S("未绑定","Unbound"):S("未知","Unknown");
    const char *match=!wa_target()?S("不适用","Not applicable"):!d?"-":
        d->multiple?S("多个候选模块","Multiple candidates"):
        d->candidate[0]?d->candidate:S("未匹配","No match");
    const char *firmware=!d || d->ambiguous?"-":d->missing_firmware?S("缺失","Missing"):
        !d->interfaces && wa_hw.firmware_issue==MAY_HW_DENIED?
        S("日志受限 · 未确认","Log restricted · Unknown"):S("未确认","Unverified");
    const char *names[]={device,S("当前驱动","Bound driver"),S("盘内候选模块","Disc candidate"),
        S("固件","Firmware"),S("本机 Wi-Fi","System Wi-Fi"),S("驱动光盘","Driver disc"),S("适用内核","Target kernel")};
    const char *values[]={label,driver,match,firmware,wa_connection(),wa_disc(),MAY_WIFI_ABI "  /  x86_64"};
    for (int i=0;i<7;i++) {
        if (i) pref_rule(x,y+2+i*row,w);
        pref_info(x,y+2+i*row+row/2-9,w,names[i],values[i]);
    }
    y+=7*row+16;
    if (wa_target()) {
        pref_button(x+w-270,y,128,S("官网下载","Get drivers"),PREF_ASSIST,WA_GUIDE,0);
        pref_button(x+w-134,y,134,S("驱动光盘","Driver disc"),PREF_ASSIST,WA_DISC,
                    d && d->candidate[0] && !d->interfaces && !wa_installed() && wa_disc_match());
    }
    if (count>1) pref_button(x,y,112,S("下一设备","Next device"),PREF_ASSIST,WA_NEXT,0);
}
#endif
