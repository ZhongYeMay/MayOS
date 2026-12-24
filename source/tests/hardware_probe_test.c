/* Isolated hardware tests: all files and symlinks stay under a temporary root. */
#define _XOPEN_SOURCE 700
#include <assert.h>
#include <ftw.h>
#include "../linux/installed/hardware_probe.h"

static MayHardware hw;
static const char *const log_name="dev/kmsg";
static unsigned log_reads;

/* A real /dev/kmsg read returns exactly one record, unlike a regular file. */
ssize_t __real_read(int,void *,size_t);
ssize_t __wrap_read(int fd, void *dst, size_t size) {
    struct stat message, input;
    if (stat(log_name,&message) || fstat(fd,&input) ||
        message.st_ino!=input.st_ino || message.st_dev!=input.st_dev)
        return __real_read(fd,dst,size);
    log_reads++;
    char *p=dst;
    size_t i=0;
    while (i<size) {
        ssize_t n=__real_read(fd,p+i,1);
        if (n<0) return -1;
        if (!n || p[i++]=='\n') break;
    }
    return (ssize_t)i;
}
static void folder(const char *name) { assert(!mkdir(name,0700)); }
static void file(const char *name, const char *text) {
    FILE *fp=fopen(name,"w");
    assert(fp && fputs(text,fp)>=0 && !fclose(fp));
}
static void link_to(const char *name,const char *to) { assert(!symlink(to,name)); }
static MayHardwareDevice *find_device(int kind) {
    for (int i=0;i<hw.count;i++) if (hw.devices[i].kind==kind) return &hw.devices[i];
    return NULL;
}
static void probe(void) {
    memset(&hw,0x5a,sizeof(hw));
    may_hardware_probe(&hw,".");
}
static int clean(const char *name, const struct stat *st, int flag, struct FTW *tree) {
    (void)st; (void)flag; (void)tree;
    return remove(name);
}

#define DEV "sys/bus/pci/devices/"
#define CLASS "sys/class/"
#define SLOT "0000:03:00.0"
#define RADIO DEV SLOT "/"
#define NET DEV "0000:01:00.0/"
#define WIFI CLASS "net/adapter/"
#define ENOENT_FW "6,0,1,-;iwlwifi " SLOT ": Direct firmware load for optional.ucode failed with error -2\n"
#define FINAL_FW "3,0,2,-;iwlwifi " SLOT ": no suitable firmware found!\n"
#define GOOD_FW "6,0,3,-;iwlwifi " SLOT ": loaded firmware version fallback\n"

