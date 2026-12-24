/* Deterministic calendar, 12-hour, fixed-offset and DST tests.  No fake
 * production time source; timestamp fixtures are passed to the formatter. */
#define _POSIX_C_SOURCE 200809L
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include "../linux/desktop_clock.h"
static const char *const weekdays[]={"Sun","Mon","Tue","Wed","Thu","Fri","Sat"};

static void expect(time_t now, int offset, int twelve,
                   const char *date, const char *watch, const char *zone) {
    clock_prefs=(ClockPrefs){offset,twelve};
    clock_face(&desktop_time,clock_prefs,now,weekdays);
    assert(!strcmp(desktop_time.date,date));
    assert(!strcmp(desktop_time.watch,watch));
    assert(!strcmp(desktop_time.zone,zone));
    assert(strlen(desktop_time.bar)<=17);
}
int main(void) {
    /* Unix epoch is Thursday; check both sides of midnight and the noon boundary. */
    expect(0,0,1,"1970-01-01  Thu","12:00:00 AM","UTC+00:00");
    expect(43200,0,1,"1970-01-01  Thu","12:00:00 PM","UTC+00:00");
    expect(86399,0,1,"1970-01-01  Thu","11:59:59 PM","UTC+00:00");
    expect(0,-210,0,"1969-12-31  Wed","20:30:00","UTC-03:30");
    expect(0,345,0,"1970-01-01  Thu","05:45:00","UTC+05:45");
    expect(1709164800,480,0,"2024-02-29  Thu","08:00:00","UTC+08:00");
    expect(1709164800+15*3600,540,0,"2024-03-01  Fri","00:00:00","UTC+09:00");
    expect(0,CLOCK_MIN,0,"1969-12-31  Wed","12:00:00","UTC-12:00");
    expect(0,CLOCK_MAX,0,"1970-01-01  Thu","14:00:00","UTC+14:00");
    assert(setenv("TZ","EST5EDT,M3.2.0/2,M11.1.0/2",1)==0);
    tzset();
    expect(1710053999,CLOCK_SYSTEM,0,"2024-03-10  Sun","01:59:59","UTC-05:00");
    expect(1710054000,CLOCK_SYSTEM,0,"2024-03-10  Sun","03:00:00","UTC-04:00");
    expect(1710054000,0,0,"2024-03-10  Sun","07:00:00","UTC+00:00");
    expect(-1,CLOCK_SYSTEM,0,"--","--:--:--","--");
    puts("PASS clock calendar, AM/PM, UTC offset range, DST and missing time");
    return 0;
}
