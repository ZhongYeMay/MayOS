/* Small, read-only C boundary for the MayOS native device manager. Never
 * invoke system helpers, execute removable content or leak raw kernel logs. */
#define _XOPEN_SOURCE 700
#include "../installed/device_probe.h"

int may_watch(void) { return pn_watch(); }
int may_changed(int fd) { return fd>=0 && pn_drain(fd); }

/* A firmware failure is stronger than an alias match. Only join one known
 * PCI Wi-Fi function to one matching, conclusive existing MayOS diagnosis.
 * Missing log access, partial scans and identical adapters stay unknown. */
static int firmware(const PnInventory *inv,const PnDevice *d,const MayHardware *hw) {
    if (d->vendor!=0x8086 || d->bus!=MAY_HW_PCI || d->kind!=PN_WIFI ||
        !d->trusted || inv->limited || hw->firmware_issue || hw->issues[MAY_HW_WIFI] ||
        hw->issues[MAY_HW_NET]) return 0;
    int n=0, evidence=0;
    for (int i=0;i<inv->count;i++) {
        const PnDevice *s=inv->rows+i;
        if (d->bus==s->bus && d->vendor==s->vendor && d->product==s->product && s!=d) return 0;
    }
    for (int i=0;i<hw->count;i++) {
        const MayHardwareDevice *s=hw->devices+i;
        if (d->bus==s->bus && d->vendor==s->vendor && d->product==s->product) {
            n++;
            evidence=s->missing_firmware && !s->interfaces &&
                s->binding==d->binding && !strcmp(s->driver,d->driver);
        }
    }
    return n==1 && evidence;
}

static int format_inventory_mode(const PnInventory *inv,const MayHardware *hw,char *buf,size_t size,int detail) {
    /* All strings are enumerated or restricted to [a-zA-Z0-9_.-] by the
     * driver-name and catalog validators. IDs stay internal selection keys. */
    if (!buf || size==0) return -1;
    size_t used=0;
#define APPEND(...) do { \
    int len=snprintf(buf+used,size-used,__VA_ARGS__); \
    if (len<0 || (size_t)len>=size-used) return -1; \
    used+=(size_t)len; \
} while(0)
    APPEND("{\"v\":1,\"partial\":%d,\"abi\":%d,\"devices\":[",inv->limited,inv->abi);
    for (int i=0;i<inv->count;i++) {
        const PnDevice *d=inv->rows+i;
        APPEND("%s{\"key\":\"%llu:%llu\",\"bus\":\"%s\",\"model\":\"%04x:%04x\","
               "\"kind\":%d,\"binding\":%d,\"transport\":%d,\"trusted\":%d,"
               "\"hint\":%d,\"multiple\":%d,\"firmware\":%d,\"driver\":\"%s\",\"candidate\":\"%s\"%s",
               i?",":"",(unsigned long long)d->dev,(unsigned long long)d->ino,hw_bus_name(d->bus),
               d->vendor,d->product,d->kind,d->binding,d->transport,d->trusted,d->hint,
               d->multiple,firmware(inv,d,hw),d->driver,d->candidate,
               d->sd_host && d->kind==PN_STORAGE ? ",\"sd_host\":1" : "");
        if (detail && d->match_count>1) {
            APPEND(",\"match_total\":%d,\"module_files\":[",d->match_count);
            for (int j=0;j<d->match_count && j<PN_DETAIL_CAP;j++) {
                /* Names come from the fixed reviewed image catalog, never sysfs. */
                APPEND("%s[\"%s\",%u]",j?",":"",pn_modules[d->matches[j].id].name,
                       (unsigned)d->matches[j].availability);
            }
            APPEND("]");
        }
        APPEND("}");
    }
    APPEND("]}");
#undef APPEND
    return (int)used;
}

static int format_inventory(const PnInventory *inv,const MayHardware *hw,char *buf,size_t size) {
    return format_inventory_mode(inv,hw,buf,size,0);
}

static int collect_json(char *buf,size_t size,int detail) {
    PnInventory inv;
    MayHardware hw={0};
    pn_scan(&inv);
    for (int i=0;i<inv.count;i++) {
        if (inv.rows[i].kind==PN_WIFI && inv.rows[i].vendor==0x8086) {
            may_hardware_probe(&hw,"");
            break;
        }
    }
    return detail ? format_inventory_mode(&inv,&hw,buf,size,1) : format_inventory(&inv,&hw,buf,size);
}

/* Old clients retain their old buffer and unchanged wire format. */
int may_devices(char *buf,size_t size) { return collect_json(buf,size,0); }
int may_devices_detailed(char *buf,size_t size) { return collect_json(buf,size,1); }
