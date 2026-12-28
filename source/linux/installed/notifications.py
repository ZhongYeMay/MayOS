#!/usr/bin/python3 -I
"""MayOS X11 user-session notifications. No privileges, shell or network."""
import collections
import dataclasses
import io
import json
import math
import os
import re
import secrets
import stat
import struct
import subprocess
import sys
import time
import unicodedata
import wave
from gi.repository import Gio, GLib

BUS = 'org.freedesktop.Notifications'
CENTER = 'org.mayos.NotificationCenter'
PATH = '/org/freedesktop/Notifications'
LIMIT, PER_APP, HISTORY, VISIBLE = 48, 12, 80, 3
MAX_MESSAGE = 1024 * 1024
XML = """<node>
<interface name="org.freedesktop.Notifications">
 <method name="GetCapabilities"><arg direction="out" type="as"/></method>
 <method name="Notify"><arg direction="in" type="s"/><arg direction="in" type="u"/>
  <arg direction="in" type="s"/><arg direction="in" type="s"/><arg direction="in" type="s"/>
  <arg direction="in" type="as"/><arg direction="in" type="a{sv}"/><arg direction="in" type="i"/>
  <arg direction="out" type="u"/></method>
 <method name="CloseNotification"><arg direction="in" type="u"/></method>
 <method name="GetServerInformation"><arg direction="out" type="s"/><arg direction="out" type="s"/><arg direction="out" type="s"/><arg direction="out" type="s"/></method>
 <signal name="NotificationClosed"><arg type="u"/><arg type="u"/></signal>
 <signal name="ActionInvoked"><arg type="u"/><arg type="s"/></signal>
</interface>
<interface name="org.mayos.NotificationCenter">
 <method name="Show"/><method name="Ping"/>
</interface></node>"""
NODE = Gio.DBusNodeInfo.new_for_xml(XML)
def plain(s, n, lines=1):
    # Gtk.Label is always fed plain UTF-8, never markup. Remove bidi control
    # characters / terminal escapes and bound work BEFORE Unicode processing.
    out = []
    for line in s[:n * 4].splitlines()[:lines]:
        line = ''.join(c if c == '\t' or not unicodedata.category(c).startswith('C') else ' ' for c in line)
        out.append(' '.join(line.split()))
    return '\n'.join(out).strip()[:n]

RULE_LIMIT = 32
RULE_BYTES = 16384
RULE_MODES = ('normal', 'silent', 'center')
DESKTOP_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}', re.ASCII)

def source_key(app, desktop):
    """Untrusted, advisory grouping only. Never a file path or sender authority."""
    if isinstance(desktop, str) and DESKTOP_ID.fullmatch(desktop):
        return 'desktop:' + desktop
    if (isinstance(app, str) and 0 < len(app) <= 72 and app == plain(app, 72)
            and not any(unicodedata.category(c).startswith('C') for c in app)):
        return 'name:' + app
    return ''

def validate_rules(rules):
    if type(rules) is not dict or len(rules) > RULE_LIMIT:
        raise ValueError('Invalid rule count')
    for key, mode in rules.items():
        kind, _, value = key.partition(':') if type(key) is str else ('','','')
        check = source_key('', value) if kind == 'desktop' else source_key(value, '')
        if not check or check != key or mode not in ('silent', 'center'):
            raise ValueError('Invalid notification preference')

@dataclasses.dataclass
class Note:
    id: int
    owner: str
    app: str
    title: str
    body: str
    actions: tuple
    urgency: int
    resident: bool
    transient: bool
    quiet: bool
    timeout: int
    stamp: float
    source: str = ''
    seen: bool = False
    desired: bool = True
    visible: bool = False
    deadline: float | None = None
    revision: int = 1
    sound_done: bool = False

class Hub:
    """No GTK, IO or privileged operations here; clocks use monotonic seconds."""
    def __init__(self, clock=time.monotonic, wall=time.time):
        self.clock, self.wall = clock, wall
        self.active, self.history = collections.OrderedDict(), collections.OrderedDict()
        self.next_id = 1
        self.dnd, self.sound_enabled = False, True
        self.app_rules = {}
        self.rules_unreadable = False
        self.signal = lambda *args: None
        self.capacity = VISIBLE
        self.chime = lambda: None
        self.changed = lambda: None
        self.last_sound = -float('inf')

    def _alloc(self):
        while self.next_id in self.active or self.next_id in self.history:
            self.next_id = self.next_id % 0xffffffff + 1
        i = self.next_id
        self.next_id = i % 0xffffffff + 1
        return i

    def _close(self, i, reason):
        n = self.active.pop(i)
        n.visible = False
        if reason == 2: n.seen = True
        n.revision += 1
        self.signal(n.owner, 'NotificationClosed', '(uu)', (i, reason))

    def _schedule(self, n, now):
        ms = n.timeout
        if n.urgency == 2:
            ms = 0
        elif ms == -1:
            ms = 6000
        n.deadline = now + ms / 1000 if ms else None

    def refresh(self, force=True):
        updated = False
        now = self.clock()
        for i, n in list(self.active.items()):
            if n.deadline is not None and now >= n.deadline:
                self._close(i, 1)
                updated = True
        visible = [n for n in self.active.values() if n.visible]
        for n in visible[self.capacity:]:
            n.visible, n.deadline = False, None
            updated = True
        slots = max(0, self.capacity - min(len(visible), self.capacity))
        for n in self.active.values():
            if not self.dnd and n.desired and not n.visible and slots > 0:
                n.visible = True
                slots -= 1
                updated = True
                self._schedule(n, now)
            if n.visible and not n.sound_done:
                n.sound_done = True
                if (self.sound_enabled and not n.quiet and self.app_rules.get(n.source) != 'silent'
                        and now - self.last_sound >= 1.5):
                    self.last_sound = now
                    self.chime()
        if force or updated:
            self.changed()

    def post(self, owner, app, replaces, title, body, actions, hints, timeout):
        if timeout < -1:
            raise ValueError('Invalid expiration')
        old = self.active.get(replaces)
        if replaces and (not old or old.owner != owner):
            raise KeyError('Stale or foreign replacement')
        if not old:
            theirs = [i for i, n in self.active.items() if n.owner == owner]
            if len(theirs) >= PER_APP:
                self._close(theirs[0], 4)
            if len(self.active) >= LIMIT:
                self._close(next(iter(self.active)), 4)
        i = old.id if old else self._alloc()
        pairs = []
        for k, v in zip(actions[:16:2], actions[1:16:2]):
            # Action keys are opaque, not commands or filenames. Do not
            # sanitize into a different key: emit *exactly* the accepted key.
            if not k or len(k) > 128 or any(unicodedata.category(c).startswith('C') for c in k):
                continue
            if any(key == k for key, _ in pairs):
                continue
            pairs.append((k, plain(v, 48)))
        n = Note(i, owner, plain(app, 72) or 'Application', plain(title, 160),
                 plain(body, 768, 5), tuple(pairs), hints.get('urgency', 1),
                 hints.get('resident', False), hints.get('transient', False),
                 hints.get('suppress-sound', False), timeout, self.wall())
        # A replacement cannot reclassify the original notice, or unhide a
        # quiet backlog simply because the preference has since changed.
        n.source = old.source if old else source_key(app, hints.get('desktop-entry'))
        n.desired = not self.dnd and self.app_rules.get(n.source) != 'center' and (not old or old.desired)
        if old:
            n.revision = old.revision + 1
            n.visible = old.visible and n.desired
            # Progress updates replace in place without beeping repeatedly.
            n.sound_done = old.sound_done
        if not n.desired or n.visible:
            self._schedule(n, self.clock())
        self.active[i] = n
        self.history.pop(i, None)
        if not n.transient:
            self.history[i] = n
            if len(self.history) > HISTORY:
                self.history.popitem(last=False)
        self.refresh()
        return i

    def from_client(self, owner, i):
        n = self.active.get(i)
        if not n or n.owner != owner:
            raise KeyError('Unknown notification')
        self.history.pop(i, None)  # withdrawn contents disappear from the center
        self._close(i, 3)
        self.refresh()

    def dismiss(self, i):
        if i in self.active:
            self._close(i, 2)
            self.refresh()

    def invoke(self, i, key):
        n = self.active.get(i)
        if not n or not any(k == key for k, _ in n.actions):
            return False
        n.seen = True
        self.signal(n.owner, 'ActionInvoked', '(us)', (i, key))
        if not n.resident:
            self._close(i, 2)
        self.refresh()
        return True

    def set_dnd(self, on):
        self.dnd = bool(on)
        if on:
            for n in self.active.values():
                if n.desired and not n.visible:
                    self._schedule(n, self.clock())
                n.desired = n.visible = False
                n.sound_done = True
        self.refresh()  # disabling never replays an old burst

    def sources(self):
        # Snapshot current history/active senders, plus explicit saved rules.
        # No persistent catalogue of apps that merely sent a notification.
        found = {key: key.split(':', 1)[1] for key in self.app_rules}
        for n in (*self.history.values(), *self.active.values()):
            if n.source:
                found[n.source] = n.source[5:] if n.source.startswith('name:') else n.app
        return sorted(found.items(), key=lambda p: (p[1].casefold(), p[0]))

    def use_rules(self, rules):
        validate_rules(rules)
        self.app_rules = dict(rules)
        self.rules_unreadable = False
        for n in self.active.values():
            if self.app_rules.get(n.source) == 'center' and n.desired:
                if not n.visible:
                    self._schedule(n, self.clock())
                n.desired = n.visible = False
                n.sound_done = True
        self.refresh()

    def read_all(self):
        for n in self.history.values():
            n.seen = True
        self.changed()

    def clear(self):
        for i in list(self.active):
            self._close(i, 2)
        self.history.clear()
        self.refresh()

