#include "calculator.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void calc_format(double value, char result[CALC_DISPLAY]) {
    if (value == 0) value = 0; /* Normalize negative zero. */
    snprintf(result, CALC_DISPLAY, "%.12g", value);
}

void calc_reset_entry(Calculator *calc) {
    strcpy(calc->display, "0");
    calc->left = calc->last_right = 0;
    calc->pending = calc->last_op = calc->replace = calc->error = 0;
}

void calc_recall(Calculator *calc, unsigned index) {
    if (index >= calc->history_count) return;
    calc_reset_entry(calc);
    strcpy(calc->display, calc->history[index].result);
    calc->replace = 1;
}

static void enter(Calculator *calc, int key) {
    if (calc->replace || strchr(calc->display, 'e')) {
        if (!calc->pending) calc->last_op = 0;
        strcpy(calc->display, "0");
        calc->replace = 0;
    }
    size_t length = strlen(calc->display);
    if (key == '.') {
        if (strchr(calc->display, '.') || strchr(calc->display, 'e')) return;
    } else if (strcmp(calc->display, "0") == 0) {
        length = 0;
    }
    if (length >= 15) return;
    calc->display[length] = (char)key;
    calc->display[length + 1] = 0;
}

static void add_history(Calculator *calc, double left, int op, double right) {
    char a[CALC_DISPLAY], b[CALC_DISPLAY];
    calc_format(left, a);
    calc_format(right, b);
    memmove(calc->history + 1, calc->history, (CALC_HISTORY - 1) * sizeof(*calc->history));
    snprintf(calc->history[0].expression, sizeof(calc->history[0].expression), "%s %c %s", a, op, b);
    strcpy(calc->history[0].result, calc->display);
    if (calc->history_count < CALC_HISTORY) calc->history_count++;
}

static void evaluate(Calculator *calc, double left, int op, double right) {
    double result;
    switch (op) {
    case '+': result = left + right; break;
    case '-': result = left - right; break;
    case '*': result = left * right; break;
    case '/': result = right == 0 ? INFINITY : left / right; break;
    default: return;
    }
    if (!isfinite(result)) {
        calc->error = op == '/' && right == 0 ? 1 : 2;
        calc->pending = calc->last_op = 0;
        return;
    }
    calc_format(result, calc->display);
    add_history(calc, left, op, right);
    calc->last_op = op;
    calc->last_right = right;
    calc->replace = 1;
}

void calc_key(Calculator *calc, int key) {
    int digit = key >= '0' && key <= '9';
    if (key == 'c' || key == 'C') {
        calc_reset_entry(calc);
        return;
    }
    if (calc->error) {
        if (!digit && key != '.') return;
        calc_reset_entry(calc);
    }
    if (digit || key == '.') {
        enter(calc, key);
        return;
    }
    double value = strtod(calc->display, NULL);
    if (key == '\b') {
        if (calc->replace) return;
        size_t length = strlen(calc->display);
        if (length <= 1 || strchr(calc->display, 'e') ||
            (length == 2 && calc->display[0] == '-')) strcpy(calc->display, "0");
        else calc->display[length - 1] = 0;
    } else if (key == CALC_SIGN || key == '%') {
        if (key == '%') {
            value /= 100;
            if (calc->pending == '+' || calc->pending == '-') value *= calc->left;
        } else value = -value;
        if (!isfinite(value)) {
            calc->error = 2;
            return;
        }
        calc_format(value, calc->display);
        calc->replace = 0;
    } else if (key == '=' || key == '\n') {
        if (calc->pending) {
            evaluate(calc, calc->left, calc->pending, value);
            calc->pending = 0;
        } else if (calc->replace && calc->last_op) {
            evaluate(calc, value, calc->last_op, calc->last_right);
        }
    } else if (key == '+' || key == '-' || key == '*' || key == '/') {
        if (calc->pending && !calc->replace)
            evaluate(calc, calc->left, calc->pending, value);
        if (calc->error) return;
        calc->left = strtod(calc->display, NULL);
        calc->pending = key;
        calc->replace = 1;
    }
}
