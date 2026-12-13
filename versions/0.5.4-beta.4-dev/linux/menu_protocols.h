#pragma once
#include "../kernel/app_menu.h"

static Atom menu_protocols, menu_delete, menu_atoms[MAY_CMD_COUNT];

static void menu_protocols_init(Display *display) {
#define MAY_MENU_NAME(name) "_MAYOS_MENU_" #name,
    char *names[] = { MAY_MENU_COMMANDS(MAY_MENU_NAME) };
#undef MAY_MENU_NAME
    XInternAtoms(display, names, MAY_CMD_COUNT, False, menu_atoms);
    menu_protocols = XInternAtom(display, "WM_PROTOCOLS", False);
    menu_delete = XInternAtom(display, "WM_DELETE_WINDOW", False);
}

static inline int menu_command(Atom atom) {
    if (atom == menu_delete) return MAY_CMD_CLOSE;
    for (int i = 0; i < MAY_CMD_COUNT; i++)
        if (atom == menu_atoms[i]) return i;
    return -1;
}
