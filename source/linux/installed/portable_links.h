/* Native MayOS shortcuts. Never parse .desktop Exec lines or run downloaded text.
 * Only a validated ID and a fixed local manager executable cross the boundary.
 * The manager verifies the marker against the signed registry before launch. */
#ifndef MAYOS_PORTABLE_LINKS_H
#define MAYOS_PORTABLE_LINKS_H
static MayPortableLink may_links[MAY_LINK_LIMIT];
static int may_link_count;
static pid_t may_link_children[16];
static int may_link_compare(const void *a, const void *b) {
    return strcmp(((const MayPortableLink *)a)->id, ((const MayPortableLink *)b)->id);
}
static int may_link_read(int dir, const char *file, MayPortableLink *value) {
    size_t n = strlen(file);
    if (n <= 8 || n-8 >= sizeof value->id || strcmp(file+n-8, ".maylink")) return 0;
    if (strspn(file, "abcdefghijklmnopqrstuvwxyz0123456789.-") != n || file[0] == '.') return 0;
    struct stat st;
    if (fstatat(dir, file, &st, AT_SYMLINK_NOFOLLOW) || !S_ISREG(st.st_mode) ||
        (st.st_mode & 07777) != 0400 || st.st_nlink != 1 || st.st_uid != getuid() ||
        st.st_size < 1 || st.st_size > 384) return 0;
    int fd = openat(dir, file, O_NOFOLLOW|O_RDONLY|O_NONBLOCK|O_CLOEXEC);
    if (fd < 0) return 0;
    char data[385];
    ssize_t length = read(fd, data, sizeof data - 1);
    close(fd);
    if (length != st.st_size || memchr(data, '\0', (size_t)length)) return 0;
    data[length] = 0;
    char *tail = data, *magic = strsep(&tail, "\n"), *id = strsep(&tail, "\n");
    char *name = strsep(&tail, "\n"), *mask = strsep(&tail, "\n");
    if (!tail || *tail || strcmp(magic, "MayOS-Link:1") || strlen(id) != n-8 ||
        strncmp(id, file, n-8) || !*name || strlen(name) >= sizeof value->name ||
        strlen(mask) != 64 || strspn(mask, "0123456789abcdef") != 64) return 0;
    for (const unsigned char *p = (const unsigned char *)name; *p; ++p)
        if (*p < 32 || *p == 127) return 0;
    strcpy(value->id,id);
    strcpy(value->name,name);
    for (int i=0; i<64; i++)
        value->mask[i] = mask[i] <= '9' ? mask[i]-'0' : mask[i]-'a'+10;
    return 1;
}
static int may_links_refresh(void) {
    MayPortableLink next[MAY_LINK_LIMIT] = {0};
    int count=0;
    const char *home = getenv("HOME");
    int parent = home && *home == '/' && getuid() ? open(home, O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC) : -1;
    int d = parent < 0 ? -1 : openat(parent,"Desktop",O_DIRECTORY|O_NOFOLLOW|O_CLOEXEC);
    if (parent >= 0) close(parent);
    DIR *desktop = d >= 0 ? fdopendir(d) : NULL;
    if (desktop) {
        int limit=2048;
        struct dirent *entry;
        while (limit-- && count<MAY_LINK_LIMIT && (entry=readdir(desktop)))
            if (may_link_read(d,entry->d_name,&next[count])) count++;
        closedir(desktop);
    } else if (d >= 0) close(d);
    qsort(next,(size_t)count,sizeof next[0],may_link_compare);
    if (count==may_link_count && !memcmp(next,may_links,sizeof next)) return 0;
    memcpy(may_links,next,sizeof next);
    may_link_count=count;
    return 1;
}
const MayPortableLink *platform_portable_links(int *count) {
    *count=may_link_count;
    return may_links;
}
int platform_portable_launch(const char *id) {
    if (geteuid()==0 || access(MAYOS_PORTABLE_PATH,X_OK)) return 0;
    for (unsigned i=0; i<sizeof may_link_children / sizeof may_link_children[0]; i++) {
        pid_t *slot=&may_link_children[i];
        if (*slot && waitpid(*slot,NULL,WNOHANG)!=*slot) continue;
        *slot=0;
        char *args[] = {MAYOS_PORTABLE_PATH, "--launch-id", (char *)id, NULL};
        return !posix_spawn(slot,MAYOS_PORTABLE_PATH,NULL,NULL,args,environ);
    }
    return 0;
}
static void may_links_reap(void) {
    for (unsigned i=0; i<sizeof may_link_children / sizeof may_link_children[0]; i++)
        if (may_link_children[i] && waitpid(may_link_children[i],NULL,WNOHANG)==may_link_children[i])
            may_link_children[i]=0;
}
#endif

