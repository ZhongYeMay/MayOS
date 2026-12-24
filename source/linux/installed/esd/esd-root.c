/*
 * MayOS Hardware Preview 5, private ESD installer. SPDX-License-Identifier: MIT
 *
 * Only expose the exact root.img of our pinned, one-file WIM. No arbitrary
 * image parser runs in the installer. The packager verifies the WIM with
 * wimlib and emits the immutable offsets, bounds and SHA-256 list below.
 * libfuse's single-threaded loop serializes reads / cache operations.
 */
#define _FILE_OFFSET_BITS 64
#define _GNU_SOURCE
#define FUSE_USE_VERSION 31
#include <errno.h>
#include <fcntl.h>
#include <fuse3/fuse.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>
#include <sha2.h>
#include <wimlib.h>
#include "esd-map.h"

#define MIB (1024U * 1024U)
#define SLOT_BYTES (1536U * MIB)
#define CHUNKS (SLOT_BYTES / BLOCK_BYTES)
#define PAGES (96U * MIB / BLOCK_BYTES)
#define FILEPATH "/root.img"
_Static_assert(sizeof(off_t) == 8 && BLOCK_BYTES >= MIB && BLOCK_BYTES <= 32*MIB &&
               (BLOCK_BYTES & (BLOCK_BYTES-1)) == 0 && SLOT_BYTES % BLOCK_BYTES == 0 &&
               sizeof(parts)/sizeof(parts[0]) == CHUNKS &&
               ESD_BYTES < SLOT_BYTES, "invalid fixed root geometry");

static struct wimlib_decompressor *dc;
static int source;
static uint8_t input[BLOCK_BYTES];
static uint64_t clock_tick;
static struct page {
    uint64_t used;
    unsigned int id;
    uint8_t data[BLOCK_BYTES];
} cache[PAGES];

static int read_all(uint8_t *dst, size_t n, off_t offset) {
    while (n > 0) {
        ssize_t r = pread(source, dst, n, offset);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return -1;
        n -= (size_t)r; dst += r; offset += r;
    }
    return 0;
}

/* Also covers the WIM header, chunk map, metadata, and trailing XML. */
static int preflight(void) {
    struct stat st;
    if (source < 0 || fstat(source, &st) || !S_ISREG(st.st_mode) ||
        st.st_size != ESD_BYTES) return -1;
    SHA2_CTX hash;
    SHA256Init(&hash);
    for (off_t pos=0; pos<ESD_BYTES; ) {
        size_t take=(size_t)(ESD_BYTES-pos);
        if (take>MIB) take=MIB;
        if (read_all(input,take,pos)) return -1;
        SHA256Update(&hash,input,take);
        pos+=(off_t)take;
    }
    uint8_t digest[32];
    SHA256Final(digest,&hash);
    return memcmp(digest, image_hash, sizeof digest);
}

static const uint8_t *page_get(unsigned id) {
    if (id >= CHUNKS) return NULL;
    struct page *slot = &cache[0];
    for (unsigned j=0; j<PAGES; ++j) {
        struct page *p=&cache[j];
        if (p->used && p->id==id) {p->used=++clock_tick; return p->data;}
        if (p->used < slot->used) slot = p;
    }
    slot->used=0;
    const unsigned length=parts[id].size, at=parts[id].offset;
    if (length==0 || length>BLOCK_BYTES || at>ESD_BYTES ||
        length>ESD_BYTES-at || read_all(input,length,at)) return NULL;
    /* A removable disc could be replaced after preflight. Verify each block
       before handing its bytes to the decoder, even on a repeat cache miss. */
    uint8_t digest[32];
    SHA2_CTX hash;
    SHA256Init(&hash); SHA256Update(&hash,input,length); SHA256Final(digest,&hash);
    if (memcmp(digest,parts[id].sha,32)) return NULL;
    if (length==BLOCK_BYTES) memcpy(slot->data,input,length);
    else if (wimlib_decompress(input,length,slot->data,BLOCK_BYTES,dc)) return NULL;
    slot->id=id; slot->used=++clock_tick;
    return slot->data;
}

