"""Slingshot Lab v3: the menu drawing never overlaps (no Tk window).

Run from 03_lab:  python3.14 tests/test_v3_layout.py
Uses the App's own geometry methods on a fake canvas size. For every
layer-1 node with 2..4 windows, once the focus has settled on it and its
layer 2 is open: no window node touches another layer-1 node, the window
nodes do not touch each other or their desktop node, and all stay on screen
(nor any other layer-1 node);
the window dots keep apart; the layer-1 nodes never touch while one is
focused.
"""
import importlib.util
import math
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "lab3", os.path.join(HERE, "..", "slingshot_lab_v3.py"))
L = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(L)

SIZES = ((1280, 800), (1440, 900), (1512, 982))  # start window, full screens
MARGIN = 3.0  # px between two drawn circles at least
AIMED = 4.0   # an aimed window node is drawn this much larger
TOP = 64.0    # px at the top kept for the instruction pill and its dots


class Menu:
    """The App's menu geometry without Tk."""


for _name in ("geometry", "node_r", "node_xy", "node_scale", "step_focus",
              "node_radius", "child_dist", "child_xy", "child_radius",
              "node_extent", "dot_points", "row_xy", "row_step", "arc2_r",
              "slices", "arc_point", "seg_spans", "arc_w", "arc2_w"):
    setattr(Menu, _name, L.App.__dict__[_name])  # keeps @staticmethod


def menu(w, h):
    m = Menu()
    m.cv = types.SimpleNamespace(winfo_width=lambda: w, winfo_height=lambda: h)
    m.focus, m.focus_t = {}, None
    return m


def settle(m, g, d):
    for k in range(120):  # 1.2 s of frames: fully grown / slid
        m.step_focus(g, d, k * 0.01)


def worst(w, h):
    """(smallest clearance in px, where) over every node and window count."""
    out = (1e9, "")
    for d in range(1, L.L1_COUNT + 1):
        for n in range(2, 5):
            counts = [1] * L.L1_COUNT
            counts[d - 1] = n
            L.apply_setup(L.setup_tree(counts))
            m = menu(w, h)
            g = m.geometry()
            settle(m, g, d)
            rn = {e: m.node_radius(g) * m.node_scale(e) for e in L.SLOTS}
            cr = m.child_radius(g) + AIMED
            kids = [m.child_xy(g, d, k) for k in range(n)]
            for k, c in enumerate(kids):
                for e in L.SLOTS:
                    # fan: its own node is checked by construction; the row
                    # must clear every node, its own one too
                    if e == d and L.CHILD_LAYOUT != "row":
                        continue
                    gap = math.dist(c, m.node_xy(g, e)) - cr - rn[e]
                    out = min(out, (gap, f"{w}x{h} node {d} ({n} windows): "
                                         f"window {k + 1} vs node {e}"))
                for c2 in kids[k + 1:]:
                    out = min(out, (math.dist(c, c2) - 2 * cr,
                                    f"{w}x{h} node {d}: windows {n}"))
                # on screen, and below the instruction pill and its dots
                edge = min(c[0], w - c[0], c[1] - TOP, h - c[1]) - cr
                out = min(out, (edge, f"{w}x{h} node {d}: window {k + 1} off screen"))
            # the window dots of the focused node: apart, clear of its circle
            x, y = m.node_xy(g, d)
            dots = m.dot_points(g, d, x, y, rn[d], L.WINDOW_DOT * 1.15)
            for p, q in zip(dots, dots[1:]):
                out = min(out, (math.dist(p, q) - 2.3 * L.WINDOW_DOT,
                                f"{w}x{h} node {d}: window dots"))
            xs = [m.node_xy(g, e) for e in L.SLOTS]
            for i in range(len(xs) - 1):
                gap = (math.dist(xs[i], xs[i + 1]) - rn[L.SLOTS[i]]
                       - rn[L.SLOTS[i + 1]])
                out = min(out, (gap, f"{w}x{h} focus {d}: nodes {i + 1}-{i + 2}"))
    L.apply_setup(L.free_setup())
    return out


def worst_arc(w, h):
    """Arc layout: every opened window slice (its outer edge) stays on
    screen and below the instruction pill."""
    out = (1e9, "")
    for d in range(1, L.L1_COUNT + 1):
        for n in range(2, 5):
            counts = [1] * L.L1_COUNT
            counts[d - 1] = n
            L.apply_setup(L.setup_tree(counts))
            m = menu(w, h)
            g = m.geometry()
            lay = L.arc_layout(d, L.MENU[d]["angle"], n * L.SLICE_ANGLE / 2)
            for a0, a1 in m.slices(d, 1.0, lay, lay[d][0]):  # opened
                for a in (a0, a1, (a0 + a1) / 2):
                    x, y = m.arc_point(g, m.arc2_r(g) + m.arc2_w() / 2 + 22, a)
                    edge = min(x, w - x, y - TOP, h - y)
                    out = min(out, (edge, f"{w}x{h} node {d} ({n} windows) "
                                          f"slice at {a:.0f} deg"))
    L.apply_setup(L.free_setup())
    return out


def test_no_overlap():
    for w, h in SIZES:
        gap, where = worst_arc(w, h) if L.CHILD_LAYOUT == "arc" else worst(w, h)
        assert gap >= MARGIN, f"{gap:.1f} px at {where}"


if __name__ == "__main__":
    print(f"layer 2 layout: {L.CHILD_LAYOUT}")
    for w, h in SIZES:
        gap, where = worst_arc(w, h) if L.CHILD_LAYOUT == "arc" else worst(w, h)
        print(f"{'ok  ' if gap >= MARGIN else 'FAIL'}  {w}x{h}: least gap "
              f"{gap:.1f} px ({where})")
    try:
        test_no_overlap()
    except AssertionError as e:
        print("FAIL", e)
        sys.exit(1)
