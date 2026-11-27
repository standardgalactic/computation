"""Minimal X11 selection requestor and shared helpers (CLIPBOARD only)."""
import select
import time

from Xlib import X, Xatom, display
from Xlib.protocol import event

SEL = "CLIPBOARD"


def connect():
    d = display.Display()
    d.set_error_handler(lambda *a: None)
    return d


def make_window(d):
    w = d.screen().root.create_window(0, 0, 1, 1, 0, X.CopyFromParent,
                                      event_mask=X.PropertyChangeMask)
    d.flush()
    return w


def next_event(d, deadline):
    while True:
        if d.pending_events():
            return d.next_event()
        left = deadline - time.monotonic()
        if left <= 0:
            return None
        select.select([d.fileno()], [], [], min(left, 0.05))


def server_time(d, w):
    prop = d.intern_atom("_SPEC_CLOCK")
    w.change_property(prop, Xatom.STRING, 8, b"", mode=X.PropModeAppend)
    d.flush()
    end = time.monotonic() + 5
    while True:
        e = next_event(d, end)
        if e is None:
            raise RuntimeError("no timestamp from server")
        if e.type == X.PropertyNotify and e.atom == prop:
            return e.time


class Result:
    def __init__(self, status, data=b"", kind=None, bound=None, incr=False):
        self.status, self.data, self.kind = status, data, kind
        self.bound, self.incr = bound, incr

    def __repr__(self):
        return "Result(%s, %d items, incr=%s, bound=%s)" % (
            self.status, len(self.data), self.incr, self.bound)


class Requestor:
    """Status is ok, refused, timeout, truncated or mistyped."""

    def __init__(self):
        self.d = connect()
        self.w = make_window(self.d)
        self.n = 0

    def atom(self, name):
        return self.d.intern_atom(name)

    def owner(self):
        o = self.d.get_selection_owner(self.atom(SEL))
        return None if o == X.NONE else o

    def read(self, prop):
        r = self.w.get_property(prop, X.AnyPropertyType, 0, 1 << 24,
                                delete=True)
        self.d.flush()
        return r

    def start(self, target, pairs=None):
        self.n += 1
        prop = self.atom("_SPEC_%d" % self.n)
        stamp = server_time(self.d, self.w)
        if pairs is not None:
            self.w.change_property(prop, self.atom("ATOM_PAIR"), 32, pairs)
        self.w.convert_selection(self.atom(SEL), self.atom(target), prop, stamp)
        self.d.flush()
        return prop

    def await_notify(self, prop, deadline):
        while True:
            e = next_event(self.d, deadline)
            if e is None:
                return "timeout"
            if e.type == X.SelectionNotify:
                if e.property == X.NONE:
                    return "refused"
                if e.property == prop:
                    return "ok"

    def finish(self, prop, timeout, hook=None):
        status = self.await_notify(prop, time.monotonic() + timeout)
        if status != "ok":
            return Result(status)
        r = self.read(prop)
        if r is None:
            return Result("refused")
        if r.property_type != self.atom("INCR"):
            return Result("ok", r.value, r.property_type)
        bound = r.value[0] if len(r.value) else 0
        parts, kind, calls = [], None, 0
        end = time.monotonic() + timeout
        while True:
            e = next_event(self.d, end)
            if e is None:
                return Result("timeout", b"".join(parts), kind, bound, True)
            if not (e.type == X.PropertyNotify and e.atom == prop
                    and e.state == X.PropertyNewValue):
                continue
            r = self.read(prop)
            if r is None:
                continue
            end = time.monotonic() + timeout
            if len(r.value) == 0:
                data = b"".join(parts)
                status = "ok" if len(data) >= bound else "truncated"
                return Result(status, data, kind, bound, True)
            if kind is None:
                kind = r.property_type
            elif r.property_type != kind:
                return Result("mistyped", b"".join(parts), kind, bound, True)
            parts.append(bytes(r.value))
            calls += 1
            if hook and calls == 1:
                hook()

    def convert(self, target, timeout=3.0, hook=None):
        return self.finish(self.start(target), timeout, hook)
