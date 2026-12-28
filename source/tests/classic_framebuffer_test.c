#define _POSIX_C_SOURCE 200809L
/* Real installed Linux painter, persistence, controls and 1080p scaler.
 * No X server, VM boot or third-party app runtime exercised. */
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>
#include "../kernel/gui.c"
#include "../linux/installed/classic_xsettings.h"
extern void classic_test_display(void);
extern void classic_test_capture(const char *);
static void draw_now(void) {
    ticks+=35;
    /* Same production picture decoder; the host fixture has no event loop. */
    int slot=appearance_slot(desktop_style);
    if(slot>=0 && local_slot!=slot){
        local_slot=slot;local_picture_ready=platform_appearance_picture_load(slot,local_wallpaper);
    }
    for(int n=0;n<8;n++){ticks+=12;platform_appearance_preview_tick(!high_contrast);}
    render();
}
static void click_pref(PrefAction a,int value) {
    for(int i=0;i<pref_count;i++) if(pref_targets[i].action==a && pref_targets[i].value==value){
        PrefTarget t=pref_targets[i];
        mx=t.x+t.w/2;my=t.y+t.h/2;left_click();release_title_control();
        mx=W-16;my=H/2;draw_now();return;
    }
    assert(!"No rendered hit target");
}
static void page(int tab) { open_settings(tab);draw_now(); }
static void appearance(int n) {page(SETTINGS_PERSONAL);click_pref(PREF_PERSONAL_PAGE,n);}
static void frame_test_button(int id,int which,int finish) {
    Window *w=&windows[id];WindowBar b=window_bar(id);
    mx=w->x+window_control_x(w,b,which)+b.button/2;my=w->y+b.top+b.button/2;
    left_click();assert(pressed_title_window==id && pressed_title_control==which);
    if (!finish)mx=w->x+5;
    release_title_control();draw_now();
}
static void normal_palette(void){
    assert(classic_windows && platform_classic_read() && !platform_classic_save(0));
    assert(classic_ui() && panel==MAY_CLASSIC_PANEL && bg==MAY_CLASSIC_BACKGROUND);
    assert(selected_fill==MAY_CLASSIC_SELECTION && selection_ink()==MAY_CLASSIC_ON_SELECTION);
    assert(desktop_caption_has_contrast(selected_fill,selection_ink()));
    assert(desktop_caption_has_contrast(panel,ink));
}
static void contrast_palette(void){
    assert(high_contrast&&classic_ui()&&classic_windows);
    assert(panel==0x000000&&bg==panel&&ink==0xffffff&&accent==0xffff00);
    assert(selected_fill==ink&&selection_ink()==0x000000);
}
int main(int argc,char **argv) {
    assert(argc==3);classic_test_display();fs_init();may_vfs_init();preferences_load();locale_load();clock_load();
    assert(disk_ready);
    if(argv[1][0]=='s'){
        assert(appearance_theme==0 && desktop_style==DESKTOP_FACTORY && !high_contrast);
        appearance(0);normal_palette();
        const unsigned old_pixels=pixels[30*W+30];
        u8 before[32],after[32];
        assert(preferences_save()&&fs_prefs_read(before,sizeof before));
        for(int i=0;i<8;i++){
            appearance(0);click_pref(PREF_THEME_APPLY,i);normal_palette();
            assert(appearance_theme==i && desktop_style==(i?DESKTOP_ANIME_FIRST+i-1:DESKTOP_FACTORY));
            assert(preferences_save()&&fs_prefs_read(after,sizeof after));
            u32 a[8],b[8];memcpy(a,before,sizeof a);memcpy(b,after,sizeof b);
            assert(a[0]==b[0]&&a[1]==b[1]&&a[2]==b[2]&&a[4]==b[4]&&a[5]==b[5]);
            assert((a[6]&0xffffff)==(b[6]&0xffffff));
            assert(pixels[30*W+30]==old_pixels);
        }
        page(SETTINGS_ABOUT);normal_palette();
        WindowBar bar=window_bar(1);assert(bar.height==17);
        unsigned left=pixels[(windows[1].y+3)*W+windows[1].x+20];
        unsigned light=pixels[(windows[1].y+3)*W+windows[1].x+windows[1].w/2+150];
        assert(((left>>16)&255)<((light>>16)&255));
        if(local_picture_ready)classic_test_capture("miku-about.ppm");
        appearance(0);click_pref(PREF_THEME_APPLY,0);page(SETTINGS_ABOUT);
        classic_test_capture("about.ppm");
        appearance(0);classic_test_capture(argv[2]);
        appearance(3);classic_test_capture("interface.ppm");
        /* There is no off command in the Interface page. High contrast is its own preset. */
        appearance(2);click_pref(PREF_CONTRAST,0);contrast_palette();
        classic_test_capture("contrast.ppm");click_pref(PREF_CONTRAST,0);normal_palette();
        frame_test_button(1,1,1);assert(windows[1].max);frame_test_button(1,1,1);assert(!windows[1].max);
        frame_test_button(1,2,0);assert(windows[1].open);
        mx=windows[1].x+90;my=windows[1].y+6;left_click();assert(drag==1);drag=-1;
        frame_test_button(1,0,1);assert(windows[1].min);raise_window(1);assert(!windows[1].min);
        frame_test_button(1,2,1);assert(!windows[1].open);
        launch_app(APP_EDITOR);draw_now();classic_test_capture("notes.ppm");close_window(3);
        launch_app(APP_TERMINAL);draw_now();classic_test_capture("terminal.ppm");close_window(2);
        launch_app(APP_CALCULATOR);draw_now();classic_test_capture("calculator.ppm");close_window(CALCULATOR_WINDOW);
        launch_app(APP_TASK);draw_now();classic_test_capture("task.ppm");close_window(TASK_WINDOW);
        toggle_launcher();draw_now();classic_test_capture("launcher.ppm");toggle_launcher();
        top_panel=3;draw_now();classic_test_capture("status.ppm");top_panel=0;
        active_menu=MENU_MAYOS;draw_now();classic_test_capture("menu.ppm");active_menu=-1;
        appearance(0);click_pref(PREF_THEME_APPLY,7);classic_test_capture("miku-themes.ppm");
        close_window(1);launch_app(APP_CALCULATOR);draw_now();
        if(local_picture_ready){assert(pixels[65*W+40]==local_wallpaper[65*W+40]);classic_test_capture("miku-calculator.ppm");}
        assert(preferences_save());
        puts("PASS all eight real theme controls, only wallpaper/theme storage changed; classic palette and caption independent of wallpaper; live controls for high contrast, title minimize/maximize/cancel/close and classic app painters.");
    } else if(argv[1][0]=='a'){
        assert(appearance_theme==7 && classic_ui() && !high_contrast);palette();normal_palette();
        /* Previous user's nondefault 32-byte preference values (no modern action survives). */
        legacy_dark_preference=1;accent_choice=6;pointer_size=2;show_brand=0;high_contrast=1;
        assert(preferences_save());
        puts("PASS persist previous-version accessibility, legacy accent and pointer fixture.");
    } else if(argv[1][0]=='r'){
        assert(appearance_theme==7&&desktop_style==DESKTOP_ANIME_LAST&&high_contrast&&pointer_size==2&&!show_brand&&accent_choice==6);
        appearance(2);contrast_palette();
        preferences_reset();draw_now();contrast_palette();
        assert(appearance_theme==0 && desktop_style==DESKTOP_FACTORY && pointer_size==2);
        puts("PASS restart and restore preserve Classic and accessibility, never default to a hybrid.");
    } else {
        appearance(0);contrast_palette();
        puts("PASS third process after reset retains the classic high-contrast variant.");
    }
    return 0;
}
