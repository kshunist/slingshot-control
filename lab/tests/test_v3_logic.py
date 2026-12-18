"""Slingshot Lab v3: NodeLogic (layer 1 / layer 2 judgement) without Tk.

Run from 03_lab:  python3.14 tests/test_v3_logic.py   (or: -m pytest tests)
Fake centroids at 120 Hz on a fake clock; the layout is free_setup()
(desktops 1-8 with 2 1 3 0 4 1 3 2 windows; desktop 4 is empty).
"""
import importlib.util
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "lab3", os.path.join(HERE, "..", "slingshot_lab_v3.py"))
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)

DT = 1 / 120
ANCHOR = (0.5, 0.5)


class Run:
    """A NodeLogic with a clock and a record of what it reported."""

    def __init__(self, mode="both", layout="arc"):
        L.CHILD_LAYOUT = layout  # "arc" (default) or the older "row" / "fan"
        L.set_open_mode(mode)
        L.apply_setup(L.free_setup())
        self.picks, self.cancels = [], []
        self.logic = L.NodeLogic(
            lambda s, p, d, i: self.picks.append((s, i)),
            lambda p, d, i: self.cancels.append(i))
        self.t = 0.0

    def frame(self, pull):
        """One frame with the hand at pull (pad widths, y up, from ANCHOR)."""
        x, y = ANCHOR[0] + pull[0], ANCHOR[1] + pull[1] * L.PAD_ASPECT
        self.logic.update((x, y), self.t)
        self.t += DT

    def move(self, a, b, secs):
        if not self.logic.active:
            self.frame(a)  # the touch: the anchor is where the hand starts
        n = max(1, round(secs / DT))
        for k in range(1, n + 1):
            self.frame((a[0] + (b[0] - a[0]) * k / n, a[1] + (b[1] - a[1]) * k / n))
        return b

    def hold(self, p, secs):
        for _ in range(max(1, round(secs / DT))):
            self.frame(p)
        return p

    def release(self):
        self.logic.update(None, self.t)
        self.t += DT

    def last(self):
        return self.picks[-1] if self.picks else None


def pull_for(angle, length):
    """Hand travel that launches toward angle (degrees, 0 = right, 90 = up)."""
    a = math.radians(angle)
    return (-math.cos(a) * length, -math.sin(a) * length)


def add(p, q):
    return (p[0] + q[0], p[1] + q[1])


def open_on(r, d, length=0.24):
    """Pull toward node d past OPEN_PULL (pull mode opens layer 2)."""
    p = r.move((0, 0), pull_for(L.MENU[d]["angle"], length), 0.15)
    r.hold(p, L.OPEN_SETTLE + 0.05)  # the windows fan out, the origin settles
    assert r.logic.layer == 2 and r.logic.node == d, (d, r.logic.layer, r.logic.node)
    return p


MULTI = [d for d in L.SLOTS if len(L.CHILDREN[d]) > 1]
SINGLE = [d for d in L.SLOTS if len(L.CHILDREN[d]) == 1]


# -- layer 1 -----------------------------------------------------------------------
def test_layout():
    assert len(L.SLOTS) == L.L1_COUNT == 8
    assert L.SLOTS == [1, 2, 3, 4, 5, 6, 7, 8] and L.APPS == {}
    assert [L.n_windows(d) for d in L.SLOTS] == [2, 1, 3, 0, 4, 1, 3, 2]
    assert abs(L.DIRECTIONS[0] - 180) < 1e-9 and abs(L.DIRECTIONS[-1]) < 1e-9
    assert L.wlabel(L.CHILDREN[3][1]) == "3.2" and L.wlabel(L.CHILDREN[2][0]) == "2"
    assert L.item_title(L.CHILDREN[5][3]) == "Desktop 5 – Window 4"
    empty = L.CHILDREN[4][0]  # the empty desktop: one stand-in item
    assert empty in L.EMPTY and L.item_title(empty) == "Desktop 4"
    assert L.wlabel(empty) == "4" and L.child_angles(4) == []


def test_d_layouts_have_an_empty_desktop():
    for n in range(1, 30):
        s = L.d_setup(n)
        assert sorted(s["windows"].values()) == sorted(L.D_WIN_POOL)
        assert 0 in s["windows"].values() and not s["apps"]


def test_every_node_straight():
    for mode in L.OPEN_MODES:
        for k, d in enumerate(L.SLOTS):
            r = Run(mode)
            p = r.move((0, 0), pull_for(L.DIRECTIONS[k], 0.11), 0.12)
            r.hold(p, 0.1)  # shorter than a dwell
            r.release()
            assert r.last() and r.last()[0] == (d, None), (mode, d, r.picks)
            assert r.last()[1]["layer"] == 1 and r.last()[1]["open_s"] is None


def test_node_boundary_and_hysteresis():
    a0, a1 = L.DIRECTIONS[0], L.DIRECTIONS[1]
    mid = (a0 + a1) / 2
    for off, want in ((+1.5, 1), (-1.5, 2)):  # nearest node either side
        r = Run("pull")
        p = r.move((0, 0), pull_for(mid + off, 0.11), 0.12)
        r.hold(p, 0.1)
        r.release()
        assert r.last()[0] == (want, None), (off, r.picks)
    # aimed at node 1, then a little past the middle: kept (the held node
    # gets ANGLE_HYSTERESIS on its distance, so the border moves by half)
    r = Run("pull")
    p = r.move((0, 0), pull_for(a0, 0.11), 0.12)
    p = r.move(p, pull_for(mid - L.ANGLE_HYSTERESIS / 2 + 1.0, 0.11), 0.1)
    r.hold(p, 0.08)
    r.release()
    assert r.last()[0] == (1, None), r.picks


