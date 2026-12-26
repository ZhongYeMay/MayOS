/* MayOS hardware inventory. Native Linux auto-probes devices with udev;
 * this unprivileged observer reads sysfs and never drives module loading.
 * The only user-visible hardware identifiers are numeric model IDs.
 */
#ifndef MAYOS_DEVICE_PROBE_H
#define MAYOS_DEVICE_PROBE_H
#include "hardware_probe.h"
#include "hardware/device_catalog.h"
#include <linux/netlink.h>
#include <sys/socket.h>

enum { PN_STORAGE, PN_NET, PN_WIFI, PN_VIDEO, PN_AUDIO, PN_HID, PN_CAMERA,
       PN_HOST, PN_BLUETOOTH, PN_OTHER, PN_COUNT };
enum { PN_NO_HINT, PN_MISSING, PN_PRESENT, PN_UNKNOWN };
enum { PN_MAX=128, PN_LIMIT=512, PN_DETAIL_CAP=6 };
enum { PN_PCI_SDHCI=0x0805 };
typedef struct {
    dev_t dev;
    ino_t ino;
    int bus, kind, binding, transport, hint, multiple, trusted, sd_host;
    unsigned vendor, product;
    char driver[48], candidate[48];
    int match_count;
    struct { unsigned short id; unsigned char availability; } matches[PN_DETAIL_CAP];
} PnDevice;

typedef struct {
    int count, limited, abi, bound, optional;
    PnDevice rows[PN_MAX];
} PnInventory;

static int pn_pci_kind(unsigned cls) {
    if ((cls>>16)==1 || (cls>>8)==PN_PCI_SDHCI) return PN_STORAGE;
    if ((cls>>16)==2) return PN_NET;
    if ((cls>>16)==3) return PN_VIDEO;
    if ((cls>>8)==0x401 || (cls>>8)==0x403) return PN_AUDIO;
    if ((cls>>16)==9) return PN_HID;
    if ((cls>>8)==0xc03) return PN_HOST;
    return PN_OTHER;
}
static int pn_usb_kind(unsigned cls,unsigned sub,unsigned protocol) {
    if (cls==1) return PN_AUDIO;
    if (cls==3) return PN_HID;
    if (cls==8) return PN_STORAGE;
    if (cls==0xe) return PN_CAMERA;
    if (cls==0xe0 && sub==1 && protocol==1) return PN_BLUETOOTH;
    if ((cls==2 && (sub==6 || sub==0xd)) ||
        (cls==0xe0 && sub==1 && protocol==3)) return PN_NET;
    return PN_OTHER;
}
static int pn_alias(PnDevice *d,const char *alias,unsigned cls) {
    unsigned v=0,p=0,a=0,b=0,c=0;
    if (d->bus==MAY_HW_PCI) {
        if (!hw_wifi_shape(alias,"pci:v0000####d0000####sv########sd########bc##sc##i##") ||
            sscanf(alias,"pci:v%8xd%8xsv%*8xsd%*8xbc%2xsc%2xi%2x",&v,&p,&a,&b,&c)!=5 ||
            d->vendor!=v || d->product!=p || cls!=((a<<16)|(b<<8)|c)) return 0;
    } else if (d->bus==MAY_HW_USB) {
        if (!hw_wifi_shape(alias,"usb:v####p####d####dc##dsc##dp##ic##isc##ip##in##") ||
            sscanf(alias,"usb:v%4xp%4xd%*4xdc%*2xdsc%*2xdp%*2xic%2xisc%2xip%2x",&v,&p,&a,&b,&c)!=5 ||
            a!=cls) return 0;
        d->kind=pn_usb_kind(a,b,c);
    } else if (d->bus==MAY_HW_SDIO) {
        if (!hw_wifi_shape(alias,"sdio:c##v####d####") ||
            sscanf(alias,"sdio:c%2xv%4xd%4x",&a,&v,&p)!=3) return 0;
        d->kind=a==7?PN_WIFI:PN_OTHER;
    } else return 0;
    d->vendor=v; d->product=p;
    return 1;
}

/* A file that is already present is not proof it loaded. On the split image
 * the kernel module paths are deliberately dangling symlinks until installation.
 * Test the trusted paths, never interpolate any string read from USB or PCI. */
