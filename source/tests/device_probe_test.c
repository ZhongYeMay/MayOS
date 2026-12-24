/* Run in an owner-only private mock sysfs directory. This never calls
 * modprobe/udev or opens the host's devices. */
#define _XOPEN_SOURCE 700
#include <assert.h>
#include <ftw.h>
#include "../linux/installed/device_probe.h"
#define P "sys/bus/pci/devices/"
#define U "sys/bus/usb/devices/"
#define S "sys/bus/sdio/devices/"
#define HDA P "0000:01:00.0/"
#define VBLK P "0000:02:00.0/"
#define MEDIA U "1-2:1.0/"
#define HFILE "usr/lib/modules/" MAY_WIFI_ABI "/kernel/sound/pci/hda/snd-hda-intel.ko.xz"
static int clean(const char *n, const struct stat *s, int a, struct FTW *f) {
    (void)s;(void)a;(void)f;return remove(n);
}
static void create(const char *name, const char *body) {
    char tmp[512];assert(strlen(name)<sizeof(tmp)); strcpy(tmp,name);
    for (char *at=tmp;*at;at++) if (*at=='/') {
        *at=0;assert(!mkdir(tmp,0700)||errno==EEXIST);*at='/';
    }
    if (body) { FILE *f=fopen(name,"w");assert(f && fputs(body,f)>=0 && !fclose(f)); }
}
static PnInventory list;
static void scan(void) {pn_collect(&list,".","x86_64",MAY_WIFI_ABI);}
static PnDevice *lookup(int i) {
    for (int n=0;n<list.count;n++) if(list.rows[n].kind==i) return &list.rows[n];
    return NULL;
}
static PnDevice *kind(int i) { PnDevice *d=lookup(i); assert(d); return d; }
int main(void) {
    char sample[]="/tmp/mayos-pnp-fixture-XXXXXX";
    assert(mkdtemp(sample) && !chdir(sample));
    MayHardware basic;
    may_hardware_probe(&basic,".");
    assert(!basic.count);
    scan();assert(!list.count && list.limited && !list.abi);
    create("etc/mayos/edition","hardware-v1\n");create("etc/mayos/hardware-preview","5\n");create("etc/mayos/driver-base","1\n");
    create(HDA "class","0x040300\n");create(HDA "vendor","0x8086\n");create(HDA "device","0x2668\n");
    create(HDA "modalias","pci:v00008086d00002668sv00001AF4sd00001100bc04sc03i00\n");
    scan();assert(list.count==1 && !list.bound && list.optional==1 && !list.limited);
    assert(!strcmp(kind(PN_AUDIO)->candidate,"snd_hda_intel"));
    pn_collect(&list,".","x86_64","6.12.121+wrong"); assert(!list.abi && !list.optional && !kind(PN_AUDIO)->candidate[0]);
    pn_collect(&list,".","aarch64",MAY_WIFI_ABI); assert(!list.abi && !list.optional);
    create("etc/mayos/driver-base","0\n");scan();assert(!list.abi && !list.optional);
    create("etc/mayos/driver-base","1\n");create(HDA "device","1234\n");scan();assert(list.limited && !list.optional);
    create(HDA "device","2668\n");create(HDA "class","0x040100\n");scan();assert(!list.optional && list.limited);
    create(HDA "class","0x040300\n");create(HFILE,"x");scan();
    assert(kind(PN_AUDIO)->hint==PN_PRESENT && !list.optional && !list.bound);
    assert(!symlink("../../drivers/snd_hda_intel",HDA "driver"));scan();
    assert(!strcmp(kind(PN_AUDIO)->driver,"snd_hda_intel") && list.bound==1 && !list.optional);
    puts("PASS disc candidate -> file present -> bound; mismatched edition, ABI, arch, class and ID fail closed");
    create(VBLK "class","0x010000\n");create(VBLK "vendor","1af4\n");create(VBLK "device","1001\n");
    create(VBLK "modalias","pci:v00001AF4d00001001sv00001AF4sd00000002bc01sc00i00\n");
    assert(!symlink("../../driver/virtio-pci",VBLK "driver"));
    scan();assert(list.bound==1 && list.count==2 && kind(PN_STORAGE)->transport);
    create(VBLK "virtio0/",NULL);
    assert(!symlink("../../../driver/virtio_blk",VBLK "virtio0/driver"));
    scan(); assert(list.bound==2 && !strcmp(kind(PN_STORAGE)->driver,"virtio_blk"));
    PnDevice old=*kind(PN_AUDIO);
    create(VBLK "virtio1/",NULL);scan();assert(list.bound==1 && kind(PN_STORAGE)->transport);
    assert(!rmdir(VBLK "virtio1"));
    create(MEDIA "bInterfaceClass","08\n");
    create(MEDIA "modalias","usb:v46F4p0001d0000dc00dsc00dp00ic08isc06ip50in00\n");
    assert(!symlink("../../../driver/usb-storage",MEDIA "driver"));scan();
    assert(list.count==3 && list.bound==3 && !list.limited);
    assert(list.rows[pn_keep(&list,&old)].ino==old.ino);
    assert(!unlink(MEDIA "driver"));scan(); assert(list.bound==2 && !list.optional);
    create(MEDIA "modalias","usb:v46F4p0001d0000dc00dsc00dp00ic03isc01ip01in00\n");scan();
    assert(list.limited && list.count==2);
    create(MEDIA "bInterfaceClass","03\n");scan();assert(list.count==3 && !list.limited && kind(PN_HID));
    assert(!symlink("../../../bad/partial driver",MEDIA "driver"));scan();assert(list.limited && !kind(PN_HID)->driver[0]);
    assert(!unlink(MEDIA "driver") && !unlink(MEDIA "modalias") && !unlink(MEDIA "bInterfaceClass") && !rmdir(MEDIA));
    scan();assert(!lookup(PN_HID) && list.count==2);
    puts("PASS PCI storage, virtio transport vs function, USB insertion/change/removal, identity retention and invalid driver");
    create(U "2-4:1.0/bInterfaceClass","E0\n");
    create(U "2-4:1.0/modalias","usb:v0BDApC811d0200dc00dsc00dp00icE0isc01ip01in00\n");
    create(U "2-4:1.1/bInterfaceClass","FF\n");
    create(U "2-4:1.1/modalias","usb:v0BDApC811d0200dc00dsc00dp00icFFiscFFipFFin01\n");
    scan();assert(kind(PN_BLUETOOTH) && kind(PN_WIFI) && list.count==4 && list.optional==1);
    assert(!strcmp(kind(PN_WIFI)->candidate,"rtw88_8821cu"));
    create(S "mmc1:0001:1/modalias","sdio:c07v024CdB822\n");
    create(P "gpu/class","0x030000\n");create(P "gpu/vendor","8086\n");create(P "gpu/device","1616\n");
    create(P "gpu/modalias","pci:v00008086d00001616sv00000000sd00000000bc03sc00i00\n");
    scan();assert(list.count==6 && list.optional==3 && !strcmp(kind(PN_VIDEO)->candidate,"i915"));
    create(S "mmc1:0001:1/modalias","sdio:c07v024CdB822;anything\n");
    scan();assert(list.count==5 && list.limited && list.optional==2);
    puts("PASS independent USB functions, SDIO and Intel GPU candidates, malformed alias rejection");
    struct sockaddr_nl sender={.nl_family=AF_NETLINK,.nl_groups=1};
    assert(pn_event(&sender,sizeof(sender),"bind@/foo",9));
    assert(pn_event(&sender,sizeof(sender),"remove@/foo",11));
    assert(!pn_event(&sender,sizeof(sender),"add@",4));
    assert(!pn_event(&sender,sizeof(sender),"custom@/foo",11));
    sender.nl_pid=77;assert(!pn_event(&sender,sizeof(sender),"bind@/foo",9));
    sender.nl_pid=0;sender.nl_groups=0;assert(!pn_event(&sender,sizeof(sender),"add@/foo",8));
    for(int i=0;i<140;i++){
        char b[100];snprintf(b,sizeof(b),U "3-%d:1.0/bInterfaceClass",i);create(b,"03\n");
        snprintf(b,sizeof(b),U "3-%d:1.0/modalias",i);create(b,"usb:v46F4p0001d0000dc00dsc00dp00ic03isc01ip01in00\n");
    }
    scan();assert(list.limited && list.count==PN_MAX);
    puts("PASS kernel-origin uevent checks, bounded inventory and overflow flag");
    assert(!chdir("/") && !nftw(sample,clean,16,FTW_DEPTH|FTW_PHYS));
    return 0;
}