def test_cancels():
    r = Run()  # released in the dead zone
    r.hold(r.move((0, 0), pull_for(90, 0.03), 0.05), 0.1)
    r.release()
    assert not r.picks and len(r.cancels) == 1
    r = Run()  # pulled up (launch down)
    r.hold(r.move((0, 0), (0.0, 0.12), 0.1), 0.1)
    r.release()
    assert not r.picks and len(r.cancels) == 1
    r = Run()  # past the right end of the arc by more than CANCEL_ANGLE
    r.hold(r.move((0, 0), pull_for(-(L.CANCEL_ANGLE + 5), 0.12), 0.1), 0.1)
    r.release()
    assert not r.picks and len(r.cancels) == 1
    r = Run()  # past it by less: still the last node
    r.hold(r.move((0, 0), pull_for(-(L.CANCEL_ANGLE - 5), 0.12), 0.1), 0.1)
    r.release()
    assert r.last()[0] == (L.SLOTS[-1], None)


# -- opening layer 2 ---------------------------------------------------------------
def test_dwell_opens():
    for d in MULTI:
        r = Run("dwell")
        p = r.move((0, 0), pull_for(L.MENU[d]["angle"], 0.11), 0.12)
        r.hold(p, 0.15)
        assert r.logic.layer == 1  # not yet
        r.hold(p, L.DWELL + 0.15)
        assert r.logic.layer == 2 and r.logic.node == d
        r.release()
        s, info = r.last()
        assert s[0] == d and info["layer"] == 2 and info["open_s"] > L.DWELL


def test_dwell_not_while_sweeping():
    r = Run("dwell")  # sweep across the arc without resting: never opens
    p = r.move((0, 0), pull_for(180, 0.11), 0.1)
    for a in range(180, -1, -6):
        p = r.move(p, pull_for(a, 0.11), 0.03)
    assert r.logic.first_open is None


def test_pull_opens_dwell_mode_does_not():
    d = MULTI[0]
    r = Run("pull")
    open_on(r, d)
    r = Run("dwell")  # the same quick long pull, released before a dwell
    p = r.move((0, 0), pull_for(L.MENU[d]["angle"], 0.24), 0.15)
    r.hold(p, 0.1)
    assert r.logic.layer == 1
    r.release()
    assert r.last()[0] == (d, None) and r.last()[1]["open_s"] is None


def test_single_window_never_opens():
    for mode in L.OPEN_MODES:
        for d in SINGLE:
            r = Run(mode)
            p = r.move((0, 0), pull_for(L.MENU[d]["angle"], 0.24), 0.15)
            r.hold(p, 0.8)
            assert r.logic.layer == 1, (mode, d)


# -- layer 2 -----------------------------------------------------------------------
def test_fan_every_window():
    for d in MULTI:
        angs = L.child_angles(d)
        mid = L.MENU[d]["angle"]  # fanned around the node's outward direction
        assert all(L.angle_diff(a, mid) <= L.CHILD_SPAN / 2 + 1e-9
                   for a in angs), (d, angs)
        for k, a in enumerate(angs):
            r = Run("pull", "fan")
            p = open_on(r, d)
            p = r.move(p, add(p, pull_for(a, 0.05)), 0.1)  # aim = 0.075 > dead
            r.hold(p, 0.1)
            r.release()
            s, info = r.last()
            assert s == (d, L.CHILDREN[d][k]), (d, k, s)
            assert info["layer"] == 2 and info["backs"] == 0


def test_fan_small_move_is_the_desktop():
    d = MULTI[0]
    r = Run("pull", "fan")
    p = open_on(r, d)
    a = L.child_angles(d)[0]
    p = r.move(p, add(p, pull_for(a, 0.6 * L.CHILD_DEAD / L.CHILD_GAIN)), 0.05)
    r.hold(p, 0.1)
    r.release()
    assert r.last()[0] == (d, None) and r.last()[1]["layer"] == 2


def test_fan_back_to_layer1_and_reopen():
    d = 5
    r = Run("pull", "fan")
    p = open_on(r, d)
    back = pull_for(L.MENU[d]["angle"], -(L.BACK_PULL + 0.08))  # toward anchor,
    # below OPEN_PULL (v3.1 lowered it to 0.17)
    p = r.move(p, add(p, back), 0.1)
    r.hold(p, 0.05)
    assert r.logic.layer == 1 and r.logic.backs == 1
    r.hold(p, 0.6)  # below OPEN_PULL now: no reopening by itself
    assert r.logic.layer == 1
    p = r.move(p, pull_for(L.MENU[d]["angle"], 0.25), 0.1)
    r.hold(p, 0.05)
    assert r.logic.layer == 2  # pulled again: open again
    r.release()
    s, info = r.last()
    assert s == (d, None) and info["backs"] == 1 and info["snaps"] == 0


def test_row_overshoot_past_the_line_is_not_an_aim():
    d = 5  # pull mode: the hand runs on past OPEN_PULL, then stops: the row
    r = Run("pull", "row")  # starts on the front window = what layer 1 gives
    p = r.move((0, 0), pull_for(L.MENU[d]["angle"], 0.27), 0.15)
    r.hold(p, 0.2)
    r.release()
    assert r.last()[0] == (d, L.CHILDREN[d][0]), r.picks


