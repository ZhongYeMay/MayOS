#define _POSIX_C_SOURCE 200809L
/* Component-only acceptance: real first-run painter, geometry, keyboard/mouse
 * actions and save path on a private marked profile. NO display server/device. */
#include <assert.h>
#include <stdio.h>
#include <sys/stat.h>
#include <unistd.h>
#include "../kernel/gui.c"
extern void classic_test_display(void);
extern void classic_test_capture(const char *);
static void draw_page(Oobe *q,int n,const char *path){
 q->page=n;q->row=0;
 ob_draw(q);
 if(path)classic_test_capture(path);
 assert(q->count>=0&&q->count<=5);
 for(int i=0;i<q->count;i++){
    OobeField f=q->fields[i];
    assert(f.n>0&&f.selected&&*f.selected>=0&&*f.selected<f.n);
    assert(f.x>=OB_X&&f.x+f.width<=OB_X+OB_W&&f.y>=OB_Y&&f.y+32<=OB_FOOT);
 }
}
int main(void){
 assert(getenv("MAYOS_PROFILE_DIR")&&getenv("HOME"));
 assert(!strcmp(getenv("HOME"),getenv("MAYOS_PROFILE_DIR")));
 classic_test_display();
 fs_init();may_vfs_init();assert(disk_ready);
 Oobe q={0}; ob_defaults(&q);
 mx=W-26;my=H-30;focus=1;windows[1].open=1;
 u8 raw[32]={0};assert(!fs_prefs_read(raw,sizeof raw));
 for(int i=0;i<OB_COUNT;i++){
    char f[50];snprintf(f,sizeof(f),"oobe-%02d-%s.ppm",i+1,ob_steps[i].log);
    draw_page(&q,i,f);
    assert(!fs_prefs_read(raw,sizeof raw));
 }
 draw_page(&q,OB_START,NULL);ob_select(&q,0x102,0);assert(q.quick==1);
 ob_select(&q,0x101,0);assert(q.quick==0);
 draw_page(&q,OB_LANGUAGE,NULL);ob_select(&q,MAYOS_KEY_RIGHT,0);assert(language_choice!=MAY_ZH_HANS);
 draw_page(&q,OB_TIME,NULL);ob_select(&q,MAYOS_KEY_RIGHT,0);ob_select(&q,0x102,0);ob_select(&q,MAYOS_KEY_RIGHT,0);
 assert(q.zone==3&&q.twelve==1);
 draw_page(&q,OB_APPEARANCE,NULL);assert(q.count==1);
 OobeField f=q.fields[0];mx=f.x+4;my=f.y+10;ob_select(&q,0,1);assert(!show_brand);
 draw_page(&q,OB_POINTER,NULL);assert(q.count==2);
 ob_select(&q,MAYOS_KEY_RIGHT,0);assert(pointer_size==1);
 ob_select(&q,0x102,0);ob_select(&q,MAYOS_KEY_RIGHT,0);assert(high_contrast);
 draw_page(&q,OB_POINTER,"oobe-highcontrast.ppm");
 assert(panel==0x000000&&ink==0xffffff&&accent==0xffff00);
 draw_page(&q,OB_REVIEW,"oobe-highcontrast-review.ppm");
 assert(!fs_prefs_read(raw,sizeof raw));
 draw_page(&q,OB_UPDATES,NULL);ob_select(&q,MAYOS_KEY_RIGHT,0);assert(q.updates==1);
 char blocked[512];assert(snprintf(blocked,sizeof(blocked),"%s/desktop-state.tmp",getenv("HOME"))<(int)sizeof(blocked));
 assert(!mkdir(blocked,0700));assert(!ob_save(&q));assert(!rmdir(blocked));
 assert(ob_save(&q)&&fs_prefs_read(raw,sizeof raw));
 assert(show_brand==0&&desktop_style==DESKTOP_FACTORY&&high_contrast&&pointer_size==1);
 assert(raw[31]==0); /* existing 32-byte preferences ABI */
 puts("PASS OOBE all ten pages, no preference receipt before explicit save, input, high contrast, save failure and retry on isolated profile.");
 return 0;
}
