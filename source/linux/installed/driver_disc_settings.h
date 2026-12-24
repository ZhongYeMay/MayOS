/* Hardware Preview driver media. Inspecting the tray never verifies or installs
 * the payload. Everything shown here comes from the host, not disc UI strings. */
#ifndef MAYOS_DRIVER_DISC_SETTINGS_H
#define MAYOS_DRIVER_DISC_SETTINGS_H
enum { DISC_SHOW=10, DISC_BACK, DISC_ASK, DISC_FIELD, DISC_CANCEL };
static DiscClient disc_job;
static DiscSnapshot disc_snapshot;
static enum DiscOptical disc_optical;
static int disc_page,disc_prompt,disc_invalid,disc_rescan;
static char disc_password[256];
static u32 disc_touched;

static int disc_showing(void) {
    return settings_tab==SETTINGS_HARDWARE && windows[1].open && !windows[1].min && disc_page;
}
static int disc_installing(void) {
    return disc_job.pid && disc_job.action==DISC_INSTALL;
}
static void disc_repaint(void) {
    if (disc_showing()) {
        pref_count=pref_body=0;
        settings_focus=-1;
    }
    dirty=1;
}
static void disc_cancel(void) {
    hw_wipe(disc_password,sizeof(disc_password));
    disc_invalid=0;
    if (disc_prompt) {
        disc_prompt=0;
        disc_repaint();
    }
}
static void disc_leave(void) {
    disc_cancel();
    disc_page=0;
}
static void disc_run(int verb) {
    if (disc_job.pid) return;
    if (verb==DISC_INSTALL && (!disc_prompt || !disc_showing() || !disc_password[0] ||
        disc_invalid || !disc_installable(&disc_snapshot) || focus!=1)) return;
    if (!disc_start(&disc_job,&disc_snapshot,verb,disc_password)) {
        disc_snapshot=(DiscSnapshot){0};
        strcpy(disc_snapshot.error,"service");
    }
    disc_cancel();
    disc_repaint();
}
static void disc_enter(void) {
    disc_page=1;
    disc_repaint();
    if (!disc_job.pid) disc_run(DISC_STATUS);
}
static void disc_announce(const char *message) {
    notify(message);
    disc_notice=1;
    notice_until=ticks+800;
}
static void disc_tick(void) {
    static unsigned long long seen;
    static u32 checked;
    static int watching;
    if (!hw_build()) return;
    int showing=disc_showing();
    if (disc_prompt && (!showing || focus!=1 || active_menu>=0 || settings_search_active ||
        start_open || context_open || modal || top_panel || (u32)(ticks-disc_touched)>9000)) disc_cancel();
    static DiscObserver observer;
    unsigned long long now;
    int due=!observer.pid && !disc_job.pid && (!watching || (u32)(ticks-checked)>=300);
    if (due) { checked=ticks; watching=1; }
    enum DiscOptical optical;
    if (disc_observe(&observer,due,&now,&optical,disc_password) && !disc_installing()) {
        if (optical!=disc_optical) {
            disc_optical=optical;
            if (showing && disc_snapshot.state==DISC_ABSENT) disc_repaint();
        }
        if (now!=seen) {
            seen=now;
            /* A transaction already in progress is never interrupted. If the
             * medium changed during verification, discard that result before
             * drawing any install action. A prompt is invalidated immediately. */
            disc_cancel();
            disc_rescan=1;
        }
    }
    int old_progress=disc_job.progress;
    int previous=disc_snapshot.state;
    char previous_media[65];
    memcpy(previous_media,disc_snapshot.media,sizeof(previous_media));
    if (disc_poll(&disc_job,&disc_snapshot)) {
        disc_repaint();
        if (!showing && !disc_rescan) {
            if (disc_job.action==DISC_INSTALL)
                disc_announce(disc_snapshot.state==DISC_RESTART ?
                    S("驱动安装完成，请重新启动。点击查看","Drivers installed. Restart required. View") :
                    disc_snapshot.state==DISC_INSTALLED ?
                    S("驱动已安装。点击查看","Drivers installed. View") :
                    S("未能完成驱动安装。点击查看","Driver installation did not finish. View"));
            else if (disc_snapshot.state==DISC_INSERTED &&
                (previous!=DISC_INSERTED || strcmp(disc_snapshot.media,previous_media)))
                disc_announce(S("发现驱动光盘，点击打开硬件设置","Driver disc detected. Click to open Settings"));
            else if ((previous==DISC_INSERTED || previous==DISC_READY) &&
                     disc_snapshot.state==DISC_ABSENT)
                notify(S("驱动光盘已移除","Driver disc removed"));
        }
    } else if (showing && old_progress!=disc_job.progress) dirty=1;
    if (disc_rescan && !disc_job.pid) {
        disc_rescan=0;
        disc_run(DISC_STATUS);
    }
}
static const char *disc_error(const char *error) {
    if (!strcmp(error,"absent")) return S("已移除光盘。请重新插入并检测。","Disc removed. Insert it again and refresh.");
    if (!strcmp(error,"wrong_media")) return S("光盘不匹配。请使用本版本配套的驱动 ISO。","Wrong disc. Use the driver ISO for this release.");
    if (!strcmp(error,"version")) return S("内核版本不匹配。请使用配套的系统和驱动盘。","Kernel mismatch. Use the matching system and disc.");
    if (!strcmp(error,"integrity")) return S("完整性校验失败。请重新下载并挂载驱动盘。","Integrity check failed. Download the driver disc again.");
    if (!strcmp(error,"changed")) return S("光盘已更换。请重新检测和校验。","Media changed. Refresh and verify again.");
    if (!strcmp(error,"space")) return S("空间不足。请释放系统盘空间后重试。","Not enough space. Free system disk space and try again.");
    if (!strcmp(error,"storage")) return S("系统盘写入失败，请检查存储状态。","Storage error. Check the system disk.");
    if (!strcmp(error,"busy")) return S("另一项驱动操作尚未完成，请稍后刷新。","Another driver operation is running. Refresh later.");
    if (!strcmp(error,"auth")) return S("管理员验证未通过。请核对密码和权限。","Authorization failed. Check the password and permissions.");
    if (!strcmp(error,"unsupported")) return S("当前系统不支持此驱动包。","This system does not support the driver pack.");
    if (!strcmp(error,"timeout")) return S("读取或安装超时。请检查光驱后刷新。","Timed out. Check the drive and refresh.");
    if (!strcmp(error,"service")) return S("无法启动驱动服务，请检查系统组件。","Driver service unavailable. Check installed components.");
    if (!strcmp(error,"protocol") || !strcmp(error,"request"))
        return S("无法确认驱动盘状态。请刷新后重试。","Could not confirm disc status. Refresh and try again.");
    return S("操作未完成，请检查光驱或存储设备后刷新。","Operation failed. Check the drive and refresh.");
}
static const char *disc_title(void) {
    if (disc_job.pid) return disc_job.action==DISC_INSTALL ? S("正在校验并安装","Verifying and installing") :
        disc_job.action==DISC_VERIFY ? S("正在校验整张光盘","Verifying the entire disc") :
        S("正在检测光驱","Checking optical drives");
    if (disc_prompt) return S("确认安装驱动包？","Install this driver pack?");
    switch (disc_snapshot.state) {
    case DISC_ABSENT: return disc_optical==DISC_OPTICAL_NONE ?
        S("未检测到受支持的光驱","No supported optical drive detected") :
        S("未插入驱动光盘","No driver disc inserted");
    case DISC_INSERTED: return S("发现匹配的驱动光盘","Matching driver disc detected");
    case DISC_READY: return S("光盘校验通过","Driver disc verified");
    case DISC_INSTALLED: return S("已安装驱动包","Driver pack installed");
    case DISC_RESTART: return S("安装完成，请重新启动","Installed. Restart required");
    default: return S("驱动操作未完成","Driver operation not completed");
    }
}
static const char *disc_subtitle(void) {
    if (disc_job.pid) return disc_job.action==DISC_STATUS ?
        S("只读检测，不会自动安装。","Read-only check. No automatic installation.") :
        S("请勿弹出光盘或关闭电脑。","Do not eject the disc or power off.");
    if (disc_prompt) return S("将写入系统盘。安装完成后请重新启动。","Writes to the system disk. Restart after installation.");
    switch (disc_snapshot.state) {
    case DISC_ABSENT: return disc_optical==DISC_OPTICAL_NONE ?
        S("先连接或添加光驱，再挂载配套驱动 ISO。","Add an optical drive, then attach the matching driver ISO.") :
        S("将另行下载的驱动 ISO 挂载到光驱。","Attach the separate driver ISO to an optical drive.");
    case DISC_INSERTED: return S("索引匹配，尚未完成整盘校验。","The index matches. Full verification is still required.");
    case DISC_READY: return S("仍需管理员确认。系统不会自动安装。","Administrator approval is required. No auto-install.");
    case DISC_INSTALLED: return S("可在硬件兼容性中心查看设备驱动。","Check device drivers in Hardware settings.");
    case DISC_RESTART: return S("保存工作后，在电源菜单中选择重新启动。","Save your work and choose Restart from the power menu.");
    default: return disc_error(disc_snapshot.error);
    }
}
static void disc_size(char out[40],unsigned long long bytes,int round_up) {
    if (!bytes) { strcpy(out,"0 MiB"); return; }
    unsigned long long units=bytes/1048576ULL;
    if (round_up && bytes%1048576ULL) units++;
    if (!units) strcpy(out,"<1 MiB");
    else snprintf(out,40,"%llu MiB",units);
}
static void disc_prompt_draw(int x,int y,int w) {
    char label[160],mask[128]={0};
    snprintf(label,sizeof(label),"%s   ·   %s",S("本机管理员密码","Local administrator password"),"mayos");
    pref_fit(x+16,y+13,w-32,label,ink);
    pref_target(x+16,y+43,w-32,38,PREF_DISC,DISC_FIELD);
    soft_roundrect(x+16,y+43,w-32,38,8,!settings_focus?pref_tint():line);
    soft_roundrect(x+17,y+44,w-34,36,7,dark?0x101014:0xffffff);
    int width=(w-64)/APP_CELL;
    size_t length=strlen(disc_password);
    if (width>(int)sizeof(mask)-1) width=sizeof(mask)-1;
    memset(mask,'*',length>(size_t)width?(size_t)width:length);
    if (!length) pref_fit(x+28,y+53,w-56,S("输入安装系统时设置的密码","Enter the password set during system installation"),muted);
    else text(x+28,y+53,mask,ink);
    if (!settings_focus) rect(x+28+text_width(mask),y+53,1,16,pref_tint());
    pref_fit(x+16,y+97,w-32,disc_invalid?
        S("密码过长，请按退格键修正。","Password too long. Use Backspace to correct it.") :
        S("仅授权本次安装。切换窗口会清空输入。","One installation only. Switching windows clears this input."),
        disc_invalid?pref_tint():muted);
    pref_fit(x+16,y+128,w-32,S("Tab 选择按钮，Enter 确认，Esc 取消。","Tab to select a button, Enter to confirm, Esc to cancel."),muted);
}
static void disc_render(PrefPane p) {
    int x=p.x,y=p.y,w=p.w;
    int header=y-42-p.extra/16;
    int h=76+p.extra/8;
    int waiting=disc_job.pid!=0;
    const DiscSnapshot *s=&disc_snapshot;
    pref_card(x,y,w,h);
    int mid=y+h/2;
    soft_roundrect(x+15,mid-23,46,46,12,pref_selected());
    circle(x+38,mid,15,pref_tint());
    circle(x+38,mid,13,pref_selected());
    circle(x+38,mid,6,pref_tint());
    circle(x+38,mid,3,pref_selected());
    pref_fit(x+75,mid-23,w-91,disc_title(),ink);
    pref_fit(x+75,mid+3,w-91,disc_subtitle(),muted);
    y+=h+12;
    int card=167+p.extra/5;
    pref_card(x,y,w,card);
    if (disc_prompt) {
        disc_prompt_draw(x,y,w);
        pref_button(x+w-270,y+card+16,117,S("取消","Cancel"),PREF_DISC,DISC_CANCEL,0);
        if (disc_password[0] && !disc_invalid)
            pref_button(x+w-141,y+card+16,141,S("确认安装","Install"),PREF_DISC,DISC_INSTALL,1);
        else center_text(x+w-141,141,y+card+21,S("确认安装","Install"),muted);
        return;
    }
    char label[168],need[40],available[40],size[40];
    int step=31+p.extra/28;
    pref_info(x,y+9,w,S("驱动包","Package"),S("MayOS 可选驱动与固件 · Linux x86_64","MayOS drivers and firmware · Linux x86_64"));
    pref_rule(x,y+step+3,w);
    pref_info(x,y+step+9,w,S("适用内核","Kernel"),s->kernel[0]?s->kernel:"-");
    disc_size(need,s->required,1);
    disc_size(available,s->free,0);
    disc_size(size,s->bytes,1);
    if (s->count) snprintf(label,sizeof(label),"%llu %s   ·   %s",s->count,S("个文件","files"),size);
    else strcpy(label,"-");
    pref_info(x,y+step*2+9,w,S("内容","Contents"),label);
    if (s->state==DISC_INSTALLED || s->state==DISC_RESTART) {
        /* The free-space snapshot predates the write, not a new requirement. */
        pref_info(x,y+step*3+9,w,S("安装状态","Installation"),hw_token(s->media) ?
                  S("无需重复安装   ·   光驱有盘","Already installed   ·   Disc present") :
                  S("无需重复安装   ·   光驱无盘","Already installed   ·   No disc"));
    } else {
        if (s->required) snprintf(label,sizeof(label),"%s %s   ·   %s %s",S("需要","Needs"),need,S("可用","Free"),available);
        else strcpy(label,"-");
        pref_info(x,y+step*3+9,w,S("系统盘","System disk"),label);
    }
    pref_rule(x,y+step*4+3,w);
    int verified=hw_token(s->sha256) && s->state>=DISC_READY;
    if (verified) {
        snprintf(label,sizeof(label),"%.32s",s->sha256);
        text(x+16,y+step*4+15,"SHA-256",muted);
        pref_right(x+w-16,y+step*4+5,w-120,label,ink);
        pref_right(x+w-16,y+step*4+22,w-120,s->sha256+32,ink);
    } else pref_info(x,y+step*4+13,w,S("整盘校验","Full disc check"),
                      s->state==DISC_INSERTED ? S("待校验","Not verified") :
                      !strcmp(s->error,"integrity")?S("失败","Failed"):"-");
    y+=card+16;
    if (waiting) {
        if (disc_job.progress>=0) {
            snprintf(label,sizeof(label),"%d%%",disc_job.progress);
            pref_right(x+w,y+3,80,label,ink);
            int span=w-82, fill=span*disc_job.progress/100;
            soft_roundrect(x,y+9,span,7,3,line);
            if (fill) soft_roundrect(x,y+9,fill,7,3,pref_tint());
        }
    } else if (s->state==DISC_INSERTED || disc_installable(s)) {
        int ready=s->state==DISC_READY;
        pref_button(x+w-146,y,146,ready?S("安装驱动包","Install drivers"):S("校验光盘","Verify disc"),
                    PREF_DISC,ready?DISC_ASK:DISC_VERIFY,1);
    }
    if (!waiting) pref_button(x,y,106,S("重新检测","Refresh"),PREF_DISC,DISC_STATUS,0);
    pref_button(x+w-134,header,134,S("返回硬件","Back to hardware"),PREF_DISC,DISC_BACK,0);
    if (!waiting) pref_fit(x,y+43,w,S("仅支持配套的驱动 ISO，不会执行光盘中的程序。","Matching driver ISO only. No programs are run from the disc."),muted);
}
static void disc_action(int action) {
    disc_touched=ticks;
    switch (action) {
    case DISC_SHOW: disc_enter(); break;
    case DISC_BACK: disc_leave(); pref_snapshot_valid=0; disc_repaint(); settings_focus=-1; break;
    case DISC_ASK:
        if (disc_showing() && !disc_job.pid && disc_installable(&disc_snapshot)) {
            disc_cancel();
            disc_prompt=1;
            disc_repaint();
            settings_focus=0;
        }
        break;
    case DISC_FIELD: settings_focus=0; break;
    case DISC_CANCEL: disc_cancel(); break;
    case DISC_STATUS: case DISC_VERIFY: case DISC_INSTALL:
        if (disc_showing()) disc_run(action);
        break;
    }
}
static int disc_key(int k) {
    if (!disc_showing()) return 0;
    if (k==27 && !settings_search_active) {
        disc_action(disc_prompt?DISC_CANCEL:DISC_BACK);
        return 1;
    }
    if (!disc_prompt) return 0;
    disc_touched=ticks;
    if (k=='\t') {
        if (pref_count>pref_body) settings_focus=(settings_focus+1)%(pref_count-pref_body);
        return 1;
    }
    if (settings_focus<=0) {
        settings_focus=0;
        unsigned length=strlen(disc_password);
        if (k=='\b' && length) { disc_password[length-1]=0; disc_invalid=0; }
        else if (k>=32 && k<127) {
            if (length>=255) disc_invalid=1;
            else { disc_password[length]=(char)k; disc_password[length+1]=0; disc_invalid=0; }
        } else if (k=='\n') settings_focus=1;
        return 1;
    }
    return k=='/';
}
#endif