def test_row_starts_on_the_front_window():
    d = next(d for d in MULTI if len(L.CHILDREN[d]) >= 3)
    for f in range(len(L.CHILDREN[d])):
        r = Run("pull", "row")
        r.logic.front = lambda _d, f=f: L.CHILDREN[d][f]
        p = open_on(r, d)
        r.hold(p, 0.05)
        assert r.logic.child == L.CHILDREN[d][f]
        p = r.move(p, add(p, (L.ROW_STEP, 0)), 0.1)  # one step right
        r.hold(p, 0.1)
        r.release()
        assert r.last()[0] == (d, L.CHILDREN[d][min(f + 1, len(L.CHILDREN[d]) - 1)])


def test_fan_overshoot_past_the_line_is_not_an_aim():
    d = 5
    r = Run("pull", "fan")
    p = r.move((0, 0), pull_for(L.MENU[d]["angle"], 0.27), 0.15)
    r.hold(p, 0.2)
    r.release()
    assert r.last()[0] == (d, None), r.picks


def test_fan_moving_inward_sideways_is_not_back():
    d = 3  # a sideways move inside the fan picks a window, not layer 1
    r = Run("pull", "fan")
    p = open_on(r, d)
    p = r.move(p, add(p, pull_for(L.child_angles(d)[-1], 0.05)), 0.1)
    r.hold(p, 0.05)
    assert r.logic.layer == 2 and r.logic.child == L.CHILDREN[d][-1]


def test_fan_release_lookback():
    d = 7
    r = Run("pull", "fan")
    p = open_on(r, d)
    p = r.move(p, add(p, pull_for(L.child_angles(d)[0], 0.05)), 0.1)
    r.hold(p, 0.1)
    r.hold(add(p, (0.2, 0.2)), 0.025)  # fingers lifting drag the centroid
    r.release()
    assert r.last()[0] == (d, L.CHILDREN[d][0]), r.picks


def test_snap_changes_counted():
    r = Run("pull")
    p = r.move((0, 0), pull_for(L.DIRECTIONS[0], 0.11), 0.1)
    p = r.move(p, pull_for(L.DIRECTIONS[3], 0.11), 0.2)  # nodes 1 -> 4
    r.hold(p, 0.1)
    r.release()
    s, info = r.last()
    assert s == (4, None) and info["snaps"] == 3, info


# -- layer 2 as a row (CHILD_LAYOUT "row", the default since 2026-11-29) -------
def row_hand(d, k, start=0):
    """Sideways hand travel that aims at window k of desktop d, the pick
    starting on window `start` (the front window; 0 here, no App)."""
    return ((k - start) * L.ROW_STEP, 0.0)


def test_row_every_window_same_motion_everywhere():
    for d in MULTI:  # the same sideways move picks the same window anywhere
        for k in range(len(L.CHILDREN[d])):
            r = Run("pull", "row")
            p = open_on(r, d)
            p = r.move(p, add(p, row_hand(d, k)), 0.1)
            r.hold(p, 0.1)
            r.release()
            s, info = r.last()
            assert s == (d, L.CHILDREN[d][k]), (d, k, s)
            assert info["layer"] == 2 and info["backs"] == 0


def test_row_holds_near_halfway():
    d = next(d for d in MULTI if len(L.CHILDREN[d]) >= 3)
    r = Run("pull", "row")
    p = open_on(r, d)
    p = r.move(p, add(p, row_hand(d, 0)), 0.1)
    r.hold(p, 0.05)
    assert r.logic.child == L.CHILDREN[d][0]
    # just past halfway to window 2: still window 1 (ROW_HOLD)
    p = r.move(p, add(p, ((0.5 + L.ROW_HOLD / 2) * L.ROW_STEP, 0)), 0.1)
    r.hold(p, 0.1)
    assert r.logic.child == L.CHILDREN[d][0]
    p = r.move(p, add(p, (0.5 * L.ROW_STEP, 0)), 0.1)
    r.hold(p, 0.1)
    assert r.logic.child == L.CHILDREN[d][1]


def test_row_up_is_back_down_is_not():
    d = MULTI[0]
    r = Run("pull", "row")
    p = open_on(r, d)
    p = r.move(p, add(p, (0, -0.08)), 0.1)  # on down: still the row
    r.hold(p, 0.05)
    assert r.logic.layer == 2
    p = r.move(p, add(p, (0, 0.08 + L.ROW_BACK + 0.02)), 0.1)  # up: back
    r.hold(p, 0.05)
    assert r.logic.layer == 1 and r.logic.backs == 1


# -- layer 2 as widening slices on the same aim (CHILD_LAYOUT "arc") ----------
def to_angle(r, p, angle, secs=0.08, length=0.11):
    """Turn the hand so the launch angle is `angle` (degrees)."""
    return r.move(p, pull_for(angle, length), secs)


def aim_slice(r, d, k):
    """Aim at node d (its middle first: it grows), then at the middle of
    its window slice k in the grown layout."""
    p = r.move((0, 0), pull_for(L.MENU[d]["angle"], 0.11), 0.1)
    r.hold(p, 0.02)
    a0, a1 = r.logic.layout()[d]
    n = len(L.CHILDREN[d])
    return to_angle(r, p, a0 - (a0 - a1) * (k + 0.5) / n - r.logic.offset)


def window_angle(r, j):
    """Launch angle that aims at window j once open."""
    lg = r.logic
    return lg.arc_left - (j + 0.5) * L.SLICE_ANGLE - lg.offset


def opened(d, k=0):
    r = Run("dwell")
    p = aim_slice(r, d, k)
    p = r.hold(p, L.DWELL + 0.1)
    assert r.logic.layer == 2 and r.logic.child == L.CHILDREN[d][k], (d, k)
    return r, p