static int getattr_ro(const char *path, struct stat *st, struct fuse_file_info *fi) {
    (void)fi;
    memset(st,0,sizeof *st);
    if (!strcmp(path,"/")) {st->st_mode=S_IFDIR|0500; st->st_nlink=2;}
    else if (!strcmp(path,FILEPATH)) {
        st->st_mode=S_IFREG|0400; st->st_nlink=1;
        st->st_size=SLOT_BYTES; st->st_blksize=4096; st->st_blocks=SLOT_BYTES/512U;
    } else return -ENOENT;
    return 0;
}
static int open_ro(const char *path, struct fuse_file_info *fi) {
    if (strcmp(path,FILEPATH)) return -ENOENT;
    if ((fi->flags&O_ACCMODE)!=O_RDONLY || (fi->flags&(O_TRUNC|O_CREAT))) return -EROFS;
    fi->keep_cache=1;
    return 0;
}
static int read_ro(const char *path, char *buf, size_t n, off_t at, struct fuse_file_info *fi) {
    (void)fi;
    if (strcmp(path,FILEPATH)) return -ENOENT;
    if (at<0 || n>MIB) return -EINVAL;
    if (at>=SLOT_BYTES) return 0;
    if (n>(size_t)(SLOT_BYTES-at)) n=(size_t)(SLOT_BYTES-at);
    size_t done=0;
    while (done<n) {
        size_t within=(size_t)at%BLOCK_BYTES;
        size_t take=BLOCK_BYTES-within;
        if (take>n-done) take=n-done;
        const uint8_t *p=page_get((unsigned int)(at/BLOCK_BYTES));
        if (!p) return -EIO;
        memcpy(buf+done,p+within,take); at+=(off_t)take; done+=take;
    }
    return (int)done;
}
static int list_ro(const char *path, void *buf, fuse_fill_dir_t add, off_t off,
                   struct fuse_file_info *fi, enum fuse_readdir_flags flags) {
    (void)off;(void)fi;(void)flags;
    if (strcmp(path,"/")) return -ENOENT;
    if (!add(buf,".",NULL,0,0) && !add(buf,"..",NULL,0,0)) add(buf,"root.img",NULL,0,0);
    return 0;
}
static const struct fuse_operations ops = {
    .getattr=getattr_ro,.open=open_ro,.read=read_ro,.readdir=list_ro
};
static int audit(void) {
    static char buffer[MIB];
    if (read_ro(FILEPATH,buffer,1,-1,NULL)!=-EINVAL ||
        read_ro(FILEPATH,buffer,5,SLOT_BYTES,NULL)!=0 ||
        read_ro(FILEPATH,buffer,MIB+1,0,NULL)!=-EINVAL ||
        read_ro("/other",buffer,1,0,NULL)!=-ENOENT ||
        open_ro(FILEPATH,&(struct fuse_file_info){.flags=O_RDWR})!=-EROFS ||
        read_ro(FILEPATH,buffer,4,SLOT_BYTES-2,NULL)!=2) return 1;
    /* Unaligned block crossings exercise the same paths the installer uses. */
    for (off_t pos=0;pos<SLOT_BYTES;) {
        int r=read_ro(FILEPATH,buffer,MIB-11,pos,NULL);
        if (r<=0 || fwrite(buffer,1,(size_t)r,stdout)!=(size_t)r) return 2;
        pos+=r;
    }
    return fflush(stdout)!=0;
}
int main(int argc,char **argv) {
    int testing=(argc==3 && !strcmp(argv[1],"--verify-stdout") && geteuid()!=0);
    if (!testing && (argc!=1 || geteuid()!=0)) return 64;
    source=open(testing?argv[2]:"/media/install.esd",O_RDONLY|O_NOFOLLOW|O_CLOEXEC|O_NONBLOCK);
    if (preflight()) {
        fputs("MayOS ESD: size or SHA-256 mismatch. Installation refused.\n",stderr);
        return 65;
    }
    if (wimlib_create_decompressor(WIMLIB_COMPRESSION_TYPE_LZMS,BLOCK_BYTES,&dc)) return 66;
    if (testing) return audit();
    puts("MayOS ESD: verified. Opening read-only system image.");
    fflush(stdout);
    char *args[]={"mayos-esd","-s","-f","-o","ro,nodev,nosuid,noexec,default_permissions,fsname=mayos-esd","/payload",NULL};
    return fuse_main(6,args,&ops,NULL);
}
