/* Never read host devices. Format and compare static typed mock records. */
#include "../linux/apps/device_probe.c"
#include <assert.h>

int main(void) {
    PnInventory inv={.count=1,.abi=1};
    PnDevice *d=inv.rows;
    *d=(PnDevice){.kind=PN_WIFI,.bus=MAY_HW_PCI,.vendor=0x8086,.product=0x2526,
        .binding=MAY_HW_UNBOUND,.trusted=1};
    MayHardware hw={.count=1};
    MayHardwareDevice *s=hw.devices;
    *s=(MayHardwareDevice){.vendor=d->vendor,.product=d->product,.bus=d->bus,
        .missing_firmware=1,.binding=MAY_HW_UNBOUND};
    assert(firmware(&inv,d,&hw)==1);
    hw.firmware_issue=1;assert(!firmware(&inv,d,&hw));hw.firmware_issue=0;
    s->interfaces=1;assert(!firmware(&inv,d,&hw));s->interfaces=0;
    hw.devices[1]=*s;hw.count=2;assert(!firmware(&inv,d,&hw));hw.count=1;
    inv.rows[1]=*d;inv.count=2;assert(!firmware(&inv,d,&hw));inv.count=1;
    inv.limited=1;assert(!firmware(&inv,d,&hw));inv.limited=0;
    d->trusted=0;assert(!firmware(&inv,d,&hw));d->trusted=1;
    d->binding=MAY_HW_BOUND;assert(!firmware(&inv,d,&hw));d->binding=MAY_HW_UNBOUND;
    s->product++;assert(!firmware(&inv,d,&hw));s->product--;
    s->missing_firmware=0;assert(!firmware(&inv,d,&hw));
    char buf[65536];
    assert(format_inventory(&inv,&hw,buf,0)<0);
    assert(format_inventory(&inv,&hw,buf,16)<0);
    inv.count=PN_MAX;
    for(int i=0;i<inv.count;i++){
        inv.rows[i]=*d;
        inv.rows[i].dev=(dev_t)-1;
        inv.rows[i].ino=(ino_t)-1;
        memset(inv.rows[i].candidate,'_',sizeof(d->candidate)-1);
        memset(inv.rows[i].driver,'x',sizeof(d->driver)-1);
    }
    int n=format_inventory(&inv,&hw,buf,sizeof(buf));
    assert(n>0 && (size_t)n==strlen(buf));
    assert(format_inventory(&inv,&hw,buf,n)<0);
    assert(format_inventory(&inv,&hw,buf,n+1)==n);
    assert(strstr(buf,"\"model\":\"8086:2526\"") && !strstr(buf,"/sys/"));
    puts("PASS evidence joins, duplicate adapters, stale or partial scans, compact inventory boundary");
    return 0;
}