def test_arc_lit_slice_is_the_window_that_opens():
    for d in MULTI:
        for k in range(len(L.CHILDREN[d])):
            r = Run("dwell")
            p = aim_slice(r, d, k)
            r.hold(p, 0.03)
            assert r.logic.layer == 1 and r.logic.node == d, (d, k, r.logic.node)
            assert r.logic.slice == k, (d, k, r.logic.slice)
            r.hold(p, L.DWELL + 0.1)
            assert r.logic.layer == 2 and r.logic.child == L.CHILDREN[d][k]
            r.release()
            s, info = r.last()
            assert s == (d, L.CHILDREN[d][k]) and info["layer"] == 2


def test_arc_grown_segment_holds_the_aim():
    d = 5  # past its usual edge, still the aimed node (ARC_FOCUS)
    r = Run("dwell")
    p = r.move((0, 0), pull_for(L.MENU[d]["angle"], 0.11), 0.1)
    t, c = L.ANGLE_TOLERANCE, L.MENU[d]["angle"]
    p = to_angle(r, p, c + t * (L.ARC_FOCUS + 1) / 2)
    r.hold(p, 0.03)
    assert r.logic.node == d
    p = to_angle(r, p, c + t * L.ARC_FOCUS + L.ANGLE_HYSTERESIS / 2 + 2)
    r.hold(p, 0.03)
    assert r.logic.node == 4


def test_arc_turn_on_to_every_window():
    for d in MULTI:  # open on window 1, then turn: window 1 is always left
        for j in range(len(L.CHILDREN[d])):
            r, p = opened(d, 0)
            p = to_angle(r, p, window_angle(r, j), 0.15)
            r.hold(p, 0.1)
            r.release()
            assert r.last()[0] == (d, L.CHILDREN[d][j]), (d, j, r.last()[0])


def test_arc_holds_near_a_border():
    d = next(d for d in MULTI if len(L.CHILDREN[d]) >= 2)
    r, p = opened(d, 0)
    border = window_angle(r, 0) - 0.5 * L.SLICE_ANGLE  # window 1 | window 2
    p = to_angle(r, p, border - L.SLICE_HOLD * L.SLICE_ANGLE / 2, 0.1)
    r.hold(p, 0.1)
    assert r.logic.child == L.CHILDREN[d][0]  # still window 1
    p = to_angle(r, p, border - 0.5 * L.SLICE_ANGLE, 0.1)
    r.hold(p, 0.1)
    assert r.logic.child == L.CHILDREN[d][1]


def test_arc_past_an_end_is_the_next_desktop():
    """The user's case (2026-11-29): desktop 3 with 4 windows open; turning
    a little past window 4 must give desktop 4, not 5 - the stretched
    segment pushes its neighbours aside, they keep their length."""
    L.apply_setup(L.setup_tree([1, 1, 4, 1, 1, 1, 1, 1]))
    for k, side, want in ((3, -1, 4), (0, +1, 2)):
        r = Run("dwell")
        L.apply_setup(L.setup_tree([1, 1, 4, 1, 1, 1, 1, 1]))
        p = aim_slice(r, 3, k)
        p = r.hold(p, L.DWELL + 0.1)
        assert r.logic.layer == 2
        end = window_angle(r, k) + side * (0.5 * L.SLICE_ANGLE + L.ARC_BACK + 3)
        p = to_angle(r, p, end, 0.12)
        r.hold(p, 0.12)  # past RELEASE_LOOKBACK
        assert r.logic.layer == 1 and r.logic.node == want, (k, r.logic.node)
        r.release()
        assert r.last()[0] == (want, None)
    L.apply_setup(L.free_setup())


def test_arc_pull_held_at_the_edge_does_not_flicker():
    """2026-11-30 (user's recording): a pull held near the dead zone's edge
    opened and closed the windows over and over. It must open once."""
    import random
    d = MULTI[0]
    a = L.MENU[d]["angle"]
    for base in (0.042, 0.048, 0.052):
        r = Run("both")
        r.move((0, 0), pull_for(a, 0.07), 0.1)
        rng = random.Random(2)
        flips, last = 0, (r.logic.layer, r.logic.node)
        for _ in range(360):  # 3 s, centroid noise
            r.frame(pull_for(a + rng.uniform(-1, 1), base + rng.uniform(-0.006, 0.006)))
            now = (r.logic.layer, r.logic.node)
            flips += now != last
            last = now
        assert flips <= 1, (base, flips)


def test_arc_far_desktop_without_letting_go():
    """Open desktop 3 (4 windows), then turn on toward desktop 7, which the
    stretch had squeezed: it takes over (2026-11-29, user)."""
    L.apply_setup(L.setup_tree([1, 1, 4, 1, 1, 1, 1, 1]))
    r = Run("dwell")
    L.apply_setup(L.setup_tree([1, 1, 4, 1, 1, 1, 1, 1]))
    p = aim_slice(r, 3, 3)
    p = r.hold(p, L.DWELL + 0.1)
    assert r.logic.layer == 2
    p = to_angle(r, p, L.MENU[7]["angle"], 0.3)  # the hand toward 7
    r.hold(p, 0.12)
    assert r.logic.layer == 1 and r.logic.node == 7, (r.logic.layer, r.logic.node)
    assert r.logic.frozen is None and r.logic.offset == 0.0
    r.release()
    assert r.last()[0] == (7, None)
    L.apply_setup(L.free_setup())