static void pn_match(PnDevice *d,const char *root,const char *alias) {
    int first=-1, missing=0,present=0,unknown=0;
    /* One module can have multiple overlapping aliases. Count modules, not
     * matched rules, and report on-disk state once per module. */
    unsigned char seen[sizeof(pn_modules)/sizeof(*pn_modules)]={0};
    for (size_t n=0;n<sizeof(pn_aliases)/sizeof(*pn_aliases);n++) {
        if (*pn_aliases[n].pattern!=*alias || fnmatch(pn_aliases[n].pattern,alias,0)) continue;
        int id=pn_aliases[n].id;
        if (pn_modules[id].wifi) d->kind=PN_WIFI;
        if (d->binding!=MAY_HW_UNBOUND || seen[id]) continue;
        seen[id]=1;
        if (first<0) first=id;
        else d->multiple=1;
        char file[MAY_HW_PATH];
        struct stat st;
        int value=PN_UNKNOWN;
        if (hw_path(file,root,pn_modules[id].path)) {
            if (!stat(file,&st)) {
                if (S_ISREG(st.st_mode) && st.st_size>0) value=PN_PRESENT;
            } else if (errno==ENOENT) value=PN_MISSING;
        }
        missing |= value==PN_MISSING;
        present |= value==PN_PRESENT;
        unknown |= value==PN_UNKNOWN;
        if (d->match_count<PN_DETAIL_CAP) {
            d->matches[d->match_count].id=(unsigned short)id;
            d->matches[d->match_count].availability=(unsigned char)value;
        }
        d->match_count++;
    }
    if (first<0) return;
    d->hint=unknown ? PN_UNKNOWN : present ? PN_PRESENT : missing ? PN_MISSING : PN_NO_HINT;
    if (!d->multiple) strcpy(d->candidate,pn_modules[first].name);
}
/* A PCI transport is not the function driver. For a single virtio child
 * prefer its own bound driver. Never attribute a sibling's driver. */
static void pn_virtio(MayHardware *status,PnDevice *d,const char *path) {
    d->transport=1;
    DIR *dir=opendir(path);
    if (!dir) { hw_fault(status,-1,MAY_HW_PARTIAL); return; }
    MayHardwareDevice leaf={0};
    int found=0;
    struct dirent *e;
    while ((errno=0,(e=readdir(dir)))) {
        const char *name=e->d_name;
        if (strncmp(name,"virtio",6) || !name[6] || name[6+strspn(name+6,"0123456789")]) continue;
        char child[MAY_HW_PATH]; struct stat st;
        if (!hw_path(child,path,name) || lstat(child,&st) || !S_ISDIR(st.st_mode)) {
            hw_fault(status,-1,MAY_HW_PARTIAL); continue;
        }
        if (++found==1) hw_driver(status,&leaf,child);
    }
    if (errno) hw_fault(status,-1,MAY_HW_PARTIAL);
    closedir(dir);
    if (found==1 && leaf.binding==MAY_HW_BOUND) {
        strcpy(d->driver,leaf.driver);
        d->transport=0;
    }
}
static void pn_bus(PnInventory *inv,const char *root,int bus) {
    const char *base=bus==MAY_HW_PCI?"sys/bus/pci/devices":
                     bus==MAY_HW_USB?"sys/bus/usb/devices":"sys/bus/sdio/devices";
    char folder[MAY_HW_PATH],path[MAY_HW_PATH],alias[112];
    DIR *dir=hw_path(folder,root,base)?opendir(folder):NULL;
    if (!dir) { if (errno!=ENOENT || bus==MAY_HW_PCI) inv->limited=1; return; }
    int visited=0;
    struct dirent *e;
    while ((errno=0,(e=readdir(dir)))) {
        if (++visited>PN_LIMIT || inv->count==PN_MAX) { inv->limited=1; break; }
        if (e->d_name[0]=='.' || (bus!=MAY_HW_PCI && !strchr(e->d_name,':'))) continue;
        struct stat st,final;
        if (!hw_path(path,folder,e->d_name) || stat(path,&st) || !S_ISDIR(st.st_mode)) {
            inv->limited=1; continue;
        }
        PnDevice d={.bus=bus,.kind=PN_OTHER,.ino=st.st_ino,.dev=st.st_dev};
        unsigned cls=0;
        if (bus==MAY_HW_PCI) {
            if (!hw_id(path,"class",&cls) || !hw_id(path,"vendor",&d.vendor) ||
                !hw_id(path,"device",&d.product) || d.vendor>0xffff || d.product>0xffff) {
                inv->limited=1; continue;
            }
            /* System peripherals include SD hosts (08:05), even with no media.
             * Keep other chipset-only classes out of the peripheral inventory. */
            if ((cls>>16)==6 || ((cls>>16)==8 && (cls>>8)!=PN_PCI_SDHCI) ||
                (cls>>8)==0xc05) continue;
            d.kind=pn_pci_kind(cls);
        } else if (bus==MAY_HW_USB) {
            if (!hw_id(path,"bInterfaceClass",&cls) || cls>255) {inv->limited=1; continue;}
            if (cls==9) continue; /* hubs, not peripheral interfaces */
        }
        int known=hw_read(path,"modalias",alias,sizeof(alias)) && pn_alias(&d,alias,cls);
        if (!known) {
            inv->limited=1;
            if (bus!=MAY_HW_PCI) continue;
        }
        MayHardware probe={0};
        MayHardwareDevice leaf={0};
        hw_driver(&probe,&leaf,path);
        d.binding=leaf.binding;
        strcpy(d.driver,leaf.driver);
        if (bus==MAY_HW_PCI && !strcmp(d.driver,"virtio-pci")) pn_virtio(&probe,&d,path);
        if (probe.issues[0]) inv->limited=1;
        /* A specific public label requires agreement between class and modalias.
         * The storage category itself is retained for a partial PCI row. */
        d.sd_host=bus==MAY_HW_PCI && known && (cls>>8)==PN_PCI_SDHCI;
        d.trusted=known && inv->abi;
        if (d.trusted) pn_match(&d,root,alias);
        if (hw_wifi_driver(d.driver)) d.kind=PN_WIFI;
        if (stat(path,&final) || st.st_dev!=final.st_dev || st.st_ino!=final.st_ino) {
            inv->limited=1; continue;
        }
        if (d.binding==MAY_HW_BOUND && !d.transport) inv->bound++;
        if (d.hint==PN_MISSING) inv->optional++;
        inv->rows[inv->count++]=d;
    }
    if (errno) inv->limited=1;
    closedir(dir);
}
static int pn_compare(const void *va,const void *vb) {
    const PnDevice *a=va,*b=vb;
    if ((a->hint==PN_MISSING)!=(b->hint==PN_MISSING)) return a->hint==PN_MISSING?-1:1;
    if (a->kind!=b->kind) return a->kind-b->kind;
    if (a->bus!=b->bus) return a->bus-b->bus;
    if (a->vendor!=b->vendor) return a->vendor<b->vendor?-1:1;
    if (a->product!=b->product) return a->product<b->product?-1:1;
    if (a->dev!=b->dev) return a->dev<b->dev?-1:1;
    return a->ino==b->ino?0:a->ino<b->ino?-1:1;
}
static void pn_collect(PnInventory *inv,const char *root,const char *arch,const char *release) {
    memset(inv,0,sizeof(*inv));
    inv->abi=hw_wifi_base(root) && hw_wifi_abi(arch,release);
    pn_bus(inv,root,MAY_HW_PCI);
    pn_bus(inv,root,MAY_HW_USB);
    pn_bus(inv,root,MAY_HW_SDIO);
    qsort(inv->rows,inv->count,sizeof(inv->rows[0]),pn_compare);
}
static inline void pn_scan(PnInventory *inv) {
    struct utsname u={0};
    if (uname(&u)) { u.machine[0]=0; u.release[0]=0; }
    pn_collect(inv,"",u.machine,u.release);
}
static inline int pn_keep(const PnInventory *inv,const PnDevice *old) {
    for (int i=0;old && i<inv->count;i++)
        if (inv->rows[i].dev==old->dev && inv->rows[i].ino==old->ino &&
            inv->rows[i].bus==old->bus && inv->rows[i].vendor==old->vendor &&
            inv->rows[i].product==old->product) return i;
    return 0;
}
/* Kernel events only invalidate the cache. No properties, names or paths
 * from an event are interpreted as commands, file paths or display text.
 * Closing the page closes the socket; missed events use a timed rescan. */
