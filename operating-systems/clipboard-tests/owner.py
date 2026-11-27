"""Reference CLIPBOARD owner. --fault injects one deliberate defect."""
import argparse
import sys
import time
import unicodedata

from Xlib import X, Xatom
from Xlib.protocol import event

from x11sel import SEL, connect, make_window, next_event, server_time

CHUNK = 65536
FAULTS = ("no-timestamp", "omit-multiple", "advertise-unsupported",
          "accept-unknown", "normalize", "disagree", "multiple-all-or-nothing",
          "mix-epochs", "drop-on-clear", "truncate-early", "die-midway",
          "serial-only", "exit-on-vanish")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--fault", choices=FAULTS)
    a = ap.parse_args()
    data = open(a.file, "rb").read()
    d = connect()
    w = make_window(d)
    atom = d.intern_atom
    sel, INCR = atom(SEL), atom("INCR")
    utf8, mime = atom("UTF8_STRING"), atom("text/plain;charset=utf-8")
    stamp = server_time(d, w)
    w.set_selection_owner(sel, stamp)
    if d.get_selection_owner(sel) != w:
        sys.exit("could not own selection")
    transfers = {}
    owned = True
    gone = []

    def on_error(err, *rest):
        gone.append(getattr(err, "resource_id", None))

    d.set_error_handler(on_error)

    def convert(req, target, prop):
        if target == atom("TARGETS"):
            names = ["TARGETS", "TIMESTAMP", "MULTIPLE", "UTF8_STRING",
                     "text/plain;charset=utf-8"]
            if a.fault == "omit-multiple":
                names.remove("MULTIPLE")
            if a.fault == "advertise-unsupported":
                names.append("image/png")
            req.change_property(prop, Xatom.ATOM, 32, [atom(n) for n in names])
        elif target == atom("TIMESTAMP"):
            if a.fault == "no-timestamp":
                return False
            req.change_property(prop, Xatom.INTEGER, 32, [stamp])
        elif target in (utf8, mime) or a.fault == "accept-unknown":
            body = data
            if a.fault == "normalize":
                body = unicodedata.normalize("NFC", data.decode()).encode()
            if a.fault == "disagree" and target == mime:
                body = data[::-1]
            if len(body) <= CHUNK:
                req.change_property(prop, target, 8, body)
            else:
                req.change_attributes(event_mask=X.PropertyChangeMask)
                req.change_property(prop, INCR, 32, [len(body)])
                transfers[(req.id, prop)] = [req, target, body, 0]
        else:
            return False
        return True

    while True:
        e = next_event(d, time.monotonic() + 1)
        if a.fault == "exit-on-vanish" and gone:
            sys.exit(3)
        if e is None:
            continue
        if e.type == X.SelectionClear:
            owned = False
            if a.fault == "drop-on-clear":
                return
        elif e.type == X.SelectionRequest:
            req, prop, target = e.requestor, e.property, e.target
            if a.fault == "serial-only" and transfers:
                continue
            ok = False
            if prop != X.NONE and target == atom("MULTIPLE"):
                r = req.get_property(prop, X.AnyPropertyType, 0, 1024)
                if r is not None:
                    pairs = list(r.value)
                    results = []
                    for i in range(0, len(pairs), 2):
                        good = convert(req, pairs[i], pairs[i + 1])
                        results.append(good)
                        if not good:
                            pairs[i + 1] = X.NONE
                    req.change_property(prop, r.property_type, 32, pairs)
                    ok = True
                    if a.fault == "multiple-all-or-nothing":
                        ok = all(results)
            elif prop != X.NONE:
                ok = convert(req, target, prop)
            reply = event.SelectionNotify(
                time=e.time, requestor=req, selection=e.selection,
                target=target, property=prop if ok else X.NONE)
            req.send_event(reply)
        elif e.type == X.PropertyNotify and e.state == X.PropertyDelete:
            key = (e.window.id, e.atom)
            if key in transfers:
                req, target, body, pos = transfers[key]
                if pos and a.fault == "die-midway":
                    return
                if pos and a.fault == "truncate-early":
                    pos = len(body)
                piece = body[pos:pos + CHUNK]
                if pos and not owned and a.fault == "mix-epochs":
                    piece = b"#" * len(piece)
                req.change_property(e.atom, target, 8, piece)
                if piece:
                    transfers[key][3] = pos + len(piece)
                else:
                    del transfers[key]
        d.flush()
        if not owned and not transfers:
            return


if __name__ == "__main__":
    main()