def test_arc_layout_neighbours_keep_length_far_ones_shrink():
    L.apply_setup(L.setup_tree([1, 1, 4, 1, 1, 1, 1, 1]))
    t = L.ANGLE_TOLERANCE
    pad = L.NEIGHBOR_PAD  # v3.1: the neighbours of an opened desktop are longer
    lay = L.arc_layout(3, L.MENU[3]["angle"], 4 * L.SLICE_ANGLE / 2, pad=pad)
    w = {d: a0 - a1 for d, (a0, a1) in lay.items()}
    assert abs(w[3] - 4 * L.SLICE_ANGLE) < 1e-6
    edge = L.arc_edge()
    hi, lo = 90 + L.ARC_SPAN / 2 + edge, 90 - L.ARC_SPAN / 2 - edge
    # the neighbours keep their length (with pad) as far as there is room
    assert abs(w[2] - max(0.0, min(2 * t + pad, hi - lay[3][0]))) < 1e-6, w
    assert abs(w[4] - max(0.0, min(2 * t + pad, lay[3][1] - lo))) < 1e-6, w
    assert w[1] < 2 * t  # the farthest on the short side gives way
    spans = sorted(lay.values(), reverse=True)
    assert all(abs(p[1] - q[0]) < 1e-6 for p, q in zip(spans, spans[1:]))
    L.apply_setup(L.free_setup())


def test_v31_layout_meets_the_arc_ends():
    """v3.1 (user, 2026-12-01 night): aiming or opening an end desktop swung
    the whole arc past the ends. Now every layout stays inside the rest
    arc's ends (desktops 1 and 8 keep their full segments), the
    segments meet both ends, and aiming one never makes another vanish."""
    L.set_variant("v3.1")
    t = L.ANGLE_TOLERANCE
    e = L.arc_edge()  # the rest arc's own ends (end desktops point flat)
    lo, hi = 90 - L.ARC_SPAN / 2 - e, 90 + L.ARC_SPAN / 2 + e
    rest = L.arc_layout()
    assert abs(rest[L.SLOTS[0]][0] - hi) < 1e-6 and abs(rest[L.SLOTS[-1]][1] - lo) < 1e-6
    for f in L.SLOTS:
        lays = [L.arc_layout(f, L.MENU[f]["angle"], t * L.ARC_FOCUS)]
        for n in (2, 3, 4):  # opened with n windows, under the aim
            lays.append(L.arc_layout(f, L.MENU[f]["angle"],
                                     n * L.SLICE_ANGLE / 2, pad=L.NEIGHBOR_PAD))
        for j, lay in enumerate(lays):
            spans = sorted(lay.values(), reverse=True)
            # an opened window arc may run half a slice past an end
            top, bottom = max(hi, lay[f][0]), min(lo, lay[f][1])
            assert abs(spans[0][0] - top) < 1e-6 and abs(spans[-1][1] - bottom) < 1e-6, (f, j, lay)
            assert all(abs(p[1] - q[0]) < 1e-6 for p, q in zip(spans, spans[1:]))
            if j == 0:  # layer 1: all still there
                assert min(a - b for a, b in spans) > 0.3 * 2 * t, (f, lay)


def test_arc_letting_go_to_the_middle_cancels():
    r, p = opened(5, 0)
    p = r.move(p, (0.0, 0.0), 0.1)  # back to the dead zone
    r.hold(p, 0.15)  # (the smoothed pull needs a moment to get past the
    r.release()      # hysteresis edge, DEAD_ZONE - DEAD_HYSTERESIS)
    assert r.cancels and r.logic.layer == 0


def test_d_layout_spread():
    for n in range(1, 60):  # windowed desktops: one per part, never adjacent
        s = L.d_setup(n)
        multi = sorted(d for d, c in s["windows"].items() if c >= 2)
        assert len(multi) == 3, (n, s["windows"])
        assert multi[0] <= 3 and 4 <= multi[1] <= 6 and multi[2] >= 7, (n, multi)
        assert all(b - a >= 2 for a, b in zip(multi, multi[1:])), (n, multi)
        assert sorted(s["windows"].values()) == sorted(L.D_WIN_POOL)


def test_variant_v3_keeps_the_experiment_day_version():
    """v3 = the Experiment Day values (v3-aabda9, 3 core blocks);
    v3.1 = other values, another version (2026-12-01)."""
    L.CHILD_LAYOUT = "arc"        # other tests leave these changed
    L.set_open_mode("both")
    L.LOOK = "classic"   # the Experiment Day look (the icons look is in the version)
    L.set_variant("v3")  # core is 3 blocks now: the Experiment Day's 3-block version
    assert L.VERSION == "v3-aabda9", L.VERSION
    L.LOOK = "icons"
    L.set_variant("v3")
    assert L.VERSION != "v3-aabda9"  # same values, new look: its own version
    assert (L.SLICE_ANGLE, L.ARC_BACK, L.DWELL) == (22.0, 15.0, 0.28)
    L.set_variant("v3.1")
    assert L.VERSION != "v3-aabda9" and L.SLICE_ANGLE == 27.0


def test_v31_overshoot_past_the_window_arc_keeps_the_edge_window():
    """v3.1 fix 1: a slip a little past the last window (here 17 degrees,
    inside the wider ARC_BACK) still picks that window, not the
    neighbouring desktop (v3: the neighbour - a third of the wrong picks)."""
    for variant, want_window in (("v3", False), ("v3.1", True)):
        L.set_variant(variant)
        L.apply_setup(L.setup_tree([1, 1, 4, 1, 1, 1, 1, 1]))
        r = Run("dwell")
        L.apply_setup(L.setup_tree([1, 1, 4, 1, 1, 1, 1, 1]))
        p = aim_slice(r, 3, 3)
        p = r.hold(p, L.DWELL + 0.1)
        assert r.logic.layer == 2
        p = to_angle(r, p, window_angle(r, 3) - (0.5 * L.SLICE_ANGLE + 17), 0.12)
        r.hold(p, 0.12)
        r.release()
        got = r.last()[0]
        if want_window:
            assert got == (3, L.CHILDREN[3][3]), (variant, got)
        else:
            assert got == (4, None), (variant, got)
    L.set_variant("v3.1")
    L.apply_setup(L.free_setup())


