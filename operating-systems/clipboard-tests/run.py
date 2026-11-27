"""Conformance runner. Starts a private Xvfb server and judges owners and
requestors against the requirements of the specification."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DEADLINE = 3.0                      # profile parameter T, seconds
SIZE = 4 * 1024 * 1024              # profile parameter N, bytes
# Composed and decomposed e-acute, Arabic with vowel marks, a newline. NUL is
# excluded: tools that treat text as a C string would stop there.
SMALL = "caf\u00e9 cafe\u0301 \u0643\u064e\u062a\u064e\u0628\u064e abc\n".encode()
LARGE = (SMALL * (SIZE // len(SMALL) + 1))[:SIZE]


class Setup(Exception):
    """The experiment could not be established; the verdict is inconclusive."""


class Bench:
    def __init__(self, tmp):
        self.tmp, self.procs = tmp, []
        self.small = self.write("small", SMALL)
        self.large = self.write("large", LARGE)

    def write(self, name, data):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as f:
            f.write(data)
        return path

    def spawn(self, argv, **kw):
        p = subprocess.Popen(argv, cwd=HERE, **kw)
        self.procs.append(p)
        return p

    def owner(self, kind, path):
        from x11sel import Requestor
        r = Requestor()
        before = r.owner()
        if kind == "xclip":
            p = self.spawn(["xclip", "-quiet", "-selection", "clipboard",
                            "-t", "UTF8_STRING", "-i", path],
                           stderr=subprocess.DEVNULL)
        elif kind == "xsel":
            p = self.spawn(["xsel", "--clipboard", "--input", "--nodetach"],
                           stdin=open(path, "rb"), stderr=subprocess.DEVNULL)
        else:
            argv = [sys.executable, "owner.py", path]
            if ":" in kind:
                argv += ["--fault", kind.split(":", 1)[1]]
            p = self.spawn(argv)
        end = time.monotonic() + 5
        while time.monotonic() < end:
            now = r.owner()
            if now is not None and (before is None or now.id != before.id):
                return p
            time.sleep(0.02)
        raise Setup("owner did not acquire the selection")

    def reap(self):
        for p in self.procs:
            if p.poll() is None:
                p.kill()
            p.wait()
        self.procs.clear()
        time.sleep(0.05)


def need(condition, message):
    if not condition:
        raise AssertionError(message)


def atoms(r, names):
    return [r.atom(n) for n in names]


# ---- owner requirements ---------------------------------------------------

def c01(b, k):
    from x11sel import Requestor
    b.owner(k, b.small)
    x = Requestor().convert("TIMESTAMP", DEADLINE)
    need(x.status == "ok", "TIMESTAMP " + x.status)
    need(len(x.data) == 1 and x.data[0] != 0, "no single nonzero time")


def c02(b, k):
    from x11sel import Requestor
    b.owner(k, b.small)
    r = Requestor()
    x = r.convert("TARGETS", DEADLINE)
    need(x.status == "ok", "TARGETS " + x.status)
    listed = set(x.data)
    missing = [n for n in ("TARGETS", "TIMESTAMP", "MULTIPLE")
               if r.atom(n) not in listed]
    need(not missing, "not listed: " + ", ".join(missing))


def c03(b, k):
    from x11sel import Requestor
    b.owner(k, b.small)
    r = Requestor()
    x = r.convert("TARGETS", DEADLINE)
    need(x.status == "ok", "TARGETS " + x.status)
    for a in x.data:
        name = r.d.get_atom_name(a)
        if name in ("MULTIPLE", "SAVE_TARGETS", "DELETE"):
            continue
        y = r.convert(name, DEADLINE)
        need(y.status == "ok", "listed target %s %s" % (name, y.status))


def c04(b, k):
    from x11sel import Requestor
    b.owner(k, b.small)
    x = Requestor().convert("application/x-spec-unknown", DEADLINE)
    need(x.status == "refused", "unknown target gave " + x.status)


def c05(b, k):
    from x11sel import Requestor
    b.owner(k, b.small)
    r = Requestor()
    names = ["UTF8_STRING", "_A", "application/x-spec-unknown", "_B"]
    prop = r.start("MULTIPLE", pairs=atoms(r, names))
    status = r.await_notify(prop, time.monotonic() + DEADLINE)
    need(status == "ok", "MULTIPLE " + status)
    pairs = list(r.read(prop).value)
    good = r.read(r.atom("_A"))
    need(good is not None and bytes(good.value) == SMALL,
         "supported item not delivered")
    need(0 in pairs[2:4], "failed item not marked None")


def c06(b, k):
    from x11sel import Requestor
    b.owner(k, b.small)
    x = Requestor().convert("UTF8_STRING", DEADLINE)
    need(x.status == "ok", x.status)
    need(bytes(x.data) == SMALL, "bytes differ from the copied bytes")


def c07(b, k):
    from x11sel import Requestor
    b.owner(k, b.small)
    r = Requestor()
    t = r.convert("TARGETS", DEADLINE)
    if r.atom("text/plain;charset=utf-8") not in set(t.data):
        return "not applicable"
    u = r.convert("UTF8_STRING", DEADLINE)
    m = r.convert("text/plain;charset=utf-8", DEADLINE)
    need(u.status == m.status == "ok", "conversion failed")
    need(bytes(u.data) == bytes(m.data), "representations differ")


def c08(b, k):
    from x11sel import Requestor
    b.owner(k, b.large)
    x = Requestor().convert("UTF8_STRING", DEADLINE)
    need(x.status == "ok", "%s after %d bytes" % (x.status, len(x.data)))
    need(bytes(x.data) == LARGE, "%d of %d bytes or altered" %
         (len(x.data), len(LARGE)))


def c09(b, k):
    from x11sel import Requestor
    b.owner(k, b.large)
    other = b.write("other", b"second copy")
    seen = []

    def recopy():
        b.owner("reference", other)
        seen.append(True)

    r = Requestor()
    x = r.convert("UTF8_STRING", DEADLINE, hook=recopy)
    if not seen:
        raise Setup("transfer was not incremental")
    need(x.status == "ok", "old transfer abandoned: " + x.status)
    need(bytes(x.data) == LARGE, "old transfer mixed or short")
    y = Requestor().convert("UTF8_STRING", DEADLINE)
    need(bytes(y.data) == b"second copy", "new request did not get new copy")


def c10(b, k):
    from x11sel import Requestor
    p = b.owner(k, b.small)
    p.kill()
    p.wait()
    time.sleep(0.1)
    x = Requestor().convert("UTF8_STRING", DEADLINE)
    need(x.status == "refused", "after source exit: " + x.status)


def c11(b, k):
    from x11sel import Requestor
    b.owner(k, b.large)
    stalled = Requestor()
    p = stalled.start("UTF8_STRING")
    stalled.await_notify(p, time.monotonic() + DEADLINE)
    stalled.read(p)                    # begin, then never read again
    x = Requestor().convert("UTF8_STRING", DEADLINE)
    need(x.status == "ok" and bytes(x.data) == LARGE,
         "second reader: " + x.status)


def c12(b, k):
    from x11sel import Requestor
    p = b.owner(k, b.large)
    quitter = Requestor()
    q = quitter.start("UTF8_STRING")
    quitter.await_notify(q, time.monotonic() + DEADLINE)
    # Ask for the next chunk and leave. The server grab holds back the owner's
    # reply until the window is gone, so the ordering is the same on every run.
    quitter.d.grab_server()
    quitter.w.delete_property(q)
    quitter.w.destroy()
    quitter.d.ungrab_server()
    quitter.d.sync()                   # the server has processed all of it
    quitter.d.close()
    time.sleep(1.3)
    x = Requestor().convert("UTF8_STRING", DEADLINE)
    need(x.status == "ok" and bytes(x.data) == LARGE,
         "after a reader vanished: " + x.status)


OWNER_TESTS = [("C-01", c01), ("C-02", c02), ("C-03", c03), ("C-04", c04),
               ("C-05", c05), ("C-06", c06), ("C-07", c07), ("C-08", c08),
               ("C-09", c09), ("C-10", c10), ("C-11", c11), ("C-12", c12)]

# ---- requestor requirements -------------------------------------------------

REQUESTOR_CASES = [("R-01", "reference", True),
                   ("R-02", "reference:die-midway", False),
                   ("R-03", "reference:truncate-early", False)]


def requestor_case(b, impl, owner, whole):
    b.owner(owner, b.large)
    if impl == "reference":
        from x11sel import Requestor
        x = Requestor().convert("UTF8_STRING", DEADLINE)
        claimed, data, how = x.status == "ok", bytes(x.data), x.status
    else:
        argv = (["xclip", "-selection", "clipboard", "-t", "UTF8_STRING", "-o"]
                if impl == "xclip" else ["xsel", "--clipboard", "--output"])
        try:
            c = subprocess.run(argv, capture_output=True, timeout=4 * DEADLINE)
        except subprocess.TimeoutExpired:
            raise AssertionError("no termination within %gs" % (4 * DEADLINE))
        claimed, data = c.returncode == 0, c.stdout
        how = "exit %d" % c.returncode
    detail = "%s, %d of %d bytes" % (how, len(data), len(LARGE))
    if whole:
        need(claimed and data == LARGE, detail)
    else:
        need(not claimed, "success reported: " + detail)
    return "pass (%s)" % detail


# What each injected defect must be caught by (checks the tests themselves).
MUTANTS = {"no-timestamp": "C-01", "omit-multiple": "C-02",
           "advertise-unsupported": "C-03", "accept-unknown": "C-04",
           "multiple-all-or-nothing": "C-05", "normalize": "C-06",
           "disagree": "C-07", "truncate-early": "C-08", "mix-epochs": "C-09",
           "drop-on-clear": "C-09", "serial-only": "C-11",
           "exit-on-vanish": "C-12"}


def judge(b, fn, *args):
    try:
        return fn(b, *args) or "pass"
    except Setup as e:
        return "inconclusive (%s)" % e
    except AssertionError as e:
        return "FAIL (%s)" % e
    except Exception as e:                      # harness or protocol error
        return "inconclusive (%s: %s)" % (type(e).__name__, e)
    finally:
        b.reap()


def main():
    rfd, wfd = os.pipe()
    server = subprocess.Popen(
        ["Xvfb", "-displayfd", str(wfd), "-nolisten", "tcp"], pass_fds=(wfd,),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.close(wfd)
    os.environ["DISPLAY"] = ":" + os.read(rfd, 16).decode().strip()
    sys.path.insert(0, HERE)
    report = {"parameters": {"T_seconds": DEADLINE, "N_bytes": SIZE},
              "owners": {}, "requestors": {}, "mutants": {}}
    try:
        with tempfile.TemporaryDirectory() as tmp:
            b = Bench(tmp)
            for impl in ("reference", "xclip", "xsel"):
                if impl != "reference" and not shutil.which(impl):
                    continue
                report["owners"][impl] = {
                    i: judge(b, f, impl) for i, f in OWNER_TESTS}
                report["requestors"][impl] = {
                    i: judge(b, requestor_case, impl, o, w)
                    for i, o, w in REQUESTOR_CASES}
            tests = dict(OWNER_TESTS)
            for fault, ident in MUTANTS.items():
                v = judge(b, tests[ident], "reference:" + fault)
                report["mutants"][fault] = {"test": ident, "verdict": v}
    finally:
        server.kill()
        server.wait()
    json.dump(report, sys.stdout, indent=2)
    print()
    ref = list(report["owners"]["reference"].values()) + list(
        report["requestors"]["reference"].values())
    good = all(v.startswith("pass") for v in ref) and all(
        m["verdict"].startswith("FAIL") for m in report["mutants"].values())
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
