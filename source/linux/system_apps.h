/* Shared by the installed desktop and Files. Staged X11 tests can use a private prefix. */
#ifndef MAYOS_SYSTEM_APPS_H
#define MAYOS_SYSTEM_APPS_H

#ifndef MAYOS_FILES_PATH
#define MAYOS_FILES_PATH "/usr/bin/mayos-files"
#endif
#ifndef MAYOS_SYSTEM_APP_DIR
#define MAYOS_SYSTEM_APP_DIR "/usr/lib/mayos/apps"
#endif
#define MAYOS_PDF_PATH MAYOS_SYSTEM_APP_DIR "/mayos_pdf.py"
#define MAYOS_CLOCK_PATH MAYOS_SYSTEM_APP_DIR "/mayos_clock.py"
#define MAYOS_PAINT_PATH MAYOS_SYSTEM_APP_DIR "/mayos_paint.py"
#define MAYOS_PLAYER_PATH MAYOS_SYSTEM_APP_DIR "/mayos_player.py"
#define MAYOS_DEVICES_PATH MAYOS_SYSTEM_APP_DIR "/mayos_devices.py"
#define MAYOS_PORTABLE_PATH MAYOS_SYSTEM_APP_DIR "/mayos_portable.py"

#endif
