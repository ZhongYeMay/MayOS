/* Read-only, in-process Linux hardware snapshot. The desktop always passes "";
 * an explicit prefix lets the tests build a private sysfs tree. Only model IDs
 * and driver names may reach the UI, not addresses, paths or kernel messages. */
#ifndef MAYOS_INSTALLED_HARDWARE_PROBE_H
#define MAYOS_INSTALLED_HARDWARE_PROBE_H
#include <dirent.h>
#include <fnmatch.h>
#include <sys/utsname.h>
#include "hardware/wifi_catalog.h"
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

enum { MAY_HW_NET, MAY_HW_WIFI, MAY_HW_GPU, MAY_HW_AUDIO, MAY_HW_KINDS };
enum { MAY_HW_DENIED=1, MAY_HW_UNAVAILABLE=2, MAY_HW_PARTIAL=4 };
enum { MAY_HW_UNKNOWN, MAY_HW_BUILTIN, MAY_HW_COMPAT };
enum { MAY_HW_DRIVER_UNKNOWN, MAY_HW_UNBOUND, MAY_HW_BOUND };
enum { MAY_HW_LINK_UNKNOWN, MAY_HW_LINK_DOWN, MAY_HW_LINK_UP };
enum { MAY_HW_MAX=48, MAY_HW_PATH=768 };
enum { MAY_HW_BUS_UNKNOWN, MAY_HW_PCI, MAY_HW_USB, MAY_HW_SDIO };

typedef struct {
    int kind, binding, interfaces, link, missing_firmware;
    unsigned vendor, product;
    char driver[48], candidate[48];
    int bus, ambiguous, multiple;
} MayHardwareDevice;
typedef struct {
    int edition, issues[MAY_HW_KINDS], firmware_issue, count;
    int wifi_base, wifi_abi;
    MayHardwareDevice devices[MAY_HW_MAX];
} MayHardware;

/* Probe-local keys for joining /sys/class to the nearest parent controller.
 * Do not expose the PCI slot, kernel inode, interface name or log contents. */
typedef struct {
    struct stat node;
    char slot[20];
    unsigned fw_errors;
} MayHwKey;

static int hw_problem(int code) {
    return code==EACCES || code==EPERM ? MAY_HW_DENIED :
           code==ENOENT ? MAY_HW_UNAVAILABLE : MAY_HW_PARTIAL;
}
static void hw_fault(MayHardware *hw, int kind, int issue) {
    if (kind<0) {
        for (int i=0;i<MAY_HW_KINDS;i++) hw->issues[i]|=issue;
    } else {
        hw->issues[kind]|=issue;
        if (kind==MAY_HW_NET) hw->issues[MAY_HW_WIFI]|=issue;
    }
}
static int hw_path(char *dst, const char *dir, const char *suffix) {
    int n=snprintf(dst,MAY_HW_PATH,"%s/%s",dir,suffix);
    if (n<0 || n>=MAY_HW_PATH) { errno=ENAMETOOLONG; return 0; }
    return 1;
}

/* Preserve uncertain 02:80 PCI controllers as Network, not Wi-Fi. The
 * compatibility assistant can still show the numeric ID as an unknown.
 * Only full, well-formed aliases may produce an optional module suggestion.
 * Catalog patterns come from the trusted Build3 kernel and official disc;
 * never read or execute configuration from removable media. */