static void check_firmware(const char *messages, int missing) {
    file(log_name,messages);
    probe();
    assert(hw.count==1 && hw.devices[0].missing_firmware==missing);
}
int main(void) {
    char path[]="/tmp/mayos-hw-test-XXXXXX";
    assert(mkdtemp(path) && !chdir(path));
    probe();
    assert(!hw.count && hw.edition==MAY_HW_UNKNOWN);
    for (int i=0;i<MAY_HW_KINDS;i++) assert(hw.issues[i]==MAY_HW_UNAVAILABLE);
    folder("boot"); file("boot/mayos-kernel-mode","builtin\n");
    folder("sys"); folder("sys/bus"); folder("sys/bus/pci"); folder(DEV);
    folder(CLASS); folder(CLASS "net"); folder(CLASS "drm"); folder(CLASS "sound");
    folder(CLASS "net/lo"); folder(CLASS "net/bridge");
    file(CLASS "net/bridge/carrier","1\n");
    probe();
    assert(!hw.count && hw.edition==MAY_HW_BUILTIN);
    for (int i=0;i<MAY_HW_KINDS;i++) assert(!hw.issues[i]);
    if (getuid()!=0) {
        assert(!chmod(CLASS "net",0));
        probe();
        assert(hw.issues[MAY_HW_NET]==MAY_HW_DENIED && hw.issues[MAY_HW_WIFI]==MAY_HW_DENIED);
        assert(!chmod(CLASS "net",0700));
    }
    folder("etc"); folder("etc/mayos");
    file("etc/mayos/edition","future-v8\n");
    probe();
    assert(hw.edition==MAY_HW_UNKNOWN);
    file("etc/mayos/edition","hardware-v1\n");
    folder(RADIO); file(RADIO "class","0x028000\n");
    file(RADIO "vendor","0x8086\n"); file(RADIO "device","0x24fd\n");
    probe();
    assert(hw.edition==MAY_HW_COMPAT && hw.count==1 && hw.devices[0].kind==MAY_HW_NET);
    assert(hw.devices[0].binding==MAY_HW_UNBOUND && !hw.devices[0].missing_firmware);

    /* Preview 5 can suggest a wireless module without claiming it is bound.
     * 02:80, even with an Intel ID, is deliberately inconclusive on its own. */
    file("etc/mayos/hardware-preview","5\n"); file("etc/mayos/driver-base","1\n");
    assert(hw_wifi_abi("x86_64","6.12.121+deb13-amd64"));
    assert(!hw_wifi_abi("aarch64",MAY_WIFI_ABI) && !hw_wifi_abi("x86_64","6.12.121"));
    file(RADIO "modalias","pci:v00008086d000024FDsv00008086sd0000FFF0bc02sc80i00\n");
    probe();
    assert(hw.wifi_base && hw.devices[0].kind==MAY_HW_NET && hw.devices[0].ambiguous);
    file(RADIO "modalias","pci:v00008086d000024FDsv00008086sd00009074bc02sc80i00\n");
    probe();
    assert(hw.devices[0].kind==MAY_HW_WIFI && !hw.devices[0].ambiguous);
    assert(!strcmp(hw.devices[0].candidate,"iwlwifi") && hw.devices[0].binding==MAY_HW_UNBOUND);
    assert(!hw.devices[0].missing_firmware && !hw.devices[0].driver[0]);
    file("etc/mayos/driver-base","1\nspoof\n");
    probe();
    assert(!hw.wifi_base && hw.devices[0].kind==MAY_HW_NET && !hw.devices[0].candidate[0]);
    file("etc/mayos/driver-base","1\n");
    file(RADIO "modalias","pci:v00008086d00002723sv00008086sd00009074bc02sc80i00\n");
    probe();
    assert(hw.devices[0].kind==MAY_HW_NET && !hw.devices[0].candidate[0]);
    assert(hw.issues[MAY_HW_WIFI]&MAY_HW_PARTIAL);
    file(RADIO "modalias","pci:v00008086d000024FDsv00008086sd00009074bc02sc80i00\n");
    folder("dev");
    check_firmware(ENOENT_FW FINAL_FW,1);
    check_firmware(ENOENT_FW FINAL_FW GOOD_FW,0);
    folder("sys/bus/usb"); folder("sys/bus/usb/devices");
    folder("sys/bus/usb/devices/1-1:1.0");
    const char *ua="sys/bus/usb/devices/1-1:1.0/modalias";
    file(ua,"usb:v0BDApC811d0200dc00dsc00dp00icE0isc01ip01in00\n");
    probe();
    assert(hw.count==1); /* Bluetooth, not the matching wireless interface. */
    file(ua,"usb:v0BDApC811d0200dc00dsc00dp00icFFiscFFipFFin00\n");
    probe();
    assert(hw.count==2 && hw.devices[1].bus==MAY_HW_USB);
    assert(!strcmp(hw.devices[1].candidate,"rtw88_8821cu") && !hw.devices[1].interfaces);
    assert(hw.devices[1].vendor==0x0bda && hw.devices[1].product==0xc811);
    folder(CLASS "net/wl"); folder(CLASS "net/wl/wireless");
    link_to(CLASS "net/wl/device","../../../bus/usb/devices/1-1:1.0");
    link_to("sys/bus/usb/devices/1-1:1.0/driver","../../drivers/rtw_8821cu");
    probe();
    assert(hw.count==2 && hw.devices[1].interfaces==1);
    assert(!strcmp(hw.devices[1].driver,"rtw_8821cu") && hw.devices[1].binding==MAY_HW_BOUND);
    assert(!unlink(CLASS "net/wl/device") && !rmdir(CLASS "net/wl/wireless") && !rmdir(CLASS "net/wl"));
    assert(!unlink("sys/bus/usb/devices/1-1:1.0/driver"));
    assert(!unlink(ua) && !rmdir("sys/bus/usb/devices/1-1:1.0"));
    MayHardwareDevice sd={0};
    assert(hw_wifi_alias(&sd,MAY_HW_SDIO,"sdio:c07v024CdB822") &&
           !strcmp(sd.candidate,"rtw88_8822bs"));
    assert(!hw_wifi_alias(&sd,MAY_HW_USB,"usb:v0BDApC811d*dc*dsc*dp*icFFiscFFipFFin*"));
    assert(!hw_wifi_alias(&sd,MAY_HW_SDIO,"sdio:c07v024CdB822;other"));
    puts("PASS Wi-Fi catalog: ID/subsystem/USB function, SDIO, boot markers, no false binding");
    link_to(RADIO "driver","../../drivers/iwlwifi");
    check_firmware(ENOENT_FW,0);
    check_firmware(FINAL_FW,0);
    check_firmware(ENOENT_FW "3,0,2,-;iwlwifi 0000:08:00.0: no suitable firmware found!\n",0);
    check_firmware(ENOENT_FW "14,0,2,-;iwlwifi " SLOT ": no suitable firmware found!\n",0);
    check_firmware(ENOENT_FW FINAL_FW,1);
    check_firmware(ENOENT_FW FINAL_FW GOOD_FW,0);
    folder(WIFI); link_to(WIFI "device","../../../bus/pci/devices/" SLOT);
    folder(WIFI "wireless"); file(WIFI "operstate","down\n");
    log_reads=0;
    check_firmware(ENOENT_FW FINAL_FW,0);
    assert(!log_reads && hw.devices[0].kind==MAY_HW_WIFI);
    assert(hw.devices[0].link==MAY_HW_LINK_DOWN && hw.devices[0].interfaces==1);
    file(WIFI "carrier","1\n");
    folder(NET); file(NET "class","0x020000\n"); link_to(NET "driver","../../drivers/virtio-pci");
    folder(NET "virtio1"); link_to(NET "virtio1/driver","../../../drivers/virtio_net");
    folder(CLASS "net/ethernet");
    link_to(CLASS "net/ethernet/device","../../../bus/pci/devices/0000:01:00.0/virtio1");
    file(CLASS "net/ethernet/carrier","0\n");
    folder(DEV "gpu"); file(DEV "gpu/class","0x030000\n");
    link_to(DEV "gpu/driver","../../drivers/bochs-drm");
    folder(CLASS "drm/card0"); link_to(CLASS "drm/card0/device","../../../bus/pci/devices/gpu");
    folder(CLASS "drm/card0-HDMI-A-1"); folder(CLASS "drm/renderD128");
    folder(DEV "hda"); file(DEV "hda/class","0x040300\n");
    link_to(DEV "hda/driver","../../drivers/snd_hda_intel");
    folder(CLASS "sound/card0"); link_to(CLASS "sound/card0/device","../../../bus/pci/devices/hda");
    folder(CLASS "sound/pcmC0D0p");
    probe();
    assert(hw.count==4 && find_device(MAY_HW_WIFI)->link==MAY_HW_LINK_UP);
    assert(find_device(MAY_HW_NET)->link==MAY_HW_LINK_DOWN);
    assert(!strcmp(find_device(MAY_HW_NET)->driver,"virtio_net"));
    for (int i=0;i<hw.count;i++)
        assert(hw.devices[i].binding==MAY_HW_BOUND && hw.devices[i].interfaces==1);
    /* DRM may point to the PCI transport, unlike the direct virtio-net
     * function above. A driver somewhere else on this host is not evidence. */
    folder(DEV "gpu/virtio5"); link_to(DEV "gpu/virtio5/driver","../../../drivers/virtio_gpu");
    probe();
    assert(!strcmp(find_device(MAY_HW_GPU)->driver,"bochs-drm"));
    assert(!unlink(DEV "gpu/driver"));
    link_to(DEV "gpu/driver","../../drivers/virtio-pci");
    probe();
    assert(hw.count==4 && find_device(MAY_HW_GPU)->interfaces==1);
    assert(!strcmp(find_device(MAY_HW_GPU)->driver,"virtio_gpu"));
    assert(!strcmp(find_device(MAY_HW_NET)->driver,"virtio_net"));
    folder(DEV "gpu/virtio12");
    link_to(DEV "gpu/virtio12/driver","../../../drivers/virtio_gpu");
    probe();
    assert(!strcmp(find_device(MAY_HW_GPU)->driver,"virtio-pci"));
    assert(hw.issues[MAY_HW_GPU]==MAY_HW_PARTIAL);
    assert(!unlink(DEV "gpu/virtio5/driver"));
    assert(!unlink(DEV "gpu/virtio12/driver"));
    link_to(DEV "gpu/virtio12/driver","../../../drivers/virtio_net");
    folder(DEV "gpu/virtio-other"); link_to(DEV "gpu/virtio-other/driver","../../../drivers/virtio_gpu");
    probe();
    assert(!strcmp(find_device(MAY_HW_GPU)->driver,"virtio-pci"));
    folder(DEV "bad"); file(DEV "bad/class","not-a-class\n");
    probe();
    assert(hw.count==4);
    for (int i=0;i<MAY_HW_KINDS;i++) assert(hw.issues[i]==MAY_HW_PARTIAL);
    assert(!chdir("/") && !nftw(path,clean,16,FTW_DEPTH|FTW_PHYS));
    puts("PASS hardware snapshots: edition, visibility, binding, nested devices, links, firmware evidence");
    return 0;
}