# Only these diagnostic tokens can leave this process. Never log user text,
# sender identity, PID, address, title, credential, exception text or coordinates.
_NOTICE_STATES = {
    'show-client': frozenset(('sent','ok','timed-out','no-owner','no-reply','disconnected','denied','bus-error','invalid-session','other-error')),
    'show-server': frozenset(('entered','returned','gtk-error','runtime-error','type-error','other-error')),
    'show-window': frozenset(('mapped','focused','unobscured','partial','obscured')),
    'daemon': frozenset(('started','bus-error','runtime-error','os-error','import-error','other-error')),
}
def center_record(role,state):
    if state not in _NOTICE_STATES.get(role,()):
        return
    try:
        print(f'MayOS: notification {role}: {state}',file=sys.stderr,flush=True)
    except OSError:
        pass  # logging is never a prerequisite for showing a user's window

# TEST ONLY: QA13 disposable-guest marker observation. This source must never
# be merged into, or published as, a production MayOS image.
import weakref
import select

_QA13_PREFIX = 'MayOS QA13 marker trace v1: '
_QA13_ENUMS = (
    ('ingress', ('seen','not-observed','ambiguous')),
    ('reply', ('returned','not-observed','unknown')),
    ('store', ('history','active-only','neither','unknown')),
    ('show-history', ('same','missing','changed','unknown')),
    ('row', ('exact-label','missing','changed','unknown')),
    ('viewport', ('inside','partial','outside','unmapped','unknown')),
)

def _qa13_call(observer, method, *args):
    """Only diagnostic side effects; an observer exception never alters the
    production handler's return value or interrupts its normal GUI/DBus work."""
    if observer is None:
        return None
    try:
        return getattr(observer,method)(*args)
    except Exception:
        try:
            observer.invalid()
        except Exception:
            pass
        return None