static int hw_marker(const char *root,const char *name,const char *expected) {
    char path[MAY_HW_PATH], value[32];
    if (!hw_path(path,root,name)) return 0;
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NONBLOCK|O_NOFOLLOW);
    if (fd<0) return 0;
    ssize_t n=read(fd,value,sizeof(value));
    close(fd);
    return n==(ssize_t)strlen(expected) && !memcmp(value,expected,(size_t)n);
}
static int hw_wifi_base(const char *root) {
    return hw_marker(root,"etc/mayos/edition","hardware-v1\n") &&
           hw_marker(root,"etc/mayos/hardware-preview","5\n") &&
           hw_marker(root,"etc/mayos/driver-base","1\n");
}
static int hw_wifi_abi(const char *arch,const char *release) {
    return !strcmp(arch,"x86_64") && !strcmp(release,MAY_WIFI_ABI);
}
static int hw_wifi_shape(const char *alias,const char *shape) {
    for (;*shape;shape++,alias++) {
        if (!*alias || (*shape=='#' ? !strchr("0123456789ABCDEF",*alias) : *alias!=*shape))
            return 0;
    }
    return !*alias;
}
static int hw_wifi_alias(MayHardwareDevice *d, int bus,const char *alias) {
    unsigned vendor=0, product=0;
    if (bus==MAY_HW_PCI) {
        if (!hw_wifi_shape(alias,"pci:v0000####d0000####sv########sd########bc##sc##i##") ||
            sscanf(alias,"pci:v%8xd%8x",&vendor,&product)!=2 ||
            vendor!=d->vendor || product!=d->product) return 0;
    } else if (bus==MAY_HW_USB) {
        if (!hw_wifi_shape(alias,"usb:v####p####d####dc##dsc##dp##ic##isc##ip##in##") ||
            sscanf(alias,"usb:v%4xp%4x",&vendor,&product)!=2) return 0;
    } else if (bus==MAY_HW_SDIO) {
        if (!hw_wifi_shape(alias,"sdio:c##v####d####") ||
            sscanf(alias,"sdio:c%*2xv%4xd%4x",&vendor,&product)!=2) return 0;
    } else return 0;
    for (size_t i=0;i<sizeof(wifi_aliases)/sizeof(*wifi_aliases);i++) {
        if (wifi_aliases[i].pattern[0]!=alias[0] ||
            fnmatch(wifi_aliases[i].pattern,alias,0)) continue;
        const char *module=wifi_aliases[i].module;
        if (d->candidate[0] && strcmp(d->candidate,module)) d->multiple=1;
        else strcpy(d->candidate,module);
    }
    d->bus=bus;
    d->vendor=vendor;
    d->product=product;
    return 1;
}
static inline const char *hw_bus_name(int bus) {
    return bus==MAY_HW_USB?"USB":bus==MAY_HW_SDIO?"SDIO":bus==MAY_HW_PCI?"PCI":"";
}
static int hw_read(const char *dir, const char *name, char *buf, size_t cap) {
    char path[MAY_HW_PATH];
    if (!hw_path(path,dir,name)) return 0;
    int fd=open(path,O_RDONLY|O_CLOEXEC|O_NONBLOCK|O_NOFOLLOW);
    if (fd<0) return 0;
    ssize_t n=read(fd,buf,cap-1);
    int error=errno;
    close(fd);
    if (n<=0 || (size_t)n==cap-1) { errno=n<0?error:EINVAL; return 0; }
    buf[n]=0;
    buf[strcspn(buf,"\r\n")]=0;
    return 1;
}
static int hw_id(const char *dir, const char *name, unsigned *value) {
    char buf[24], *end;
    if (!hw_read(dir,name,buf,sizeof(buf))) return 0;
    unsigned long id=strtoul(buf,&end,16);
    if (buf==end || *end || id>0xffffff) { errno=EINVAL; return 0; }
    *value=(unsigned)id;
    return 1;
}
static void hw_driver(MayHardware *hw, MayHardwareDevice *d, const char *path) {
    char file[MAY_HW_PATH], link[MAY_HW_PATH];
    if (!hw_path(file,path,"driver")) { hw_fault(hw,d->kind,MAY_HW_PARTIAL); return; }
    ssize_t n=readlink(file,link,sizeof(link)-1);
    if (n<0) {
        struct stat st;
        if (errno==ENOENT && !stat(path,&st)) d->binding=MAY_HW_UNBOUND;
        else hw_fault(hw,d->kind,hw_problem(errno));
        return;
    }
    link[n]=0;
    const char *base=strrchr(link,'/');
    base=base?base+1:link;
    size_t len=strspn(base,"abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-");
    if (n>=(ssize_t)sizeof(link)-1 || !len || base[len] || len>=sizeof(d->driver)) {
        hw_fault(hw,d->kind,MAY_HW_PARTIAL);
        return;
    }
    memcpy(d->driver,base,len+1);
    d->binding=MAY_HW_BOUND;
}
static int hw_wifi_driver(const char *driver) {
    static const char *const names[]={"iwlwifi","iwlegacy","iwl3945","iwl4965",
        "ath5k","ath9k","ath10k_pci","ath11k_pci","ath12k_pci","brcmfmac",
        "brcmsmac","mt7921e","mt7925e","mt76x2e","rt2800pci","rtw_pci",
        "rtl8821ae","rtl8723be","rtl8188ee","rtw_8822ce","rtw89_8852ae","rtw89_8852be"};
    for (size_t i=0;i<sizeof(names)/sizeof(*names);i++)
        if (!strcmp(driver,names[i])) return 1;
    return 0;
}
static int hw_add(MayHardware *hw, MayHwKey keys[], int kind, const struct stat *st) {
    if (hw->count==MAY_HW_MAX) { hw_fault(hw,kind,MAY_HW_PARTIAL); return -1; }
    int i=hw->count++;
    hw->devices[i].kind=kind;
    if (st) keys[i].node=*st;
    return i;
}

