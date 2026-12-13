#pragma once

/* Installed desktop only. The two ends exchange fixed, argument-free
 * WM_PROTOCOLS atoms. Never turn a menu item into a program or keystroke. */
#define MAY_MENU_COMMANDS(X) \
    X(OPEN) X(SAVE_AS) X(UNDO) X(RESIZE) X(COLOR) \
    X(NEW_FOLDER) X(SEARCH) X(LOCATION) X(HIDDEN) X(REFRESH) \
    X(PREVIOUS) X(NEXT) X(ZOOM_IN) X(ZOOM_OUT) X(FIT) X(ROTATE) \
    X(TIMER) X(STOPWATCH) X(ALARM) \
    X(PLAY_PAUSE) X(BACK_10) X(FORWARD_10) X(SUBTITLES) \
    X(SOURCE) X(DESTINATION)

enum MenuCommand {
#define MAY_MENU_ID(name) MAY_CMD_##name,
    MAY_MENU_COMMANDS(MAY_MENU_ID)
#undef MAY_MENU_ID
    MAY_CMD_COUNT,
    MAY_CMD_MINIMIZE, MAY_CMD_MAXIMIZE, MAY_CMD_FULLSCREEN, MAY_CMD_CLOSE
};
#define MAY_BIT(id) (1u << (id))
_Static_assert(MAY_CMD_CLOSE < 32, "Increase the menu capability bitset");