class _QA13Marker:
    """Only a single, exact, synthetic summary-only Notify in this guest.
    No other notifications are inspected, no client/row IDs, raw messages,
    label text, geometry, times, exceptions or user/account data are emitted."""
    def __init__(self, clock=time.monotonic, stream=None):
        self.clock, self.stream = clock, stream
        self.ingress, self.reply = 'not-observed', 'not-observed'
        self.store = self.show_history = 'unknown'
        self.ident = self.original = self.label = None
        self.started = self.first_at = self.first = None
        self.returned = self.rebuilt = self.done = False

    def invalid(self):
        if self.done:
            return
        self.ingress = 'ambiguous'
        self.reply = self.store = self.show_history = 'unknown'
        self.ident = self.original = self.label = None
        self.first = self.first_at = None
        self.rebuilt = False

    def begin(self):
        if self.done:
            return False
        if self.started is not None or self.ingress != 'not-observed':
            self.invalid()
            return False
        self.ingress = 'seen'
        return True

    def posted(self, hub, i):
        if self.ingress != 'seen' or self.ident is not None or self.done:
            self.invalid()
            return
        # Keep the exact own ID and weak object reference internally only.
        # Never enumerate history or read any other notification content.
        if type(i) is not int or not 0 < i <= 0xffffffff:
            self.invalid()
            return
        self.ident = i
        n = hub.history.get(i)
        if n is not None:
            self.store = 'history'
        else:
            n = hub.active.get(i)
            self.store = 'active-only' if n is not None else 'neither'
        if n is not None:
            if n.title != 'W2KQA' or n.body != '':
                self.invalid()
                return
            self.original = weakref.ref(n)

    def replied(self):
        if not self.done and self.ingress == 'seen' and self.ident is not None:
            self.reply = 'returned'

    def history_state(self,hub):
        if self.ingress != 'seen' or self.ident is None:
            return 'unknown'
        n=hub.history.get(self.ident)
        if n is None:
            return 'missing'
        if self.original is not None and self.original() is n and n.title=='W2KQA' and n.body=='':
            return 'same'
        return 'changed'

    def show(self,hub):
        if self.done:
            return
        if self.started is not None:
            self.invalid()
            return
        self.started = self.clock()
        self.show_history = self.history_state(hub)
        self.label = None
        self.rebuilt = False

    def show_returned(self):
        if self.started is not None and not self.done:
            self.returned = True

    def rebuild_start(self):
        if self.started is not None and not self.done:
            self.label = None
            self.rebuilt = False

    def row_label(self, note, widget):
        # Do not read text or identity of unrelated rows: pointer identity
        # with this one weak reference is the first and only comparison.
        if (self.started is not None and not self.done and
                self.original is not None and note is self.original()):
            if self.label is not None:
                self.invalid()
                return
            self.label = weakref.ref(widget)

    def rebuild_end(self):
        if self.started is not None and not self.done:
            self.rebuilt = True

    @staticmethod
    def viewport_state(view,label):
        """Allocation geometry only, not proof of paint, foreground or OCR."""
        if not (label.get_realized() and label.get_mapped() and label.get_visible()):
            return 'unmapped'
        listing=view.listing
        if not (listing.get_realized() and listing.get_mapped() and label.is_ancestor(listing)):
            return 'unknown'
        viewport=listing.get_parent()
        if not isinstance(viewport,view.Gtk.Viewport) or viewport.get_child() is not listing:
            return 'unknown'
        if not (viewport.get_realized() and viewport.get_mapped()):
            return 'unmapped'
        # PyGObject's GTK3 binding reports success plus coordinates; any
        # unexpected return shape or invalid scroll allocation fails closed.
        pos=label.translate_coordinates(listing,0,0)
        if not isinstance(pos,tuple):
            return 'unknown'
        if len(pos)!=3 or pos[0] is not True or any(type(v) is not int for v in pos[1:]):
            return 'unknown'
        x,y=pos[1:]
        a=label.get_allocation()
        w,h=a.width,a.height
        if type(w) is not int or type(h) is not int or min(w,h)<=0:
            return 'unknown'
        listing_size=(listing.get_allocated_width(),listing.get_allocated_height())
        if any(type(v) is not int or not 0 < v <= 65536 for v in listing_size):
            return 'unknown'
        if not (0<=x<x+w<=listing_size[0] and 0<=y<y+h<=listing_size[1]):
            return 'unknown'
        win=viewport.get_view_window()
        if win is None:
            return 'unknown'
        window_size=(win.get_width(),win.get_height())
        axes=[]
        for adj,extent,actual in zip((viewport.get_hadjustment(),viewport.get_vadjustment()),listing_size,window_size):
            if adj is None or type(actual) is not int or actual<=0:
                return 'unknown'
            lower,upper,value,page=(adj.get_lower(),adj.get_upper(),adj.get_value(),adj.get_page_size())
            if not all(type(v) in (int,float) and math.isfinite(v) for v in (lower,upper,value,page)):
                return 'unknown'
            if not (lower==0 and 0<page<=upper<=65536 and 0<=value<=upper-page and
                    abs(upper-extent)<=1 and abs(page-actual)<=1):
                return 'unknown'
            axes.append((value,value+page))
        # Refuse ellipsized marker, stale, unallocated or out-of-bounds label.
        layout=label.get_layout()
        if layout is None or layout.is_ellipsized():
            return 'unknown'
        overlap=all(max(lo,p)<min(hi,p+s) for (lo,hi),p,s in zip(axes,(x,y),(w,h)))
        if not overlap:
            return 'outside'
        inside=all(lo<=p and p+s<=hi for (lo,hi),p,s in zip(axes,(x,y),(w,h)))
        return 'inside' if inside else 'partial'

    def sample(self,hub,view):
        if self.ingress != 'seen' or self.show_history != 'same':
            return ('unknown','unknown')
        if self.history_state(hub)!='same':
            return ('changed','unknown')
        if not self.rebuilt:
            return ('unknown','unknown')
        if self.label is None:
            return ('missing','unknown')
        widget=self.label()
        if widget is None:
            return ('unknown','unknown')
        if widget.get_text()!='W2KQA':
            return ('changed','unknown')
        return ('exact-label',self.viewport_state(view,widget))

    def emit(self,row,viewport):
        if self.done:
            return
        self.done=True  # no repeat if a partial write or flush fails
        values=(self.ingress,self.reply,self.store,self.show_history,row,viewport)
        if any(type(v) is not str or v not in vals for v,(_,vals) in zip(values,_QA13_ENUMS)):
            return
        text=_QA13_PREFIX+' '.join(k+'='+v for (k,_),v in zip(_QA13_ENUMS,values))+'\n'
        # Only this short, exact enum line can enter existing guest stderr.
        try:
            if self.stream is not None:
                self.stream.write(text);self.stream.flush()
            else:
                fd=sys.stderr.fileno()
                # Single best-effort ready write. Do not change shared fd
                # flags, retry or wait for diagnostic I/O readiness.
                if select.select([], [fd], [], 0)[1]:
                    os.write(fd,text.encode('ascii'))
        except Exception:
            pass
        self.ident=self.original=self.label=None

    def tick(self,hub,view):
        # Existing 200 ms native service tick, no timers/process/extra guest
        # query. Two samples separated by >=1 second, valid only in [1,5].
        if self.done or self.started is None or not self.returned:
            return
        now=self.clock();age=now-self.started
        if not math.isfinite(age) or age<0 or age>5:
            self.emit('unknown','unknown')
            return
        if age<1:
            return
        if self.first is None:
            self.first=self.sample(hub,view);self.first_at=now
            return
        if age<3 or now-self.first_at<1:
            return
        second=self.sample(hub,view)
        row=second[0] if self.first[0]==second[0] else 'unknown'
        viewport=second[1] if row=='exact-label' and self.first[1]==second[1] else 'unknown'
        self.emit(row,viewport)