/* USB interface modaliases include class/subclass/protocol (a composite
 * device may also have Bluetooth). SDIO is matched at the function level.
 * Record only positively matched modules; never infer Wi-Fi from a USB
 * vendor or a class code. Reuse the real interface's parent where possible. */
static void hw_wifi_bus(MayHardware *hw,MayHwKey keys[],const char *root,int type) {
    char folder[MAY_HW_PATH], path[MAY_HW_PATH], alias[112];
    const char *sub=type==MAY_HW_USB?"sys/bus/usb/devices":"sys/bus/sdio/devices";
    DIR *dir=hw_path(folder,root,sub)?opendir(folder):NULL;
    if (!dir) {
        if (errno!=ENOENT) hw_fault(hw,MAY_HW_WIFI,hw_problem(errno));
        return;
    }
    struct dirent *ent;
    while ((errno=0,(ent=readdir(dir)))) {
        if (ent->d_name[0]=='.' || !strchr(ent->d_name,':')) continue;
        struct stat st;
        if (!hw_path(path,folder,ent->d_name) || stat(path,&st) ||
            !hw_read(path,"modalias",alias,sizeof(alias))) {
            hw_fault(hw,MAY_HW_WIFI,hw_problem(errno));
            continue;
        }
        MayHardwareDevice d={.kind=MAY_HW_WIFI};
        if (!hw_wifi_alias(&d,type,alias)) {
            hw_fault(hw,MAY_HW_WIFI,MAY_HW_PARTIAL);
            continue;
        }
        if (!d.candidate[0]) continue;
        hw_driver(hw,&d,path);
        int i=hw_add(hw,keys,MAY_HW_WIFI,&st);
        if (i>=0) hw->devices[i]=d;
    }
    if (errno) hw_fault(hw,MAY_HW_WIFI,hw_problem(errno));
    closedir(dir);
}
static void hw_pci(MayHardware *hw, MayHwKey keys[], const char *root) {
    char bus[MAY_HW_PATH], path[MAY_HW_PATH];
    DIR *dir=hw_path(bus,root,"sys/bus/pci/devices")?opendir(bus):NULL;
    if (!dir) { hw_fault(hw,-1,hw_problem(errno)); return; }
    struct dirent *ent;
    while ((errno=0,(ent=readdir(dir)))) {
        if (ent->d_name[0]=='.') continue;
        unsigned id;
        struct stat st;
        if (!hw_path(path,bus,ent->d_name) || !hw_id(path,"class",&id) || stat(path,&st)) {
            hw_fault(hw,-1,hw_problem(errno)); continue;
        }
        /* PCI 02:80 means "other network controller", not necessarily Wi-Fi. */
        int kind=(id>>16)==2 ? MAY_HW_NET : (id>>16)==3 ? MAY_HW_GPU :
                 ((id>>8)==0x401 || (id>>8)==0x403) ? MAY_HW_AUDIO : -1;
        if (kind<0) continue;
        int i=hw_add(hw,keys,kind,&st);
        if (i<0) continue;
        MayHardwareDevice *d=&hw->devices[i];
        if (strlen(ent->d_name)<sizeof(keys[i].slot)) strcpy(keys[i].slot,ent->d_name);
        if (!hw_id(path,"vendor",&d->vendor) || !hw_id(path,"device",&d->product)
                || d->vendor>0xffff || d->product>0xffff)
            d->vendor=d->product=0;
        hw_driver(hw,d,path);
        d->bus=MAY_HW_PCI;
        if (kind==MAY_HW_NET && hw_wifi_driver(d->driver)) d->kind=MAY_HW_WIFI;
        if (kind==MAY_HW_NET && hw->wifi_base) {
            char alias[112];
            if (!hw_read(path,"modalias",alias,sizeof(alias)) ||
                !hw_wifi_alias(d,MAY_HW_PCI,alias)) {
                if ((id>>8)==0x280 || d->binding!=MAY_HW_BOUND)
                    hw_fault(hw,MAY_HW_WIFI,MAY_HW_PARTIAL);
            }
            if (d->candidate[0]) d->kind=MAY_HW_WIFI;
            else if ((id>>8)==0x280 && d->binding!=MAY_HW_BOUND) d->ambiguous=1;
        }
    }
    if (errno) hw_fault(hw,-1,hw_problem(errno));
    closedir(dir);
}
static int hw_card(const char *name) {
    if (strncmp(name,"card",4) || !name[4]) return 0;
    return name[4+strspn(name+4,"0123456789")]==0;
}
static int hw_wireless(MayHardware *hw, const char *base) {
    const char *marks[]={"phy80211","wireless"};
    for (int i=0;i<2;i++) {
        char path[MAY_HW_PATH];
        struct stat st;
        if (hw_path(path,base,marks[i]) && !lstat(path,&st)) return 1;
        if (errno!=ENOENT) hw_fault(hw,MAY_HW_WIFI,hw_problem(errno));
    }
    return 0;
}
/* virtio-net, SOF and other nested function devices may sit below a PCI
 * transport; associate the endpoint but prefer its actual driver. */