static inline int pn_watch(void) {
    int fd=socket(AF_NETLINK,SOCK_DGRAM|SOCK_NONBLOCK|SOCK_CLOEXEC,NETLINK_KOBJECT_UEVENT);
    if (fd<0) return -1;
    struct sockaddr_nl a={.nl_family=AF_NETLINK,.nl_groups=1};
    if (bind(fd,(struct sockaddr*)&a,sizeof(a))<0) { close(fd); return -1; }
    return fd;
}
static inline int pn_event(const struct sockaddr_nl *src,socklen_t length,const char *text,ssize_t n) {
    if (length!=sizeof(*src) || src->nl_family!=AF_NETLINK || src->nl_pid!=0 ||
        !(src->nl_groups&1) || n<=0) return 0;
    const char *const actions[]={"add@","remove@","bind@","unbind@","change@","move@","online@","offline@"};
    for (unsigned i=0;i<sizeof(actions)/sizeof(*actions);i++) {
        size_t k=strlen(actions[i]);
        if (n>(ssize_t)k && !memcmp(text,actions[i],k)) return 1;
    }
    return 0;
}
static inline int pn_drain(int fd) {
    int changed=0;
    for (int k=0;k<32;k++) {
        char message[256]; struct sockaddr_nl src={0}; socklen_t length=sizeof(src);
        ssize_t n=recvfrom(fd,message,sizeof(message),MSG_DONTWAIT,(struct sockaddr *)&src,&length);
        if (n<0) {
            if (errno==ENOBUFS) changed=1;
            break;
        }
        if (pn_event(&src,length,message,n)) changed=1;
    }
    return changed;
}
#endif

