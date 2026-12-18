"""Slingshot Lab v3: run a whole session (core + D) with fake fingers,
clicks and Option+Tab keys.

Run from 03_lab:  python3.14 tests/run_v3_session.py [--open both] [--shots]
A Tk window opens and the session plays itself in real time (about six
minutes with the tutorials: each demo plays once, then the robot "presses
Space" and does the try moves; --run core / windows for one part). Logs go to a temporary folder (not logs/v3); it is printed at the
end with a summary, and the script checks every row. --shots also saves
canvas snapshots (PNG, needs Ghostscript `gs`) of the menu in that folder.

Robot: Slingshot pulls toward the target's desktop node, opens layer 2 when
the target is not that desktop's front window and aims at the window;
Mission Control swipes up and clicks the desktop thumbnail, then (opened
again) the window; Linear swipes one desktop at a time; Option+Tab presses
Tab until the target is picked, then lets Option go. On purpose, step 4 of each Slingshot block first picks a
wrong window or desktop (errors = 1) and step 6 first cancels by pulling up
(cancels = 1).
"""
import argparse
import csv
import importlib.util
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "lab3", os.path.join(HERE, "..", "slingshot_lab_v3.py"))
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)


class FakePad:
    """Four fingers that follow a script of (time, pull) keyframes."""

    def __init__(self):
        self.frames = 0
        self.keys = []      # (t, pull); pull None = fingers up
        self.anchor = (0.5, 0.45)
        self.thumb = (0.0, 0.0)  # (from, to): a fifth finger down (OPEN_MODE thumb)
        self.wide = False        # fingers spread (the tutorial's four-finger check)
        self.lift = 0.0          # from then the little finger is up (OPEN_MODE lift)

    def play(self, keys):
        t0 = time.time()
        self.lift = 0.0
        self.keys = [(t0 + t, p) for t, p in keys] + [(t0 + keys[-1][0] + 0.02, None)]

    def busy(self):
        return bool(self.keys) and time.time() < self.keys[-1][0] + 0.05

    def pull_now(self):
        now = time.time()
        k = self.keys
        if not k or now < k[0][0] or now >= k[-1][0]:
            return None
        for (ta, pa), (tb, pb) in zip(k, k[1:]):
            if ta <= now < tb:
                if pa is None or pb is None:
                    return pa
                q = (now - ta) / (tb - ta)
                return (pa[0] + (pb[0] - pa[0]) * q, pa[1] + (pb[1] - pa[1]) * q)
        return None

    def snapshot(self):
        self.frames += 1
        p = self.pull_now()
        if p is None:
            return []
        cx = self.anchor[0] + p[0]
        cy = self.anchor[1] + p[1] * L.PAD_ASPECT
        k = 2.5 if self.wide else 1.0
        f = [(i, cx + dx * k, cy + dy, 4) for i, (dx, dy) in
             enumerate(((-0.06, 0.01), (-0.02, 0.03), (0.02, 0.03), (0.06, 0.0)))]
        if self.thumb[0] <= time.time() < self.thumb[1]:
            f.append((9, cx - 0.2, cy - 0.2, 4))
        if self.lift and time.time() >= self.lift:
            f = f[:3]  # the little finger up: the three aim on
        return f


ACTION_AT = 0.35  # s into a click / thumb script: the action (past THUMB_GRACE)


def pull_for(angle, length):
    a = math.radians(angle)
    return (-math.cos(a) * length, -math.sin(a) * length)


def add(p, q):
    return (p[0] + q[0], p[1] + q[1])


