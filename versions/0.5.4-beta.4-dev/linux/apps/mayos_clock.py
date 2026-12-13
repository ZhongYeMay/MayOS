#!/usr/bin/python3
"""MayOS wall clock, local alarms, timer and stopwatch."""
from datetime import datetime, timedelta
import math
import time
from tkinter import StringVar, ttk

from mayos_ui import ACCENT, AppMenu, compact, setup


class Clock:
    def __init__(self, root):
        self.root = root
        self.timer_end = None
        self.timer_left = 0.0
        self.watch_start = None
        self.watch_elapsed = 0.0
        self.alarm_at = None

        body = ttk.Frame(root, padding=compact(24))
        body.pack(fill="both", expand=True)
        ttk.Label(body, text="Local time", style="Title.TLabel").pack(anchor="w")
        self.wall = ttk.Label(body, style="Time.TLabel")
        self.wall.pack(anchor="w", pady=(10, 0))
        self.date = ttk.Label(body, style="Muted.TLabel")
        self.date.pack(anchor="w", pady=(0, compact(18)))
        tabs = ttk.Notebook(body)
        tabs.pack(fill="both", expand=True)
        timer = self.tab(tabs, "Timer")
        self.timer_display = ttk.Label(timer, style="Time.TLabel")
        self.timer_display.pack(anchor="w")
        self.duration = self.field(timer, "Minutes:seconds", "05:00")
        self.timer_button = self.actions(timer, "Start", self.toggle_timer, self.reset_timer)
        watch = self.tab(tabs, "Stopwatch")
        self.watch_display = ttk.Label(watch, style="Time.TLabel")
        self.watch_display.pack(anchor="w", pady=(0, compact(15)))
        self.watch_button = self.actions(watch, "Start", self.toggle_watch, self.reset_watch)
        alarm = self.tab(tabs, "Alarm")
        self.alarm_input = self.field(alarm, "Local time (24-hour)", "07:00")
        self.actions(alarm, "Set alarm", self.set_alarm, self.clear_alarm, reset_label="Clear")
        self.alarm_display = ttk.Label(alarm, text="No alarm set", style="Muted.TLabel")
        self.alarm_display.pack(anchor="w", pady=(12, 0))
        self.status = StringVar(value="Alarms ring while Clock is open.")
        self.menu = AppMenu(root, TIMER=lambda: tabs.select(timer),
                            STOPWATCH=lambda: tabs.select(watch), ALARM=lambda: tabs.select(alarm))
        ttk.Label(body, textvariable=self.status, foreground=ACCENT).pack(anchor="w", pady=(compact(13), 0))
        self.tick()
        root.bind("<Destroy>", self.stop_ticking, add="+")

    def stop_ticking(self, event):
        if event.widget is self.root:
            self.root.after_cancel(self.scheduled_tick)

    @staticmethod
    def tab(tabs, name):
        frame = ttk.Frame(tabs, padding=(compact(12), compact(10)))
        tabs.add(frame, text=name)
        return frame

    @staticmethod
    def field(parent, label, sample):
        row = ttk.Frame(parent)
        row.pack(anchor="w", pady=(8, 10))
        ttk.Label(row, text=label).pack(side="left", padx=(0, 12))
        value = StringVar(value=sample)
        ttk.Entry(row, width=9, textvariable=value).pack(side="left")
        return value

    @staticmethod
    def actions(parent, start, callback, reset, reset_label="Reset"):
        row = ttk.Frame(parent)
        row.pack(anchor="w")
        button = ttk.Button(row, text=start, command=callback)
        button.pack(side="left", padx=(0, 8))
        ttk.Button(row, text=reset_label, command=reset).pack(side="left")
        return button

    def toggle_timer(self):
        if self.timer_end is not None:
            self.timer_left = max(0, self.timer_end - time.monotonic())
            self.timer_end = None
            self.timer_button.configure(text="Resume")
            return
        if not self.timer_left:
            try:
                minutes, seconds = map(int, self.duration.get().split(":"))
                if not 0 <= minutes <= 999 or not 0 <= seconds <= 59 or not (minutes or seconds):
                    raise ValueError
            except ValueError:
                self.status.set("Enter a duration such as 05:00.")
                return
            self.timer_left = 60 * minutes + seconds
        self.timer_end = time.monotonic() + self.timer_left
        self.timer_button.configure(text="Pause")
        self.status.set("Timer running")

    def reset_timer(self):
        self.timer_left, self.timer_end = 0, None
        self.timer_button.configure(text="Start")
        self.status.set("Timer reset")

    def toggle_watch(self):
        now = time.monotonic()
        if self.watch_start is None:
            self.watch_start = now
            self.watch_button.configure(text="Pause")
        else:
            self.watch_elapsed += now - self.watch_start
            self.watch_start = None
            self.watch_button.configure(text="Resume")

    def reset_watch(self):
        self.watch_start, self.watch_elapsed = None, 0
        self.watch_button.configure(text="Start")

    def set_alarm(self):
        try:
            selected = datetime.strptime(self.alarm_input.get(), "%H:%M").time()
        except ValueError:
            self.status.set("Enter a local time such as 07:00.")
            return
        now = datetime.now()
        target = datetime.combine(now.date(), selected)
        if target <= now:
            target += timedelta(days=1)
        self.alarm_at = target.timestamp()
        self.alarm_display.configure(text=target.strftime("Next alarm • %a %H:%M"))
        self.status.set("Keep Clock open to hear the alarm.")

    def clear_alarm(self):
        self.alarm_at = None
        self.alarm_display.configure(text="No alarm set")
        self.status.set("Alarm cleared")

    def ring(self, message):
        self.status.set(message)
        self.root.bell()
        self.root.deiconify()
        self.root.lift()

    def tick(self):
        now = datetime.now()
        self.wall.configure(text=now.strftime("%H:%M:%S"))
        self.date.configure(text=now.strftime("%A, %d %B %Y"))
        monotonic = time.monotonic()
        remaining = self.timer_left if self.timer_end is None else max(0, self.timer_end - monotonic)
        if self.timer_end is not None and not remaining:
            self.reset_timer()
            self.ring("Timer finished")
        minutes, seconds = divmod(math.ceil(remaining), 60)
        self.timer_display.configure(text=f"{minutes:02d}:{seconds:02d}")
        elapsed = self.watch_elapsed
        if self.watch_start is not None:
            elapsed += monotonic - self.watch_start
        minutes, seconds = divmod(int(elapsed), 60)
        self.watch_display.configure(text=f"{minutes:02d}:{seconds:02d}.{int(elapsed * 10) % 10}")
        if self.alarm_at is not None and time.time() >= self.alarm_at:
            self.clear_alarm()
            self.ring("Alarm ringing")
        self.scheduled_tick = self.root.after(100, self.tick)


if __name__ == "__main__":
    window = setup("MayOS Clock", "520x435", (470, 420))
    Clock(window)
    window.mainloop()
