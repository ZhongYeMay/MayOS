#ifndef MAYOS_CALCULATOR_H
#define MAYOS_CALCULATOR_H

enum { CALC_DISPLAY = 32, CALC_HISTORY = 5 };

typedef struct {
    char expression[3 * CALC_DISPLAY];
    char result[CALC_DISPLAY];
} CalcHistory;

typedef struct {
    char display[CALC_DISPLAY];
    double left, last_right;
    int pending, last_op, replace, error;
    CalcHistory history[CALC_HISTORY];
    unsigned history_count;
} Calculator;

enum { CALC_SIGN = 0x4000 };

void calc_key(Calculator *calc, int key);
void calc_reset_entry(Calculator *calc);
void calc_recall(Calculator *calc, unsigned index);
void calc_format(double value, char result[CALC_DISPLAY]);

#endif