def test_v31_aim_stays_put_when_windows_open():
    """v3.1 (user, 2026-12-01): opening layer 2 must not turn the aim -
    the window arc goes under the aim (ARC_ANCHOR 1). The aim moves at
    most the SLICE_EDGE nudge (off a slice border) - unless the window arc
    would run past the layer-1 arc's ends (arc_edge, 2026-12-01 night):
    then it stops at the end and the aim moves to its window."""
    L.set_variant("v3.1")
    for d in MULTI:
        for k in range(len(L.CHILDREN[d])):
            r = Run("dwell")
            p = aim_slice(r, d, k)
            r.hold(p, 0.03)
            before = r.logic.shown()
            r.hold(p, L.DWELL + 0.1)
            assert r.logic.layer == 2 and r.logic.child == L.CHILDREN[d][k]
            moved = abs(L.sdiff(r.logic.shown(), before))
            # at most the SLICE_EDGE nudge that keeps the aim off a slice border
            limit = L.SLICE_EDGE * L.SLICE_ANGLE + 0.5
            a0, a1 = r.logic.layout()[d]
            over = L.arc_edge()
            at_end = (a0 >= 90 + L.ARC_SPAN / 2 + over - 0.5
                      or a1 <= 90 - L.ARC_SPAN / 2 - over + 0.5)
            assert moved <= limit or at_end, (d, k, moved)


def test_v31_window_arc_stays_inside_the_desktop_arc():
    """User, 2026-12-01 night: desktop 8's windows ran far below the arc;
    the opened window arc never goes past the layer-1 arc's ends."""
    L.set_variant("v3.1")
    for d in MULTI:
        for k in range(len(L.CHILDREN[d])):
            r = Run("click")
            p = aim_slice(r, d, k)
            r.logic.press()
            r.hold(p, 0.05)
            assert r.logic.layer == 2 and r.logic.child == L.CHILDREN[d][k], (d, k)
            a0, a1 = r.logic.layout()[d]
            over = L.arc_edge()  # where the rest arc ends
            assert a0 <= 90 + L.ARC_SPAN / 2 + over + 1e-6, (d, k, a0)
            assert a1 >= 90 - L.ARC_SPAN / 2 - over - 1e-6, (d, k, a1)
    L.set_open_mode("both")


def test_v31_end_desktops_open_to_the_end():
    """User, 2026-12-01 night: desktop 1 / 8's window arc always runs half
    a slice past the end (its end window's middle flat), wherever the aim
    was on the desktop when it opened."""
    L.set_variant("v3.1")
    half = L.arc_edge()
    for d in (L.SLOTS[0], L.SLOTS[-1]):
        if d not in MULTI:
            continue
        for k in range(len(L.CHILDREN[d])):
            r = Run("click")
            p = aim_slice(r, d, k)
            r.logic.press()
            r.hold(p, 0.05)
            assert r.logic.child == L.CHILDREN[d][k], (d, k)
            a0, a1 = r.logic.layout()[d]
            if d == L.SLOTS[0]:
                assert abs(a0 - (90 + L.ARC_SPAN / 2 + half)) < 1e-6, (d, k, a0)
            else:
                assert abs(a1 - (90 - L.ARC_SPAN / 2 - half)) < 1e-6, (d, k, a1)
    L.set_open_mode("both")


def test_v31_back_in_the_middle_lets_the_stretch_go():
    """User's recording, 2026-12-01 night: after opening, coming back to
    the middle left the arc stretched until the fingers lifted."""
    L.set_variant("v3.1")
    d = MULTI[0]
    r = Run("click")
    p = aim_slice(r, d, 0)
    r.logic.press()
    r.hold(p, 0.05)
    assert r.logic.layer == 2 and r.logic.frozen
    p = r.move(p, (0.0, 0.0), 0.1)
    r.hold(p, 0.15)
    assert r.logic.active and r.logic.layer == 0
    assert r.logic.frozen is None and r.logic.layout() == L.arc_layout()
    L.set_open_mode("both")


def test_home_opening_follows_the_variant():
    """v3.1 opens with a click on Home and in core too (the Expand row is
    gone); v3 rests / pulls as on Experiment Day; --open wins."""
    class App:
        open_arg = None
    a = App()
    for v, want in (("v3.1", L.R_OPEN), ("v3", "both")):
        a.home_variant = v
        assert L.App.home_open(a) == want
    a.open_arg = "thumb"
    assert L.App.home_open(a) == "thumb"


def test_click_mode_opens_only_on_a_click():
    """OPEN_MODE click (F5, 2026-12-01): resting or pulling far does not
    open; a trackpad click opens the aimed desktop on the lit slice."""
    L.set_variant("v3.1")
    for d in MULTI:
        for k in range(len(L.CHILDREN[d])):
            r = Run("click")
            p = aim_slice(r, d, k)
            p = r.hold(p, L.DWELL + 0.3)              # rest: nothing
            assert r.logic.layer == 1, (d, k)
            r.logic.press()
            r.hold(p, 0.1)   # > RELEASE_LOOKBACK: the release reads 0.05 s back
            assert r.logic.layer == 2 and r.logic.child == L.CHILDREN[d][k], (d, k)
            r.release()
            s, info = r.last()
            assert s == (d, L.CHILDREN[d][k]) and info["open_mode"] == "click"
    L.set_open_mode("both")


