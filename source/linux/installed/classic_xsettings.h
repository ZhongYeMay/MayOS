#ifndef MAYOS_CLASSIC_XSETTINGS_H
#define MAYOS_CLASSIC_XSETTINGS_H
/* One XSETTINGS string. Write the full wire serial little-endian, independent
 * of CPU byte order. Mode 2 is the matching Classic accessibility theme. */
static inline void classic_put32(unsigned char *p, unsigned x) {
    for (unsigned i=0;i<4;i++) p[i]=(unsigned char)(x>>(i*8));
}
static inline unsigned classic_xsettings_packet(unsigned char out[64], int mode, unsigned serial) {
    static const char key[]="Net/ThemeName", normal[]="MayOS-Classic", contrast[]="MayOS-Classic-HC";
    if(mode!=1 && mode!=2)return 0;
    const char *val=mode==1?normal:contrast;
    const unsigned len=mode==1?sizeof(normal)-1:sizeof(contrast)-1;
    for(unsigned i=0;i<64;i++)out[i]=0;
    classic_put32(out+4,serial);classic_put32(out+8,1);
    out[12]=1;out[14]=sizeof(key)-1;
    for(unsigned i=0;i<sizeof(key)-1;i++)out[16+i]=(unsigned char)key[i];
    unsigned pos=16+((sizeof(key)-1+3)&~3u);
    classic_put32(out+pos,serial);pos+=4;
    classic_put32(out+pos,len);pos+=4;
    for(unsigned i=0;i<len;i++)out[pos+i]=(unsigned char)val[i];
    return pos+((len+3)&~3u);
}
/* Existing private wire fixture exercises the initial classic value. */
static inline unsigned classic_xsettings_message(unsigned char out[64]) {
    return classic_xsettings_packet(out,1,1);
}
#endif