static int hw_parent(const MayHardware *hw, const MayHwKey keys[], int kind,
                     const char *device, struct stat node) {
    char parent[MAY_HW_PATH];
    if (!hw_path(parent,device,"..")) return -1;
    for (int n=0;n<5;n++) {
        for (int i=0;i<hw->count;i++) {
            int k=hw->devices[i].kind;
            if (k!=kind && !(kind==MAY_HW_NET && k==MAY_HW_WIFI)) continue;
            if (keys[i].node.st_dev==node.st_dev && keys[i].node.st_ino==node.st_ino) return i;
        }
        if (stat(parent,&node) || strlen(parent)+3>=sizeof(parent)) break;
        strcat(parent,"/..");
    }
    return -1;
}
/* Some virtio DRM cards link their "device" to the PCI transport, not to
 * virtioN. Only prefer a unique, actually bound GPU child of that exact
 * transport. Neither the PCI model nor a loaded module proves a binding. */
static void hw_drm_function(MayHardware *hw, MayHardwareDevice *leaf, const char *device) {
    DIR *dir=opendir(device);
    if (!dir) { hw_fault(hw,MAY_HW_GPU,hw_problem(errno)); return; }
    int matches=0;
    MayHardwareDevice gpu={.kind=MAY_HW_GPU};
    struct dirent *ent;
    while ((errno=0,(ent=readdir(dir)))) {
        const char *name=ent->d_name;
        if (strncmp(name,"virtio",6) || !name[6] || name[6+strspn(name+6,"0123456789")]) continue;
        char path[MAY_HW_PATH];
        struct stat st;
        if (!hw_path(path,device,name) || lstat(path,&st)) {
            hw_fault(hw,MAY_HW_GPU,hw_problem(errno)); continue;
        }
        if (!S_ISDIR(st.st_mode)) continue;
        MayHardwareDevice candidate={.kind=MAY_HW_GPU};
        hw_driver(hw,&candidate,path);
        if (candidate.binding==MAY_HW_BOUND && !strcmp(candidate.driver,"virtio_gpu")) {
            gpu=candidate;
            matches++;
        }
    }
    if (errno) hw_fault(hw,MAY_HW_GPU,hw_problem(errno));
    closedir(dir);
    if (matches==1 && !hw->issues[MAY_HW_GPU]) *leaf=gpu;
    else if (matches>1) hw_fault(hw,MAY_HW_GPU,MAY_HW_PARTIAL);
}
static void hw_interface(MayHardware *hw, MayHwKey keys[], int kind, const char *root) {
    const char *folders[]={"sys/class/net",NULL,"sys/class/drm","sys/class/sound"};
    char folder[MAY_HW_PATH], path[MAY_HW_PATH], device[MAY_HW_PATH];
    DIR *dir=hw_path(folder,root,folders[kind])?opendir(folder):NULL;
    if (!dir) { hw_fault(hw,kind,hw_problem(errno)); return; }
    struct dirent *ent;
    while ((errno=0,(ent=readdir(dir)))) {
        const char *name=ent->d_name;
        if (name[0]=='.' || (kind==MAY_HW_NET ? !strcmp(name,"lo") : !hw_card(name))) continue;
        if (!hw_path(path,folder,name) || !hw_path(device,path,"device")) {
            hw_fault(hw,kind,MAY_HW_PARTIAL); continue;
        }
        struct stat st;
        int present=!stat(device,&st);
        if (!present && errno!=ENOENT) hw_fault(hw,kind,hw_problem(errno));
        int wireless=kind==MAY_HW_NET && hw_wireless(hw,path);
        /* Ignore software-only bridges, tunnels and virtual Ethernet.
         * A carrier on these must not be attributed to a physical adapter. */
        if (!present && kind==MAY_HW_NET && !wireless) continue;
        int i=present?hw_parent(hw,keys,kind,device,st):-1;
        if (i<0) i=hw_add(hw,keys,kind,present?&st:NULL);
        if (i<0) continue;
        MayHardwareDevice *d=&hw->devices[i];
        if (present) {
            MayHardwareDevice leaf={.kind=kind};
            hw_driver(hw,&leaf,device);
            if (kind==MAY_HW_GPU && !strcmp(leaf.driver,"virtio-pci"))
                hw_drm_function(hw,&leaf,device);
            if (leaf.binding==MAY_HW_BOUND) {
                d->binding=leaf.binding;
                memcpy(d->driver,leaf.driver,sizeof(d->driver));
            }
        }
        d->interfaces++;
        if (kind!=MAY_HW_NET) continue;
        if (wireless || hw_wifi_driver(d->driver)) d->kind=MAY_HW_WIFI;
        d->ambiguous=0;
        if (hw->wifi_base && d->kind==MAY_HW_WIFI && !d->bus && present) {
            char alias[112];
            if (hw_read(device,"modalias",alias,sizeof(alias))) {
                if (!strncmp(alias,"usb:",4)) hw_wifi_alias(d,MAY_HW_USB,alias);
                else if (!strncmp(alias,"sdio:",5)) hw_wifi_alias(d,MAY_HW_SDIO,alias);
            }
        }
        char state[40];
        int link=MAY_HW_LINK_UNKNOWN;
        errno=0;
        if (hw_read(path,"carrier",state,sizeof(state)) &&
            (!strcmp(state,"0") || !strcmp(state,"1"))) {
            link=state[0]=='1'?MAY_HW_LINK_UP:MAY_HW_LINK_DOWN;
        } else {
            if (errno==EACCES || errno==EPERM) hw_fault(hw,d->kind,MAY_HW_DENIED);
            if (hw_read(path,"operstate",state,sizeof(state))) {
                if (!strcmp(state,"up")) link=MAY_HW_LINK_UP;
                if (!strcmp(state,"down") || !strcmp(state,"lowerlayerdown")) link=MAY_HW_LINK_DOWN;
            } else if (errno==EACCES || errno==EPERM) hw_fault(hw,d->kind,MAY_HW_DENIED);
        }
        if (link>d->link) d->link=link;
    }
    if (errno) hw_fault(hw,kind,hw_problem(errno));
    closedir(dir);
}
/* A failed optional filename alone is not evidence of a broken installation.
 * Only pair an actual ENOENT and iwlwifi's terminal error for this PCI slot;
 * clear on a later successful load. No file or raw message is retained. */