class Grip:
    """The App's finger handling for OPEN_MODE thumb, without Tk."""

    def __init__(self, r):
        self.r, self.logic, self.need = r, r.logic, 4

    def frame(self, pull, thumb=None, lift=False):
        """Four fingers around the hand (one lifted with lift), plus a
        thumb at thumb (pad offset from the hand) if given."""
        x, y = ANCHOR[0] + pull[0], ANCHOR[1] + pull[1] * L.PAD_ASPECT
        f = [(i, x + dx, y, "touch") for i, dx in
             enumerate((-0.06, -0.02, 0.02, 0.06)[:3 if lift else 4])]
        if thumb is not None:
            f.append((9, x + thumb[0], y + thumb[1], "touch"))
        f = L.App.thumb_grip(self, f, self.r.t)
        c = ((sum(q[1] for q in f) / len(f), sum(q[2] for q in f) / len(f))
             if len(f) >= self.need else None)
        self.logic.update(c, self.r.t)
        self.r.t += DT


def test_thumb_opens_without_moving_the_aim():
    """OPEN_MODE thumb (2026-12-01): resting does not open; a fifth finger
    touching down opens the aimed desktop; the aim stays on the four."""
    L.set_variant("v3.1")
    for d in MULTI:
        r = Run("thumb")
        g = Grip(r)
        p = pull_for(L.MENU[d]["angle"], 0.11)
        for k in range(30):
            g.frame((p[0] * k / 29, p[1] * k / 29))
        for _ in range(60):                      # 0.5 s rest: nothing
            g.frame(p)
        assert r.logic.layer == 1 and r.logic.node == d, d
        before = r.logic.shown()
        for _ in range(3):
            g.frame(p, thumb=(-0.15, -0.12))     # the thumb, far off
        assert r.logic.layer == 2 and r.logic.node == d, d
        a0, a1 = r.logic.layout()[d]
        over = L.arc_edge()
        at_end = (a0 >= 90 + L.ARC_SPAN / 2 + over - 0.5
                  or a1 <= 90 - L.ARC_SPAN / 2 - over + 0.5)
        assert abs(L.sdiff(r.logic.shown(), before)) < 1.0 or at_end, d
        for _ in range(12):
            g.frame(p)                            # thumb lifted: still held
        assert r.logic.active and r.logic.layer == 2
        g.frame(p, lift=True)                     # a grip finger lifted
        assert not r.logic.active and r.picks and r.picks[-1][0][0] == d
    L.set_open_mode("both")


def test_thumb_landing_with_the_grip_does_not_open():
    L.set_variant("v3.1")
    r = Run("thumb")
    g = Grip(r)
    d = MULTI[0]
    p = pull_for(L.MENU[d]["angle"], 0.11)
    g.frame((0, 0))
    g.frame((0, 0), thumb=(-0.15, -0.12))        # a fifth finger, at once
    for k in range(40):
        g.frame((p[0] * k / 39, p[1] * k / 39), thumb=(-0.15, -0.12))
    assert r.logic.layer == 1 and r.logic.node == d
    L.set_open_mode("both")


class LiftGrip:
    """The App's finger handling for OPEN_MODE lift (App.lift_aim), without
    Tk. ids: the finger ids down this frame (0-3 = the grip, 7 = a finger
    put back)."""

    def __init__(self, r):
        self.r, self.logic, self.need = r, r.logic, 4

    def frame(self, pull, ids=(0, 1, 2, 3)):
        x, y = ANCHOR[0] + pull[0], ANCHOR[1] + pull[1] * L.PAD_ASPECT
        spots = {0: -0.06, 1: -0.02, 2: 0.02, 3: 0.06, 7: 0.06}
        f = [(i, x + spots[i], y, "touch") for i in ids]
        c = L.App.lift_aim(self, f, self.r.t)
        self.logic.update(c, self.r.t)
        self.r.t += DT

    def frames(self, pull, secs, ids=(0, 1, 2, 3)):
        for _ in range(max(1, round(secs / DT))):
            self.frame(pull, ids)


def test_lift_three_fingers_stay_on_the_windows():
    """OPEN_MODE lift with LIFT_LAYERS (2026-12-03, R2's F8-F9): a finger up
    opens; three fingers never slip onto a neighbour (the end window holds),
    the middle picks nothing; the finger put back returns to the desktops."""
    L.set_variant("v3.1")
    for d in MULTI:
        r = Run("lift")
        g = LiftGrip(r)
        a = L.MENU[d]["angle"]
        p = pull_for(a, 0.11)
        g.frame((0, 0))
        g.frames(p, 0.3)
        assert r.logic.layer == 1 and r.logic.node == d, d
        g.frames(p, L.LIFT_CONFIRM + 0.05, ids=(0, 1, 2))      # little finger up
        assert r.logic.layer == 2 and r.logic.node == d, d
        far = 0.0 if a > 90 else 180.0                          # across the arc
        g.frames(pull_for(far, 0.11), 0.4, ids=(0, 1, 2))
        assert r.logic.layer == 2 and r.logic.node == d, (d, "slipped")
        assert r.logic.sel()[1] is not None, d                  # an end window
        g.frames((0, 0.0), 0.3, ids=(0, 1, 2))                 # the middle
        assert r.logic.sel() is None, d
        g.frames(p, 0.3, ids=(0, 1, 2))                         # out again
        assert r.logic.layer == 2 and r.logic.node == d, d
        g.frames(p, L.LIFT_CONFIRM + 0.05, ids=(0, 1, 2, 7))   # a finger back
        assert r.logic.layer == 1, (d, "finger back = desktops")
        other = L.SLOTS[(L.SLOTS.index(d) + 1) % len(L.SLOTS)]
        g.frames(pull_for(L.MENU[other]["angle"], 0.11), 0.4, ids=(0, 1, 2, 7))
        assert r.logic.node == other, d                         # free to aim again
        g.frames(pull_for(L.MENU[other]["angle"], 0.11), 0.1, ids=())
        assert r.picks and r.picks[-1][0][0] == other, d
    L.set_open_mode("both")