class Server:
    def __init__(self, hub, show_center=lambda: None):
        self.hub, self.show_center, self.conn = hub, show_center, None
        self.hub.signal = self.emit
        self.qa13 = None

    def emit(self, owner, name, signature, values):
        if self.conn is not None:
            try:
                self.conn.emit_signal(owner, PATH, BUS, name, GLib.Variant(signature, values))
            except GLib.Error:
                pass  # a short-lived sender can already have gone away

    def call(self, conn, sender, path, iface, method, params, invocation):
        V = GLib.Variant
        qa_marker = qa_show = False
        def err(s, msg):
            invocation.return_dbus_error('org.freedesktop.DBus.Error.' + s, msg)
        if path != PATH or not sender or not sender.startswith(':'):
            return err('AccessDenied', 'Expected session bus peer')
        if params.get_size() > MAX_MESSAGE:
            return err('LimitsExceeded', 'Notification is too large')
        self.conn = conn
        t = params.get_type_string()
        if iface == BUS and method == 'GetCapabilities' and t == '()':
            out = V('(as)', (['body', 'actions'],))
        elif iface == BUS and method == 'GetServerInformation' and t == '()':
            out = V('(ssss)', ('MayOS Notifications', 'MayOS', '1.0', '1.3'))
        elif iface == BUS and method == 'Notify' and t == '(susssasa{sv}i)':
            get = params.get_child_value
            strings = lambda x: get(x).get_string()
            aa, hh = get(5), get(6)
            action_count = aa.n_children()
            actions = [aa.get_child_value(j).get_string() for j in range(min(16, action_count))]
            # Do not unpack image-data blobs, file paths, URLs or custom sounds.
            hints = {}
            for k, typ in [('urgency','y'), ('resident','b'), ('transient','b'), ('suppress-sound','b'), ('desktop-entry','s')]:
                v = hh.lookup_value(k, GLib.VariantType.new(typ))
                if v is not None:
                    hints[k] = v.unpack()
            try:
                app, replaces, title, body, timeout = strings(0), get(1).get_uint32(), strings(3), strings(4), get(7).get_int32()
                if self.qa13 is not None and app == "notify-send" and title == "W2KQA" and body == "" and replaces == 0 and action_count == 0 and timeout == -1:
                    qa_marker = _qa13_call(self.qa13,"begin") is True
                i = self.hub.post(sender,app,replaces,title,body,actions,hints,timeout)
            except (KeyError, ValueError):
                return err('InvalidArgs', 'Invalid notification ID or expiration')
            out = V('(u)', (i,))
            if qa_marker:_qa13_call(self.qa13,'posted',self.hub,i)
        elif iface == BUS and method == 'CloseNotification' and t == '(u)':
            try:
                self.hub.from_client(sender, params.unpack()[0])
            except KeyError:
                return err('InvalidArgs', 'Unknown notification')
            out = V('()', ())
        elif iface == CENTER and method in ('Ping', 'Show') and t == '()':
            if method == 'Show':
                center_record('show-server','entered')
                qa_show = self.qa13 is not None
                if qa_show:_qa13_call(self.qa13,'show',self.hub)
                try:
                    self.show_center()
                except Exception as exc:
                    kind=('gtk-error' if isinstance(exc,GLib.Error) else
                          'runtime-error' if isinstance(exc,RuntimeError) else
                          'type-error' if isinstance(exc,(TypeError,AttributeError)) else 'other-error')
                    center_record('show-server',kind)
                    return err('Failed','MayOS could not present the notification center')
                center_record('show-server','returned')
            out = V('()', ())
        else:
            return err('UnknownMethod', 'Unknown notification method/signature')
        invocation.return_value(out)
        if qa_marker:_qa13_call(self.qa13,'replied')
        if qa_show:_qa13_call(self.qa13,'show_returned')

    def register(self, conn):
        self.conn = conn
        # Register before RequestName so the first client never races export.
        ids = [conn.register_object(PATH, intf, self.call, None, None) for intf in NODE.interfaces]
        answer = conn.call_sync('org.freedesktop.DBus','/org/freedesktop/DBus',
                    'org.freedesktop.DBus','RequestName', GLib.Variant('(su)',(BUS,4)),
                    GLib.VariantType.new('(u)'),Gio.DBusCallFlags.NONE,1500,None).unpack()[0]
        if answer != 1:  # DO_NOT_QUEUE; never replace an existing daemon
            for i in ids: conn.unregister_object(i)
            raise RuntimeError('An existing notification provider owns the session bus name')

class PreferenceSyncUncertain(OSError):
    """The atomic rename succeeded; durable storage is not yet confirmed."""


class Preferences:
    """Two global switches and explicitly chosen source rules; never save notification history."""
    def __init__(self, config=None):
        root = config or GLib.get_user_config_dir()
        self.path = os.path.join(root, 'mayos-notifications')
        self.rules_sync_pending = False
    def directory(self, create):
        if create:
            os.makedirs(self.path, mode=0o700, exist_ok=True)
        fd = os.open(self.path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC)
        s = os.fstat(fd)
        if s.st_uid != os.getuid() or s.st_mode & 0o077:
            os.close(fd)
            raise OSError('Unsafe preference directory')
        return fd
    def _read(self, name, limit, *, synchronize=None):
        d = self.directory(False)
        try:
            f = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=d)
            with os.fdopen(f, 'rb') as stream:
                s = os.fstat(f)
                if (not stat.S_ISREG(s.st_mode) or s.st_uid != os.getuid()
                        or s.st_mode & 0o077 or s.st_size > limit or s.st_nlink != 1):
                    raise ValueError('Unsafe preference file')
                data = stream.read(limit + 1)
                if len(data) > limit:
                    raise ValueError('Preference file too large')
                value = json.loads(data)
                if synchronize is not None:
                    # Retry durability of the exact selected rule file, not a
                    # rewrite which might overwrite changes from another process.
                    validate_rules(value)
                    message = 'App settings changed; reopen the session'
                    if value != synchronize:
                        raise ValueError(message)
                    fingerprint = lambda st: (st.st_dev, st.st_ino, st.st_mode,
                                               st.st_uid, st.st_nlink, st.st_size,
                                               st.st_mtime_ns, st.st_ctime_ns)
                    if len(data) != s.st_size or fingerprint(s) != fingerprint(os.fstat(f)):
                        raise ValueError(message)
                    os.fsync(f)
                    os.fsync(d)
                    visible = self.directory(False)
                    try:
                        if (not os.path.samestat(os.fstat(d), os.fstat(visible))
                                or fingerprint(s) != fingerprint(os.fstat(f))
                                or fingerprint(s) != fingerprint(os.stat(name, dir_fd=visible,
                                                                        follow_symlinks=False))):
                            raise ValueError(message)
                    finally:
                        os.close(visible)
                return value
        finally:
            os.close(d)
    def load(self):
        try:
            o = self._read('controls.json', 128)
            if type(o) is dict and set(o) == {'dnd','sound'} and all(type(v) is bool for v in o.values()):
                return o['dnd'], o['sound']
        except (ValueError, OSError, RecursionError):
            pass
        return False, True
    def read_rules(self):
        try:
            rules = self._read('apps-v1.json', RULE_BYTES)
        except FileNotFoundError:
            return {}
        validate_rules(rules)
        return rules
    def save(self, dnd, sound):
        self._write('controls.json', {'dnd':bool(dnd), 'sound':bool(sound)})
    def save_rules(self, rules):
        validate_rules(rules)
        try:
            self._write('apps-v1.json', rules)
        except PreferenceSyncUncertain:
            self.rules_sync_pending = True
            raise
        self.rules_sync_pending = False
    def confirm_rules(self, expected):
        validate_rules(expected)
        self._read('apps-v1.json', RULE_BYTES, synchronize=expected)
        self.rules_sync_pending = False
    def _write(self, target, data):
        d = self.directory(True)
        name = '.controls-' + secrets.token_hex(8)
        made = False
        try:
            f = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_CLOEXEC, 0o600, dir_fd=d)
            made = True
            with os.fdopen(f, 'w', encoding='utf-8') as stream:
                json.dump(data, stream, ensure_ascii=False)
                stream.flush()
                os.fsync(f)
            os.replace(name, target, src_dir_fd=d, dst_dir_fd=d)
            made = False
            try:
                os.fsync(d)
            except OSError as exc:
                # The new file can already be visible. Do not report durable
                # success and never try to undo the committed rename.
                raise PreferenceSyncUncertain(exc.errno, 'Preference published; durability unconfirmed') from exc
        finally:
            if made:
                os.unlink(name, dir_fd=d)
            os.close(d)

def cue_bytes():
    # Original 70-ms damped UI tick; a single percussive event, not a melody.
    rate, samples = 16000, 1120
    pcm = bytearray()
    for i in range(samples):
        t = i / rate
        attack = min(1.0, i / 52)
        amp = attack * math.exp(-80*t) * min(1.0,(samples-i-1)/90)
        value = (math.sin(2*math.pi*810*t) + 0.23*math.sin(2*math.pi*1480*t))
        pcm.extend(struct.pack('<h', round(4600 * amp * value)))
    output = io.BytesIO()
    with wave.open(output, 'wb') as wav:
        wav.setparams((1,2,rate,0,'NONE','not compressed'))
        wav.writeframes(pcm)
    return output.getvalue()