static void hw_firmware_line(MayHardware *hw, MayHwKey keys[], const char *line) {
    /* Only LOG_KERN (facility 0), never user messages. */
    if (line[0]<'0' || line[0]>'7' || line[1]!=',') return;
    const char *p=strchr(line,';');
    if (!p || strncmp(++p,"iwlwifi ",8)) return;
    p+=8;
    for (int i=0;i<hw->count;i++) {
        MayHardwareDevice *d=&hw->devices[i];
        size_t len=strlen(keys[i].slot);
        if (!len || d->vendor!=0x8086 || d->interfaces ||
            (d->kind!=MAY_HW_WIFI && d->kind!=MAY_HW_NET) ||
            (d->binding==MAY_HW_BOUND && strcmp(d->driver,"iwlwifi")) ||
            strncmp(p,keys[i].slot,len) || strncmp(p+len,": ",2)) continue;
        const char *msg=p+len+2;
        const char *missing=strstr(msg," failed with error -2");
        if (!strncmp(msg,"Direct firmware load for ",25) && missing &&
            !missing[strlen(" failed with error -2")]) keys[i].fw_errors=1;
        else if (!strcmp(msg,"no suitable firmware found!") && keys[i].fw_errors==1)
            keys[i].fw_errors=3;
        else if (!strncmp(msg,"loaded firmware version ",24)) keys[i].fw_errors=0;
    }
}
static void hw_firmware(MayHardware *hw, MayHwKey keys[], const char *root) {
    if (hw->issues[MAY_HW_WIFI]) return; /* interface presence is inconclusive */
    int candidate=0;
    for (int i=0;i<hw->count;i++) {
        MayHardwareDevice *d=&hw->devices[i];
        if (keys[i].slot[0] && d->vendor==0x8086 && !d->interfaces &&
            (!strcmp(d->driver,"iwlwifi") ||
             ((d->kind==MAY_HW_NET || d->kind==MAY_HW_WIFI) &&
              d->binding==MAY_HW_UNBOUND))) candidate=1;
    }
    if (!candidate) return;
    char path[MAY_HW_PATH], line[4096];
    int fd=hw_path(path,root,"dev/kmsg") ? open(path,O_RDONLY|O_NONBLOCK|O_CLOEXEC|O_NOFOLLOW) : -1;
    if (fd<0) { hw->firmware_issue=hw_problem(errno); return; }
    for (int i=0;i<4096;i++) {
        ssize_t n=read(fd,line,sizeof(line)-1);
        if (!n || (n<0 && errno==EAGAIN)) break;
        if (n<0 || i==4095) { hw->firmware_issue=MAY_HW_PARTIAL; break; }
        line[n]=0;
        line[strcspn(line,"\n")]=0;
        hw_firmware_line(hw,keys,line);
    }
    close(fd);
    if (hw->firmware_issue) return;
    for (int i=0;i<hw->count;i++)
        if (keys[i].fw_errors==3) {
            hw->devices[i].kind=MAY_HW_WIFI;
            hw->devices[i].missing_firmware=1;
        }
}
static void may_hardware_probe(MayHardware *hw, const char *root) {
    char tag[48];
    memset(hw,0,sizeof(*hw));
    if (hw_read(root,"etc/mayos/edition",tag,sizeof(tag)))
        hw->edition=!strcmp(tag,"hardware-v1")?MAY_HW_COMPAT:MAY_HW_UNKNOWN;
    else if (errno==ENOENT && hw_read(root,"boot/mayos-kernel-mode",tag,sizeof(tag)) &&
             !strcmp(tag,"builtin")) hw->edition=MAY_HW_BUILTIN;
    MayHwKey keys[MAY_HW_MAX]={0};
    hw->wifi_base=hw->edition==MAY_HW_COMPAT && hw_wifi_base(root);
    if (hw->wifi_base) {
        struct utsname system;
        hw->wifi_abi=!uname(&system) && hw_wifi_abi(system.machine,system.release);
    }
    hw_pci(hw,keys,root);
    if (hw->wifi_base) {
        hw_wifi_bus(hw,keys,root,MAY_HW_USB);
        hw_wifi_bus(hw,keys,root,MAY_HW_SDIO);
    }
    hw_interface(hw,keys,MAY_HW_NET,root);
    hw_interface(hw,keys,MAY_HW_GPU,root);
    hw_interface(hw,keys,MAY_HW_AUDIO,root);
    hw_firmware(hw,keys,root);
}
#endif