def sling_script(d, k=None, open_mode="both", start=0, turn=False):
    """Keyframes: pull toward node d; with window index k open layer 2
    (dwell or pull, whichever the mode has) and aim at that window. Arc:
    aim at window k's slice (turn: at the next slice, then turn on to k
    once open). Row: slide from the front window `start`."""
    a = L.MENU[d]["angle"]
    if k is None:
        p = pull_for(a, 0.11)
        return [(0, (0, 0)), (0.12, p), (0.25, p)]
    n = min(len(L.CHILDREN[d]), L.CHILD_MAX)
    explicit = open_mode in ("click", "thumb", "lift")  # the robot acts at ACTION_AT
    length = 0.11 if open_mode == "dwell" or explicit else 0.23
    if L.CHILD_LAYOUT == "arc":  # the node first (it grows), then the slice
        j = (k + 1) % n if turn else k
        mid = pull_for(a, 0.11)
        a0, a1 = L.arc_layout(d, a, L.ARC_FOCUS * L.ANGLE_TOLERANCE)[d]
        a = a0 - (a0 - a1) * (j + 0.5) / n  # slice j of the grown segment
        p = pull_for(a, length)
        on = pull_for(a, 0.11)
        if explicit:
            keys = [(0, (0, 0)), (0.1, mid), (0.18, on), (ACTION_AT + 0.25, on)]
        elif open_mode == "dwell":
            keys = [(0, (0, 0)), (0.1, mid), (0.18, on), (0.18 + L.DWELL + 0.2, p)]
        else:
            keys = [(0, (0, 0)), (0.1, mid), (0.18, on), (0.3, p), (0.4, p)]
    else:
        p = pull_for(a, length)
        if open_mode == "dwell":
            keys = [(0, (0, 0)), (0.12, p), (0.12 + L.DWELL + 0.25, p)]
        else:
            keys = [(0, (0, 0)), (0.15, p), (0.15 + L.OPEN_SETTLE + 0.1, p)]
    t_ = keys[-1][0]
    if L.CHILD_LAYOUT == "arc":
        if not turn:
            return keys + [(t_ + 0.1, p)]
        q = pull_for(a + (j - k) * L.SLICE_ANGLE, length)
    elif L.CHILD_LAYOUT == "row":  # slide sideways from the front window
        q = add(p, ((k - start) * L.ROW_STEP, 0.0))
    else:
        q = add(p, pull_for(L.child_angles(d)[k], 0.05))
    return keys + [(t_ + 0.15, q), (t_ + 0.3, q)]


def click(app, x, y):
    app.press = (x, y)
    app.on_click(types.SimpleNamespace(x=x, y=y))