def change_app_mode(hub, prefs, key, mode):
    # Called from an explicit local Apply action, never from a D-Bus method.
    if not key or mode not in RULE_MODES or key not in dict(hub.sources()):
        raise ValueError('Invalid source or mode')
    current = prefs.read_rules()
    if current != hub.app_rules:
        raise ValueError('App settings changed; reopen the session')
    updated = dict(current)
    if mode == 'normal':
        updated.pop(key, None)
    else:
        updated[key] = mode
    if updated != current:
        validate_rules(updated)
        try:
            prefs.save_rules(updated)
        except PreferenceSyncUncertain:
            # Reconcile only a validated, exact copy of this user's requested
            # change. A missing, invalid or externally changed file is not
            # authority for changing the in-memory policy.
            try:
                observed = prefs.read_rules()
            except (ValueError, OSError, RecursionError):
                pass
            else:
                if observed == updated:
                    hub.use_rules(observed)
            raise  # The existing Apply UI must still report uncertainty.
        hub.use_rules(updated)
    elif prefs.rules_sync_pending:
        # An explicit second Apply of the same setting must actually check
        # durability. No automatic retry, rollback, or config overwrite.
        prefs.confirm_rules(current)

class Sound:
    def __init__(self):
        self.data, self.child, self.started = cue_bytes(), None, 0
    def reap(self):
        if self.child is not None:
            if self.child.poll() is not None:
                self.child = None
            elif time.monotonic() - self.started > 2:
                try: self.child.kill()
                except ProcessLookupError: pass
    def play(self):
        self.reap()
        if self.child is not None:
            return
        try:
            # Fixed destination, arguments and bounded PCM smaller than PIPE_BUF.
            self.child = subprocess.Popen(['/usr/bin/aplay','-q','-t','wav','-'],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.started = time.monotonic()
            with self.child.stdin as sink:
                sink.write(self.data)
        except (OSError, BrokenPipeError):
            pass

def geometry(x, y, width, height):
    # X11 workareas do not always exclude the custom MayOS status strip.
    gap, top = 12, 48
    panel = max(100, min(362, width - 2*gap))
    return x + max(0,width-panel-gap), y + min(top,height//4), panel

def center_placement(x,y,width,height):
    # GDK workarea coordinates (including non-zero or negative monitor
    # origins), not the shell's internal 1280x720 coordinate system.
    # The custom status strip/Dock need not publish WM struts. Reserve
    # space for their edges on first open; never pin the window there.
    width,height=max(1,width),max(1,height)
    gap=min(12,width//12)
    top,bottom=min(48,height//8),min(80,height//6)
    usable=max(1,height-top-bottom)
    w,h=max(1,min(426,width-2*gap)),max(1,min(500,usable))
    return (x+(width-w)//2,y+top+(usable-h)//2,w,h)

def tr(zh, en):
    lang = os.environ.get('LC_ALL') or os.environ.get('LC_MESSAGES') or os.environ.get('LANG','C')
    return en if lang.lower().startswith('en') else zh

class DesktopView:
    def __init__(self, hub, preferences):
        import gi
        gi.require_version('Gtk','3.0')
        from gi.repository import Gtk, Gdk, Pango
        self.Gtk, self.Gdk, self.Pango = Gtk, Gdk, Pango
        ready, _ = Gtk.init_check(None)
        if not ready:
            raise RuntimeError('No graphical desktop')
        self.hub, self.prefs = hub, preferences
        self.display = Gdk.Display.get_default()
        self.pending, self.rows_version = False, None
        self.popups, self.center = {}, None
        self.center_resume = None
        self.last_anchor = None
        self.qa13 = None
        self.hub.changed = self.schedule
        self.mon = self.display.get_primary_monitor() or self.display.get_monitor(0)
        if self.mon is None:
            raise RuntimeError('No desktop monitor')
        def on_screen(*_):
            self.mon = self.display.get_primary_monitor() or self.display.get_monitor(0)
            self.schedule()
        self.display.connect('monitor-added', on_screen)
        self.display.connect('monitor-removed', on_screen)
        self.apply_geometry()
    def apply_geometry(self):
        if not self.mon:
            return (0,48,320)
        r = self.mon.get_workarea()
        a = geometry(r.x,r.y,r.width,r.height)
        self.hub.capacity = max(1,min(VISIBLE,(r.height-58)//182))
        return a
    def label(self, value, lines, emphasis=False):
        Gtk,Pango = self.Gtk,self.Pango
        obj=Gtk.Label(xalign=0)
        obj.set_text(value)
        obj.set_single_line_mode(lines==1)
        obj.set_line_wrap(lines>1)
        obj.set_line_wrap_mode(Pango.WrapMode.WORD_CHAR)
        obj.set_ellipsize(Pango.EllipsizeMode.END)
        obj.set_lines(lines)
        obj.set_max_width_chars(36)
        if emphasis:
            attrs=Pango.AttrList()
            attrs.insert(Pango.attr_weight_new(Pango.Weight.BOLD))
            obj.set_attributes(attrs)
        return obj
    def btn(self, title, handler, compact=False):
        btn=self.Gtk.Button.new_with_label(title)
        btn.connect('clicked',lambda *_: handler())
        if compact:
            btn.set_relief(self.Gtk.ReliefStyle.NONE)
        return btn
    def schedule(self):
        if not self.pending:
            self.pending=True
            GLib.idle_add(self.sync)
    def toggle(self, key, value):
        if key=='dnd':
            self.hub.set_dnd(value)
        else:
            self.hub.sound_enabled=value
        try:
            self.prefs.save(self.hub.dnd,self.hub.sound_enabled)
        except OSError:
            self.feedback.set_text(tr('本次会话已生效，偏好未能保存。','Active for this session; could not save preferences.'))
        self.schedule()
    def app_preferences(self):
        Gtk = self.Gtk
        sources = self.hub.sources()
        if not sources:
            self.feedback.set_text(tr('收到应用通知后可在这里设置。', 'App settings appear after a notification arrives.'))
            return
        dialog = Gtk.Dialog(title=tr('按应用设置通知', 'Notifications by app'),
                            transient_for=self.center, modal=True, destroy_with_parent=True)
        cancel, apply = Gtk.ResponseType.CANCEL, Gtk.ResponseType.APPLY
        dialog.add_button(tr('取消', 'Cancel'), cancel)
        dialog.add_button(tr('应用', 'Apply'), apply)
        box = dialog.get_content_area()
        box.set_border_width(12)
        box.set_spacing(8)
        apps, modes = Gtk.ComboBoxText(), Gtk.ComboBoxText()
        for cell in apps.get_cells():
            if isinstance(cell, Gtk.CellRendererText):
                cell.set_property('ellipsize', self.Pango.EllipsizeMode.END)
                cell.set_property('max-width-chars', 38)
        for ident, label in sources:
            kind, value = ident.split(':', 1)
            display = f'{label} · {value}' if kind == 'desktop' else tr(f'{label}（按名称）', f'{label} (by name)')
            apps.append(ident, display)
        for value, caption in zip(RULE_MODES, (tr('使用全局设置', 'Use global settings'),
                tr('显示横幅，不响铃', 'Show banners silently'),
                tr('仅通知中心', 'Notification center only'))):
            modes.append(value, caption)
        for title, widget in [(tr('应用来源','Application source'), apps), (tr('通知方式','Delivery'), modes)]:
            box.pack_start(self.label(title,1), False,False,0)
            widget.get_accessible().set_name(title)
            box.pack_start(widget, False,False,0)
        # Keep app labels as plain text. Names/IDs are provided by the client,
        # not verified publisher identity or a permissions boundary.
        hint = tr('来源按应用自报标识或名称分组，同名来源可能共享设置。勿扰优先；临时通知不会存入中心。',
                  'Apps are grouped by reported ID or name. Do Not Disturb takes priority; transient notices do not enter history.')
        box.pack_start(self.label(hint, 4),False,False,0)
        def select(*_):
            ident = apps.get_active_id()
            apps.set_tooltip_text(ident.split(':', 1)[1] if ident else None)
            modes.set_active_id(self.hub.app_rules.get(ident, 'normal'))
        apps.connect('changed', select)
        apps.set_active(0)
        dialog.show_all()
        try:
            if dialog.run() == apply:
                try:
                    change_app_mode(self.hub, self.prefs, apps.get_active_id(), modes.get_active_id())
                except (ValueError, RecursionError):
                    self.feedback.set_text(tr('未更改。请检查来源、32 条规则上限及已有配置。', 'No change. Check the source, 32-rule limit and existing preferences.'))
                except OSError:
                    self.feedback.set_text(tr('无法确认保存，请检查配置目录。', 'Could not confirm save. Check the preferences folder.'))
                else:
                    self.feedback.set_text(tr('应用通知方式已保存。', 'App notification preference saved.'))
        finally:
            dialog.destroy()

    def content(self, n, toast):
        Gtk=self.Gtk
        col=Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        col.set_border_width(12)
        header=Gtk.Box(spacing=6)
        origin=self.label(n.app,1,True)
        origin.get_style_context().add_class('dim-label')
        header.pack_start(origin,True,True,0)
        stamp=time.strftime('%H:%M',time.localtime(n.stamp))
        header.pack_start(self.label(stamp,1),False,False,0)
        if n.id in self.hub.active:
            x=self.btn('×',lambda:self.hub.dismiss(n.id),True)
            x.set_tooltip_text(tr('关闭通知','Dismiss notification'))
            x.get_accessible().set_name(tr('关闭通知','Dismiss notification'))
            header.pack_end(x,False,False,0)
        col.pack_start(header,False,False,0)
        if n.title or not n.body:
            title_label=self.label(n.title or n.app,1,True)
            col.pack_start(title_label,False,False,0)
            if not toast:_qa13_call(getattr(self,'qa13',None),'row_label',n,title_label)
        if n.body: col.pack_start(self.label(n.body,2 if toast else 5),False,False,0)
        if n.id in self.hub.active and n.actions:
            actions=Gtk.Box(spacing=4)
            # More than two actions remain accessible by keyboard in the center.
            pairs=n.actions[:2] if toast else n.actions
            if not toast:
                actions=Gtk.FlowBox()
                actions.set_selection_mode(Gtk.SelectionMode.NONE)
                actions.set_min_children_per_line(1)
                actions.set_max_children_per_line(3)
            for key,name in pairs:
                label=name or (tr('打开','Open') if key=='default' else tr('执行','Run action'))
                ctl=self.btn(label,lambda i=n.id,k=key:self.hub.invoke(i,k))
                child=ctl.get_child()
                if isinstance(child,Gtk.Label):
                    child.set_ellipsize(self.Pango.EllipsizeMode.END)
                    child.set_max_width_chars(13)
                actions.add(ctl)
            if toast and len(n.actions)>2:
                actions.pack_end(self.btn('…',self.show_center,True),False,False,0)
            col.pack_start(actions,False,False,0)
        return col
    def new_popup(self):
        Gtk,Gdk=self.Gtk,self.Gdk
        win=Gtk.Window(type=Gtk.WindowType.POPUP)
        win.set_wmclass('mayos-notifications','MayOSNotifications')
        win.set_name('mayos-notification')
        win.set_title(tr('MayOS 通知','MayOS notification'))
        win.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
        win.set_accept_focus(False)
        win.set_focus_on_map(False)
        win.set_decorated(False)
        win.set_resizable(False)
        win.set_keep_above(True)
        win.set_skip_taskbar_hint(True)
        win.set_skip_pager_hint(True)
        return win
    def sync(self):
        self.pending=False
        x,y,width=self.apply_geometry()
        live=[n for n in self.hub.active.values() if n.visible]
        ids={n.id for n in live}
        for i in list(self.popups):
            if i not in ids:
                self.popups.pop(i)[0].destroy()
        for n in live:
            if n.id not in self.popups:
                self.popups[n.id]=(self.new_popup(),0)
            win,rev=self.popups[n.id]
            if rev!=n.revision:
                old=win.get_child()
                if old: old.destroy()
                widget=self.content(n,True)
                widget.set_size_request(width,-1)
                win.add(widget)
                widget.show_all()
                self.popups[n.id]=(win,n.revision)
            child=win.get_child()
            child.set_size_request(width,-1)
            height=child.get_preferred_height_for_width(width)[1]
            win.move(x,y)
            win.show()
            y+=max(58,height)+8
        sig=tuple((n.id,n.revision,n.seen,n.id in self.hub.active) for n in self.hub.history.values())
        if self.center and self.center.get_visible() and sig!=self.rows_version:
            self.rows_version=sig
            _qa13_call(getattr(self,'qa13',None),'rebuild_start')
            for obj in self.listing.get_children(): obj.destroy()
            unread=sum(not n.seen for n in self.hub.history.values())
            self.count.set_text(tr(f'{unread} 条未读 · 仅此会话',f'{unread} unread · this session'))
            if not sig:
                self.listing.add(self.label(tr('还没有通知。','No notifications yet.'),1))
            for n in reversed(self.hub.history.values()):
                frame=self.Gtk.Frame()
                frame.set_shadow_type(self.Gtk.ShadowType.IN)
                frame.add(self.content(n,False))
                self.listing.pack_start(frame,False,False,0)
            self.listing.show_all()
            _qa13_call(getattr(self,'qa13',None),'rebuild_end')
        return False
    def center_event(self,window,event,name):
        if window is not self.center:
            return False
        if name=='map-event':
            state='mapped'
        elif name=='focus-in-event':
            state='focused'
        else:
            visibility=self.Gdk.VisibilityState
            state={visibility.UNOBSCURED:'unobscured',visibility.PARTIAL:'partial',
                   visibility.FULLY_OBSCURED:'obscured'}.get(event.state)
        if state and state not in self.center_events:
            self.center_events.add(state)
            center_record('show-window',state)
        return False
    def hide_center(self,w):
        if w.get_mapped():
            self.center_resume=tuple(w.get_position())
        w.hide()
        return True
    def restore_center_position(self,w,saved):
        # Preserve a user move (including to a second monitor) across hide/
        # reopen. If its display disappeared, keep the title reachable.
        x,y=saved
        for i in range(self.display.get_n_monitors()):
            r=self.display.get_monitor(i).get_workarea()
            if r.x<=x+24<r.x+r.width and r.y<=y+12<r.y+r.height:
                w.move(x,y)
                return
        r=self.mon.get_workarea()
        x,y,_,_=center_placement(r.x,r.y,r.width,r.height)
        w.move(x,y)
    def make_center(self):
        Gtk=self.Gtk
        w=Gtk.Window(title=tr('通知中心','Notification center'))
        w.set_icon_name('org.mayos.NotificationCenter')
        # Publish one complete window and all its controls, or nothing. A
        # first-open exception must not turn a later request into a blank shell.
        try:
            w.set_wmclass('mayos-notifications','MayOSNotificationCenter')
            r=self.mon.get_workarea()
            x,y,width,height=center_placement(r.x,r.y,r.width,r.height)
            w.set_default_size(width,height)
            w.move(x,y)
            w.add_events(self.Gdk.EventMask.VISIBILITY_NOTIFY_MASK)
            for name in ('map-event','focus-in-event','visibility-notify-event'):
                w.connect(name,self.center_event,name)
            w.connect('delete-event',lambda window,*_: self.hide_center(window))
            w.connect('key-press-event',lambda window,event: self.hide_center(window)
                      if event.keyval==self.Gdk.KEY_Escape else False)
            layout=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=9)
            layout.set_border_width(12)
            w.add(layout)
            layout.pack_start(self.label(tr('通知中心','Notification center'),1,True),False,False,0)
            count=self.label('',1)
            layout.pack_start(count,False,False,0)
            bar=Gtk.Box(spacing=8)
            for title,k,val in [(tr('勿扰模式','Do not disturb'),'dnd',self.hub.dnd),(tr('提示音','Sound'),'sound',self.hub.sound_enabled)]:
                btn=Gtk.CheckButton.new_with_label(title)
                btn.set_active(val)
                btn.connect('toggled',lambda obj,k=k:self.toggle(k,obj.get_active()))
                bar.pack_start(btn,False,False,0)
            bar.pack_end(self.btn(tr('按应用设置…','App settings…'), self.app_preferences),False,False,0)
            layout.pack_start(bar,False,False,0)
            feedback=self.label(tr('应用规则不可读取；当前使用全局设置。','App rules could not be read; global settings are in use.') if self.hub.rules_unreadable else '',2)
            layout.pack_start(feedback,False,False,0)
            scroll=Gtk.ScrolledWindow()
            scroll.set_policy(Gtk.PolicyType.NEVER,Gtk.PolicyType.AUTOMATIC)
            listing=Gtk.Box(orientation=Gtk.Orientation.VERTICAL,spacing=6)
            scroll.add(listing)
            layout.pack_start(scroll,True,True,0)
            footer=Gtk.Box(spacing=6)
            footer.add(self.btn(tr('全部标为已读','Mark all read'),self.hub.read_all))
            footer.pack_end(self.btn(tr('清空通知','Clear all'),self.hub.clear),False,False,0)
            layout.pack_end(footer,False,False,0)
        except Exception:
            try: w.destroy()
            except Exception: pass
            raise
        self.center,self.count,self.feedback,self.listing=w,count,feedback,listing
    def show_center(self):
        self.center_events=set()  # each bounded visibility state at most once per Show
        if self.center is None:
            self.make_center()
        w=self.center
        try:
            saved=getattr(self,'center_resume',None)
            if saved is not None and not w.get_visible():
                self.restore_center_position(w,saved)
            self.center_resume=None
            w.show_all()
            w.present()
            if not (w.get_visible() and w.get_mapped()):
                raise RuntimeError('Notification window did not map')
            self.rows_version=None
            self.schedule()
        except Exception:
            self.center=self.count=self.feedback=self.listing=None
            try: w.destroy()
            except Exception: pass
            raise

# Readiness is an identity check, not just "someone answers on this name".
# Return fixed exit states for the session launcher. No other provider is
# activated, replaced, signalled, or asked to handle a MayOS request.
READY_EXITED, READY_FOREIGN, READY_TIMEOUT, READY_BUS = 4, 5, 6, 7
def wait_ready(conn, pid, *, seconds=18):
    bus='org.freedesktop.DBus'
    path='/org/freedesktop/DBus'
    end=time.monotonic()+seconds
    def call(dest, obj, interface, method, params, typ):
        left=int((end-time.monotonic())*1000)
        if left<=0:
            raise TimeoutError
        return conn.call_sync(dest,obj,interface,method,params,
                              GLib.VariantType.new(typ),Gio.DBusCallFlags.NO_AUTO_START,
                              min(left,1250),None)
    def owner():
        return call(bus,path,bus,'GetNameOwner',GLib.Variant('(s)',(BUS,)),'(s)').unpack()[0]
    while time.monotonic()<end:
        if conn.is_closed():
            return READY_BUS
        try:
            os.kill(pid,0)  # only a liveness test; never deliver a signal
        except ProcessLookupError:
            return READY_EXITED
        except PermissionError:
            return READY_FOREIGN
        try:
            name=owner()
            if not Gio.dbus_is_unique_name(name):
                return READY_BUS
            peer=GLib.Variant('(s)',(name,))
            actual=call(bus,path,bus,'GetConnectionUnixProcessID',peer,'(u)').unpack()[0]
            uid=call(bus,path,bus,'GetConnectionUnixUser',peer,'(u)').unpack()[0]
            if actual!=pid or uid!=os.getuid():
                return READY_FOREIGN
            # Pin the Ping to this exact connection, not to a mutable alias.
            call(name,PATH,CENTER,'Ping',None,'()')
            if owner()==name:
                return 0
        except TimeoutError:
            break
        except GLib.Error:
            # Cold daemon, unowned name, or a just-disconnected connection.
            # Only this single client retries, within the same total deadline.
            if conn.is_closed():
                return READY_BUS
        time.sleep(min(.15,max(0,end-time.monotonic())))
    return READY_TIMEOUT

# The old synchronous 1500ms Ping limit is unsuitable for the *first* Show:
# building fonts/widgets can outlast it, and an expired call can still be
# delivered, spuriously reopening the native fallback on top of the display.
# One explicit Show, one total deadline including bus connection and identity.
SHOW_BUDGET_MS=15000
def show_error_kind(exc):
    if not isinstance(exc,GLib.Error):
        return 'other-error'
    remote=Gio.DBusError.get_remote_error(exc)
    labels={'NoReply':'no-reply','TimedOut':'timed-out','Timeout':'timed-out',
            'NameHasNoOwner':'no-owner','ServiceUnknown':'no-owner',
            'Disconnected':'disconnected','AccessDenied':'denied','AuthFailed':'denied'}
    names={('org.freedesktop.DBus.Error.'+k):v for k,v in labels.items()}
    if remote in names:
        return names[remote]
    io=Gio.IOErrorEnum
    for code,kind in ((io.TIMED_OUT,'timed-out'),(io.CLOSED,'disconnected'),
                      (io.CONNECTION_CLOSED,'disconnected'),(io.NOT_CONNECTED,'disconnected'),
                      (io.PERMISSION_DENIED,'denied')):
        if exc.matches(Gio.io_error_quark(),code):return kind
    db=Gio.DBusError
    for code,kind in ((db.NO_REPLY,'no-reply'),(db.TIMEOUT,'timed-out'),(db.TIMED_OUT,'timed-out'),
                      (db.NAME_HAS_NO_OWNER,'no-owner'),(db.SERVICE_UNKNOWN,'no-owner'),
                      (db.DISCONNECTED,'disconnected'),(db.ACCESS_DENIED,'denied'),(db.AUTH_FAILED,'denied')):
        if exc.matches(Gio.dbus_error_quark(),code):return kind
    return 'bus-error'

def request_center():
    expected=os.environ.get('MAYOS_NOTIFICATIONS_PID')
    if expected is not None and (not re.fullmatch(r'[1-9][0-9]{0,9}',expected) or
                                 not 1<int(expected)<=2147483647):
        center_record('show-client','invalid-session');return 1
    driver='org.freedesktop.DBus';dpath='/org/freedesktop/DBus'
    loop=GLib.MainLoop();cancel=Gio.Cancellable();conn=None;target=None
    result=None;timer=0;end=time.monotonic()+SHOW_BUDGET_MS/1000
    def finish(state):
        nonlocal result,timer
        if result is not None:return
        result=0 if state=='ok' else 1
        if timer:
            GLib.source_remove(timer);timer=0
        if result:cancel.cancel()
        center_record('show-client',state)
        if loop.is_running():loop.quit()
    def expired():
        nonlocal timer
        timer=0;finish('timed-out');return GLib.SOURCE_REMOVE
    def rpc(dest,path,iface,method,param,typ,then):
        if result is not None:return
        left=int((end-time.monotonic())*1000)
        if left<=0:return finish('timed-out')
        def answer(c,res,*unused):
            if result is not None:return
            try:then(c.call_finish(res).unpack())
            except Exception as exc:finish(show_error_kind(exc))
        # Never activate another provider. Show is pinned to the checked unique
        # connection; a name transfer cannot redirect an already-approved action.
        conn.call(dest,path,iface,method,param,GLib.VariantType.new(typ),
                  Gio.DBusCallFlags.NO_AUTO_START,min(left,SHOW_BUDGET_MS),cancel,answer,None)
        if method=='Show':center_record('show-client','sent')
    def show():
        rpc(target,PATH,CENTER,'Show',None,'()',lambda value:finish('ok' if value==() else 'bus-error'))
    def peer_user(value):
        if value!=(os.getuid(),):return finish('denied')
        if expected is not None:
            rpc(driver,dpath,driver,'GetConnectionUnixProcessID',GLib.Variant('(s)',(target,)),
                '(u)',lambda v:show() if v==(int(expected),) else finish('denied'))
        else:
            # A standalone launcher need not inherit the desktop's daemon PID.
            # Query harmless standard metadata; never send Show to a different product.
            rpc(target,PATH,BUS,'GetServerInformation',None,'(ssss)',
                lambda v:show() if v[:2]==('MayOS Notifications','MayOS') else finish('denied'))
    def peer_name(value):
        nonlocal target
        target=value[0]
        if not Gio.dbus_is_unique_name(target):return finish('no-owner')
        rpc(driver,dpath,driver,'GetConnectionUnixUser',GLib.Variant('(s)',(target,)),'(u)',peer_user)
    def connected(_obj,res,*unused):
        nonlocal conn
        if result is not None:return
        try:
            conn=Gio.bus_get_finish(res)
            conn.set_exit_on_close(False)
            if conn.is_closed():return finish('disconnected')
            rpc(driver,dpath,driver,'GetNameOwner',GLib.Variant('(s)',(BUS,)),'(s)',peer_name)
        except Exception as exc:finish(show_error_kind(exc))
    timer=GLib.timeout_add(SHOW_BUDGET_MS,expired)
    try:
        Gio.bus_get(Gio.BusType.SESSION,cancel,connected,None)
        if result is None:loop.run()
    except Exception as exc:
        finish(show_error_kind(exc))
    finally:
        if timer:GLib.source_remove(timer)
    return 1 if result is None else result

def main(args):
    waiting=len(args)==2 and args[0]=='--wait-ready'
    if waiting:
        if not re.fullmatch(r'[1-9][0-9]{0,9}',args[1]) or not 1<int(args[1])<=2147483647:
            return 2
    elif args not in ([], ['--center'], ['--ping']):
        return 2
    if not os.getuid() or os.getuid()!=os.geteuid() or not os.environ.get('DBUS_SESSION_BUS_ADDRESS'):
        if args==['--center']:center_record('show-client','invalid-session')
        return READY_BUS if waiting else 1  # never open the system bus or autolaunch another one
    if args==['--center']:
        return request_center()
    try:
        conn=Gio.bus_get_sync(Gio.BusType.SESSION,None)
        if waiting:
            return wait_ready(conn,int(args[1]))
        if args:
            conn.call_sync(BUS,PATH,CENTER,'Ping',None,
                           GLib.VariantType.new('()'),Gio.DBusCallFlags.NO_AUTO_START,1500,None)
            return 0
        prefs=Preferences()
        h=Hub()
        h.dnd,h.sound_enabled=prefs.load()
        try:
            h.use_rules(prefs.read_rules())
        except (ValueError, OSError, RecursionError):
            # A broken optional file must not take down the notification service.
            # change_app_mode also refuses to overwrite it. Show a warning in the center.
            h.rules_unreadable = True
        sound=Sound()
        h.chime=sound.play
        view=DesktopView(h,prefs)
        server=Server(h,view.show_center)
        try:qa13=_QA13Marker()  # diagnostic-only source; never in production
        except Exception:qa13=None
        server.qa13=view.qa13=qa13
        server.register(conn)
        center_record('daemon','started')
        def tick():
            sound.reap()
            anchor=view.apply_geometry()
            if anchor != view.last_anchor:
                view.last_anchor=anchor
                view.schedule()
            h.refresh(False)
            _qa13_call(qa13,'tick',h,view)
            return True
        GLib.timeout_add(200,tick)
        loop=GLib.MainLoop()
        conn.connect('closed',lambda *_:loop.quit())
        import signal
        def stop():
            loop.quit()
            return False
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM,stop)
        loop.run()
        if sound.child and sound.child.poll() is None:
            sound.child.kill()
            sound.child.wait()
        return 0
    except (GLib.Error, RuntimeError, OSError, ValueError, ImportError) as exc:
        if waiting:
            return READY_BUS
        if not args:
            kind=('bus-error' if isinstance(exc,GLib.Error) else 'runtime-error' if isinstance(exc,RuntimeError)
                  else 'os-error' if isinstance(exc,OSError) else 'import-error' if isinstance(exc,ImportError) else 'other-error')
            center_record('daemon',kind)
        # No notification body or user application content is ever logged.
        print('MayOS: notification service unavailable ('+type(exc).__name__+')',file=sys.stderr)
        return 1
if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