def test_lift_holds_a_desktop_with_nothing_to_open():
    L.set_variant("v3.1")
    d = SINGLE[0]
    r = Run("lift")
    g = LiftGrip(r)
    p = pull_for(L.MENU[d]["angle"], 0.11)
    g.frame((0, 0))
    g.frames(p, 0.3)
    g.frames(p, L.LIFT_CONFIRM + 0.05, ids=(0, 1, 2))
    assert r.logic.layer == 1 and r.logic.node == d
    other = L.SLOTS[(L.SLOTS.index(d) + 2) % len(L.SLOTS)]
    g.frames(pull_for(L.MENU[other]["angle"], 0.11), 0.4, ids=(0, 1, 2))
    assert r.logic.node == d, "three fingers hold the desktop"
    g.frames(p, 0.1, ids=())
    assert r.picks and r.picks[-1][0] == (d, None)
    L.set_open_mode("both")


def test_lift_version_moves_only_the_lift_blocks():
    L.set_variant("v3")
    L.set_open_mode("both")
    assert L.VERSION == "v3-669d2f"
    L.set_variant("v3.1")
    L.set_open_mode("click")
    assert L.VERSION == "v3-b33bd1"
    L.set_open_mode("lift")
    lift = L.VERSION
    assert lift not in ("v3-b33bd1", "v3-c153b1")
    L.set_open_mode("both")


def test_none_never_opens():
    L.set_variant("v3.1")
    r = Run("none")
    d = MULTI[0]
    p = r.move((0, 0), pull_for(L.MENU[d]["angle"], 0.30), 0.2)
    r.hold(p, 1.0)
    r.logic.press()
    r.hold(p, 0.1)
    assert r.logic.layer == 1
    r.release()
    assert r.last()[0] == (d, None)
    L.set_open_mode("both")


def test_click_on_a_single_window_desktop_is_not_kept():
    L.set_variant("v3.1")
    r = Run("click")
    one = next(d for d in L.SLOTS if len(L.CHILDREN[d]) == 1)
    p = r.move((0, 0), pull_for(L.MENU[one]["angle"], 0.11), 0.1)
    r.hold(p, 0.05)
    r.logic.press()                                # nothing to open here
    r.hold(p, 0.03)
    assert r.logic.layer == 1 and not r.logic.press_req
    d = MULTI[0]                                   # then turn to one with windows
    p = to_angle(r, p, L.MENU[d]["angle"], 0.15)
    r.hold(p, 0.3)
    assert r.logic.layer == 1                      # the old click does not open it
    L.set_open_mode("both")


def test_v31_opens_sooner():
    L.set_variant("v3.1")
    assert L.DWELL < 0.28 and L.OPEN_PULL < 0.20 and L.DWELL_SPEED > 0.30


def test_squeezed_dots_do_not_overlap():
    """2026-12-01 (user): the segments squeezed to dots at the ends sat on
    one angle, on top of the last segment. Now they line up outward."""
    L.set_variant("v3.1")
    L.apply_setup(L.setup_tree([1, 1, 4, 1, 1, 1, 1, 4]))
    r0 = 300.0  # px, the arc's radius
    for focus, n in ((3, 4), (8, 4), (1, 1)):
        half = n * L.SLICE_ANGLE / 2
        spans = L.arc_layout(focus, L.MENU[focus]["angle"], half)
        dots = L.App.squeezed_dots(L.App, spans, r0)
        px = lambda deg: abs(deg) * 3.14159 / 180 * r0
        shown = [d for d in L.SLOTS if d not in dots]
        for d, a in dots.items():  # clear of every shown segment
            for e in shown:
                a0, a1 = spans[e]
                g0, g1 = a0 - L.ARC_GAP / 2, a1 + L.ARC_GAP / 2
                inside = g1 <= a <= g0
                gap = 0 if inside else min(px(a - g0), px(a - g1))
                assert gap >= L.App.SQUEEZE_DOT, (focus, d, e, gap)
        angs = sorted(dots.values())
        for a, b in zip(angs, angs[1:]):  # and of each other
            assert px(b - a) >= 2 * L.App.SQUEEZE_DOT, (focus, angs)
    L.apply_setup(L.free_setup())


def test_version_follows_open_mode():
    L.set_open_mode("dwell")
    v1 = L.VERSION
    L.set_open_mode("pull")
    assert L.VERSION != v1 and L.VERSION.startswith("v3-")
    L.set_open_mode("both")


if __name__ == "__main__":
    tests = [(n, f) for n, f in sorted(globals().items())
             if n.startswith("test_") and callable(f)]
    bad = 0
    for name, f in tests:
        try:
            f()
            print(f"ok    {name}")
        except AssertionError as e:
            bad += 1
            print(f"FAIL  {name}: {e}")
    print(f"{len(tests) - bad} / {len(tests)} passed")
    sys.exit(1 if bad else 0)