class Robot:
    def __init__(self, app, pad, open_mode, shots):
        self.app, self.pad, self.open_mode = app, pad, open_mode
        self.shots, self.shot_n = shots, 0
        self.next_at = 0.0
        self.mc_step = None     # Mission Control: what was clicked last
        self.done = False
        self.key = None         # (block idx, step) being worked on
        self.tries = 0

    def ready(self, now):
        a = self.app
        return (a.session and a.trial and not a.trial["done_at"]
                and a.countdown(now) is None and not a.motion
                and not self.pad.busy() and now >= self.next_at
                and not a.logic.active and not a.linear.active
                and not a.switcher
                # not yet counted as arrived (the app ticks apart from us)
                and not a.at(a.seq[a.trial["step"]]))

    def tick(self):
        a, now = self.app, time.time()
        if a.session is None and self.key is not None:
            self.done = True
            a.root.after(300, a.quit)
            return
        tut = a.session.get("tut") if a.session else None
        self.pad.wide = tut == "intro"
        if tut == "intro" and not self.pad.busy():  # rest four fingers on the pad
            self.pad.play([(0, (0, 0)), (3.0, (0, 0))])
        if tut == "watch" and a.demo and a.demo["plays"] >= 1:
            a.tutorial_try()  # Space: try it
            self.next_at = time.time() + 0.3
        if self.shots and tut == "watch" and a.demo and a.demo["plays"] == 0:
            t = now - a.demo["t0"]
            name = f"demo-{a.demo['run']['module']}-{a.demo['run']['tech']}"
            if t > a.demo["end"] * 0.6 and self.taken.get(name, 0) < 1:
                self.taken[name] = 1
                self.snap(name)
        if tut == "try" and self.shots and self.taken.get("try", 0) < 1 and a.trial:
            self.taken["try"] = 1
            self.snap("try")
        if self.ready(now):
            self.act(now)
        shot = a.anim("shot", now) if self.shots else None
        if shot and 0.15 < shot[1] < 0.4 and self.taken.get("shot", 0) < 2:
            self.taken["shot"] = self.taken.get("shot", 0) + 1
            self.snap(f"shot-{self.taken['shot']}")
        left = a.countdown(now) if self.shots else None
        if left is not None and 0.2 < left < 0.5 and self.taken.get("ready", 0) < 1:
            self.taken["ready"] = 1
            self.snap("ready")
        if self.shots and a.logic.active:
            lg = a.logic
            kind = None
            if lg.layer == 1 and 0.4 < a.open_q(now, lg.node) < 0.8:
                kind = "fill"
            elif lg.layer == 2 and 0.04 < now - lg.t_open < 0.12:
                kind = "bud"
            elif lg.layer == 1 and math.hypot(*lg.pull) > 0.09:
                kind = "layer1"
            elif lg.layer == 2 and now - lg.t_open > 0.2:
                kind = "layer2-window" if lg.child else "layer2-desktop"
            soon = now >= self.next_shot or kind in ("fill", "bud")
            if kind and self.taken.get(kind, 0) < 2 and soon:
                self.taken[kind] = self.taken.get(kind, 0) + 1
                self.snap(f"{kind}-{self.taken[kind]}")
        a.root.after(15, self.tick)

    next_shot = 0.0
    taken = {}

    def snap(self, name):
        """Canvas -> PostScript -> PNG (Ghostscript)."""
        a = self.app
        self.next_shot = time.time() + 1.0
        ps = os.path.join(self.shots, f"{name}.ps")
        a.cv.postscript(file=ps, colormode="color")
        subprocess.run(["gs", "-q", "-dSAFER", "-dBATCH", "-dNOPAUSE",
                        "-sDEVICE=png16m", "-r60", "-dEPSCrop",
                        f"-sOutputFile={ps[:-3]}.png", ps],
                       capture_output=True)
        os.remove(ps)

    def act(self, now):
        a = self.app
        tr = a.trial
        key = (a.session["idx"], tr["step"])
        if key != self.key:
            self.key, self.tries, self.mc_step = key, 0, None
        self.tries += 1
        if self.tries > 8:
            raise SystemExit(f"stuck at {key}: target {a.seq[tr['step']]}")
        target = a.seq[tr["step"]]
        if tr["tech"] == "sequential":
            self.sequential(target)
        elif tr["tech"] == "slingshot":
            self.slingshot(target, tr["step"])
        elif tr["tech"] == "linear":
            self.swipe(target)
        elif tr["tech"] == "switcher":
            self.switch(target)
        else:
            self.mission(target)

    def swipe(self, target):
        """One desktop toward the target's (fingers left = next)."""
        a = self.app
        here, goal = L.ROW.index(a.current), L.ROW.index(L.host(target))
        dx = -0.12 if goal > here else 0.12
        self.pad.play([(0, (0, 0)), (0.15, (dx, 0)), (0.2, (dx, 0))])
        self.tries = 0  # a walk of several swipes is not stuck

    def switch(self, target):
        """Option+Tab: Tab until the target is picked, then Option up."""
        a = self.app
        a.update_mru()
        n = a.mru.index(target)
        for k in range(n):
            a.root.after(90 * k, lambda: a.switch_key(1))
        a.root.after(90 * n + 60, a.switch_commit)
        self.next_at = time.time() + 0.09 * n + 0.5

    def sequential(self, target):
        """Slingshot to the desktop (layer 1), then click the window."""
        a = self.app
        d = L.host(target)
        if a.current != d:
            self.pad.play(sling_script(d))
            return
        hit = next(b for b, w in a.win_hits if w == target)
        click(a, (hit[0] + hit[2]) / 2, (hit[1] + hit[3]) / 2)
        self.next_at = time.time() + 0.3

    def play(self, keys, mode):
        """Play a slingshot script; click / thumb: the action at ACTION_AT."""
        a = self.app
        self.pad.play(keys)
        if mode == "thumb":
            t0 = time.time()
            self.pad.thumb = (t0 + ACTION_AT, t0 + ACTION_AT + 0.2)
        elif mode == "lift" and len(keys) > 3:
            self.pad.lift = time.time() + ACTION_AT
        elif mode == "click" and len(keys) > 3:
            ev = types.SimpleNamespace(x=10, y=10)
            a.root.after(int(ACTION_AT * 1000), lambda: (
                setattr(a, "press", (10, 10)), a.on_press(ev)))
            a.root.after(int(ACTION_AT * 1000) + 120, lambda: a.on_click(ev))

    def slingshot(self, target, step):
        a = self.app
        mode = L.OPEN_MODE  # this block's (re-eval: v3 both, v3.1 Home's)
        d = L.host(target)
        kids = L.CHILDREN[d]
        if self.tries == 1 and step == 5:  # cancel first: pull up
            self.pad.play([(0, (0, 0)), (0.1, (0, 0.12)), (0.2, (0, 0.12))])
            return
        if self.tries == 1 and step == 3:  # a wrong pick first
            if len(kids) > 1:
                k = (kids.index(target) + 1) % len(kids)
                self.play(sling_script(d, k, mode, self.start(d)), mode)
            else:
                other = L.SLOTS[(L.SLOTS.index(d) + 1) % len(L.SLOTS)]
                self.pad.play(sling_script(other))
            return
        if a.front.get(d) == target:
            self.pad.play(sling_script(d))
        else:
            k = kids.index(target)
            self.play(sling_script(d, k, mode, self.start(d),
                                   turn=step % 2 == 1), mode)

    def start(self, d):
        """Row: the window the pick starts on (the front one)."""
        f, kids = self.app.front.get(d), L.CHILDREN[d]
        return kids.index(f) if f in kids else 0

    def mission(self, target):
        a = self.app
        d = L.host(target)
        if not a.mc_open:
            self.pad.play([(0, (0, 0)), (0.12, (0, 0.09)), (0.18, (0, 0.09))])
            self.next_at = time.time() + 0.6  # swipe + opening
            return
        if a.mc_progress(time.time()) < 1.0:
            return
        if a.current != d:
            hit = next(h for h in a.mc_hits if h[4] == "desk" and h[5] == d)
        else:
            hit = next(h for h in a.mc_hits if h[4] == "win" and h[5] == target)
        x0, y0, x1, y1 = hit[:4]
        click(a, (x0 + x1) / 2, (y0 + y1) / 2)
        self.next_at = time.time() + 0.4


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--open", choices=L.OPEN_MODES, default="both")
    ap.add_argument("--shots", action="store_true")
    ap.add_argument("--keep", action="store_true", help="keep the log folder")
    ap.add_argument("--run", choices=("all", "core", "windows", "reeval"),
                    default="all")
    ap.add_argument("--variant", choices=("v3", "v3.1"),
                    help="v3 = core + windows, v3.1 = core + re-eval")
    ap.add_argument("--tutorial", action="store_true",
                    help="run the tutorial (demos + try moves) instead")
    ap.add_argument("--order", type=int, choices=range(1, len(L.ORDERS) + 1))
    args = ap.parse_args()
    out = tempfile.mkdtemp(prefix="v3run-")
    L.LOG_DIR = out
    L.LOG_PATH = os.path.join(out, "slingshot_log.csv")
    L.EXP_PATH = os.path.join(out, "experiment_log.csv")
    L.ASSIGN_PATH = os.path.join(out, "assignments.csv")
    L.MAIN_DIR = os.path.join(out, "main")
    L.COUNTDOWN = 0.6
    L.use_theme("soft")
    root = L.tk.Tk()
    ns = types.SimpleNamespace(mouse=True, fingers=4, mode="slingshot",
                               participant="EXT901", session="test", order=args.order,
                               open=args.open, theme="soft",
                               no_practice=False)
    app = L.App(root, ns)
    pad = FakePad()
    app.source, app.need, app.input_name, app.cg = pad, 4, "fake4", None
    app.gestures = []
    app.configure()
    # the set follows the variant (2026-12-01 night): v3 = core + windows,
    # v3.1 = core + re-eval; --run picks the whole set or one part of it
    var = args.variant or ("v3" if args.run == "windows" else "v3.1")
    app.home_variant = var
    L.set_variant(var)
    app.configure()
    app.pick_experiment({"all": 0, "core": 5, "windows": 6, "reeval": 6}[args.run])
    robot = Robot(app, pad, args.open, out if args.shots else None)
    root.after(500, app.start_tutorial if args.tutorial else app.start_session)
    root.after(600, robot.tick)
    t0 = time.time()
    root.mainloop()
    took = time.time() - t0
    rows = list(csv.DictReader(open(L.EXP_PATH, newline="")))
    gest = list(csv.DictReader(open(L.LOG_PATH, newline="")))
    print(f"logs: {out}  ({took:.0f} s, version {L.VERSION}, open {args.open})")
    print(f"layout: {rows[0]['setup'] if rows else '-'}")
    bad = []
    n_plan = 0 if args.tutorial else sum(len(r["seq"]) for r in app.plan
                                         if not r.get("tutorial"))
    if len(rows) != n_plan:
        bad.append(f"{len(rows)} rows, plan has {n_plan}")
    for r in rows:
        sl = r["condition"] == "slingshot"
        if sl and r["step"] == "4" and r["errors"] != "1":
            bad.append(f"step 4 errors {r['errors']}: {r['to']} {r['path']}")
        if sl and r["step"] == "6" and r["cancels"] != "1":
            bad.append(f"step 6 cancels {r['cancels']}")
        if sl and r["step"] not in ("4", "6") and (r["errors"] != "0" or r["cancels"] != "0"):
            bad.append(f"step {r['step']} errors {r['errors']} cancels {r['cancels']}")
        if r["condition"] == "sequential" and (r["errors"] != "0" or r["cancels"] != "0"
                                               or r["layer"] != "1"):
            bad.append(f"sequential step {r['step']}: errors {r['errors']} "
                       f"cancels {r['cancels']} layer {r['layer']}")
        if sl and r["layer"] == "2" and not r["open_s"]:
            bad.append(f"layer 2 without open_s: {r}")
        if r["path"].split()[-1:] != [r["to"]] and r["from"] != r["to"]:
            bad.append(f"path {r['path']} does not end at {r['to']}")
    print(f"order: {rows[0]['order'] if rows else '-'}")
    for module in ("core", "D", "R"):
        for tech, group in (("linear", None), ("mission", None), ("switcher", None),
                            ("slingshot", None), ("slingshot", "R:v3"),
                            ("slingshot", "R:v3.1"), ("slingshot", "R:lift"),
                            ("sequential", None)):
            m = [r for r in rows if r["condition"] == tech
                 and r["practice"] == "0" and r["module"] == module
                 and (group is None and r["group"] not in ("R:v3", "R:v3.1", "R:lift")
                      or r["group"] == group)]
            if m:
                ts = [float(r["time_s"]) for r in m]
                name = f"{tech}{' ' + group[2:] if group else ''}"
                print(f"{module:4s} {name:14s} measured {len(m)}  mean time_s "
                      f"{sum(ts) / len(ts):.2f}"
                      f"  layer 2 {sum(r['layer'] == '2' for r in m)}"
                      f"  same-desktop {sum(r['distance'] == '0' for r in m)}"
                      f"  open {sorted({r['open_mode'] for r in m})}"
                      f"  version {sorted({r['version'] for r in m})}")
    sel = [g for g in gest if g["result"] == "select"]
    print(f"gestures {len(gest)}  selects {len(sel)}  layer-2 selects "
          f"{sum(g['layer'] == '2' for g in sel)}  to labels e.g. "
          f"{sorted({g['to'] for g in sel})[:8]}")
    print("FAIL:\n  " + "\n  ".join(bad[:20]) if bad else "all rows ok")
    if not args.keep and not args.shots and not bad:
        shutil.rmtree(out)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
