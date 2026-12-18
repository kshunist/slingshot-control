"""
Slingshot Lab v3 - hierarchical node menu (CSE333)

v2 (slingshot_lab_v2.py, v2-a6ae0f) stays frozen for the 11/30 experiment;
this file starts from a copy of it (2026-11-29). Plan: v3-plan.md. Logs go
to logs/v3/.

What is new
  Layer 1 = the spaces (desktops, full-screen apps) as round nodes on one
  arc (L1_COUNT, any pull length - v2's F module). Layer 2 = the windows of
  the aimed desktop, fanned out around it. It opens when the aim rests on
  the node (dwell) or the pull gets longer (pull), see OPEN_MODE. In layer
  2 the hand position at the opening is the new origin; moving back toward
  the slingshot returns to layer 1. A release picks the aimed window, the
  desktop itself (its front window), or cancels.
  Targets are written 3.2 (desktop 3, window 2), or 3 for a desktop with one
  window (and for a release on the desktop node itself).

Experiment (2026-11-29): core, then D.
  Core: Linear, Mission Control, Option+Tab and Slingshot (layer 1 only) on
  8 desktops without windows to pick, in a balanced Latin square order (4
  orders, from the running number), practice + 3 blocks x 8 moves each.
  D (windows): Mission Control and Slingshot in the order they had in core,
  on one random layout per participant (8 desktops: windows 0 1 1 1 1 2 3 4,
  side by side, never overlapping), practice + 3 blocks x 8 moves each.

Run
  start_v3.command (double-click), or: python3 slingshot_lab_v3.py
  Home is the operator's form (as v2). Options: --participant --session
  --order 1-4 --open dwell|pull|both|click --no-practice [--mouse --fingers 1]

Keys (while the id field is not being typed in)
  Space start   R new experiment   H Home   M technique   D debug
  0 core + windows   5 core only   6 windows only
  1-4 one technique only (again = all)   P practice on / off
  Esc / Q stop a running experiment, otherwise quit

Look and feel: every color, size and font is in THEME below.
Turn the 3/4-finger system gestures off first (System Settings > Trackpad >
More Gestures).
"""

import argparse
import collections
import csv
import ctypes
import ctypes.util
import hashlib
import math
import os
import platform
import random
import re
import subprocess
import sys
import threading
import time
import types

try:
    import tkinter as tk
    import tkinter.font as tkfont
except ImportError:  # logic stays importable for tests without Tk
    tk = tkfont = None

# ----------------------------------------------------------------------------
# Tunable parameters (these are what you iterate on after pilot tests)
# ----------------------------------------------------------------------------
DEAD_ZONE = 0.05         # min pull length (fraction of pad width) to arm
MAX_PULL = 0.28          # pull length drawn at the menu's outer edge (scale)
ANGLE_HYSTERESIS = 5.0   # extra degrees the aimed node / window keeps
DEAD_HYSTERESIS = 0.02   # extra pull length an aimed node keeps (dead zone;
                         # 0.01 until 2026-11-30: holding the pull right at
                         # the edge flickered the aim, its motion and tick)
SMOOTHING = 0.5          # weight of the newest centroid (1.0 = no smoothing)
RELEASE_LOOKBACK = 0.05  # s; judge a release by the pull this long before it
# v3 node menu (v3-plan.md section 2): starting values, set by hand tests
L1_COUNT = 8             # layer 1: spaces on the arc (2026-11-29: 8)
ARC_SPAN = 180.0         # degrees the layer-1 arc spans, centred on up
CANCEL_ANGLE = 20.0      # a launch this far past either end of the arc cancels
MAGNET = 0.5             # drawn aim point pulled toward what is aimed (0-1);
                         # drawing only, the judgement never uses it
OPEN_MODE = "both"       # layer 2 opens on: dwell / pull / both (first wins);
                         # both only since 2026-11-29 (user: no need to
                         # compare them; the Home row and key O are gone)
OPEN_MODES = ("dwell", "pull", "both", "click", "thumb", "lift", "none")
                         # click (2026-12-01, F5): only a trackpad click
                         # (press) while aiming opens layer 2. thumb
                         # (2026-12-01): a further finger (the thumb) touching
                         # down while the four aim opens it - no force; the
                         # aim stays on the four. none: layer 2 never opens
                         # (the sequential condition: desktop, then a click
                         # on the window)
LIFT_CONFIRM = 0.07      # s, OPEN_MODE lift (2026-12-03, re-test participants R1 /
                         # R2; the app's "Lift one finger"): one of the
                         # aiming fingers up and the others still down this long
                         # opens layer 2 (press) and the rest aim on; more up =
                         # release, as before
LIFT_LAYERS = True       # OPEN_MODE lift (2026-12-03, R2's F8-F9, as in the app):
                         # the finger count is the layer - three fingers stay on
                         # the opened desktop's windows (past the window arc's
                         # ends they keep the end window, the middle picks
                         # nothing), putting the fourth finger back returns to
                         # the desktops; on a desktop with nothing to open the
                         # three hold it
THUMB_GRACE = 0.15       # s: fingers landing this soon after the gesture
                         # starts are part of the grip, not the thumb
DWELL = 0.28             # s the aim rests on a node, moving slower than
DWELL_SPEED = 0.30       # this (pad widths / s), before layer 2 opens
                         # (0.15 until 2026-11-29: a pilot session needed
                         # 0.9 s on average to expand)
OPEN_PULL = 0.20         # pull length that opens layer 2 (the dashed line)
OPEN_SETTLE = 0.12       # s after opening while the windows fan out: the
                         # origin follows the hand (an overshoot past the line
                         # or the last of the dwell is not an aim)
CHILD_STEP = 45.0        # degrees between windows in layer 2 ...
CHILD_SPAN = 120.0       # ... at most this wide in all (4 windows: 40 apart)
CHILD_MAX = 6            # windows a desktop can show in layer 2
CHILD_GAP = 4.0          # layer 2: window nodes hug their desktop node, px
                         # apart from it and from each other (2026-11-29: was
                         # a fixed distance, 0.30 then 0.25 of R)
CHILD_TURN_IN = False    # True = fans of the end nodes turned toward the
                         # middle (first version: their outer window then
                         # points at the neighbour node); False = every fan
                         # centred on its node's own outward direction
CHILD_GAIN = 1.5         # layer 2: hand travel x this = aim travel
CHILD_DEAD = 0.03        # layer 2: aim this close to the parent = the desktop
                         # itself (aim travel, pad widths)
CHILD_TOLERANCE = 30.0   # layer 2: degrees past the outer windows still aimed
CHILD_LAYOUT = "arc"     # layer 2. "arc" (2026-11-29, the user's design after
                         # two hand tests): layer 1 is the arc cut into one
                         # segment per desktop, each already cut into one
                         # slice per window (the slice under the aim is lit);
                         # opening widens the slices around the aim to
                         # SLICE_ANGLE each, so the same slingshot aim just
                         # turns on to the window - no new origin, window 1
                         # always on the left. Aim past an end of the open
                         # arc by ARC_BACK (or into the dead zone) = back.
                         # Earlier: "row" and "fan" below.
SLICE_ANGLE = 22.0       # arc: degrees of aim per window once open
SLICE_HOLD = 0.2         # arc: the aimed slice holds this much of a slice
                         # past its border (layer 1 preview and layer 2)
SLICE_EDGE = 0.15        # arc: on opening the aim sits at least this much
                         # of a slice inside the previewed window
ARC_BACK = 15.0          # arc: degrees past an end of the open arc = back
ARC_RING = 0.55          # arc: radius of the desktop arc (share of R)
ARC_GAP = 2.5            # arc: degrees of space between two segments (round
                         # ends included; 5 + the ends looked apart, user)
ARC_WIDTH = 30.0         # px: a desktop segment; the aimed one ARC_WIDTH_ON.
ARC_WIDTH_ON = 38.0      # Thick and blunt (flat ends, small round corners,
                         # ref14; round ends looked like ovals)
ARC_CORNER = 7.0         # px: corner radius of a segment
GLOW_FADE = 0.55         # the light inside the aimed segment (ref11) runs
                         # from the segment to the centre ring, fading into
                         # the dimmed desktop (this much linear, the rest
                         # eased; 2026-11-30: all the way to the middle)
GLOW_CORNER = 10.0       # px: its corners, rounded
ARC_MAGNET = 0.25        # arc: the drawn aim turns this much of the way to
                         # the middle of what it picks (the whole line turns,
                         # so it stays straight; weaker than MAGNET)
ARC_FOCUS = 1.4          # arc: the aimed segment grows this much longer; on
                         # opening it grows to the window arc's length. Its
                         # neighbours keep their length, the farthest give
                         # way (down to a dot): arc_layout(). Judging uses
                         # the same layout, so what is drawn is what is aimed
EDGE_HOLD = 5.0          # arc: degrees past its reach a held aim keeps
AIM_GLIDE = 0.12         # s: the drawn aim's glide to its window on opening
ARC_ANCHOR = 0.7         # arc, on opening: the window arc sits this much of
                         # the way from centred on its desktop (0) to where
                         # the aim need not move (1); the rest of the way the
                         # drawn aim glides, over AIM_GLIDE s
ARC_REACH = 20.0         # arc: degrees past the arc's ends (0 / 180) the
                         # layout may use (= CANCEL_ANGLE: farther cancels)
LOOK = "icons"           # menu look (2026-12-01): "icons" = numbers on icon
                         # tiles on a thicker, slightly larger arc and a larger
                         # aim cursor; "classic" = the Experiment Day look.
                         # Drawing only; in the version unless classic. (A
                         # clock-hand ring cursor, ui-ref15-17, was tried the
                         # same day and withdrawn by the user.)
ICON_SIZE = 24.0         # px: a desktop's number tile on its segment
ICON_SIZE_ON = 30.0      # px: the aimed one (and a window's tile + 4 px)
ICON_CORNER = 7.0        # px: the tiles' round corners
ICON_ARC_EXTRA = 8.0     # px: icons look - segments and the window arc this
                         # much thicker, so a tile has room inside (2026-12-01)
ICON_RING_SCALE = 1.05   # icons look: the desktop arc a little larger
CURSOR_SCALE = 1.4       # icons look: the aim ring and hand dot this much larger
# (OPEN_REACH, how far an opened window arc may run past the ends, is gone:
# 70 deg reached far below the arc; 0 / half a slice measured from 0 / 180
# cut desktops 1 and 8 in half. Both arcs now end where the layer-1 arc does
# at rest, arc_edge(); 2026-12-01 night)
ARC2_GAP = 10.0          # px between the desktop arc and the window arc
ARC2_WIDTH = 34.0        # px: the window arc
# (row: 2026-11-29 second design: the fan turned with
                         # its node and was re-aimed from a new origin -
                         # confusing, most at the ends of the arc):
                         # "row" = the windows always in one horizontal row
                         # just outside their desktop (an end node's runs
                         # sideways, a top node's above it), window 1 on
                         # the left; the pick starts on
                         # the desktop's front window (what layer 1 gives)
                         # and the hand slides left / right a window per
                         # ROW_STEP (no slingshot reversal); up by ROW_BACK
                         # goes back to layer 1. "fan" = the
                         # radial fan below (CHILD_* angles, BACK_PULL)
ROW_STEP = 0.05          # row: hand travel (pad widths) per window
ROW_HOLD = 0.2           # row: the aimed window holds this much of a step
                         # past halfway (no flicker between two)
ROW_BACK = 0.05          # row: hand up this much = back to layer 1
BACK_PULL = 0.04         # layer 2: the hand back toward the slingshot by this
                         # (pad widths, from where it opened) = layer 1 again
SMOOTHING_L2 = 0.3       # newest-centroid weight in layer 2 (steadier)
WINDOW_DOT = 5.0         # px, radius of the dots that count a node's windows
DOT_GAP = 2.6            # their spacing, centre to centre, in dot radii
NODE_RING = 0.44         # nodes this far from the slingshot (share of the
                         # menu radius R): 0.43 first, 0.50 felt far to reach
                         # (2026-11-29)
NODE_SIZE = 0.092        # node radius (share of R), as large as on the 0.50
                         # ring (user liked the size)
AIM_REACH = 0.11         # pull (pad widths) at which the drawn aim reaches
                         # the nodes (drawing only; was 0.14 on the 0.50 ring)
FOCUS_FALLOFF = 1.0      # share of the focus push passed on to each next
                         # node (1 = that whole side slides together; less
                         # overlaps two nodes away on the 0.44 ring)
PULL_FILL_FROM = 0.6     # the fill toward layer 2 follows the pull from this
                         # share of OPEN_PULL (pull / both)
HAPTICS = True           # Slingshot taps the Force Touch trackpad (2026-11-30):
                         # a light tick when the aimed desktop or window
                         # changes, a firmer one when the windows open.
                         # Fixed on for the experiment (2026-11-30, user)
FOCUS_SCALE = 1.6        # the aimed node is drawn this much larger; its
                         # neighbours slide aside (halving with each step).
                         # Drawing only: the judgement keeps the fixed angles
FOCUS_TIME = 0.07        # s; time constant of that growing / sliding
PAD_ASPECT = 1.6         # trackpad width / height (MacBook ~1.6)
LINEAR_GAIN = 1.1        # desktops the row moves per pad width of travel
                         # (native ~1.1, measured 2026-11-20; was 2.6 by feel)
LINEAR_COMMIT = 0.05     # travel (pad widths) that commits a linear swipe
LINEAR_FLICK = 0.3       # speed (pad widths / s) that commits it regardless
                         # (0.07 / 0.5 until 2026-11-30: slow short swipes of
                         # 0.02-0.04 at 0.2-0.4 /s snapped back; the timing
                         # of the slide after it is unchanged)
# native macOS timing, measured 2026-11-16 on this MacBook with
# 04_app/native_timing.py + native_profile.py (screen sampled ~57/s); every
# condition animates like the real thing so their times compare fairly
NATIVE_LAG = 0.02        # s; "Switch to Desktop N" key -> the slide starts
NATIVE_SLIDE = 0.24      # s; then the slide (smoothstep), the same for any
                         # distance: 0.26 s key -> still (a real slingshot app
                         # sends that key on release)
SWIPE_TIME = 0.6         # s; 4-finger swipe: release -> the row is still
SWIPE_SPAN = 0.82        # its ease-out 1 - (1 - t / SWIPE_SPAN) ** SWIPE_POWER
SWIPE_POWER = 6          # (fit to the native curve), cut at SWIPE_TIME where
                         # less than half a point is left
MC_OPEN_TIME = 0.27      # s; swipe up released -> Mission Control fully open
MC_CLOSE_TIME = 0.18     # s; swipe down released / click outside -> closed
MC_PICK_LAG = 0.10       # s; click on a thumbnail (button up) -> zoom starts
                         # (native starts ~0.13 s after the press, Tk ~0.03)
MC_PICK_TIME = 0.15      # s; then the zoom into that desktop
FLIGHT_TIME = NATIVE_SLIDE  # s; slingshot flight (after NATIVE_LAG)
FLIGHT_ZOOM = 0.9       # smallest zoom mid-flight: 1 = no zoom-out, 0 = zoom
                         # out until both desktops fit (the full Prezi look)
FLIGHT_CURVE = 0.3       # 0 = straight flight, 1 = swing through the slingshot
SWITCH_LAG = NATIVE_LAG  # s; Option+Tab: Option released -> the slide starts
SWITCH_SLIDE = NATIVE_SLIDE  # s; then the slide to the item's desktop. Taken
                         # equal to Ctrl+N: native Cmd+Tab across Spaces is
                         # not measured yet
CURSOR_HOME = True       # pointer to the screen centre at every instruction
                         # (Mission Control feedback 2026-11-28)
# the slingshot always flies (above); fade / exit / expand / hud, compared
# before the pilot, are in archive/slingshot_lab_v3_transitions.py
PARAMS_VERSION = "v3"      # bump on purpose when the values below change
                           # (the logged version also hashes them)
# not used here: 04_app/slingshot_hud.py and the Swift app (params.json) keep
# their slingshot menu up over the system slide after the release
HUD_TIME = 0.45          # s; the menu stays up after the release
HUD_DIM = 0.55           # screen darkening behind the menu meanwhile
RESIZE_HOLD = 0.2        # s; after the window size changes (full screen on /
                         # off) only the background is drawn until it has been
                         # still this long: no half-resized layout on screen
HOME_DETAIL_Z = 0.97     # Home's form shows only at full size; while it zooms
                         # (Mission Control, flights) it is just the house
FAN_RADII = (1.6, 2.5)   # slingshot world: least distance of a desktop from
                         # the slingshot, in screen widths (v2 names kept)
LINE_GAP = 0.03          # linear world: gap between desktops, in screen widths
AXIS_LOCK = 0.03         # linear: travel that picks horizontal (switch desktop)
                         # or vertical (Mission Control) for the gesture
MC_COMMIT = 0.06         # vertical travel that opens / closes Mission Control
MC_TRAVEL = 0.10         # vertical travel that opens it all the way while dragging

N_STEPS = 8              # experiment: moves per block (one random sequence)
N_BLOCKS = 3             # measured blocks per technique (windows part)
CORE_BLOCKS = 3          # measured blocks per technique in core (2026-12-01:
                         # fixed at 3, the 2 / 3 switch is gone; 2 blocks =
                         # v3-63844c rows of the Experiment Day)
N_PRACTICE = 0           # practice blocks per technique first (0 since
                         # 2026-11-30: the tutorial, its own button, teaches)
COUNTDOWN = 3            # s; "3 2 1" before each block
TUTORIAL = True          # a tutorial before each technique's first block
                         # (2026-11-29): watch a demo - the real screen run
                         # by scripted fingers, the trackpad drawn beside it
                         # (no hand, as macOS's own gesture previews) - then
                         # try TUTORIAL_STEPS moves (not in experiment_log)
TUTORIAL_STEPS = 4      # (2 until 2026-11-30)
TUTOR_ORDER = ("linear", "mission", "switcher", "slingshot")  # the same for all
TUTOR_STEP_SECS = 4.0    # s each line of a demo's explanation stays
INTRO_SPREAD = 0.07      # four-finger check: neighbouring fingers at least
                         # this far apart (pad widths), else "spread them"
DEMO_PAUSE = 1.6         # s between two plays of a demo (1.3 until 2026-11-30)
DEMO_SCALE = 1.2        # the demo plays run this much slower than written
READY_MAX = 5.0          # s: a condition's first Ready card (it plays the
READY_SLOW = 1.3         # gesture, one touch, this much slower, again and
                         # again; 8 s and the whole demo were too long/fast)
CONCEPT_TIME = 22.5      # s: the desktops-and-windows explanation (4.5 a line)
INTRO_HOLD = 1.2         # s four fingers rest on the pad: the tutorial's first
                         # step is done (0.5 too quick, 2.0 too long)
CORE_CLASSES = ((1, 2), (3, 4), (5, 8))  # core: near / mid / far moves (row
                         # slots; 1-4, Home, 5-8), equal shares
D_TECHS = ("mission", "slingshot")  # D (windows): the techniques compared, in
                         # the order they had in the participant's core order
D_WIN_POOL = (0, 1, 1, 1, 1, 2, 3, 4)  # D: windows of the 8 desktops, shuffled
                         # per participant (the same for the session); one
                         # empty desktop (0 windows, numbered like the rest).
                         # 2026-11-29 pilot: three desktops with windows to
                         # pick (was 0 1 1 2 2 3 3 4, five: confusing)
D_APPS = ()              # D: full-screen app spaces after the desktops (none)
D_CLASSES = ((1, 9),)    # D (2026-11-29 pilot): every move goes to a window
                         # of another desktop that has 2+ windows, no
                         # return moves (D_RETURNS) - switching windows on
                         # the same desktop favoured Mission Control's click
D_RETURNS = 0
D_CLASSES_OLD = ((0, 0), (1, 2), (3, 9))  # until then: same desktop / near / far (row
                                      # slots between their spaces), equal shares
FREE_WINDOWS = (2, 1, 3, 0, 4, 1, 3, 2)  # outside a session: desktops 1-8
FREE_APPS = ()
D_SPREAD = True          # D: the desktops with 2+ windows one per part of the
                         # row (left / middle / right), never side by side
                         # (2026-11-29 pilot: 1-3 all at the left end)
WIN_SIZE = (0.44, 0.39)  # every window: width, height (fractions of the
                         # screen), a quarter of it (2026-11-29 pilot)
WIN_GAP = (0.03, 0.04)   # between windows side by side / in rows
PULSE_TIME = 2.5         # s a block's instruction pill glows at its start
HOME_LEAVE_TIME = 0.45   # s Home's position dot takes to rise away
HOME_LEAVES = True       # Home leaves the row after a block's first move
RETURNS = 2              # moves per block that go back to the item two steps
                         # before (A -> B -> A), as in v2; the rest follow
                         # D_CLASSES

# ----------------------------------------------------------------------------
# Spaces of the running block. apply_setup() rebinds these module globals, so
# every function below sees the current layout
# ----------------------------------------------------------------------------
HOME = 0                 # the Home desktop (start screen); spaces are 1, 2..
ROW = []                 # linear order with Home: first half, Home, rest
FULL_ROW = []            # the same, kept with Home when drop_home() takes it out
SPACES = []              # ROW without Home
N_ALL = 0
DIRECTIONS = []          # launch angles of the layer-1 nodes, left -> right
N_DIR = 0
N_RINGS = 1              # one arc (v2 name)
ANGLE_TOLERANCE = 0.0    # half the angle between neighbouring nodes
SLOTS = []               # layer-1 node k (left -> right) -> its space
MENU = {}                # space -> {"slot", "dir", "angle", "ring"}
WINDOWS = {}             # item id (1..) -> its space: the windows, and for an
                         # empty desktop one stand-in item (in EMPTY), so every
                         # space has at least one item to go to
CHILDREN = {}            # space -> its item ids in order (window 1, 2 ..)
EMPTY = set()            # stand-in items of empty desktops (no window drawn)
APPS = {}                # space -> app name (full-screen app spaces)
SETUP = {}


def arc(n, span=None):
    """n launch angles from the left end of the arc to the right end."""
    span = ARC_SPAN if span is None else span
    if n <= 1:
        return [90.0]
    return [90.0 + span / 2 - span * k / (n - 1) for k in range(n)]


def apply_setup(s):
    """Make setup s the current one (see setup_tree)."""
    global ROW, SPACES, N_ALL, DIRECTIONS, N_DIR, ANGLE_TOLERANCE, SLOTS, FULL_ROW
    global MENU, WINDOWS, CHILDREN, APPS, SETUP, EMPTY
    SETUP = s
    ROW = list(s["row"])
    FULL_ROW = list(ROW)
    SPACES = [i for i in ROW if i != HOME]
    N_ALL = len(ROW)
    SLOTS = sorted(SPACES)  # desktops left to right, then the apps
    N_DIR = len(SLOTS)
    DIRECTIONS = arc(N_DIR)
    ANGLE_TOLERANCE = ARC_SPAN / (N_DIR - 1) / 2 if N_DIR > 1 else 90.0
    MENU = {it: {"slot": k, "dir": k, "angle": DIRECTIONS[k], "ring": 1}
            for k, it in enumerate(SLOTS)}
    APPS = dict(s.get("apps", {}))
    CHILDREN, WINDOWS, EMPTY, w = {}, {}, set(), 1
    for d in SLOTS:
        n = s["windows"][d]
        CHILDREN[d] = list(range(w, w + max(1, n)))
        WINDOWS.update({x: d for x in CHILDREN[d]})
        if n == 0:
            EMPTY.add(w)
        w += max(1, n)


def n_windows(d):
    """Real windows of space d (an empty desktop has 0)."""
    return 0 if CHILDREN.get(d, [None])[0] in EMPTY else len(CHILDREN.get(d, []))


def row_of(n):
    """Spaces 1..n in a row around Home (v1: 1-5, Home, 6-10)."""
    h = (n + 1) // 2
    return list(range(1, h + 1)) + [HOME] + list(range(h + 1, n + 1))


def setup_tree(windows, apps=()):
    """Desktops 1..len(windows) with that many windows each (0 = an empty
    desktop), then a space per full-screen app (one window each); Home in
    the middle of the row."""
    counts = {d: max(0, min(CHILD_MAX, c)) for d, c in enumerate(windows, 1)}
    names = {}
    for k, a in enumerate(apps):
        d = len(windows) + k + 1
        counts[d], names[d] = 1, a
    return {"row": row_of(len(counts)), "windows": counts, "apps": names}


def core_setup():
    """Core: desktops 1..L1_COUNT with one window each (nothing to open)."""
    return setup_tree([1] * L1_COUNT)


def free_setup():
    """The layout outside a session."""
    return setup_tree(FREE_WINDOWS, FREE_APPS)


def d_setup(number):
    """D: the participant's layout (from the running number, so the same
    participant always gets the same one). D_SPREAD: the desktops with two
    or more windows go one into each part of the row (8 desktops, three of
    them: 1-3 / 4-6 / 7-8), at least one desktop apart."""
    rng = random.Random(f"v3-D-{number}")
    pool = list(D_WIN_POOL)
    multi = [c for c in pool if c >= 2]
    rest = [c for c in pool if c < 2]
    rng.shuffle(multi)
    rng.shuffle(rest)
    n = len(pool)
    if not D_SPREAD or not multi:
        rng.shuffle(pool)
        return setup_tree(pool, D_APPS)
    k = len(multi)
    cuts = [math.ceil(n * i / k) for i in range(k + 1)]
    parts = [list(range(cuts[i] + 1, cuts[i + 1] + 1)) for i in range(k)]
    while True:
        spots = [rng.choice(part) for part in parts]
        if all(q - p >= 2 for p, q in zip(spots, spots[1:])):
            break
    counts = [None] * n
    for spot, c in zip(spots, multi):
        counts[spot - 1] = c
    it = iter(rest)
    counts = [c if c is not None else next(it) for c in counts]
    return setup_tree(counts, D_APPS)


assert len(D_WIN_POOL) + len(D_APPS) == L1_COUNT
assert len(FREE_WINDOWS) + len(FREE_APPS) == L1_COUNT
apply_setup(free_setup())


def setup_label():
    """The current layout in one log cell: spaces in the row | windows per
    node (or the app) | arc."""
    nodes = " ".join(f"{d}:{APPS[d]}" if d in APPS else f"{d}:{n_windows(d)}"
                     for d in SLOTS)
    return (f"{' '.join(label(i) for i in ROW)} | windows {nodes} | "
            f"arc {ARC_SPAN:g}")


# techniques: key, title, switching mode
TECHS = [("linear", "Linear", "linear"),
         ("mission", "Mission Control", "linear"),
         ("slingshot", "Slingshot", "slingshot"),
         ("switcher", "Option+Tab", "switcher")]
TECH = {t[0]: t[1] for t in TECHS}
MODE = {t[0]: t[2] for t in TECHS}
TECH["sequential"] = "Slingshot + click"  # re-eval only (not in TECHS):
MODE["sequential"] = "slingshot"         # Slingshot to the desktop, then a
                                         # click on the window (OPEN_MODE none)
MODE_NAME = {"linear": "Linear", "slingshot": "Slingshot",
             "switcher": "Option+Tab"}
# Session = core (the 4 techniques, desktops only) then D (windows: Mission
# Control and Slingshot in the order they had in core; 2026-11-29).
# Core order: balanced Latin square (Williams) as in v2, every technique once
# in every position and once after each other one; participant number n runs
# ORDERS[(n - 1) % 4]. Mission Control comes before Slingshot in orders 1-2
# and after it in 3-4, so D is AB / BA in equal shares too.
ORDERS = [("linear", "mission", "switcher", "slingshot"),
          ("mission", "slingshot", "linear", "switcher"),
          ("slingshot", "switcher", "mission", "linear"),
          ("switcher", "linear", "slingshot", "mission")]
# Re-evaluation (2026-12-01, v31-plan 3.2): windows only, four conditions in
# the same balanced Latin square: ORDERS with linear -> seq (Slingshot to the
# desktop, then a click on the window), mission -> MC, switcher -> Slingshot
# v3, slingshot -> Slingshot v3.1. v3 and v3.1 are shown as Slingshot A / B
# by their place in the order (v3 first in orders 1 and 4, v3.1 in 2 and 3).
# 2026-12-03 (user): the sequential condition (Slingshot to the desktop, then
# a window click) is replaced by Slingshot v3.1 opened by lifting one finger
# ("lift"); the three Slingshot conditions show as Slingshot A / B / C by
# their place in the order (blind). Sessions before have "seq" (kept in the
# logs). Version: v3 and v3.1 + click keep their hashes; lift has its own.
R_MAP = {"linear": "lift", "mission": "mission", "switcher": "v3",
         "slingshot": "v3.1"}
R_SHORT = {"mission": "MC"}  # A / B / C for the Slingshot conditions
R_BLOCKS = 2             # measured blocks per condition (2 x 8 moves)
R_OPEN = "click"         # v3.1's opening in the re-eval (user, 2026-12-01:
                         # click chosen over thumb after the hand test)

def label(i):
    return "Home" if i == HOME else str(i)


def title(i):
    if i == HOME:
        return "Home"
    return f"{APPS[i]} (full screen)" if i in APPS else f"Desktop {i}"


def host(it):
    """Space of a window (Home is its own)."""
    return WINDOWS.get(it, it) if it != HOME else HOME


def wlabel(w):
    """3.2 = window 2 of desktop 3; 3 when desktop 3 has one window."""
    d = WINDOWS[w]
    if len(CHILDREN[d]) == 1:
        return str(d)
    return f"{d}.{CHILDREN[d].index(w) + 1}"


def win_face(w):
    """What a window shows on screen: (big, small) - its number on its
    desktop, with "Desktop 3" small above it; a desktop's only window just
    the desktop number. (2026-12-01 night: "3.2" read like a decimal and
    confused participants; the logs keep 3.2, wlabel)"""
    d = WINDOWS[w]
    if len(CHILDREN[d]) == 1:
        return str(d), None
    return str(CHILDREN[d].index(w) + 1), f"Desktop {d}"


def sel_label(sel):
    """A slingshot pick (space, window or None): 3 or 3.2."""
    d, w = sel
    return str(d) if w is None else wlabel(w)


def item_title(it):
    """Instruction text of a window target."""
    if it == HOME:
        return "Home"
    if it not in WINDOWS:
        return title(it)
    d = WINDOWS[it]
    if d in APPS:
        return APPS[d]
    if len(CHILDREN[d]) == 1:
        return f"Desktop {d}"
    return f"Desktop {d} – Window {CHILDREN[d].index(it) + 1}"


def ilabel(it, win=False):
    """Log label: windows (win) 3.2 / 3, spaces 1, 2 ..; Home."""
    if it is None:
        return ""
    if it == HOME:
        return "Home"
    return wlabel(it) if win and it in WINDOWS else str(it)


def row_dist(a, b):
    """Linear swipes between two desktops. With HOME_LEAVES Home is in the
    row only for a block's first move (from Home), so it counts only for a
    move to or from Home."""
    full = FULL_ROW or ROW  # the block's row with Home (drop_home keeps it)
    row = full if (HOME in (a, b) or not HOME_LEAVES) else [i for i in full if i != HOME]
    return abs(row.index(a) - row.index(b))


HOME_DROP_T = None       # when Home last left the row (its dot animates)


def drop_home():
    """After a block's first move: Home leaves the row (and so the Linear
    row, Mission Control's strip, the position dots), so going from 4 to 5
    is one swipe as for any neighbours (2026-11-30 feedback; crossing Home
    cost Linear an extra swipe, 0.36-0.65 s in v1-v3 pilot data)."""
    global ROW, N_ALL, HOME_DROP_T
    if HOME in ROW:
        HOME_DROP_T = time.time()
    ROW = [i for i in ROW if i != HOME]
    N_ALL = len(ROW)


def item_dist(a, b):
    """Linear swipes between the desktops of two items."""
    return row_dist(host(a), host(b))


def return_steps(n, k, rng=random):
    """k step indexes (from the third step on, never two in a row) that go
    back to the item two steps before."""
    if k <= 0:
        return []
    while True:
        steps = sorted(rng.sample(range(2, n), k))
        if all(b - a > 1 for a, b in zip(steps, steps[1:])):
            return steps


def make_sequence(n=None, rng=random, classes=None, prefer=(), returns=None,
                  items=None):
    """n (default N_STEPS) items to visit from Home. `returns` of them
    (default RETURNS) go back to the item two steps before; the rest come in
    equal shares of the distance classes (default D_CLASSES) in random
    order, never the same item twice in a row, items in prefer first, then
    the least visited."""
    n, classes = n or N_STEPS, classes or D_CLASSES
    returns = RETURNS if returns is None else returns
    items = list(WINDOWS) if items is None else list(items)
    k, m = len(classes), n - returns
    shares = [c for c in range(k) for _ in range(m // k + (c < m % k))]
    for _ in range(20000):
        rng.shuffle(shares)
        back = set(return_steps(n, returns, rng))
        todo = list(shares)
        seq, prev, used = [], HOME, {i: 0 for i in items}
        for step in range(n):
            if step in back:  # A -> B -> A
                prev = seq[step - 2]
                used[prev] += 1
                seq.append(prev)
                continue
            lo, hi = classes[todo.pop()]
            cand = [i for i in items
                    if i != prev and lo <= item_dist(prev, i) <= hi]
            if not cand:
                break
            first = [i for i in cand if i in prefer and not used[i]]
            if first:
                cand = first
            least = min(used[i] for i in cand)
            prev = rng.choice([i for i in cand if used[i] == least])
            used[prev] += 1
            seq.append(prev)
        else:
            return seq
    raise RuntimeError(f"no sequence for {classes} in {ROW}")


def is_return(seq, step):
    """Step `step` of seq goes back to the item two steps before."""
    return step >= 2 and seq[step] == seq[step - 2]


# Registered participants (student ids): participants.csv next to this file,
# columns id, role, order, note; lines starting with # are comments. v2 reads
# "order" as the participant's running number (1, 2, ...): it picks the
# technique order (and the D layout). Ids not listed use --order.
REGISTRY_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                             "participants.csv")
ROLES = ("admin", "pilot")


def load_registry(path=REGISTRY_PATH):
    """{id: {"role", "order", "note"}}; {} without the file."""
    if not os.path.exists(path):
        return {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        lines = [ln for ln in f if ln.strip() and not ln.lstrip().startswith("#")]
    out = {}
    for row in csv.DictReader(lines):
        pid = (row.get("id") or "").strip().upper()
        try:
            order = int(row.get("order") or 0)
        except ValueError:
            order = 0
        if pid and (row.get("role") or "").strip() in ROLES and order >= 1:
            out[pid] = {"role": row["role"].strip(), "order": order,
                        "note": (row.get("note") or "").strip()}
    return out


def participant_number(participant, registry=None):
    """Running number: the registered one, else the number in the id."""
    reg = load_registry() if registry is None else registry
    if participant.upper() in reg:
        return reg[participant.upper()]["order"]
    digits = "".join(ch for ch in participant if ch.isdigit())
    return int(digits or 1)


def order_index(n):
    """Technique order (0-3) of running number n: 1, 2, 3, 4, 1 ..."""
    return (n - 1) % len(ORDERS)


def participant_order(participant, order=None, registry=None):
    """Technique order: --order (1-4) first, else from the running number."""
    if order:
        return ORDERS[order - 1]
    return ORDERS[order_index(participant_number(participant, registry))]


# Participant ids: student number (8 digits) or EXT + 3 digits
ID_RE = re.compile(r"^([0-9]{8}|EXT[0-9]{3})$")
ID_MAX = 8
# typed characters an id can have (the Korean input source gives the jamo)
ID_CHARS = {**{str(d): str(d) for d in range(10)},
            "e": "E", "x": "X", "t": "T", "ㄷ": "E", "ㅌ": "X", "ㅅ": "T"}


def valid_id(pid, registry=None):
    return bool(ID_RE.match(pid)) or pid in (registry or {})


# 4-finger system gestures that must be off (missing setting = on)
GESTURE_KEYS = (("TrackpadFourFingerHorizSwipeGesture", "swipe between desktops"),
                ("TrackpadFourFingerVertSwipeGesture", "Mission Control"),
                ("TrackpadFourFingerPinchGesture", "pinch"))


def gestures_on():
    """Names of the 4-finger system gestures that are on ([] off or unknown
    system)."""
    if sys.platform != "darwin":
        return []
    on = []
    for key, name in GESTURE_KEYS:
        try:
            v = subprocess.run(["defaults", "read",
                                "com.apple.AppleMultitouchTrackpad", key],
                               capture_output=True, text=True,
                               timeout=2).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            v = "0"
        if v != "0":
            on.append(name)
    return on


def order_name(n):
    """'Linear -> Mission Control -> ...' for order n (1-4)."""
    return " -> ".join(TECH[c] for c in ORDERS[n - 1])


# Tutorial texts (2026-11-29): friendly and step by step, Korean first (the
# Toss voice: short sentences ending in -요) and English under it.
# Key: (part, technique); part "core" = desktops, "D" = windows.
TUTOR = {
    # ko: the user's wording (2026-11-30; small spacing fixes), en: matched to
    # it line by line. Each line shows while its part of the demo plays
    # (demo_script's "line" events)
    ("core", "linear"): dict(
        title=("쓸어서 데스크탑 전환", "Swipe to switch desktops"),
        ko=["네 손가락을 올리고 왼쪽이나 오른쪽으로 쓸어 주세요.",
            "한 번 쓸 때마다 옆 데스크탑으로 한 칸씩 가요."],
        en=["Place four fingers and swipe left or right.",
            "Each swipe moves you one desktop over."],
        hint=("네 손가락으로 쓸어서 한 칸씩 가 보세요",
              "Swipe with four fingers, one desktop at a time")),
    ("core", "mission"): dict(
        title=("모든 데스크탑 한눈에 보기", "See all your desktops at once"),
        ko=["네 손가락으로 위로 쓸어 올려 주세요.",
            "화면 위쪽에 데스크탑들이 나타나요.",
            "가고 싶은 데스크탑을 클릭해 보세요."],
        en=["Swipe up with four fingers.",
            "Your desktops appear along the top.",
            "Click the desktop you want to go to."],
        hint=("위로 쓸어 올리고, 데스크탑을 클릭해 보세요",
              "Swipe up, then click the desktop")),
    ("core", "switcher"): dict(
        title=("키보드로 데스크탑 전환", "Switch desktops with the keyboard"),
        ko=["⌥ Option + Tab을 눌러 보세요.",
            "Tab을 다시 누를 때마다 다음 칸으로 넘어가요.",
            "⌥ Option 키를 누른 채로 ← → 화살표로도 움직일 수 있어요.",
            "원하는 데스크탑에서 ⌥ Option을 떼 주세요."],
        en=["Press ⌥ Option + Tab.",
            "Each further press of Tab moves to the next one.",
            "While holding ⌥ Option, the ← → arrow keys move it too.",
            "Let go of ⌥ Option on the desktop you want."],
        hint=("Option + Tab과 ← → 화살표를 사용해서 원하는 곳으로 이동해 보세요",
              "Use Option + Tab and the ← → keys to get where you want")),
    ("core", "slingshot"): dict(
        title=("새총처럼 당겨서 데스크탑 고르기", "Pull, aim, release: pick a desktop"),
        ko=["가고 싶은 데스크탑의 반대쪽으로 살짝 당겨 주세요.",
            "그 데스크탑이 조준되면 손가락을 떼세요.",
            "취소하려면 가운데 동그라미로 돌아와서 떼요."],
        en=["Pull: drag a little away from the desktop you want.",
            "Aim, then release: once it is aimed at, lift your fingers.",
            "To cancel, come back to the middle circle and lift."],
        hint=("당기고, 조준하고, 발사하세요", "Pull, aim, release")),
    ("D", "mission"): dict(
        title=("데스크탑 안의 창까지 고르기", "Pick a window inside a desktop"),
        ko=["위로 쓸어 올리고, 위쪽에서 데스크탑을 클릭해 이동해요.",
            "그 데스크탑에서 원하는 창을 클릭해요."],
        en=["Swipe up and click a desktop at the top to go there.",
            "Then click the window you want on that desktop."],
        hint=("쓸어 올려 데스크탑으로 이동하고, 창을 클릭해 보세요",
              "Swipe up, go to the desktop, then click the window")),
    ("D", "slingshot"): dict(
        title=("조준한 그대로 창까지 고르기", "Keep aiming through to a window"),
        ko=["데스크탑을 조준하고 잠깐 멈춰 주세요.",
            "창들이 바깥쪽에 펼쳐져요.",
            "원하는 창을 조준하고 손가락을 떼세요."],
        en=["Aim at a desktop and hold still for a moment.",
            "Its windows open up along the outside.",
            "Aim at the window you want and release."],
        hint=("조준한 채 멈추면 창이 펼쳐져요. 원하는 창을 조준하고 발사하세요",
              "Hold to open the windows, then aim and release")),
}
TUTOR.update({  # re-eval (2026-12-01): explicit openings and the sequential way
    ("D", "slingshot", "thumb"): dict(
        title=("엄지로 창 펼치기", "Touch with your thumb to open the windows"),
        ko=["데스크탑을 조준한 채 엄지를 트랙패드에 살짝 대 주세요.",
            "창들이 바깥쪽에 펼쳐져요.",
            "원하는 창을 조준하고 손가락을 떼세요."],
        en=["Aim at a desktop, then touch the trackpad lightly with your thumb.",
            "Its windows open up along the outside.",
            "Aim at the window you want and release."],
        hint=("조준하고 엄지를 대면 창이 펼쳐져요. 원하는 창을 조준하고 발사하세요",
              "Aim, touch with your thumb to open, then aim and release")),
    ("D", "slingshot", "click"): dict(
        title=("눌러서 창 펼치기", "Press to open the windows"),
        ko=["데스크탑을 조준한 채 트랙패드를 꾹 눌러 클릭해 주세요.",
            "창들이 바깥쪽에 펼쳐져요.",
            "원하는 창을 조준하고 손가락을 떼세요."],
        en=["Aim at a desktop, then press the trackpad down to click.",
            "Its windows open up along the outside.",
            "Aim at the window you want and release."],
        hint=("조준하고 꾹 누르면 창이 펼쳐져요. 원하는 창을 조준하고 발사하세요",
              "Aim, press to open, then aim and release")),
    ("D", "slingshot", "lift"): dict(
        title=("손가락 하나 떼서 창 펼치기", "Lift one finger to open the windows"),
        ko=["데스크탑을 조준한 채 손가락 하나(새끼손가락)를 떼 주세요.",
            "창들이 펼쳐져요. 세 손가락은 이 창들 안에서만 움직여요(다시 대면 데스크탑으로).",
            "원하는 창을 조준하고 손가락을 모두 떼세요."],
        en=["Aim at a desktop, then lift one finger (the little finger).",
            "Its windows open. Three fingers stay on them (put the finger back for desktops).",
            "Aim at the window you want and lift the rest."],
        hint=("조준하고 새끼손가락을 떼면 창이 펼쳐져요. 원하는 창을 조준하고 발사하세요",
              "Aim, lift your little finger to open, then aim and release")),
    ("R", "sequential"): dict(
        title=("데스크탑으로 간 뒤 창 클릭하기", "Go to the desktop, then click the window"),
        ko=["창이 있는 데스크탑을 당겨서 조준하고 떼세요.",
            "도착한 데스크탑에서 원하는 창을 클릭해요."],
        en=["Pull, aim at the desktop that holds the window, and release.",
            "Then click the window you want on that desktop."],
        hint=("데스크탑으로 쏜 뒤, 창을 클릭해 보세요",
              "Shoot to the desktop, then click the window")),
})


def tutor_text(run):
    """The tutorial text of a block: by module, technique and opening (re-eval
    blocks use the windows texts)."""
    m, t = run["module"], run["tech"]
    o = run.get("open_mode", OPEN_MODE)
    for key in ((m, t, o), (m, t), ("D", t, o) if m == "R" else None,
                ("D", t) if m == "R" else None, ("core", t)):
        if key in TUTOR:
            return TUTOR[key]
    return TUTOR[("core", "slingshot")]


def run_name(run):
    """What the participant sees for a block's technique (Slingshot A / B in
    the re-eval)."""
    return run.get("label") or TECH[run["tech"]]


TUTOR_GO = ("이제 직접 해 보세요", "Now try it yourself")  # shown after one play
# which phase it is, in one place under the card (2026-12-01 night: many
# participants could not tell the demo from their own turn): while the demo
# plays "just watch" (a light pill, the screen framed like a video), after
# one play TUTOR_GO (dark, glowing), once they start "your turn" (dark, a
# live dot, no frame)
TUTOR_WATCH = ("데모 · 보기만 하세요", "Demo · just watch")
TUTOR_YOURS = ("직접 해 보기", "Your turn")
TUTOR_TRY = ("↑ 위에 나온 곳으로 가 보세요", "Your turn: go where the instruction above says")
TUTOR_DONE = ("잘했어요! 다음으로 넘어갈게요", "Nice work! On to the next one")
TUTOR_INTRO = ("네 손가락을 트랙패드에 편하게 올려 놓아 주세요",
               "Rest four fingers comfortably on the trackpad")
TUTOR_INTRO_OK = ("좋아요! 네 손가락이 잘 느껴져요", "Great, all four fingers are there")
TUTOR_SPREAD = ("손가락을 자연스럽게 조금 벌려 주세요", "Spread your fingers a little, naturally")
# After the four fingers: what desktops and windows are (2026-11-30), one
# line after another with the animation (draw_concept, CONCEPT_TIME s)
TUTOR_CONCEPT = [  # (Korean, English, highlighted (desktop, window) or None)
    ("여러 개의 데스크탑이 옆으로 나란히 펼쳐져 있어요",
     "Several desktops are laid out side by side", None),
    ("데스크탑마다 그 안에 창들이 들어 있어요",
     "Each desktop holds its own windows", None),
    ("지시는 이렇게 나와요: 데스크탑 2의 두 번째 창이라는 뜻이에요",
     "Instructions read like this: the second window on desktop 2", (2, 2)),
    ("이건 데스크탑 4의 세 번째 창이에요",
     "And this one is the third window on desktop 4", (4, 3)),
    ("이제 데스크탑을 옮기는 방법을 하나씩 배워 볼게요",
     "Now let's learn the ways to switch, one at a time", None),
]


def run_label(run):
    if run.get("tutorial"):
        return "Tutorial"
    if run["practice"]:
        return "Practice"
    return f"Block {run['block']} / {run['of']}"

# ----------------------------------------------------------------------------
# Look and feel - change these to restyle the whole demo
# ----------------------------------------------------------------------------
# Colors (2026-11-29). Light screens are the default: in a lit room dark
# text on a light screen reads better than the reverse (positive polarity:
# Buchner & Baumgartner 2007, Piepenbrock et al. 2013 - more so for small
# text), and every text / background pair meets WCAG 2.1 (body text >= 4.5:1).
#   soft  (default) - light greys, no pure white (less glare than "light")
#   light - white cards
#   dark  - the dark look with the same contrast rules (no pure black/white)
# The overlays (slingshot menu, Option+Tab) follow the theme: a light glass
# panel on soft / light, the black HUD on dark.
HUD_LIGHT = {
    "overlay_dim": 0.30,               # how dark the desktop gets behind it
    "overlay_bg": "#f1f1f3",           # panel, gaps between sectors, centre
    "overlay_fg": "#232326",           # aimed target, primary text (14:1)
    "overlay_dim_fg": "#85858b",       # idle band, secondary text
    "overlay_line": "#a9a9af",         # outlines, guides, the fork
    "overlay_fill": "#e2e2e6",         # idle target fill
    "overlay_hint": "#232326",         # hint text over the dimmed desktop
    "slot_empty": "#c4c4c9",           # outline of an empty menu slot (C)
    "switch_bg": "#f1f1f3",            # Option+Tab panel
    "switch_edge": "#a9a9af",
    "switch_sel": "#c9c9ce",           # rounded box behind the picked item
    "switch_tile": "#e2e2e6",
    "switch_text": "#232326",
}
HUD_DARK = {
    "overlay_dim": 0.55,
    "overlay_bg": "#000000",
    "overlay_fg": "#f2f2f2",
    "overlay_dim_fg": "#8a8a8a",
    "overlay_line": "#3a3a3a",
    "overlay_fill": "#1c1c1c",
    "overlay_hint": "#f2f2f2",
    "slot_empty": "#262626",
    "switch_bg": "#1c1c1e",
    "switch_edge": "#3a3a3c",
    "switch_sel": "#48484a",
    "switch_tile": "#2c2c2f",
    "switch_text": "#f5f5f7",
}
PALETTES = {
    "soft": {
        "void": "#bcbcc1",             # around desktops (gaps, zoomed out)
        "wall_top": "#d8d8dc",         # desktop background (top -> bottom)
        "wall_bottom": "#d8d8dc",
        "window": "#ebebee",           # card on the desktop
        "window_edge": "#a3a3a8",
        "numeral": "#232326",          # the big number, main text (13:1)
        "caption": "#55555a",          # small text (6.3:1 on the card)
        "faint": "#5e5e63",            # least important text (5.5:1, 4.6 on wall)
        "hover": "#dcdce0",            # control under the pointer
        "track": "#e0e0e4",            # input field and switch background
        "primary_hover": "#000000",
        "keycap": "#e0e0e4",
        "table_bg": "#e4e4e8",
        "table_head": "#d9d9de",
        "task_bg": "#2a2a2d",          # instruction pill, chosen switch
        "task_fg": "#f4f4f6",
        "task_sub": "#a9a9ae",
        "dock_tile": "#c6c6cb",
        "dock_tile_text": "#36363a",
        "dock_tile_on": "#2a2a2d",
        "dock_tile_on_text": "#f4f4f6",
        "mc_bar": "#cbcbd0",
        "mc_current": "#2a2a2d",
        "mc_hover": "#5e5e63",
        **HUD_LIGHT,
    },
    "light": {
        "void": "#c7c7cc",
        "wall_top": "#e5e5ea",
        "wall_bottom": "#e5e5ea",
        "window": "#ffffff",
        "window_edge": "#aeaeb2",
        "numeral": "#1c1c1e",
        "caption": "#636366",
        "faint": "#76767b",
        "hover": "#e5e5ea",
        "track": "#f2f2f7",
        "primary_hover": "#000000",
        "keycap": "#f2f2f7",
        "table_bg": "#f7f7fa",
        "table_head": "#ececf1",
        "task_bg": "#1c1c1e",
        "task_fg": "#ffffff",
        "task_sub": "#aeaeb2",
        "dock_tile": "#d1d1d6",
        "dock_tile_text": "#3a3a3c",
        "dock_tile_on": "#1c1c1e",
        "dock_tile_on_text": "#ffffff",
        "mc_bar": "#d8d8dd",
        "mc_current": "#1c1c1e",
        "mc_hover": "#76767b",
        **HUD_LIGHT,
    },
    "dark": {
        "void": "#101012",
        "wall_top": "#1c1c1e",
        "wall_bottom": "#1c1c1e",
        "window": "#2c2c2e",
        "window_edge": "#545458",
        "numeral": "#f2f2f7",
        "caption": "#aeaeb2",
        "faint": "#98989d",
        "hover": "#3a3a3c",
        "track": "#1c1c1e",
        "primary_hover": "#ffffff",
        "keycap": "#3a3a3c",
        "table_bg": "#262628",
        "table_head": "#323234",
        "task_bg": "#f2f2f7",
        "task_fg": "#1c1c1e",
        "task_sub": "#636366",
        "dock_tile": "#2c2c2e",
        "dock_tile_text": "#aeaeb2",
        "dock_tile_on": "#f2f2f7",
        "dock_tile_on_text": "#1c1c1e",
        "mc_bar": "#161618",
        "mc_current": "#f2f2f7",
        "mc_hover": "#98989d",
        **HUD_DARK,
    },
}
THEME_NAME = "soft"
THEME = {
    "font": None,                      # None = macOS system font (SF)
    "shade": "#000000",                # what dimmed things fade toward
    # desktops (2026-11-29: plain cards, no macOS menu bar or window chrome)
    "window_frame": (0.20, 0.14, 0.80, 0.80),  # x0, y0, x1, y1 of the screen
                                       # (Home; windows: win_frames)
    "corner": 22,                      # card corner radius (px)
    "numeral_size": 150,               # pt
    "wallpaper_bands": 1,              # background gradient steps (1 = flat)
    # Home desktop (start screen)
    "home_frame": (0.05, 0.04, 0.95, 0.905),  # its card, larger than the rest
    "count_dim": 0.45,                 # Home darkening behind the countdown
    # experiment instruction pill (also marks the fastest total)
    "task_size": 19,                   # pt, the instruction line (14 until
    "task_h": 46,                      # px, its pill height     2026-11-30)
    "task_pad": 28,                    # px, text to pill end
    # position strip at the bottom: desktops in the linear order
    "dock_tile_size": 30,
    # Mission Control (linear mode, swipe up)
    "mc_bar_h": 0.19,                  # strip height, fraction of the screen
    "mc_window_frame": (0.28, 0.30, 0.72, 0.76),  # the window while open
    "mc_wall_dim": 0.35,               # wallpaper darkening while open
    # slingshot overlay
    # windows: see win_frames / expose_frames (1-4 per desktop)
    "d_numeral_size": 110,             # pt, the window number (win_face)
    "app_name_size": 64,               # pt, a full-screen app's name
    "back_dim": 0.18,                  # darkening of the window behind
    # Option+Tab panel (the Cmd+Tab look, monochrome)
    "switch_tile_size": 76,            # px, shrinks to fit the screen
    **PALETTES[THEME_NAME],
}


def use_theme(name):
    """Switch the colors (before the App starts)."""
    global THEME_NAME, BG, FG, DIM, LINE, FILL
    THEME_NAME = name
    THEME.update(PALETTES[name])
    BG, FG = THEME["overlay_bg"], THEME["overlay_fg"]
    DIM, LINE, FILL = (THEME["overlay_dim_fg"], THEME["overlay_line"],
                       THEME["overlay_fill"])
BG, FG = THEME["overlay_bg"], THEME["overlay_fg"]
DIM, LINE, FILL = THEME["overlay_dim_fg"], THEME["overlay_line"], THEME["overlay_fill"]
CREDIT = "UNIST CSE333 HCI Project  ·  Team 5  ·  shunkim"  # Home, bottom right
FONT = "Helvetica Neue"  # replaced by THEME["font"] / the system font at start


def angle_diff(a, b):
    return abs((a - b + 180) % 360 - 180)


def sdiff(a, b):
    """Signed a - b in degrees, -180 .. 180 (+ = counterclockwise = left
    on the upper arc)."""
    return (a - b + 180.0) % 360.0 - 180.0


def arc_edge():
    """Degrees past 0 / 180 the layer-1 arc (and an opened window arc) may
    reach. v3: ARC_REACH. v3.1: the rest arc's own outer ends - the end
    desktops point at 0 / 180, so their segments reach ANGLE_TOLERANCE past
    them - plus LAYOUT_REACH (user, 2026-12-01 night: measured from 0 / 180,
    desktops 1 and 8 were cut in half)."""
    if LAYOUT_REACH is None:
        return ARC_REACH
    return ANGLE_TOLERANCE + LAYOUT_REACH


def arc_layout(focus=None, center=None, half=None, pad=0.0):
    """Arc: {desktop: (left, right)} angles of the layer-1 segments, in the
    shown (display) angles. No focus: each desktop its own range, its
    direction +- ANGLE_TOLERANCE. Focus: its segment `half` either side of
    `center` (moved in to stay within ARC_REACH past the ends); going
    outward the others keep their own length while there is room, the
    farthest shrink to nothing (drawn as dots, never picked).

    pad (v3.1, the opened layout only): the two neighbours of the opened
    desktop are `pad` degrees longer - that much past the window arc's ends
    still picks the edge window (ARC_BACK), and the neighbour keeps its own
    length beyond it, as far as the reach allows. pad 0 = v3 exactly."""
    t = ANGLE_TOLERANCE
    if focus is None:
        return {d: (MENU[d]["angle"] + t, MENU[d]["angle"] - t) for d in SLOTS}
    edge = arc_edge()
    hi, lo = 90 + ARC_SPAN / 2 + edge, 90 - ARC_SPAN / 2 - edge
    half = min(half, (hi - lo) / 2)
    i = SLOTS.index(focus)
    # kept within the reach only - moving the window arc in to make room
    # for the padded neighbours turned the aim by 20-60 degrees on opening
    # (2026-12-01); a neighbour pushed past the reach is not pickable there.
    # The window arc ends where the desktop arc does (arc_edge)
    c_hi = 90 + ARC_SPAN / 2 + edge - half
    c_lo = 90 - ARC_SPAN / 2 - edge + half
    center = max(c_lo, min(c_hi, center))
    a0, a1 = center + half, center - half
    out = {focus: (a0, a1)}

    def widths(n, room):
        """Nearest first. v3: each keeps its length while there is room, the
        farthest shrink to nothing. v3.1 (LAYOUT_REACH set, 2026-12-01
        night): the nearest keeps its length (with pad), the others shrink
        evenly to fill the room to the end - none vanishes just because one
        desktop is aimed, and the last one meets the arc's end. Opened (pad):
        the nearest keeps its length first."""
        ws = [2 * t + (pad if k == 0 else 0.0) for k in range(n)]
        if LAYOUT_REACH is None:
            out_ = []
            for w in ws:
                w = max(0.0, min(w, room))
                out_.append(w)
                room -= w
            return out_
        room = max(0.0, room)
        if not ws or sum(ws) <= room:
            return ws
        if not pad:  # layer 1 (nothing opened): all on that side alike
            return [w * room / sum(ws) for w in ws]
        first, rest = min(ws[0], room), sum(ws[1:])  # opened: the neighbour
        # keeps its length (it holds the ARC_BACK margin), the rest shrink
        k = (room - first) / rest if rest > 0 else 0.0
        return [first] + [w * k for w in ws[1:]]

    edge = a0
    left = list(reversed(SLOTS[:i]))             # to the left, nearest first
    for d, w in zip(left, widths(len(left), hi - a0)):
        out[d] = (edge + w, edge)
        edge += w
    edge = a1
    right = SLOTS[i + 1:]                        # to the right, nearest first
    for d, w in zip(right, widths(len(right), a1 - lo)):
        out[d] = (edge, edge - w)
        edge -= w
    return out


def launch_angle(pull):
    return math.degrees(math.atan2(-pull[1], -pull[0])) % 360  # opposite of pull


# ----------------------------------------------------------------------------
# Interaction logic (input-independent, so it can be unit-tested)
# ----------------------------------------------------------------------------
def child_angles(d):
    """Launch angles of desktop d's windows in layer 2 (left -> right):
    CHILD_STEP apart (CHILD_SPAN at most) around d's own outward direction
    (CHILD_TURN_IN: turned toward the middle near the ends). [] for one
    window."""
    n = min(len(CHILDREN.get(d, ())), CHILD_MAX)
    if n < 2:
        return []
    span = min(CHILD_SPAN, CHILD_STEP * (n - 1))
    c = MENU[d]["angle"]
    if CHILD_TURN_IN:
        lo, hi = 90.0 - ARC_SPAN / 2 + span / 2, 90.0 + ARC_SPAN / 2 - span / 2
        c = max(lo, min(hi, c)) if lo <= hi else 90.0
    return [c + span / 2 - span * k / (n - 1) for k in range(n)]


class NodeLogic:
    """v3 slingshot: feed it the centroid of the touching fingers each frame.

    Coordinates: x in [0,1] left->right, y in [0,1] bottom->top (as
    MultitouchSupport). layer 0 = nothing aimed (dead zone, off the arc),
    1 = layer-1 node `node` aimed, 2 = layer 2 open on `node` with window
    `child` aimed (None = the desktop itself). sel() = what a release picks.
    on_select((space, window or None), pull, duration, info) /
    on_cancel(pull, duration, info); info = layer, open_s (first opening,
    s after the touch), backs (layer 2 -> 1), snaps (aimed item changes),
    open_mode.
    """

    def __init__(self, on_select=None, on_cancel=None, front=None):
        self.on_select = on_select or (lambda *a: None)
        self.on_cancel = on_cancel or (lambda *a: None)
        self.front = front or (lambda d: None)  # desktop -> its front window
        self.reset()

    def reset(self):
        self.active = False
        self.anchor = self.smooth = None
        self.pull = (0.0, 0.0)   # hand travel from the touch (aspect-corrected)
        self.t_start = None
        self.layer = 0
        self.node = None         # aimed layer-1 space
        self.child = None        # aimed window in layer 2 (None = the desktop)
        self.origin = None       # pull where layer 2 opened
        self.aim2 = (0.0, 0.0)   # layer-2 aim from the parent (launch side)
        self.row_start = 0       # row: index the pick starts on (front window)
        self.slice = None        # arc: window index the aim lights in layer 1
        self.frozen = None       # arc: (desktop, centre, half) of the last
                                 # opened segment: the layout keeps it for
                                 # the rest of the gesture (back included)
        self.offset = 0.0        # arc: shown aim = hand's launch angle + this
                                 # (set on opening, so the aim stays on its
                                 # window while the slices widen)
        self.arc_left = None     # arc: shown angle of the window arc's left end
        self.arc_x = None        # arc: the aim on it, in windows from the left
        self.t_open = None       # when layer 2 opened (the latest time)
        self.first_open = None   # first opening, s after the touch
        self.dwell_t0 = None     # aim resting on this node since
        self.armed = True        # pull opening allowed (re-armed below OPEN_PULL)
        self.press_req = False   # OPEN_MODE click: a trackpad click asked to open
        self.speed = 0.0         # hand speed, pad widths / s
        self.backs = 0
        self.snaps = 0
        self._prev_slice = None
        self.last_sel = None
        self.trail = collections.deque()    # (time, pull), last 0.1 s
        self.history = collections.deque()  # (time, pull, sel, layer)
        self.parked = False      # lift layers: three fingers back in the middle

    @property
    def target(self):
        """v2 name: what a release now would pick, or None."""
        return self.sel()

    def sel(self):
        if self.parked:  # lift layers: in the middle, nothing picked
            return None
        if self.layer == 2:
            return (self.node, self.child)
        if self.layer == 1:
            return (self.node, None)
        return None

    def update(self, centroid, now=None):
        """centroid: (x, y) while the gesture finger count is down, else None."""
        now = time.time() if now is None else now
        if centroid is not None:
            if not self.active:
                self.active = True
                self.anchor = self.smooth = centroid
                self.t_start = now
            a = SMOOTHING_L2 if self.layer == 2 else SMOOTHING
            self.smooth = (a * centroid[0] + (1 - a) * self.smooth[0],
                           a * centroid[1] + (1 - a) * self.smooth[1])
            self.pull = (self.smooth[0] - self.anchor[0],
                         (self.smooth[1] - self.anchor[1]) / PAD_ASPECT)
            self.trail.append((now, self.pull))
            while len(self.trail) > 1 and self.trail[0][0] < now - 0.1:
                self.trail.popleft()
            t0, p0 = self.trail[0]
            self.speed = math.dist(p0, self.pull) / (now - t0) if now > t0 else 0.0
            if self.layer == 2:
                self._layer2(now)
            else:
                self._layer1(now)
            s = self.sel()
            if s is not None:
                if self.last_sel is not None and s != self.last_sel:
                    self.snaps += 1
                self.last_sel = s
            view = ((self.layout(), self.arc_left if self.layer == 2 else None)
                    if CHILD_LAYOUT == "arc" else None)
            self.history.append((now, self.pull, s, self.layer, view))
            # keep the newest sample that is at least RELEASE_LOOKBACK old
            while (len(self.history) > 1
                   and self.history[1][0] <= now - RELEASE_LOOKBACK):
                self.history.popleft()
        elif self.active:  # released
            # lifting fingers drags the centroid, so judge from just before it
            _, pull, s, layer, view = self.history[0]
            dur = now - self.t_start
            info = {"layer": layer if s else 0, "open_s": self.first_open,
                    "backs": self.backs, "snaps": self.snaps,
                    "open_mode": OPEN_MODE, "view": view}
            if s is not None:
                self.on_select(s, pull, dur, info)
            else:
                self.on_cancel(pull, dur, info)
            self.reset()

    def layout(self):
        """Arc: the layer-1 layout now (see arc_layout): the opened segment
        stretched (frozen), else the aimed one ARC_FOCUS longer, else rest."""
        if self.frozen:
            return arc_layout(*self.frozen, pad=NEIGHBOR_PAD)
        if self.layer >= 1 and self.node is not None:
            return arc_layout(self.node, MENU[self.node]["angle"],
                              ANGLE_TOLERANCE * ARC_FOCUS)
        return arc_layout()

    def shown(self):
        """Arc: the shown aim angle (the hand's launch angle + offset), in
        -90 .. 270 (the arc is 0 .. 180, right to left)."""
        return 90 + sdiff(launch_angle(self.pull) + self.offset, 90)

    def _pick_arc(self, current=None):
        """Arc, layer 1: the segment under the shown aim in the current
        layout (the current one held ANGLE_HYSTERESIS / 2 past its edges);
        None in the dead zone or beyond ARC_REACH past the ends."""
        dx, dy = self.pull
        if math.hypot(dx, dy) < DEAD_ZONE - (DEAD_HYSTERESIS if current else 0):
            return None
        a = self.shown()
        # past the arc's ends: none (a held aim keeps EDGE_HOLD more, so it
        # does not flicker on the edge)
        if abs(a - 90) > ARC_SPAN / 2 + ARC_REACH + (EDGE_HOLD if current else 0):
            return None
        spans = self.layout()
        h = ANGLE_HYSTERESIS / 2
        if current in spans:
            a0, a1 = spans[current]
            if a1 - h <= a <= a0 + h:
                return current
        live = [(d, a0, a1) for d, (a0, a1) in spans.items() if a0 - a1 > 0.5]
        hit = next((d for d, a0, a1 in live if a1 <= a <= a0), None)
        if self.frozen:
            f = SLOTS.index(self.frozen[0])
            if hit is None or abs(SLOTS.index(hit) - f) > 1:
                # past the opened desktop's neighbours (toward the squeezed
                # ones): let go of the stretch, the hand's own angle again
                self.frozen, self.offset = None, 0.0
                return self._pick_arc(None)
        if hit is not None:
            return hit
        return min(live, key=lambda x: min(abs(a - x[1]), abs(a - x[2])))[0]

    def _layer1(self, now):
        if CHILD_LAYOUT == "arc":
            node = self._pick_arc(self.node if self.layer == 1 else None)
        else:
            node = self._pick_node(*self.pull, self.node if self.layer == 1 else None)
        if node is None and self.frozen and LAYOUT_REACH is not None:
            # v3.1: back in the middle after opening - the stretched arc lets
            # go at once, not only when the fingers lift (user's recording,
            # 2026-12-01 night: it stayed stretched and looked stuck)
            self.frozen, self.offset = None, 0.0
        if node != self.node or node is None or self.speed >= DWELL_SPEED:
            self.dwell_t0 = now  # dwell = resting on one node
        same = node == self.node
        self.node = node
        self.layer = 1 if node is not None else 0
        self.slice = None
        if CHILD_LAYOUT == "arc" and node is not None and child_angles(node):
            a0, a1 = self.layout()[node]
            pos = (a0 - self.shown()) / max(1e-6, a0 - a1) * self._n(node)
            self.slice = self._pick_slice(node, pos, self._prev_slice if same else None)
        self._prev_slice = self.slice
        if math.hypot(*self.pull) < OPEN_PULL:
            self.armed = True
        opening = node is not None and self._can_open(node, now)
        self.press_req = False  # a click counts only on the frame after it
        if opening:
            self.layer, self.origin, self.child = 2, self.pull, None
            self.aim2 = (0.0, 0.0)
            self.t_open = now
            if self.first_open is None:
                self.first_open = now - self.t_start
            if CHILD_LAYOUT == "arc":  # the segment stretches to the window arc
                n = self._n(node)
                k = self.slice if self.slice is not None else 0
                a0, a1 = self.layout()[node]
                pos = (a0 - self.shown()) / max(1e-6, a0 - a1) * n
                x = max(k + SLICE_EDGE, min(k + 1 - SLICE_EDGE, pos))
                # where the window arc goes: centred on the desktop moves the
                # aim far when the edge window is aimed (window 4 of 4 jumped
                # well to the right); centred so the aim stays put does not
                # move it at all. ARC_ANCHOR of the way between (2026-11-30)
                mid = (a0 + a1) / 2
                still = self.shown() + x * SLICE_ANGLE - n * SLICE_ANGLE / 2
                if NEIGHBOR_PAD and node in (SLOTS[0], SLOTS[-1]):
                    # v3.1, the end desktops: the window arc always goes to
                    # the end, the end window's middle flat (0 / 180 deg) -
                    # under the aim it reached past the end only sometimes
                    # (user, 2026-12-01 night)
                    still = 1e3 if node == SLOTS[0] else -1e3
                self.frozen = (node, mid + ARC_ANCHOR * (still - mid),
                               n * SLICE_ANGLE / 2)
                self.arc_left = arc_layout(*self.frozen, pad=NEIGHBOR_PAD)[node][0]
                # the aim keeps its window: shown = arc_left - x slices
                self.offset += (self.arc_left - x * SLICE_ANGLE) - self.shown()
                self.arc_x = x
                self.child = CHILDREN[node][k]

    def press(self):
        """A trackpad click (press) during the gesture: OPEN_MODE click opens
        layer 2 on the aimed desktop at the next frame (F5, 2026-12-01)."""
        if self.active and self.layer == 1:
            self.press_req = True

    def _can_open(self, node, now):
        if not child_angles(node):
            return False  # one window: nothing to open
        if OPEN_MODE in ("click", "thumb", "lift"):
            return self.press_req
        if OPEN_MODE == "none":
            return False
        dwell = now - self.dwell_t0 >= DWELL
        pull = self.armed and math.hypot(*self.pull) >= OPEN_PULL
        return {"dwell": dwell, "pull": pull, "both": dwell or pull}[OPEN_MODE]

    def _layer2(self, now):
        d = self.node
        if CHILD_LAYOUT == "arc" and OPEN_MODE == "lift" and LIFT_LAYERS:
            # three fingers stay on these windows (F9): no slipping back to
            # layer 1 past the ends (the end window holds) or in the middle
            # (nothing picked there, a release cancels); the fourth finger put
            # back is the way back (close_windows)
            ln = math.hypot(*self.pull)
            self.parked = ln < DEAD_ZONE - (0.0 if self.parked else DEAD_HYSTERESIS)
            if self.parked:
                return
            n = self._n(d)
            x = min(n, max(0.0, (self.arc_left - self.shown()) / SLICE_ANGLE))
            self.arc_x = x
            self.child = self._pick_row(d, x - 0.5, self.child)
            return
        if CHILD_LAYOUT == "arc":  # the same aim, now over the window slices
            # back to the middle: the same DEAD_HYSTERESIS as layer 1 (it was
            # missing here - a pull held near the edge opened and closed the
            # windows over and over, with a tick each time; 2026-11-30)
            if math.hypot(*self.pull) < DEAD_ZONE - DEAD_HYSTERESIS:
                self._back(now)
                return
            # turning left (+) moves toward window 1, SLICE_ANGLE a window
            x = (self.arc_left - self.shown()) / SLICE_ANGLE
            self.arc_x = x
            n = self._n(d)
            if not -ARC_BACK / SLICE_ANGLE <= x <= n + ARC_BACK / SLICE_ANGLE:
                self._back(now)
                return
            self.child = self._pick_row(d, x - 0.5, self.child)
            return
        if now - self.t_open < OPEN_SETTLE:  # fanning out: the hand settles
            self.origin, self.child, self.aim2 = self.pull, None, (0.0, 0.0)
            return
        hx, hy = self.pull[0] - self.origin[0], self.pull[1] - self.origin[1]
        if CHILD_LAYOUT == "row":
            if hy > ROW_BACK:  # hand up: back to layer 1
                self._back(now)
                return
            kids = CHILDREN[d][:CHILD_MAX]
            if self.child is None:  # settled: start on the front window
                f = self.front(d)
                self.row_start = kids.index(f) if f in kids else 0
            self.aim2 = (hx, hy)
            self.child = self._pick_row(d, self.row_start + hx / ROW_STEP,
                                        self.child)
            return
        a = math.radians(MENU[d]["angle"])
        # the hand pulls away from the launch direction; back toward the
        # slingshot is along it
        if hx * math.cos(a) + hy * math.sin(a) > BACK_PULL:
            self._back(now)
            return
        self.aim2 = (-hx * CHILD_GAIN, -hy * CHILD_GAIN)
        self.child = self._pick_child(d, self.aim2, self.child)

    def close_windows(self, now):
        """Lift layers (F8): the fourth finger put back - from the windows
        back to the desktops."""
        if self.active and self.layer == 2:
            # the desktops at rest again: free to aim at any of them (the
            # stretched layout kept from the opening held the aim on this one)
            self.parked, self.frozen, self.offset = False, None, 0.0
            self._back(now)

    def _back(self, now):
        """Layer 2 -> layer 1 (the node under the pull now)."""
        self.layer, self.child, self.origin = 1, None, None
        self.aim2 = (0.0, 0.0)
        self.arc_x = None  # the layout and offset stay (frozen)
        self.backs += 1
        self.armed = math.hypot(*self.pull) < OPEN_PULL
        self.dwell_t0 = now
        self._layer1(now)

    @staticmethod
    def _n(d):
        return min(len(CHILDREN[d]), CHILD_MAX)

    @staticmethod
    def _pick_slice(d, pos, current=None):
        """Arc, layer 1: the window slice of segment d at pos (in slices from
        its left end; window 1 is left)."""
        n = min(len(CHILDREN[d]), CHILD_MAX)
        pos -= 0.5  # 0 = middle of slice 1
        if current is not None and abs(pos - current) <= 0.5 + SLICE_HOLD:
            return current
        return int(max(0, min(n - 1, math.floor(pos + 0.5))))

    @staticmethod
    def _pick_row(d, pos, current=None):
        """Row: the window at position pos (0 = window 1, left; fractions
        between two), holding the current one ROW_HOLD past halfway."""
        kids = CHILDREN[d][:CHILD_MAX]
        if current in kids and abs(pos - kids.index(current)) <= 0.5 + ROW_HOLD:
            return current
        return kids[int(max(0, min(len(kids) - 1, math.floor(pos + 0.5))))]

    @staticmethod
    def _pick_child(d, aim, current=None):
        """Window of d under the layer-2 aim, None = the desktop itself."""
        if math.hypot(*aim) < CHILD_DEAD:
            return None
        angs = child_angles(d)
        launch = math.degrees(math.atan2(aim[1], aim[0])) % 360
        span = angs[0] - angs[-1]
        if angle_diff(launch, (angs[0] + angs[-1]) / 2) > span / 2 + CHILD_TOLERANCE:
            return None
        best, best_diff = None, 1e9
        for k, ang in enumerate(angs):
            diff = angle_diff(launch, ang)
            if CHILDREN[d][k] == current:
                diff -= ANGLE_HYSTERESIS
            if diff < best_diff:
                best, best_diff = k, diff
        return CHILDREN[d][best]

    @staticmethod
    def _pick_node(dx, dy, current=None):
        """Layer-1 space under the pull: None in the dead zone or off the arc
        (a launch more than CANCEL_ANGLE past its ends, e.g. pulling up)."""
        if math.hypot(dx, dy) < DEAD_ZONE - (DEAD_HYSTERESIS if current else 0):
            return None
        launch = launch_angle((dx, dy))
        if angle_diff(launch, 90.0) > ARC_SPAN / 2 + CANCEL_ANGLE:
            return None
        held = MENU[current]["dir"] if current in MENU else None
        hold = ANGLE_HYSTERESIS
        best, best_diff = None, 1e9
        for i, ang in enumerate(DIRECTIONS):
            diff = angle_diff(launch, ang)
            if i == held:
                diff -= hold
            if diff < best_diff:
                best, best_diff = i, diff
        return SLOTS[best]


class LinearLogic:
    """Today's macOS Spaces gestures. Horizontal travel drags the row of
    desktops and a release moves at most one desktop (step +1 = next, -1 =
    previous). Vertical travel drives Mission Control (step +1 = up = open,
    -1 = down = close). The first AXIS_LOCK of travel picks the axis; a touch
    that never gets that far is not a gesture."""

    def __init__(self, on_release=None, on_vertical=None):
        self.on_release = on_release or (lambda *a: None)
        self.on_vertical = on_vertical or (lambda *a: None)
        self.reset()

    def reset(self):
        self.active = False
        self.anchor = None
        self.dx = self.dy = 0.0  # travel (fraction of pad width), y up
        self.axis = None         # "x" or "y" once travel passes AXIS_LOCK
        self.t_start = None
        self.history = collections.deque()  # (time, dx, dy), last 0.2 s

    def update(self, centroid, now=None):
        """centroid: (x, y) while the gesture finger count is down, else None."""
        now = time.time() if now is None else now
        if centroid is not None:
            if not self.active:
                self.active = True
                self.anchor = centroid
                self.t_start = now
            self.dx = centroid[0] - self.anchor[0]
            self.dy = (centroid[1] - self.anchor[1]) / PAD_ASPECT
            if self.axis is None and max(abs(self.dx), abs(self.dy)) >= AXIS_LOCK:
                self.axis = "x" if abs(self.dx) >= abs(self.dy) else "y"
            self.history.append((now, self.dx, self.dy))
            while self.history[0][0] < now - 0.2:
                self.history.popleft()
        elif self.active:  # released
            dur = now - self.t_start
            if self.axis == "x":
                dx, vx = self.release_state(1)
                # fingers to the left = next desktop
                self.on_release(-self._step(dx, vx, LINEAR_COMMIT), dx, vx, dur)
            elif self.axis == "y":
                dy, vy = self.release_state(2)
                self.on_vertical(self._step(dy, vy, MC_COMMIT), dy, vy, dur)
            self.reset()

    @staticmethod
    def _step(travel, speed, commit):
        """+1 / -1 / 0 along the axis; a flick wins over the distance."""
        if abs(speed) >= LINEAR_FLICK:
            return 1 if speed > 0 else -1
        if abs(travel) >= commit:
            return 1 if travel > 0 else -1
        return 0

    def release_state(self, k=1):
        """(travel, velocity) along x (k=1) or y (k=2) just before lift-off,
        as NodeLogic does. A flick shorter than two RELEASE_LOOKBACKs is
        judged at its last sample (2026-11-30: quick flicks of 20-60 ms were
        read at their first sample - no travel - and snapped back; most of
        the Linear 'cancels' in the pilots)."""
        h = self.history
        if h[-1][0] - h[0][0] < 2 * RELEASE_LOOKBACK:
            end = h[-1]
        else:
            end = next((s for s in reversed(h)
                        if s[0] <= h[-1][0] - RELEASE_LOOKBACK), h[0])
        start = next((s for s in reversed(h) if s[0] <= end[0] - 0.08), h[0])
        dt = end[0] - start[0]
        return end[k], ((end[k] - start[k]) / dt if dt > 0 else 0.0)


# ----------------------------------------------------------------------------
# Desktop layouts ("worlds"), in screen widths, y up
# ----------------------------------------------------------------------------
def linear_world(i):
    return ROW.index(i) * (1 + LINE_GAP), 0.0


def fan_world(i):
    """Desktops sit where the slingshot menu shows them; the slingshot and
    Home are at 0,0."""
    t = MENU.get(i)
    if i == HOME or t is None:
        return 0.0, 0.0
    r, a = FAN_RADII[t["ring"] - 1], math.radians(t["angle"])
    if N_RINGS == 1:  # far enough out that neighbours (one desktop wide,
        # ANGLE_TOLERANCE * 2 apart) do not overlap mid-flight
        r = max(FAN_RADII[0],
                0.6 / max(math.sin(math.radians(ANGLE_TOLERANCE)), 1e-6))
    return r * math.cos(a), r * math.sin(a)


def bezier(p0, p1, p2, t):
    return tuple((1 - t) ** 2 * a + 2 * (1 - t) * t * b + t ** 2 * c
                 for a, b, c in zip(p0, p1, p2))


# ----------------------------------------------------------------------------
# Input sources: snapshot() -> list of (id, x, y, state)
# ----------------------------------------------------------------------------
TOUCHING_STATES = (3, 4)  # 3 = make touch, 4 = touching


class MacTrackpad:
    """macOS raw trackpad input (MultitouchSupport private framework)."""

    def __init__(self):
        import ctypes as C

        class MTPoint(C.Structure):
            _fields_ = [("x", C.c_float), ("y", C.c_float)]

        class MTReadout(C.Structure):
            _fields_ = [("pos", MTPoint), ("vel", MTPoint)]

        class Finger(C.Structure):
            _fields_ = [
                ("frame", C.c_int), ("timestamp", C.c_double),
                ("identifier", C.c_int), ("state", C.c_int),
                ("finger_id", C.c_int), ("hand_id", C.c_int),
                ("normalized", MTReadout), ("size", C.c_float),
                ("zero1", C.c_int), ("angle", C.c_float),
                ("major_axis", C.c_float), ("minor_axis", C.c_float),
                ("absolute", MTReadout), ("zero2", C.c_int * 2),
                ("density", C.c_float),
            ]

        CALLBACK = C.CFUNCTYPE(C.c_int, C.c_void_p, C.POINTER(Finger),
                               C.c_int, C.c_double, C.c_int)

        mt = C.CDLL("/System/Library/PrivateFrameworks/"
                    "MultitouchSupport.framework/MultitouchSupport")
        cf = C.CDLL("/System/Library/Frameworks/"
                    "CoreFoundation.framework/CoreFoundation")
        mt.MTDeviceCreateList.restype = C.c_void_p
        mt.MTRegisterContactFrameCallback.argtypes = [C.c_void_p, CALLBACK]
        mt.MTDeviceStart.argtypes = [C.c_void_p, C.c_int]
        cf.CFArrayGetCount.argtypes = [C.c_void_p]
        cf.CFArrayGetCount.restype = C.c_long
        cf.CFArrayGetValueAtIndex.argtypes = [C.c_void_p, C.c_long]
        cf.CFArrayGetValueAtIndex.restype = C.c_void_p

        self.lock = threading.Lock()
        self.fingers = []  # list of (id, x, y, state)
        self.frames = 0    # contact frames received (for the input rate)

        def _cb(device, data, n, timestamp, frame):
            snap = [(data[i].identifier, data[i].normalized.pos.x,
                     data[i].normalized.pos.y, data[i].state)
                    for i in range(n)]
            with self.lock:
                self.fingers = snap
                self.frames += 1
            return 0

        self._cb = CALLBACK(_cb)  # keep a reference or it gets GC'd
        devices = mt.MTDeviceCreateList()
        count = cf.CFArrayGetCount(devices)
        if count == 0:
            raise RuntimeError("No multitouch device found")
        for i in range(count):
            dev = cf.CFArrayGetValueAtIndex(devices, i)
            mt.MTRegisterContactFrameCallback(dev, self._cb)
            mt.MTDeviceStart(dev, 0)
        print(f"[trackpad] listening on {count} device(s)")

    def snapshot(self):
        with self.lock:
            return list(self.fingers)


class MouseInput:
    """Mouse drag on the canvas as a one-finger touch (any OS)."""

    def __init__(self, widget):
        self.widget = widget
        self.pos = None
        self.frames = 0
        widget.bind("<ButtonPress-1>", self._move)
        widget.bind("<B1-Motion>", self._move)
        widget.bind("<ButtonRelease-1>", lambda e: setattr(self, "pos", None))

    def _move(self, e):
        w = max(self.widget.winfo_width(), 1)
        h = max(self.widget.winfo_height(), 1)
        self.pos = (e.x / w, 1 - e.y / h)
        self.frames += 1

    def snapshot(self):
        return [] if self.pos is None else [(0, self.pos[0], self.pos[1], 4)]


class ScriptPad:
    """Tutorial demo: four fingers that follow a script of (time, pull)
    keyframes (pull in pad widths from where they land, y up; None = up),
    as the tests' FakePad. Swapped in for the real input while a demo
    plays, so the real screen does what the fingers do."""

    def __init__(self):
        self.frames = 0
        self.keys = []           # (time, pull or None)
        self.anchor = (0.5, 0.42)

    def play(self, keys, t0):
        self.keys = [(t0 + t, p) for t, p in keys]

    def pull_now(self):
        now = time.time()
        k = self.keys
        if not k or now < k[0][0] or now >= k[-1][0]:
            return None
        for (ta, pa), (tb, pb) in zip(k, k[1:]):
            if ta <= now < tb:
                if pa is None or pb is None:
                    return pa
                q = smoothstep((now - ta) / (tb - ta))
                return (pa[0] + (pb[0] - pa[0]) * q, pa[1] + (pb[1] - pa[1]) * q)
        return None

    def snapshot(self):
        self.frames += 1
        p = self.pull_now()
        if p is None:
            return []
        cx = self.anchor[0] + p[0]
        cy = self.anchor[1] + p[1] * PAD_ASPECT
        f = [(i, cx + dx, cy + dy, 4) for i, (dx, dy) in
             enumerate(((-0.16, -0.01), (-0.055, 0.04), (0.055, 0.045), (0.16, 0.0)))]
        if getattr(self, "thumb", False):  # OPEN_MODE thumb's demo: the thumb
            f.append((9, cx - 0.21, cy - 0.20, 4))
        if getattr(self, "lift", False):  # OPEN_MODE lift's demo: the little
            f = f[:3]                     # finger (rightmost) up
        return f


class CoreGraphics:
    """Pointer warp and the Option key state (macOS CoreGraphics, ctypes)."""
    OPTION = 0x80000  # kCGEventFlagMaskAlternate

    def __init__(self):
        import ctypes as C

        class Point(C.Structure):
            _fields_ = [("x", C.c_double), ("y", C.c_double)]

        cg = C.CDLL("/System/Library/Frameworks/CoreGraphics.framework/"
                    "CoreGraphics")
        cg.CGWarpMouseCursorPosition.argtypes = [Point]
        cg.CGWarpMouseCursorPosition.restype = C.c_int32
        cg.CGAssociateMouseAndMouseCursorPosition.argtypes = [C.c_int32]
        cg.CGEventSourceFlagsState.argtypes = [C.c_int32]
        cg.CGEventSourceFlagsState.restype = C.c_uint64
        self.cg, self.Point = cg, Point

    def warp(self, x, y):
        """Move the pointer to x, y (global screen points)."""
        self.cg.CGWarpMouseCursorPosition(self.Point(x, y))
        self.cg.CGAssociateMouseAndMouseCursorPosition(1)

    def option_down(self):
        return bool(self.cg.CGEventSourceFlagsState(0) & self.OPTION)



# ----------------------------------------------------------------------------
# Logging
# ----------------------------------------------------------------------------
# logs/v3/ next to this file (v1 logs/v1, v2 logs/v2)
LOG_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "v3")
LOG_PATH = os.path.join(LOG_DIR, "slingshot_log.csv")
# to = what was picked: 3 (a desktop node) or 3.2 (a window); layer 1 / 2 /
# 0 (cancel); direction = the node's angle; open_s = first layer-2 opening,
# s after the touch; backs = layer 2 -> 1; snap_changes = aimed item changes
LOG_FIELDS = ["time", "mode", "result", "from", "to", "layer", "direction",
              "pull_dist", "launch_angle", "open_s", "backs", "snap_changes",
              "open_mode", "swipe_dx", "swipe_vx",
              "duration_s", "keys",
              "input", "task", "participant", "session", "version", "setup"]
# one row per instruction: time from the instruction to arriving there
EXP_PATH = os.path.join(LOG_DIR, "experiment_log.csv")
# module   = D; group = what the results table sums up
# condition = technique: mission / slingshot (linear / switcher: free use)
# open_mode = how layer 2 opens; spaces = layer-1 nodes; windows = in all
# from, to = windows: 3.2 = desktop 3 window 2, 3 = desktop with one window
# distance = linear row slots between their spaces
# layer    = layer of the step's last slingshot pick (1 = a desktop node,
#            2 = layer 2 was open); parent = the target's space, child = its
#            window number, n_windows = windows of that space
# open_s   = instruction -> first layer-2 opening of the step
# backs    = layer 2 -> layer 1 returns; snap_changes = aimed item changes
# return   = 1 if the target is the item two steps before (A -> B -> A)
# mru_rank = the target's place in the Option+Tab list at the instruction
#            (0 = shown now, 1 = the previous one ...), kept in every technique
#            (shuffled at every block start, then follows the visits)
# time_s   = instruction -> target fully on screen (transition included)
# select_s = instruction -> the last committing gesture (slingshot release,
#            swipe, thumbnail / window click, Option release)
# start_s  = instruction -> start of the step's first gesture
# keys     = Tab / arrow presses (Option+Tab)
# errors   = committing gestures that went wrong: a slingshot select, a
#            thumbnail or window click, an Option+Tab pick to another item;
#            a swipe away from the target's desktop
# cancels  = slingshot cancels, swipe snap-backs, Mission Control closed
#            without a pick, Option+Tab cancelled with Esc
# path     = items landed on, in order (the last one is the target)
# setup    = desktops in linear order | menu slots | windows
EXP_FIELDS = ["time", "participant", "session", "version", "order", "module",
              "group", "condition", "open_mode", "spaces",
              "windows",
              "practice", "block", "sequence", "step", "from", "to",
              "distance", "layer", "parent", "child", "n_windows", "return",
              "mru_rank", "time_s", "select_s", "start_s", "open_s", "backs",
              "snap_changes", "actions", "keys", "errors", "cancels", "path",
              "setup", "input", "input_hz", "screen", "mac"]
SESSIONS = ("test", "pilot", "main")  # --session: kind of run ("tune" was
                         # never used; dropped 2026-12-01, old logs keep it)
# Running numbers of ids not in participants.csv, one list per session kind:
# the first new id of a kind is 1, the next 2 ... (order and layout follow it,
# see order_index, d_setup). Written when a session starts; holds student ids.
ASSIGN_PATH = os.path.join(LOG_DIR, "assignments.csv")
# main sessions also go to a file of their own: logs/v3/main/
# logs_<id>_<MMDD-HHMM>.csv (the experiment_log.csv rows of that session,
# HHMM = when it started). Other kinds stay only in the shared logs.
MAIN_DIR = os.path.join(LOG_DIR, "main")
ASSIGN_FIELDS = ["time", "participant", "session", "number", "order", "module",
                 "version"]


def load_assignments(path=None):
    path = path or ASSIGN_PATH
    if not os.path.exists(path):
        return []
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def assigned_number(pid, kind, rows):
    """(number, new): the number pid already has in sessions of this kind,
    else the next free one."""
    seen = []
    for r in rows:
        if r.get("session") != kind:
            continue
        if r.get("participant") == pid:
            return int(r["number"]), False
        if r.get("participant") not in seen:
            seen.append(r.get("participant"))
    return len(seen) + 1, True


COMMITS = ("select", "swipe", "edge", "mission", "switch", "window")
CANCELS = ("cancel", "snapback", "mc_close", "switch_cancel")


def params_version():
    """PARAMS_VERSION plus a short hash of every value that shapes the
    interaction or the experiment: rows of different values never mix."""
    names = ("DEAD_ZONE MAX_PULL ANGLE_HYSTERESIS DEAD_HYSTERESIS SMOOTHING "
             "RELEASE_LOOKBACK PAD_ASPECT LINEAR_GAIN LINEAR_COMMIT LINEAR_FLICK "
             "NATIVE_LAG NATIVE_SLIDE SWIPE_TIME SWIPE_SPAN SWIPE_POWER "
             "MC_OPEN_TIME MC_CLOSE_TIME MC_PICK_LAG MC_PICK_TIME FLIGHT_TIME "
             "FLIGHT_ZOOM FLIGHT_CURVE SWITCH_LAG SWITCH_SLIDE CURSOR_HOME "
             "FAN_RADII LINE_GAP AXIS_LOCK MC_COMMIT MC_TRAVEL L1_COUNT ARC_SPAN "
             "CANCEL_ANGLE MAGNET OPEN_MODE DWELL DWELL_SPEED OPEN_PULL OPEN_SETTLE "
             "CHILD_STEP CHILD_SPAN CHILD_MAX CHILD_GAP CHILD_TURN_IN CHILD_GAIN CHILD_DEAD "
             "CHILD_TOLERANCE CHILD_LAYOUT ROW_STEP ROW_HOLD ROW_BACK SLICE_ANGLE SLICE_HOLD "
             "SLICE_EDGE ARC_BACK ARC_RING ARC_GAP ARC_WIDTH ARC_WIDTH_ON ARC_CORNER EDGE_HOLD ARC_ANCHOR GLOW_FADE GLOW_CORNER ARC_MAGNET ARC_FOCUS ARC_REACH ARC2_GAP "
             "ARC2_WIDTH D_SPREAD BACK_PULL SMOOTHING_L2 HAPTICS FOCUS_SCALE FOCUS_TIME "
             "NODE_RING NODE_SIZE AIM_REACH FOCUS_FALLOFF PULL_FILL_FROM "
             "N_STEPS N_BLOCKS "
             "N_PRACTICE CORE_BLOCKS COUNTDOWN TUTORIAL_STEPS CORE_CLASSES D_TECHS D_WIN_POOL D_APPS D_CLASSES D_RETURNS "
             "FREE_WINDOWS FREE_APPS WIN_SIZE WIN_GAP HOME_LEAVES RETURNS ORDERS").split()
    text = repr([(n, globals()[n]) for n in names])
    if LOOK != "classic":  # the Experiment Day versions stay as they were
        text += repr(("LOOK", LOOK))
        # the second icons look (2026-12-01: old cursor larger, thicker arc,
        # no tile outline, ring short of the tiles) is a version of its own
        text += repr(("ICON", ICON_ARC_EXTRA, ICON_RING_SCALE, CURSOR_SCALE))
    if OPEN_MODE == "lift":  # 2026-12-03: only the lift blocks carry it
        text += repr(("LIFT", LIFT_CONFIRM, LIFT_LAYERS))
    if globals().get("NEIGHBOR_PAD"):  # v3.1 only (v3 never uses it): the window arc's reach
        text += repr(("LAYOUT_REACH from the rest ends", LAYOUT_REACH,
                      "end desktops open to the end",
                      "middle lets the stretch go"))  # 2026-12-01 night
    return f"{PARAMS_VERSION}-{hashlib.sha1(text.encode()).hexdigest()[:6]}"


def mac_name():
    """Model and macOS version, e.g. 'Mac17,2 macOS 26.6.2'."""
    if sys.platform != "darwin":
        return platform.platform()
    try:
        model = subprocess.run(["sysctl", "-n", "hw.model"], text=True,
                               capture_output=True, timeout=2).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        model = "Mac"
    return f"{model} macOS {platform.mac_ver()[0]}"


VERSION = params_version()


# v3 = the Experiment Day (2026-11-30) values; v3.1 = the fixes it pointed to
# (03_lab/v31-plan.md, 2026-12-01): (1) a wider margin past the ends of the
# open window arc before the aim falls back to the neighbouring desktop
# (a third of the wrong picks), (2) wider window slices that hold the aim a
# little longer (wrong window of the same desktop), (3) the windows open
# sooner (instruction -> open took about 1.5 s). Only the window part
# changes; the desktop arc is the same. The version hash follows the values,
# so v3 rows keep the Experiment Day version and never mix with v3.1.
# NEIGHBOR_PAD (arc_layout's pad) is not in the version hash, so that v3 keeps
# its Experiment Day version; it only moves together with ARC_BACK (which is).
VARIANTS = {
    "v3":   {"ARC_BACK": 15.0, "SLICE_ANGLE": 22.0, "ROW_HOLD": 0.20,
             "DWELL": 0.28, "DWELL_SPEED": 0.30, "OPEN_PULL": 0.20,
             "ARC_ANCHOR": 0.7, "NEIGHBOR_PAD": 0.0, "SLICE_MAGNET": False,
             "LAYOUT_REACH": None},  # None = ARC_REACH, as on Experiment Day
    # SLICE_ANGLE 30 -> 27 (user, 2026-12-01 night: the window arc felt a
    # little wide; the click is an explicit step, so slightly smaller slices)
    "v3.1": {"ARC_BACK": 20.0, "SLICE_ANGLE": 27.0, "ROW_HOLD": 0.25,
             "DWELL": 0.20, "DWELL_SPEED": 0.45, "OPEN_PULL": 0.17,
             # the aim stays put when the windows open (user, 2026-12-01:
             # a layer-1 aim is not made with layer 2 in mind, so the aim
             # gliding over to the window was a large, unasked turn); the
             # window arc is placed under the aim instead
             "ARC_ANCHOR": 1.0, "NEIGHBOR_PAD": 20.0,
             # drawn aim pulled toward the lit window slice (not the desktop's
             # middle), so it does not jump when that slice opens
             "SLICE_MAGNET": True,
             # the layer-1 layout (drawn and judged) and an opened window
             # arc stay inside the rest arc's ends (arc_edge; user,
             # 2026-12-01 night: aiming or opening desktop 1 / 8 swung the
             # whole arc 20 degrees past them)
             "LAYOUT_REACH": 0.0},
}
VARIANT = "v3.1"         # the default from 2026-12-01; Home's Variant row / --variant


def set_variant(name):
    """Switch the window-part values to a variant; the version follows."""
    global VARIANT, VERSION
    for k, v in VARIANTS[name].items():
        globals()[k] = v
    VARIANT = name
    VERSION = params_version()


set_variant(VARIANT)


HAPTIC_QUIET = 0.35      # s: no second tick for the same target this soon
CLICK_QUIET = 0.15       # s: OPEN_MODE click - no app ticks while the trackpad is
                         # held down and this long after it comes up: the
                         # trackpad's own click (down and up) is the feedback;
                         # with our ticks a click felt like several (2026-12-01)


def set_haptics(on):
    """Haptics on / off; the logged version follows."""
    global HAPTICS, VERSION
    HAPTICS = bool(on)
    VERSION = params_version()


class Haptics:
    """The trackpad's haptic engine (NSHapticFeedbackManager), called
    through the Objective-C runtime with ctypes - no PyObjC needed (Tk has
    AppKit loaded already). macOS plays it only while a finger is on a
    Force Touch trackpad and this app is in front; elsewhere it does
    nothing. Patterns: 0 generic, 1 alignment, 2 level change."""

    def __init__(self):
        self.ok = False
        try:
            objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
            ctypes.cdll.LoadLibrary("/System/Library/Frameworks/AppKit.framework/AppKit")
            objc.objc_getClass.restype = ctypes.c_void_p
            objc.objc_getClass.argtypes = [ctypes.c_char_p]
            objc.sel_registerName.restype = ctypes.c_void_p
            objc.sel_registerName.argtypes = [ctypes.c_char_p]
            addr = ctypes.cast(objc.objc_msgSend, ctypes.c_void_p).value
            send0 = ctypes.CFUNCTYPE(ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(addr)
            self._send = ctypes.CFUNCTYPE(None, ctypes.c_void_p, ctypes.c_void_p,
                                          ctypes.c_long, ctypes.c_ulong)(addr)
            cls = objc.objc_getClass(b"NSHapticFeedbackManager")
            self._perf = send0(cls, objc.sel_registerName(b"defaultPerformer")) if cls else None
            self._sel = objc.sel_registerName(b"performFeedbackPattern:performanceTime:")
            self.ok = bool(self._perf)
        except (OSError, AttributeError, TypeError):
            self.ok = False

    def play(self, pattern=1):
        if self.ok and HAPTICS:
            try:
                self._send(self._perf, self._sel, pattern, 1)  # 1 = now
            except Exception:
                self.ok = False


def set_open_mode(mode):
    """Layer-2 opening (dwell / pull / both); the logged version follows."""
    global OPEN_MODE, VERSION
    OPEN_MODE = mode
    VERSION = params_version()


def open_log(path, fields=LOG_FIELDS):
    """Append to a CSV log; a log with other columns is set aside first."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path):
        with open(path, newline="") as f:
            header = next(csv.reader(f), None)
        if header is None:  # empty file: just start over
            os.remove(path)
        elif header != fields:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            os.rename(path, path[:-4] + f"_old_{stamp}.csv")
    new_file = not os.path.exists(path)
    log_f = open(path, "a", newline="")
    log = csv.writer(log_f)
    if new_file:
        log.writerow(fields)
        log_f.flush()  # stopping from VS Code kills the process without quit()
    return log_f, log


# ----------------------------------------------------------------------------
# Drawing helpers
# ----------------------------------------------------------------------------
def mix(a, b, t):
    """Blend two hex colors: t = 0 -> a, t = 1 -> b (Tk has no alpha)."""
    t = max(0.0, min(1.0, t))
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * t)
                                   for x, y in zip(ca, cb))


def ease_out(p):
    return 1 - (1 - p) ** 3


def smoothstep(p):
    """The native desktop slide (Ctrl+N) curve."""
    return p * p * (3 - 2 * p)


def swipe_ease(p):
    """The native 4-finger swipe after the release (0..1 over SWIPE_TIME)."""
    def f(t):
        return 1 - (1 - min(1.0, t / SWIPE_SPAN)) ** SWIPE_POWER
    return f(p * SWIPE_TIME) / f(SWIPE_TIME)


class Painter:
    """Canvas drawing darkened by dim (0..1), since Tk has no alpha."""

    def __init__(self, cv, dim=0.0):
        self.cv, self.dim = cv, dim

    def c(self, color):
        return (mix(color, THEME["shade"], self.dim) if color and self.dim
                else color)

    def rect(self, x0, y0, x1, y1, fill, r=0, outline="", width=1):
        if r >= 1:
            r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
            pts = [x0 + r, y0, x0 + r, y0, x1 - r, y0, x1 - r, y0, x1, y0,
                   x1, y0 + r, x1, y0 + r, x1, y1 - r, x1, y1 - r, x1, y1,
                   x1 - r, y1, x1 - r, y1, x0 + r, y1, x0 + r, y1, x0, y1,
                   x0, y1 - r, x0, y1 - r, x0, y0 + r, x0, y0 + r, x0, y0]
            self.cv.create_polygon(pts, smooth=True, fill=self.c(fill),
                                   outline=self.c(outline), width=width)
        else:
            self.cv.create_rectangle(x0, y0, x1, y1, fill=self.c(fill),
                                     outline=self.c(outline), width=width)

    def pill(self, x0, y0, x1, y1, fill, outline="", width=1):
        """Bar with fully round ends, drawn as round-capped strokes: smooth
        edges (Tk's smoothed polygons look jagged on round corners)."""
        h, cy = y1 - y0, (y0 + y1) / 2
        a = x0 + h / 2
        b = max(a + 0.01, x1 - h / 2)
        if outline:
            self.cv.create_line(a, cy, b, cy, width=h, fill=self.c(outline),
                                capstyle="round")
            h -= 2 * width
        if fill and h > 0:
            self.cv.create_line(a, cy, b, cy, width=h, fill=self.c(fill),
                                capstyle="round")

    def rrect(self, x0, y0, x1, y1, r, fill="", outline="", width=1):
        """Rounded rectangle from Tk's own arcs, ovals and lines (drawn
        smooth; a smoothed polygon's round corners look jagged)."""
        cv, r = self.cv, max(1.0, min(r, (x1 - x0) / 2, (y1 - y0) / 2))
        if fill:
            f = self.c(fill)
            cv.create_rectangle(x0 + r, y0, x1 - r, y1, fill=f, outline="")
            cv.create_rectangle(x0, y0 + r, x1, y1 - r, fill=f, outline="")
            for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r),
                           (x1 - r, y1 - r)):
                cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=f, outline="")
        if outline:
            o = self.c(outline)
            for (cx, cy), start in (((x1 - r, y0 + r), 0), ((x0 + r, y0 + r), 90),
                                    ((x0 + r, y1 - r), 180), ((x1 - r, y1 - r), 270)):
                cv.create_arc(cx - r, cy - r, cx + r, cy + r, start=start,
                              extent=90, style="arc", outline=o, width=width)
            for xa, ya, xb, yb in ((x0 + r, y0, x1 - r, y0), (x0 + r, y1, x1 - r, y1),
                                   (x0, y0 + r, x0, y1 - r), (x1, y0 + r, x1, y1 - r)):
                cv.create_line(xa, ya, xb, yb, fill=o, width=width)

    def poly(self, pts, fill):
        self.cv.create_polygon(pts, fill=self.c(fill), outline="")

    def house(self, cx, cy, s, fill, door=None):
        """Minimal house icon of size s (the Home desktop)."""
        self.poly([cx - s * 0.5, cy - s * 0.02, cx, cy - s * 0.5,
                   cx + s * 0.5, cy - s * 0.02], fill)
        self.rect(cx - s * 0.34, cy - s * 0.06, cx + s * 0.34, cy + s * 0.45, fill)
        if door:
            self.rect(cx - s * 0.09, cy + s * 0.14, cx + s * 0.09, cy + s * 0.45,
                      door)

    def oval(self, x, y, r, fill, outline=""):
        self.cv.create_oval(x - r, y - r, x + r, y + r, fill=self.c(fill),
                            outline=self.c(outline))

    def line(self, x0, y0, x1, y1, fill, width=1):
        self.cv.create_line(x0, y0, x1, y1, fill=self.c(fill), width=width,
                            capstyle="round")

    def text(self, x, y, s, fill, size=12, anchor="center", bold=False,
             width=0):
        size = int(round(size))
        if size >= 4:  # too small to read once zoomed out
            self.cv.create_text(x, y, text=s, anchor=anchor, fill=self.c(fill),
                                font=(FONT, size, "bold") if bold else (FONT, size),
                                width=width)


# ----------------------------------------------------------------------------
# Window (tkinter, standard library)
# ----------------------------------------------------------------------------
class App:
    FRAME_MS = 8  # ~120 Hz
    KEYMAP = {"d": "debug", "m": "mode", "q": "quit", "h": "home", "r": "new",
              " ": "start", "t": "tutorial",
              # same keys with the Korean input source active
              "ㅇ": "debug", "ㅡ": "mode", "ㅂ": "quit", "ㅗ": "home", "ㄱ": "new",
              "ㅅ": "tutorial"}
    KEYMAP.update({str(n): "pick" for n in range(7)})  # 0 5 6 run, 1-4 one
    OPTION_KEYS = ("Alt_L", "Alt_R", "Option_L", "Option_R")
    OPTION_MASK = 0x10    # Tk on macOS: Option = Mod2
    MODES = ("linear", "slingshot", "switcher")  # M goes through them

    def __init__(self, root, args):
        global FONT
        FONT = THEME["font"] or tkfont.nametofont("TkDefaultFont").actual()["family"]
        self.root = root
        root.title("Slingshot Lab v3")
        root.configure(bg=THEME["void"])
        root.geometry("1280x800")
        self.cv = tk.Canvas(root, bg=THEME["void"], highlightthickness=0)
        self.cv.pack(fill="both", expand=True)
        apply_setup(free_setup())

        if args.mouse:
            self.source, self.need, self.input_name = MouseInput(self.cv), 1, "mouse"
        else:
            self.source, self.need = MacTrackpad(), args.fingers
            self.input_name = f"trackpad{args.fingers}"
        try:
            self.cg = CoreGraphics() if sys.platform == "darwin" else None
        except (OSError, AttributeError):
            self.cg = None
        self.cg_ok = False                # CoreGraphics has seen Option down
        self.opt_key = False              # Option is down (Tk key events)

        self.mode = args.mode
        self.logic = NodeLogic(self.on_select, self.on_cancel,
                               lambda d: self.front.get(d))
        self.linear = LinearLogic(self.on_swipe, self.on_vertical)
        self.mc_open = False              # Mission Control (linear mode)
        self.mc_anim = None               # open / close ease: t0, dur, p0, p1
        self.mc_since = None              # start of the gesture that opened it
        self.mc_hits = []                 # click boxes: x0, y0, x1, y1, kind, id
        self.win_hits = []                # D: (box, window) on screen, front last
        self.switcher = None              # Option+Tab panel: items, sel, t0, keys
        self.pointer = self.press = None  # system pointer
        self.cv.bind("<Motion>", lambda e: setattr(self, "pointer", (e.x, e.y)))
        self.cv.bind("<Leave>", lambda e: setattr(self, "pointer", None))
        self.cv.bind("<ButtonPress-1>",
                     lambda e: setattr(self, "press", (e.x, e.y)), add="+")
        self.cv.bind("<ButtonPress-1>", self.on_press, add="+")
        self.cv.bind("<ButtonRelease-1>", self.on_click, add="+")
        self.press_in_gesture = False     # this click came during a slingshot pull
        self.log_f, self.log = open_log(LOG_PATH)
        self.exp_f, self.exp_log = open_log(EXP_PATH, EXP_FIELDS)
        self.mac = mac_name()
        # Home's setup form (the operator fills it in for each participant)
        pid = (getattr(args, "participant", None) or "").strip().upper()
        self.pid = "" if pid in ("", "P0") else pid
        self.kind_pick = getattr(args, "session", None)   # None = from the id
        self.order_pick = getattr(args, "order", None)    # None = from number
        if getattr(args, "open", None):
            set_open_mode(args.open)
        if getattr(args, "look", None):
            global LOOK
            LOOK = args.look
            set_variant(VARIANT)  # the version follows the look
        if getattr(args, "variant", None):
            set_variant(args.variant)
        self.kind, self.only = "all", None  # what Space runs (keys 0-6)
        self.home_variant = VARIANT       # Home's Variant row
        self.open_arg = getattr(args, "open", None)  # --open (tests), else
        set_open_mode(self.home_open())   # the variant's own (home_open)
        self.practice = False             # no practice blocks (N_PRACTICE 0)
        self.tutorial = False             # this plan is the tutorial (key T /
                                          # the Start tutorial button)
        self.demo = None                  # tutorial demo playing (see demo_start)
        self.real_source = None           # the real input while a demo plays
        self.pad_trail = collections.deque(maxlen=14)  # drawn finger trail
        self.demo_keys = set()            # keys the demo holds (drawn)
        self.tab_t = 0.0                  # last Tab press (key caps flash)
        self.arrow_t = 0.0                # last ← / → press
        self.arrow_dir = 1                # which: -1 ←, 1 →
        self.last_fingers = []            # touching fingers of the last frame
        self.ready_demo = None            # the Ready card's small gesture demo
        self.haptics = Haptics() if sys.platform == "darwin" else None
        self.felt = None                  # last (layer, node, child) felt
        self.ghost_under = None           # draw the tutorial pad on the wallpaper
        self.registry = load_registry()
        self.assign = load_assignments()
        self.gestures = [] if args.mouse else gestures_on()
        self.typing = not self.pid        # keys go to the id field
        self.home_hits, self.home_rec = [], False  # Home's click boxes
        self.cursor = ""                  # pointer shape over the canvas
        self.fonts = {}                   # point size -> bold font (measuring)
        self.part_f = self.part_log = None  # main session: its own CSV
        self.size, self.size_t = None, 0.0  # canvas size and when it changed
        self.saved = None                 # that file, once the session ended
        self.results = {}  # group -> (time_s, actions) per measured step
        self.session = None               # running experiment: idx, count_at
        self.trial = None                 # running block
        self.current = HOME               # desktop shown right now
        self.front = {}                   # D: desktop -> window in front
        self.mru = []                     # Option+Tab list, most recent first
        self.mru_windows = False
        self.motion = None                # swipe, slide or slingshot flight
        self.anims = []                   # slingshot anims: kind, t0, dur + data
        self.focus = {}                   # node -> [scale, shift deg] drawn now
        self.arc_drawn, self.arc_t = None, None  # arc: segments as drawn now
        self.arc_off = 0.0                # arc: aim offset as drawn now
        self.focus_t = None               # when the focus was last stepped
        self.dim = 0.0                    # desktop darkening behind the overlay
        self.stats = {"select": 0, "cancel": 0, "swipe": 0, "last_ms": None}
        self.debug = False
        self.rate, self.rate_t, self.rate_frames = 0, time.time(), 0
        self.sync_items()
        self.configure()
        self.update_cursor()

        root.bind("<KeyPress>", self.on_key)
        root.bind("<KeyRelease>", self.on_key_up)
        root.protocol("WM_DELETE_WINDOW", self.quit)
        self.tick()

    # -- events ---------------------------------------------------------------
    def option_held(self, e):
        cg = bool(self.cg and self.cg.option_down())
        if cg:
            self.cg_ok = True  # from now on its state also ends the switcher
        return bool(e.state & self.OPTION_MASK) or cg or self.opt_key

    def on_key(self, e):
        if e.keysym in self.OPTION_KEYS:
            self.opt_key = True
            if self.tutor_ready() and self.mode == "switcher":
                self.tutorial_try()  # the participant starts: their turn
            return None
        if e.keysym in ("Tab", "ISO_Left_Tab"):
            if self.option_held(e):
                back = e.keysym == "ISO_Left_Tab" or bool(e.state & 1)
                self.switch_key(-1 if back else 1)
            return "break"  # never Tk's focus traversal
        if self.typing and not self.session:  # the id field has the keys
            self.type_id(e)
            return "break"
        if self.switcher:  # the panel takes the keys while it is up
            if e.keysym in ("Left", "Right"):
                self.switch_key(1 if e.keysym == "Right" else -1, key="arrow")
            elif e.keysym == "Escape":
                self.switch_cancel()
            return "break"
        char = (e.char or "").lower()
        action = "quit" if e.keysym == "Escape" else self.KEYMAP.get(char)
        busy = self.logic.active or self.linear.active
        if action == "debug":
            self.debug = not self.debug
        elif action == "quit":
            if self.session:  # Esc during an experiment only stops it
                self.stop_session()
            else:
                self.quit()
        elif busy or self.session:
            return None  # the rest would disturb a gesture or an experiment
        elif action == "mode":
            k = self.MODES.index(self.mode)
            self.set_mode(self.MODES[(k + 1) % len(self.MODES)])
        elif action == "home":
            self.go_home(fly=True)
        elif action == "new":
            self.new_experiment()
        elif action == "start":
            self.start_session()
        elif action == "pick":
            self.pick_experiment(int(char))
        elif action == "tutorial":
            self.start_tutorial()
        elif action == "haptics":
            set_haptics(not HAPTICS)
        return None

    def on_key_up(self, e):
        if e.keysym in self.OPTION_KEYS:
            self.opt_key = False
            if self.switcher:
                self.switch_commit()

    def quit(self):
        self.close_part()
        self.log_f.close()
        self.exp_f.close()
        self.root.destroy()

    def set_mode(self, mode):
        if self.motion:
            self.finish_motion()
        self.mode = mode
        self.anims = []
        self.switcher = None
        self.set_mc(False, time.time(), 0.0)

    def go_home(self, fly=False):
        """Back to the Home desktop: a flight or slide if fly, else a jump."""
        now = time.time()
        if self.motion:
            self.finish_motion()
        self.switcher = None
        self.set_mc(False, now, 0.0)
        if fly and self.current != HOME:
            self.go_item(HOME, now)
        else:
            self.current = HOME

    def current_item(self):
        """What is in front: the desktop, or in D its front window."""
        if WINDOWS and self.current != HOME:
            return self.front.get(self.current)
        return self.current

    def at(self, it):
        """Item it is in front (its desktop shown, in D its window raised)."""
        if self.current != host(it):
            return False
        return not WINDOWS or it == HOME or self.front.get(self.current) == it

    def go_item(self, it, now):
        """Show item it: its desktop comes on screen (a flight in the
        slingshot fan, else the system slide that a real app's key or Cmd+Tab
        starts); in D its window is raised there."""
        desk = host(it)
        if WINDOWS and it != HOME:
            self.front[desk] = it
        if desk == self.current:
            return
        if self.world_kind() == "fan":
            self.transit(desk, now)
        else:
            self.motion = {"kind": "slide", "t0": now,
                           "dur": SWITCH_LAG + SWITCH_SLIDE,
                           "from": self.current, "to": desk, "final": desk}

    def sync_items(self):
        """After a setup change: the Option+Tab list and D's front windows."""
        items = [HOME] + (list(WINDOWS) if WINDOWS else list(SPACES))
        if self.mru_windows != bool(WINDOWS):  # windows and desktops differ
            self.mru, self.mru_windows = [], bool(WINDOWS)
        rest = [i for i in items if i not in self.mru]
        random.shuffle(rest)
        self.mru = [i for i in self.mru if i in items] + rest
        for d in SPACES:
            own = [w for w, h in WINDOWS.items() if h == d]
            if own and self.front.get(d) not in own:
                self.front[d] = random.choice(own)
        if self.current not in ROW:
            self.current = HOME
        self.logic.reset()
        self.linear.reset()
        self.switcher = None

    def update_mru(self):
        it = self.current_item()
        if it is not None and (not self.mru or self.mru[0] != it):
            if it in self.mru:
                self.mru.remove(it)
            self.mru.insert(0, it)

    def update_cursor(self):
        """The pointer shows where it is needed: Mission Control, and in D
        the window clicks of Linear and Mission Control."""
        if self.input_name == "mouse":
            return
        clicks = any(len(c) > 1 for c in CHILDREN.values())  # windows to pick
        show = self.mc_open or (clicks and (
            self.mode == "linear"
            or (self.mode == "slingshot" and OPEN_MODE == "none")))
        try:
            self.cv.config(cursor="" if show else "none")
        except tk.TclError:
            pass

    def center_pointer(self):
        """Pointer to the middle of the window, so every move starts alike."""
        if not CURSOR_HOME or self.input_name == "mouse" or not self.cg:
            return
        w, h = self.cv.winfo_width(), self.cv.winfo_height()
        try:
            self.cg.warp(self.cv.winfo_rootx() + w / 2,
                         self.cv.winfo_rooty() + h / 2)
            self.pointer = (w / 2, h / 2)
        except Exception:  # never stop an experiment over the pointer
            pass

    # -- participant setup (Home) ---------------------------------------------
    def configure(self, keep_results=False):
        """Participant, session kind, number, order and module from the form;
        then a new plan. A new id clears the results (privacy)."""
        pid = self.pid
        self.registered = self.registry.get(pid)
        self.session_kind = self.kind_pick or ("pilot" if self.registered
                                               else "main")
        if self.registered:
            self.number, self.number_new = self.registered["order"], False
        else:
            self.number, self.number_new = assigned_number(
                pid, self.assign_key(), self.assign)
        self.auto_order = ORDERS[order_index(self.number)]
        self.order = (ORDERS[self.order_pick - 1] if self.order_pick
                      else self.auto_order)
        self.module = "D"
        self.participant = pid or "P0"
        self.new_experiment(keep_results=keep_results)

    def assign_key(self):
        """Running numbers per session kind; the re-eval counts on its own
        (main-R ...), so its orders cycle 1-4 from its first participant."""
        return self.session_kind + ("-R" if self.reeval() else "")

    def id_ok(self):
        return valid_id(self.pid, self.registry)

    def type_id(self, e):
        """A key while the id field has the focus."""
        if e.keysym == "BackSpace":
            self.pid = self.pid[:-1]
        elif e.keysym in ("Return", "KP_Enter", "Escape"):
            self.typing = False
            return
        else:
            ch = ID_CHARS.get((e.char or "").lower())
            if ch is None or len(self.pid) >= ID_MAX:
                return
            self.pid += ch
        self.configure()

    def next_participant(self):
        """Clear the form and the results for the next person."""
        self.pid = ""
        self.kind_pick = self.order_pick = None
        self.kind, self.only = "all", None
        self.tutorial = False
        self.saved = None
        self.registry = load_registry()
        self.assign = load_assignments()
        self.gestures = [] if self.input_name == "mouse" else gestures_on()
        self.typing = True
        self.configure()

    def commit_assignment(self):
        """Keep the running number of a new id (on its first start)."""
        if self.registered or not self.number_new or not self.pid:
            return
        new = not os.path.exists(ASSIGN_PATH)
        os.makedirs(os.path.dirname(ASSIGN_PATH), exist_ok=True)
        with open(ASSIGN_PATH, "a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if new:
                w.writerow(ASSIGN_FIELDS)
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), self.pid,
                        self.assign_key(), self.number,
                        ORDERS.index(self.order) + 1,
                        "R" if self.reeval() else self.module or "none",
                        VERSION])
        self.assign = load_assignments()
        self.number_new = False

    def home_click(self, x, y):
        """A click on Home's form; True if it hit something."""
        hit = next((a for (x0, y0, x1, y1), a in reversed(self.home_hits)
                    if x0 <= x <= x1 and y0 <= y <= y1), None)
        if hit is None:
            self.typing = False
            return False
        kind, val = hit if isinstance(hit, tuple) else (hit, None)
        self.typing = kind == "id"
        if kind == "session":
            self.kind_pick = val
            self.configure(keep_results=True)
        elif kind == "order":
            self.order_pick = val
            self.configure(keep_results=True)
        elif kind == "open":
            self.open_arg = val
            set_open_mode(val)
            self.configure(keep_results=True)
        elif kind == "tutorial":
            self.start_tutorial()
        elif kind == "haptics":
            set_haptics(val)
        elif kind == "variant":  # also the experiment set (see reeval)
            self.home_variant = val
            set_variant(val)
            set_open_mode(self.home_open())
            self.configure(keep_results=True)
        elif kind == "pick":
            self.pick_experiment(val)
        elif kind == "start":
            self.start_session()
        elif kind == "next":
            self.next_participant()
        elif kind == "gestures":
            self.gestures = gestures_on()
        return True

    # -- experiment -----------------------------------------------------------
    def pick_experiment(self, n):
        """Keys (no Home row since 2026-12-01 night: the set follows the
        variant): 0 = the whole set, 5 = core only, 6 = the second part only
        (v3: windows, v3.1: re-eval); 1-4 = one technique only (TECHS
        order), in the parts it is in. Results of the rest stay."""
        if n in (0, 5, 6):
            self.kind = {0: "all", 5: "core", 6: "part2"}[n]
            self.only = None
            self.configure(keep_results=True)  # re-eval numbers apart
            return
        else:
            t = TECHS[n - 1][0]
            self.only = None if self.only == t else t
        self.new_experiment(keep_results=True)

    def make_plan(self, rng=random):
        """Blocks to run: core (desktops only) per technique in the
        participant's order, practice then measured blocks; then D (windows)
        for Mission Control and Slingshot in that same order, on the
        participant's layout (d_setup)."""
        plan = []

        def add(group, title_, module, tech, setup, note, classes,
                returns=None, items=None, blocks=N_BLOCKS, extra=None):
            apply_setup(setup)
            if self.tutorial:  # the tutorial: watch a demo, try a few moves
                plan.append({
                    "group": group, "title": title_, "module": module,
                    "tech": tech, "layout": "", "setup": setup, "note": note,
                    "practice": True, "tutorial": True, "block": 0,
                    "seq": make_sequence(TUTORIAL_STEPS, rng=rng, classes=classes,
                                         returns=0, items=items), **(extra or {})})
                return  # nothing else in the tutorial plan
            for b in range(N_PRACTICE + blocks):
                practice = b < N_PRACTICE
                if practice and not self.practice:
                    continue  # practice blocks off (key P / --no-practice)
                seq = make_sequence(rng=rng, classes=classes, returns=returns,
                                    items=items)
                while any(r["seq"] == seq and r["group"] == group for r in plan):
                    seq = make_sequence(rng=rng, classes=classes,
                                        returns=returns, items=items)
                plan.append({
                    "group": group, "title": title_, "module": module,
                    "tech": tech, "layout": "", "setup": setup,
                    "note": note, "practice": practice, "seq": seq,
                    "block": b + 1 if practice else b + 1 - N_PRACTICE,
                    **(extra or {})})

        # the tutorial goes in one order for everyone (2026-11-30): Linear,
        # MC, Option+Tab, Slingshot, then MC and Slingshot with windows
        order = TUTOR_ORDER if self.tutorial else self.order
        techs = [t for t in order if self.only in (None, t)]
        if self.tutorial and techs:  # first: four fingers on the trackpad
            plan.append({"group": "intro", "title": "Ready", "module": "core",
                         "tech": techs[0], "layout": "", "setup": core_setup(),
                         "note": "", "practice": True, "tutorial": True,
                         "intro": True, "block": 0, "seq": []})
            plan.append(dict(plan[-1], intro=False, concept=True))  # desktops & windows
        if self.kind in ("all", "core"):
            core = core_setup()
            for t in techs:
                add(f"core:{t}", TECH[t], "core", t, core,
                    f"{L1_COUNT} desktops", CORE_CLASSES, blocks=CORE_BLOCKS)
        if self.kind in ("all", "part2") and not self.reeval():
            setup = d_setup(self.number)
            apply_setup(setup)
            note = (f"{len(SPACES)} desktops  ·  "
                    f"{len(WINDOWS) - len(EMPTY)} windows")
            for t in [t for t in techs if t in D_TECHS]:
                add(f"D:{t}", f"{TECH[t]}  ·  windows", "D", t, setup, note,
                    D_CLASSES, D_RETURNS,
                    [w for w, d in WINDOWS.items() if n_windows(d) >= 2])
        if self.kind in ("all", "part2") and self.reeval():  # v31-plan 3.2
            setup = d_setup(self.number)
            apply_setup(setup)
            note = (f"{len(SPACES)} desktops  ·  "
                    f"{len(WINDOWS) - len(EMPTY)} windows")
            items = [w for w, d in WINDOWS.items() if n_windows(d) >= 2]
            ab = iter("ABC")
            for c in self.r_order():
                if c == "mission":  # no layer 2 here: logged as v3.1 / none
                    tech, extra = "mission", {"variant": "v3.1",
                                              "open_mode": "none"}
                elif c == "seq":
                    tech, extra = "sequential", {"variant": "v3.1",
                                                 "open_mode": "none"}
                elif c == "lift":  # v3.1, opened by lifting one finger
                    tech = "slingshot"
                    extra = {"variant": "v3.1", "label": f"Slingshot {next(ab)}",
                             "open_mode": "lift"}
                else:
                    tech = "slingshot"
                    extra = {"variant": c, "label": f"Slingshot {next(ab)}",
                             "open_mode": "both" if c == "v3" else R_OPEN}
                name = extra.get("label") or TECH[tech]
                add(f"R:{c}", f"{name}  ·  windows", "R", tech, setup, note,
                    D_CLASSES, D_RETURNS, items, blocks=R_BLOCKS, extra=extra)
        for r in plan:
            r["of"] = sum(1 for q in plan
                          if q["group"] == r["group"] and not q["practice"])
        apply_setup(free_setup())
        return plan

    def home_open(self):
        """Opening outside the re-eval blocks (Home, core, v3's windows):
        v3.1 opens with a click (R_OPEN) everywhere, v3 with rest / pull as
        on Experiment Day (2026-12-01 night: Home had gone back to rest /
        pull when the Expand row went, so a click did nothing there)."""
        if self.open_arg:
            return self.open_arg
        return R_OPEN if self.home_variant == "v3.1" else "both"

    def reeval(self):
        """The experiment set follows the variant (user, 2026-12-01 night):
        v3 = core + windows (the Experiment Day session), v3.1 = core +
        re-eval (MC · v3 · v3.1 click · v3.1 lift, 2026-12-03)."""
        return self.home_variant == "v3.1"

    def r_order(self):
        """The re-eval conditions in this participant's order."""
        return [R_MAP[t] for t in self.order]

    def order_text(self, run=None):
        """The order as logged: the core techniques, or for a re-eval block
        the re-eval conditions."""
        if run is not None and run["module"] == "R":
            return " ".join(self.r_order())
        return " ".join(self.order)

    def order_short(self, short):
        """The order for Home; the re-eval part with v3 / v3.1 as A / B only
        (blind)."""
        core = "  →  ".join(short[t] for t in self.order)
        if not self.reeval() or self.kind == "core":
            return core
        ab = iter("ABC")
        r = "  →  ".join(R_SHORT.get(c) or next(ab) for c in self.r_order())
        return r if self.kind == "part2" else f"Core  {core}\nRe-eval  {r}"

    def apply_run_params(self, run):
        """A re-eval block's variant and opening (the others keep Home's)."""
        if run.get("variant"):
            set_variant(run["variant"])
            set_open_mode(run["open_mode"])
        else:  # core / windows blocks: Home's values (a re-eval block before
            set_variant(self.home_variant)  # may have changed them)
            set_open_mode(self.home_open())

    def new_experiment(self, keep_results=False):
        self.plan = self.make_plan()
        self.sync_items()
        self.seq = []      # items of the running block
        if not keep_results:
            self.results = {}

    def groups(self):
        """(group, title) of the plan, in order."""
        out = []
        for r in self.plan:
            if r.get("intro") or r.get("concept"):
                continue  # the tutorial's four-finger check and explanation
            if r["group"] not in [g for g, _ in out]:
                out.append((r["group"], r["title"]))
        return out

    def start_tutorial(self):
        """The tutorial on its own (button / key T): for each technique of
        the run, in the participant's order, a demo to watch and a few
        moves to try; nothing goes to experiment_log. Then Home again,
        ready for Start."""
        if self.session or not self.id_ok():
            self.typing = not self.id_ok()
            return
        self.tutorial = True
        self.new_experiment(keep_results=True)
        self.start_session()

    def start_session(self):
        """Run every block in a row: countdown, task, back Home, next. Clears
        the results of the groups it runs (not for the tutorial)."""
        if not self.plan:
            return
        if not self.id_ok():
            self.typing = True
            return
        self.typing = False
        self.commit_assignment()
        self.close_part()
        self.saved = None
        if self.session_kind == "main" and not self.tutorial:
            path = os.path.join(MAIN_DIR, f"logs_{self.pid}_"
                                f"{time.strftime('%m%d-%H%M')}.csv")
            self.part_f, self.part_log = open_log(path, EXP_FIELDS)
            self.saved = path
        if not self.tutorial:
            self.results.update({g: [] for g, _ in self.groups()})
        self.session = {"idx": 0}
        self.begin_countdown(time.time())

    def stop_session(self):
        self.demo_stop()
        self.session = self.trial = None
        self.close_part()
        self.restore_setup()
        self.end_tutorial()

    def end_tutorial(self):
        """After the tutorial: the plan of the real blocks again."""
        if self.tutorial:
            self.tutorial = False
            self.new_experiment(keep_results=True)

    # -- tutorial (2026-11-29) ----------------------------------------------------
    def demo_start(self, now):
        """Watch phase: the real input gives way to scripted fingers that
        play the technique on the real screen, again and again."""
        if self.real_source is None:
            self.real_source = self.source
        self.source = ScriptPad()
        self.demo = {"run": self.session_run(), "plays": 0, "watch_t0": now}
        self.demo_play(now)

    def demo_reset(self):
        if self.motion:
            self.finish_motion()
        self.logic.reset()
        self.linear.reset()
        self.switcher = None
        self.mc_open, self.mc_anim = False, None
        self.demo_keys = set()
        self.pad_trail.clear()

    def clean_view(self):
        """The tutorial's demo shows the screens without numbers (2026-11-30:
        they clashed with the trackpad drawn in the middle)."""
        return bool(self.session and self.session.get("tut") == "watch")

    def tutor_start(self):
        """The tutorial starts on a desktop in the middle of the row, not on
        Home (2026-11-30), and Home is out of the row the whole time."""
        drop_home()
        self.mru = [i for i in self.mru if i != HOME]
        self.current = SLOTS[max(0, len(SLOTS) // 2 - 1)]
        global HOME_DROP_T
        HOME_DROP_T = None  # no leaving animation here

    def demo_play(self, now):
        """One play of the demo, from the tutorial's start desktop."""
        run = self.demo["run"]
        self.demo_reset()
        # the block's own variant and opening (2026-12-03: the tutorial kept
        # Home's - C's demo and try opened with a click, not a lifted finger)
        self.apply_run_params(run)
        self.apply_run_setup(run["setup"])
        self.go_home()
        self.tutor_start()
        keys, events, end = self.demo_script(run)
        self.source.play(keys, now)
        self.source.thumb = False
        self.source.lift = False
        self.demo.update(t0=now, events=sorted(events, key=lambda e: e[0]),
                         end=end, cursor=None, say=None, line=0)

    def demo_stop(self):
        if self.real_source is not None:
            self.source, self.real_source = self.real_source, None
        if self.demo:
            self.demo = None
            self.demo_reset()

    def step_demo(self, now):
        d = self.demo
        if not d:
            return
        t = now - d["t0"]
        while d["events"] and d["events"][0][0] <= t:
            _, name, arg = d["events"].pop(0)
            self.demo_event(name, arg, now)
        if t >= d["end"] + DEMO_PAUSE:
            d["plays"] += 1
            self.demo_play(now)

    def demo_hit(self, what):
        """Centre of a Mission Control target: ("desk", d) / ("win", w)."""
        kind, i = what
        if kind == "win_desk":  # a window on the desktop on screen
            for (x0, y0, x1, y1), w in self.win_hits:
                if w == i:
                    return (x0 + x1) / 2, (y0 + y1) / 2
            return None
        for x0, y0, x1, y1, k, j in self.mc_hits:
            if k == kind and j == i:
                return (x0 + x1) / 2, (y0 + y1) / 2
        return None

    def demo_event(self, name, arg, now):
        d = self.demo
        if name == "say":
            d["say"] = arg
        elif name == "line":
            d["line"] = arg
        elif name == "arrow":
            self.switch_key(arg, demo=True, key="arrow")
        elif name == "cursor":
            to = self.demo_hit(arg)
            if to:
                g = self.geometry()
                c = d.get("cursor")
                start = c["to"] if c else (g.W / 2, g.H * 0.62)
                d["cursor"] = {"from": start, "to": to, "t0": now, "dur": 0.55}
        elif name == "click":
            to = self.demo_hit(arg)
            if to:
                self.press = to
                self.on_click(types.SimpleNamespace(x=to[0], y=to[1]))
                d["click_t"] = now
        elif name == "opt":
            if arg:
                self.demo_keys.add("opt")
            else:
                self.demo_keys.discard("opt")
                self.switch_commit()
        elif name == "thumb":  # OPEN_MODE thumb: a fifth finger down / up
            self.source.thumb = arg
        elif name == "lift":  # OPEN_MODE lift: the little finger up (to the end)
            self.source.lift = arg
        elif name == "press":  # OPEN_MODE click: the trackpad pressed
            self.logic.press()
            d["press_t"] = now
        elif name == "tab":
            self.demo_keys.add("tab")
            d["tab_t"] = now
            self.switch_key(1, demo=True)

    @staticmethod
    def demo_pull(angle, length=0.11):
        a = math.radians(angle)
        return (-math.cos(a) * length, -math.sin(a) * length)

    def demo_script(self, run):
        """demo_script_raw stretched DEMO_SCALE times (2026-11-30: the lines
        changed too fast to read; the whole play, gestures included, runs
        slower)."""
        keys, events, end = self.demo_script_raw(run)
        k = DEMO_SCALE
        return ([(t * k, pv) for t, pv in keys],
                [(t * k, name, arg) for t, name, arg in events], end * k)

    def demo_script_raw(self, run):
        """(keys, events, end) of one play: finger keyframes for ScriptPad
        (s, pull; None = fingers up) and timed events (s, name, arg). Each
        explanation line (TUTOR ko / en) comes with the part of the play it
        tells about: ("line", k) events (2026-11-30, slower plays)."""
        tech, part = run["tech"], run["module"]
        keys, ev = [], []

        def touch(t, moves):
            """Fingers land at t, then each (dt, pull) in turn, then up."""
            keys.append((t, (0.0, 0.0)))
            for dt, pv in moves:
                t += dt
                keys.append((t, pv))
            keys.append((t + 0.02, None))
            return t + 0.02
        multi = [d for d in SLOTS if n_windows(d) >= 2]
        pull = self.demo_pull
        if tech == "linear":
            ev.append((0.2, "line", 0))
            t = touch(1.0, [(0.35, (-0.13, 0.0)), (0.08, (-0.13, 0.0))])
            ev.append((t + 0.3, "line", 1))
            t = touch(t + SWIPE_TIME + 1.6, [(0.35, (-0.13, 0.0)), (0.08, (-0.13, 0.0))])
            return keys, ev, t + SWIPE_TIME + 1.2
        if tech == "switcher":  # Option + Tab opens it; then Tab, ← →, let go
            ev += [(0.2, "line", 0), (0.9, "opt", True), (1.5, "tab", None),
                   (2.6, "line", 1), (3.1, "tab", None), (3.8, "tab", None),
                   (4.8, "line", 2), (5.4, "arrow", 1), (6.1, "arrow", -1),
                   (7.1, "line", 3), (7.7, "opt", False)]
            return keys, ev, 8.8
        if tech == "mission":
            if part in ("D", "R") and multi:  # windows (re-eval too: it went
                # to desktop 7, which has none - user, 2026-12-01 night)
                desk = multi[-1]
                win = CHILDREN[desk][1]
            else:
                desk, win = (SLOTS[-2] if len(SLOTS) > 1 else SLOTS[0]), None
            ev.append((0.2, "line", 0))
            t = touch(1.0, [(0.4, (0.0, 0.11)), (0.08, (0.0, 0.11))])
            t += MC_OPEN_TIME + 0.3
            if win is None:
                ev.append((t, "line", 1))
                t += 1.6
                ev += [(t, "line", 2), (t + 0.3, "cursor", ("desk", desk)),
                       (t + 1.2, "click", ("desk", desk))]
                return keys, ev, t + 1.2 + MC_PICK_LAG + MC_PICK_TIME + 1.2
            ev += [(t + 0.3, "cursor", ("desk", desk)), (t + 1.2, "click", ("desk", desk))]
            t += 1.2 + MC_PICK_LAG + MC_PICK_TIME + 0.8
            ev += [(t, "line", 1), (t + 0.4, "cursor", ("win_desk", win)),
                   (t + 1.3, "click", ("win_desk", win))]
            return keys, ev, t + 2.4
        # slingshot
        if tech == "sequential" and multi:  # to the desktop, then click
            desk = max(multi, key=n_windows)
            win = CHILDREN[desk][1]
            c = MENU[desk]["angle"]
            ev.append((0.2, "line", 0))
            t = touch(1.0, [(0.5, pull(c)), (0.9, pull(c))])
            t += NATIVE_LAG + FLIGHT_TIME + 0.6
            ev += [(t, "line", 1), (t + 0.4, "cursor", ("win_desk", win)),
                   (t + 1.3, "click", ("win_desk", win))]
            return keys, ev, t + 2.4
        if part in ("D", "R") and multi and OPEN_MODE in ("click", "thumb", "lift"):
            desk = max(multi, key=n_windows)
            n = min(len(CHILDREN[desk]), CHILD_MAX)
            c = MENU[desk]["angle"]
            a0, a1 = arc_layout(desk, c, ANGLE_TOLERANCE * ARC_FOCUS)[desk]
            first = a0 - (a0 - a1) * 0.5 / n  # window 1's slice
            at = 1.0 + 0.5 + 0.2 + 0.7          # aimed, still: the action
            if OPEN_MODE == "thumb":
                ev += [(at, "thumb", True), (at + 0.45, "thumb", False)]
            elif OPEN_MODE == "lift":  # stays up: the three aim on, then release
                ev.append((at, "lift", True))
            else:
                ev.append((at, "press", None))
            ev += [(0.2, "line", 0), (at + 0.3, "line", 1), (at + 1.6, "line", 2)]
            t = touch(1.0, [(0.5, pull(c)), (0.2, pull(first)),
                            (0.7 + 1.6, pull(first)),            # the action
                            (0.7, pull(first - SLICE_ANGLE)),   # turn to window 2
                            (0.9, pull(first - SLICE_ANGLE))])
            return keys, ev, t + 1.2
        if part in ("D", "R") and multi:
            desk = max(multi, key=n_windows)
            n = min(len(CHILDREN[desk]), CHILD_MAX)
            c = MENU[desk]["angle"]
            a0, a1 = arc_layout(desk, c, ANGLE_TOLERANCE * ARC_FOCUS)[desk]
            first = a0 - (a0 - a1) * 0.5 / n  # window 1's slice
            ev += [(0.2, "line", 0), (1.0 + 0.5 + 0.2 + DWELL + 0.5, "line", 1),
                   (1.0 + 0.5 + 0.2 + DWELL + 2.0, "line", 2)]
            t = touch(1.0, [(0.5, pull(c)), (0.2, pull(first)),
                            (DWELL + 2.0, pull(first)),          # rest: it opens
                            (0.7, pull(first - SLICE_ANGLE)),   # turn to window 2
                            (0.9, pull(first - SLICE_ANGLE))])
            return keys, ev, t + 1.2
        goal = SLOTS[-3] if len(SLOTS) > 3 else SLOTS[-1]
        back = SLOTS[2] if len(SLOTS) > 2 else SLOTS[0]
        ev.append((0.2, "line", 0))
        t = 1.0
        keys.append((t, (0.0, 0.0)))
        keys += [(t + 0.8, pull(MENU[goal]["angle"]))]          # pull
        ev.append((t + 1.2, "line", 1))
        keys += [(t + 2.4, pull(MENU[goal]["angle"])),           # aim, hold
                 (t + 2.42, None)]                               # release
        t += 2.42 + 1.3
        ev.append((t - 0.3, "line", 2))
        t = touch(t, [(0.6, pull(MENU[back]["angle"])), (0.6, pull(MENU[back]["angle"])),
                      (0.6, (0.0, 0.0)), (0.3, (0.0, 0.0))])
        return keys, ev, t + 1.0

    def tutorial_try(self):
        """Try phase: the real input back, the block's few moves with a
        hint on screen (they are not written to experiment_log)."""
        now = time.time()
        self.demo_stop()
        run = self.session_run()
        self.apply_run_params(run)  # the block's opening (see demo_play)
        self.apply_run_setup(run["setup"])
        self.go_home()
        self.tutor_start()
        # the moves to try, from the start desktop (never it first)
        start = self.current
        i = next((k for k, it in enumerate(self.seq) if host(it) != start), 0)
        self.seq = self.seq[i:] + self.seq[:i]
        self.session["tut"] = "try"
        self.trial = {"tech": run["tech"], "run": run, "step": 0, "steps": [],
                      "done_at": None, "t_start": now}
        self.new_step(now)
        self.center_pointer()

    def close_part(self):
        """End the main session's own CSV (it is written row by row)."""
        if self.part_f:
            self.part_f.close()
        self.part_f = self.part_log = None

    def restore_setup(self):
        set_variant(self.home_variant)   # a re-eval block may have changed them
        set_open_mode(self.home_open())
        self.apply_run_setup(free_setup())
        self.go_home()

    def apply_run_setup(self, setup):
        if self.motion:
            self.finish_motion()
        apply_setup(setup)
        self.sync_items()
        self.update_cursor()

    def begin_countdown(self, now):
        run = self.session_run()
        self.apply_run_params(run)
        self.apply_run_setup(run["setup"])
        random.shuffle(self.mru)  # each block: a fresh random Option+Tab order
        self.seq = run["seq"]
        self.set_mode(MODE[run["tech"]])
        self.go_home()
        self.session["tut"] = None
        if run.get("concept"):  # desktops and windows, explained (timed)
            self.set_mode("switcher")
            self.tutor_start()
            self.session.update(count_at=None, tut="concept", concept_t0=now)
            return
        if run.get("intro"):  # four fingers on the trackpad, then go on
            self.set_mode("switcher")  # no gestures while it waits
            self.tutor_start()
            self.session.update(count_at=None, tut="intro", since=None, ok_at=None)
            return
        if run.get("tutorial"):  # watch the demo first (Space: try it)
            self.session["count_at"] = None
            self.session["tut"] = "watch"
            self.demo_start(now)
            return
        self.session["count_at"] = now
        self.session["count_len"] = COUNTDOWN
        self.ready_demo = None
        if run["block"] == 1 and not run["practice"]:
            # a condition's first block: its gesture once more on the card
            # (2026-11-30), the count long enough to see it play
            # one gesture only (the first touch, or the keys), played
            # READY_SLOW times slower and again until the count ends
            keys, events, _ = self.demo_script(run)
            cut = next((i for i, (_, pv) in enumerate(keys) if pv is None), len(keys) - 1)
            first = keys[:cut + 1]
            t0 = first[0][0] if first else 0.0
            dur = (first[-1][0] - t0) if first else 0.0
            slow = min(READY_SLOW, (READY_MAX - 0.9) / dur) if dur > 0 else READY_SLOW
            first = [((t - t0) * slow, pv) for t, pv in first]
            ev = [((t - 0.6) * 0.62, name, arg) for t, name, arg in events
                  if name in ("opt", "tab", "arrow")]
            span = max([t for t, _ in first] + [t for t, _, _ in ev] + [1.0])
            pad = ScriptPad()
            self.ready_demo = {"pad": pad, "keys": first, "events": ev,
                               "span": span + 0.7, "t0": now + 0.3, "flip": False,
                               "mirror": MODE[run["tech"]] == "slingshot",
                               "trail": collections.deque(maxlen=12)}
            pad.play(first, now + 0.3)
            self.session["count_len"] = READY_MAX
        self.center_pointer()

    def countdown(self, now):
        """Seconds left before the next block starts, or None."""
        s = self.session
        if s and s.get("count_at") is not None:
            return max(0.0, s.get("count_len", COUNTDOWN) - (now - s["count_at"]))
        return None

    def session_run(self):
        return self.plan[self.session["idx"]] if self.session else None

    def check_trial(self, now):
        """Drives the experiment. A step ends when its item is in front and
        everything is still (transition done, Mission Control closed)."""
        s, tr = self.session, self.trial
        if not s:
            return
        if s.get("tut") == "watch":
            self.step_demo(now)
            return
        if s.get("tut") == "concept":
            if now - s["concept_t0"] >= CONCEPT_TIME:
                s["idx"] += 1
                if s["idx"] < len(self.plan):
                    self.begin_countdown(now)
                else:
                    self.session = None
                    self.restore_setup()
                    self.end_tutorial()
            return
        if s.get("tut") == "intro":  # INTRO_HOLD s with all fingers down
            need = max(4, self.need) if self.input_name != "mouse" else 1
            down = len(self.last_fingers) >= need
            xs = sorted(f[1] for f in self.last_fingers)
            s["tight"] = need > 1 and down and min(
                (b - a for a, b in zip(xs, xs[1:])), default=1.0) < INTRO_SPREAD
            down = down and not s["tight"]
            if s["ok_at"] is None:
                s["since"] = (s["since"] or now) if down else None
                if s["since"] and now - s["since"] >= INTRO_HOLD:
                    s["ok_at"] = now
            elif now - s["ok_at"] >= 1.4:  # the check has been seen
                s["idx"] += 1
                if s["idx"] < len(self.plan):
                    self.begin_countdown(now)
                else:
                    self.session = None
                    self.restore_setup()
                    self.end_tutorial()
            return
        if s.get("count_at") is not None:
            if now - s["count_at"] >= s.get("count_len", COUNTDOWN):  # go
                s["count_at"] = None
                run = self.session_run()
                self.trial = {"tech": run["tech"], "run": run, "step": 0,
                              "steps": [], "done_at": None, "t_start": now}
                self.new_step(now)
            return
        if tr["done_at"]:
            hold = 2.4 if tr["run"].get("tutorial") else 1.2  # tutorial: read it
            if now - tr["done_at"] >= hold:  # show "Done" briefly, then Home
                self.trial = None
                s["idx"] += 1
                if s["idx"] < len(self.plan):
                    self.begin_countdown(now)
                else:
                    self.session = None
                    self.close_part()
                    self.restore_setup()
                    self.end_tutorial()
            return
        target = self.seq[tr["step"]]
        m = self.motion
        if m and now >= m["t0"] + m["dur"]:
            self.finish_motion()
        if (HOME_LEAVES and HOME in ROW and self.current != HOME
                and not self.motion and self.mc_progress(now) == 0):
            drop_home()  # the first move is done: no Home in the row now
            self.mru = [i for i in self.mru if i != HOME]
        if (not self.at(target) or self.motion or self.switcher
                or self.mc_progress(now) > 0):
            return
        t = now - tr["t_step"]
        frm = HOME if tr["step"] == 0 else self.seq[tr["step"] - 1]
        tr["steps"].append((t, tr["actions"]))
        run = tr["run"]
        desk = host(target)
        kids = CHILDREN.get(desk, [])

        def since(t_):
            return "" if t_ is None else f"{t_ - tr['t_step']:.4f}"
        cv = self.cv
        row = [
            f"{now:.3f}", self.participant, self.session_kind, VERSION,
            self.order_text(run), run["module"], run["group"], tr["tech"],
            OPEN_MODE, len(SPACES), len(WINDOWS) - len(EMPTY),
            int(run["practice"]), run["block"],
            " ".join(ilabel(i, True) for i in self.seq), tr["step"] + 1,
            ilabel(frm, True), ilabel(target, True), item_dist(frm, target),
            tr["layer"], desk,
            kids.index(target) + 1 if target in kids and target not in EMPTY
            else "", n_windows(desk), int(is_return(self.seq, tr["step"])), tr["mru_rank"],
            f"{t:.4f}", since(tr["commit"]), since(tr["first"]),
            since(tr["open"]), tr["backs"], tr["snaps"],
            tr["actions"], tr["keys"], tr["errors"], tr["cancels"],
            " ".join(tr["path"]), setup_label(),
            self.input_name, f"{self.rate:.0f}",
            f"{cv.winfo_width()}x{cv.winfo_height()}/"
            f"{cv.winfo_screenwidth()}x{cv.winfo_screenheight()}", self.mac]
        if not run.get("tutorial"):  # tutorial moves are not data
            self.exp_log.writerow(row)
            self.exp_f.flush()
            if self.part_log:
                self.part_log.writerow(row)
                self.part_f.flush()
        tr["step"] += 1
        self.new_step(now)
        if tr["step"] == len(self.seq):
            tr["done_at"] = now
            if not run["practice"]:
                self.results[run["group"]] += tr["steps"]

    def new_step(self, now):
        """The next instruction is shown: its counts start over, the pointer
        goes back to the centre."""
        tr = self.trial
        self.update_mru()
        target = self.seq[tr["step"]] if tr["step"] < len(self.seq) else None
        tr.update({"t_step": now, "actions": 0, "keys": 0, "first": None,
                   "commit": None, "errors": 0, "cancels": 0, "path": [],
                   "open": None, "backs": 0, "snaps": 0, "layer": "",
                   "mru_rank": (self.mru.index(target) if target in self.mru
                                else "")})
        if target is not None:
            self.center_pointer()

    def count_gesture(self, result, frm, to, dur, now, win=False, keys=0):
        """Step counts for a logged gesture (see EXP_FIELDS)."""
        tr = self.trial
        target = self.seq[tr["step"]]
        tr["actions"] += 1  # every logged gesture counts as an action
        tr["keys"] += keys
        if tr["first"] is None:
            tr["first"] = now - dur  # start of the first gesture
        if result in COMMITS:
            tr["commit"] = now
            if to is not None and to != frm:
                landed, as_win = to, win  # a desktop shows its front
                if result in ("swipe", "edge", "mission") and to in CHILDREN:
                    landed, as_win = self.front.get(to, to), True  # window
                tr["path"].append(ilabel(landed, as_win))
            if result in ("swipe", "edge"):  # desktops
                goal = host(target)
                wrong = row_dist(to, goal) >= row_dist(frm, goal)
            elif result == "mission":        # a desktop thumbnail
                wrong = to != host(target)
            elif result == "select" and tr["tech"] == "sequential":
                wrong = host(to) != host(target)  # step 1 of 2: the desktop
            else:                            # the item itself
                wrong = to != target
            tr["errors"] += wrong
        elif result in CANCELS:
            tr["cancels"] += 1

    def swipe_ok(self):
        return not self.trial or self.trial["tech"] == "linear"

    def mc_ok(self):
        return self.mode == "linear" and (
            not self.trial or self.trial["tech"] == "mission")

    def click_ok(self):
        if self.mode == "slingshot" and OPEN_MODE == "none":
            return True  # the sequential condition: then click the window
        return self.mode == "linear" and (
            not self.trial or self.trial["tech"] in ("linear", "mission"))

    def switch_ok(self):
        tr = self.trial
        if self.demo:
            return self.mode == "switcher"
        return (self.mode == "switcher" and self.countdown(time.time()) is None
                and not (tr and tr["done_at"])
                and (not tr or tr["tech"] == "switcher"))

    # -- slingshot ------------------------------------------------------------
    def on_select(self, sel, pull, dur, info):
        """A release on a desktop node (its front window comes forward) or
        on a window of layer 2."""
        now = time.time()
        d, w = sel
        it = w if w is not None else self.front.get(d, CHILDREN[d][0])
        frm = self.current_item()
        info = dict(info, sel=sel)
        # the layout as it was at the judged moment (RELEASE_LOOKBACK before
        # the lift: lifting fingers may have moved the aim since), so the
        # menu stays as it was picked while the pick's anim runs
        spans, left = info.get("view") or (arc_layout(), None)
        self.anims.append({"kind": "shot", "t0": now, "dur": 0.3, "pull": pull,
                           "sel": sel, "spans": spans,
                           "left": left if info["layer"] == 2 else None,
                           "open": d if info["layer"] == 2 else None})
        self.stats["select"] += 1
        self.stats["last_ms"] = dur * 1000
        self.note_layers(info, now - dur, picked=True)
        self.write_log("select", frm, it, dur, pull=pull, win=True, info=info)
        if it != frm:  # at once, like the key a real app sends
            self.go_item(it, now)

    def note_layers(self, info, t0, picked=False):
        """Layer-2 counts of the running step (see EXP_FIELDS)."""
        tr = self.trial
        if not tr or tr["done_at"]:
            return
        tr["backs"] += info["backs"]
        tr["snaps"] += info["snaps"]
        if info["open_s"] is not None and tr["open"] is None:
            tr["open"] = t0 + info["open_s"]
        if picked:
            tr["layer"] = info["layer"]

    def transit(self, to, t0):
        """Slingshot flight to desktop to. Like the system slide that a real
        app's key starts, it begins NATIVE_LAG after t0."""
        self.motion = {"kind": "flight", "t0": t0,
                       "dur": NATIVE_LAG + FLIGHT_TIME,
                       "from": self.current, "to": to, "final": to}

    def on_cancel(self, pull, dur, info):
        now = time.time()
        self.anims.append({"kind": "snap", "t0": now, "dur": 0.4, "pull": pull})
        self.stats["cancel"] += 1
        self.note_layers(info, now - dur)
        self.write_log("cancel", self.current_item(), None, dur, pull=pull,
                       win=True, info=info)

    # -- linear and Mission Control -------------------------------------------
    def on_swipe(self, step, dx, vx, dur):
        if not self.swipe_ok():
            return  # this condition uses Mission Control only
        s0 = self.drag_screens(self.linear.dx)  # where the row is on screen now
        slot = ROW.index(self.current) + step
        if step and not 0 <= slot < N_ALL:
            result, step, to = "edge", 0, self.current
        else:
            result, to = ("swipe" if step else "snapback"), ROW[slot]
        self.motion = {"kind": "swipe", "t0": time.time(),
                       "dur": SWIPE_TIME, "s0": s0,
                       "s1": float(-step), "final": to}
        if step:
            self.stats["swipe"] += 1
            self.stats["last_ms"] = dur * 1000
        self.write_log(result, self.current, to, dur, swipe=(dx, vx))

    def on_vertical(self, step, dy, vy, dur):
        """Swipe up opens Mission Control, swipe down closes it."""
        if not self.mc_ok():
            return
        now = time.time()
        p0 = self.mc_progress(now)  # where the fingers left it
        want = self.mc_open if step == 0 else step > 0
        if want and not self.mc_open:
            self.mc_since = now - dur
            self.write_log("mc_open", self.current, None, dur)
        elif self.mc_open and not want:
            self.write_log("mc_close", self.current, None, now - self.mc_since)
        self.set_mc(want, now, p0)

    def on_press(self, e):
        """A trackpad click while the slingshot is held: OPEN_MODE click opens
        the windows (F5). Such a click never counts as a click on the
        screen (Home's form, Mission Control)."""
        self.press_in_gesture = bool(self.mode == "slingshot" and self.logic.active)
        if self.press_in_gesture:
            self.click_down = True
            # only the click opening opens with a click (2026-12-03: in the
            # lift condition a click opened too); thumb / lift press elsewhere
            if OPEN_MODE == "click":
                self.logic.press()

    def on_click(self, e):
        """Mission Control: a thumbnail goes to that desktop, a spread window
        (D) comes to the front, anywhere else returns. D, Linear and Mission
        Control: a click on a window of the desktop brings it to the front."""
        self.click_down, self.click_up = False, time.time()
        if self.press_in_gesture:  # part of a slingshot gesture
            self.press_in_gesture, self.press = False, None
            return
        press, self.press = self.press, None
        if (not self.session and press is not None
                and math.dist(press, (e.x, e.y)) <= 6
                and self.home_click(e.x, e.y)):
            return
        seq = self.mode == "slingshot" and OPEN_MODE == "none"
        if ((self.mode != "linear" and not seq) or press is None
                or math.dist(press, (e.x, e.y)) > 6):  # a drag, not a click
            return
        now = time.time()
        if self.mc_open:
            if self.motion:
                self.finish_motion()
            hit = next(((k, i) for x0, y0, x1, y1, k, i in reversed(self.mc_hits)
                        if x0 <= e.x <= x1 and y0 <= e.y <= y1), None)
            since = now - self.mc_since
            if hit is None:
                self.write_log("mc_close", self.current, None, since)
                self.set_mc(False, now, 1.0, MC_CLOSE_TIME)
                return
            kind, i = hit
            if kind == "desk":
                self.write_log("mission", self.current, i, since)
                self.current = i
            else:
                frm = self.current_item()
                self.front[self.current] = i
                self.write_log("window", frm, i, since, win=True)
            self.stats["last_ms"] = since * 1000
            # stays open for MC_PICK_LAG, then zooms in (as macOS)
            self.set_mc(False, now, 1.0, MC_PICK_TIME, delay=MC_PICK_LAG)
        elif WINDOWS and not self.motion and self.click_ok():
            i = next((w for (x0, y0, x1, y1), w in reversed(self.win_hits)
                      if x0 <= e.x <= x1 and y0 <= e.y <= y1), None)
            if i is not None and i != self.front.get(self.current):
                frm = self.current_item()
                self.front[self.current] = i
                self.write_log("window", frm, i, 0.0, win=True)

    def set_mc(self, open_, now, p0, dur=None, delay=0.0):
        """Ease Mission Control open or closed from p0 (0 = closed, 1 = open)
        in the native time (MC_OPEN_TIME / MC_CLOSE_TIME unless given),
        holding still for `delay` first."""
        p1 = 1.0 if open_ else 0.0
        self.mc_open = open_
        if dur is None:
            dur = MC_OPEN_TIME if open_ else MC_CLOSE_TIME
        self.mc_anim = {"t0": now + delay, "dur": dur, "p0": p0, "p1": p1}
        self.update_cursor()

    def mc_progress(self, now):
        """How far Mission Control is open, 0..1 (follows the fingers)."""
        if self.mode != "linear":
            return 0.0
        L = self.linear
        if L.active and L.axis == "y" and self.mc_ok():
            return max(0.0, min(1.0, float(self.mc_open) + L.dy / MC_TRAVEL))
        a = self.mc_anim
        if a:
            q = max(0.0, (now - a["t0"]) / a["dur"])  # < 0 during a delay
            if q < 1:
                return a["p0"] + (a["p1"] - a["p0"]) * ease_out(q)
            self.mc_anim = None
        return float(self.mc_open)

    # -- Option+Tab -----------------------------------------------------------
    def switch_key(self, step, demo=False, key="tab"):
        """Option+Tab (step +1) or Shift / left arrow (-1): the first press
        opens the panel on the previous item, as Cmd+Tab does."""
        if not self.switch_ok() or (self.demo and not demo):
            return
        if key == "tab":  # drawn on the tutorial's key caps
            self.tab_t = time.time()
        else:
            self.arrow_t, self.arrow_dir = time.time(), step
        now = time.time()
        s = self.switcher
        if s is None:
            if self.motion:
                self.finish_motion()
            self.update_mru()
            items = list(self.mru)
            n = len(items)
            self.switcher = {"items": items, "sel": (1 if step > 0 else n - 1) % n,
                             "t0": now, "keys": 1}
        else:
            s["sel"] = (s["sel"] + step) % len(s["items"])
            s["keys"] += 1

    def switch_commit(self):
        """Option released: go to the picked item."""
        s, self.switcher = self.switcher, None
        if s is None:
            return
        now = time.time()
        it, frm = s["items"][s["sel"]], self.current_item()
        self.stats["last_ms"] = (now - s["t0"]) * 1000
        self.write_log("switch", frm, it, now - s["t0"], win=bool(WINDOWS),
                       keys=s["keys"])
        if it != frm:
            self.go_item(it, now)

    def switch_cancel(self):
        s, self.switcher = self.switcher, None
        if s:
            self.write_log("switch_cancel", self.current_item(), None,
                           time.time() - s["t0"], win=bool(WINDOWS),
                           keys=s["keys"])

    def write_log(self, result, frm, to, dur, pull=None, swipe=None, win=False,
                  keys=0, info=None):
        if self.demo:
            return  # the tutorial's scripted fingers are not logged
        sel = info.get("sel") if info else None
        tr = self.trial
        task = ""
        if tr and not tr["done_at"]:
            self.count_gesture(result, frm, to, dur, time.time(), win, keys)
            run = tr["run"]
            task = (f"{run['group']} {'p' if run['practice'] else 'b'}"
                    f"{run['block']} {tr['step'] + 1}/{len(self.seq)}")
        self.log.writerow([
            f"{time.time():.3f}", self.mode, result, ilabel(frm, win),
            sel_label(sel) if sel else ilabel(to, win),
            info["layer"] if info else "",
            f"{MENU[sel[0]]['angle']:.0f}" if sel else "",
            f"{math.hypot(*pull):.4f}" if pull else "",
            f"{launch_angle(pull):.1f}" if pull else "",
            "" if not info or info["open_s"] is None else f"{info['open_s']:.4f}",
            info["backs"] if info else "", info["snaps"] if info else "",
            info["open_mode"] if info else "",
            f"{swipe[0]:.4f}" if swipe else "", f"{swipe[1]:.3f}" if swipe else "",
            f"{dur:.4f}", keys or "", self.input_name, task,
            # no (valid) id yet: someone trying it out, not a participant
            *((self.participant, self.session_kind) if self.id_ok()
              else ("P0", "test")), VERSION, setup_label()])
        self.log_f.flush()

    def lift_aim(self, fingers, now):
        """OPEN_MODE lift: the centroid to feed (None = released). The fingers
        down when the gesture starts aim; one of them up while the others
        stay down LIFT_CONFIRM s opens layer 2 (logic.press) and the rest aim
        on - the centroid shifted so the aim does not jump. More fingers up
        (or one more after that) = release. Until it is clear, the last aim
        is held (a release lifts the others too, a few ms apart)."""
        by = {f[0]: f for f in fingers}
        if not self.logic.active:
            if len(fingers) < self.need:
                return None
            self.lift_ids = set(by)
            self.lift_t = self.lift_last = None
            self.lift_done, self.lift_shift = False, (0.0, 0.0)
            self.land_t = self.lift_lock = None
        aim = [by[i] for i in self.lift_ids if i in by]
        missing = len(self.lift_ids) - len(aim)

        def centre(fs):
            n = len(fs)
            return (sum(f[1] for f in fs) / n + self.lift_shift[0],
                    sum(f[2] for f in fs) / n + self.lift_shift[1])
        if missing == 0 and aim:
            self.lift_t = None
            extra = [i for i in by if i not in self.lift_ids]
            if LIFT_LAYERS and self.lift_done and extra and self.lift_last is not None:
                # F8: the fourth finger back down for LIFT_CONFIRM s = back to
                # the desktops (a brush does not count); the aim kept still
                if self.land_t is None:
                    self.land_t = now
                if now - self.land_t >= LIFT_CONFIRM:
                    self.land_t, self.lift_lock, self.lift_done = None, None, False
                    self.lift_ids.add(extra[0])
                    four = [by[i] for i in self.lift_ids]
                    self.lift_shift = (0.0, 0.0)
                    raw = centre(four)
                    self.lift_shift = (self.lift_last[0] - raw[0],
                                       self.lift_last[1] - raw[1])
                    self.logic.close_windows(now)
                    return self.lift_last
            else:
                self.land_t = None
            if self.lift_lock is not None:  # three fingers holding a desktop
                return self.lift_lock
            self.lift_last = centre(aim)
            return self.lift_last
        if (not self.lift_done and missing == 1 and len(aim) >= 3
                and self.lift_last is not None):
            if self.lift_t is None:
                self.lift_t = now
            if now - self.lift_t < LIFT_CONFIRM:
                return self.lift_last
            self.lift_done, self.lift_t = True, None
            self.lift_ids = {f[0] for f in aim}
            self.lift_shift = (0.0, 0.0)
            raw = centre(aim)
            self.lift_shift = (self.lift_last[0] - raw[0], self.lift_last[1] - raw[1])
            if self.logic.layer == 1:
                self.logic.press()
                # F8: three fingers mean "this desktop": with no windows to
                # open, the aim stays on it until a fourth finger comes back
                if LIFT_LAYERS and not child_angles(self.logic.node):
                    self.lift_lock = self.lift_last
            return self.lift_last
        return None

    def thumb_grip(self, fingers, now):
        """OPEN_MODE thumb: the fingers that started the gesture (and any
        landing within THUMB_GRACE) are the grip; a finger landing later is
        the thumb - it opens the windows (logic.press) and is left out of
        the aim. The grip alone keeps the gesture: one of its fingers
        lifted = release, as before."""
        ids = {f[0] for f in fingers}
        if not self.logic.active:
            self.grip = ids if len(fingers) >= self.need else None
            self.grip_t, self.thumbs = now, set()
            return fingers
        if getattr(self, "grip", None) is None:
            return fingers
        if now - self.grip_t < THUMB_GRACE and ids - self.grip:
            # a late lander joins the grip: start again from all of them
            # (else the centroid jumps, which reads as a pull)
            self.logic.reset()
            self.grip = ids
            return fingers
        new = ids - self.grip - self.thumbs
        if new:
            self.thumbs |= new
            self.logic.press()
        return [f for f in fingers if f[0] in self.grip]

    def feel(self):
        """Haptics for Slingshot: a tick when the aimed desktop or window
        changes, a firmer one when the windows open. Not for the tutorial's
        scripted fingers."""
        L = self.logic
        if self.mode != "slingshot" or not self.haptics or self.demo or not L.active:
            self.felt = None
            return
        now_ = (L.layer, L.node, L.child if L.layer == 2 else None)
        was, self.felt = self.felt, now_
        if was is None or L.node is None or now_ == was:
            return
        # the same target felt again within HAPTIC_QUIET s (the aim slipped
        # off and back, e.g. at an edge): no tick (2026-11-30)
        t = time.time()
        key = now_[1:] if now_[0] != 2 or was[0] == 2 else ("open", now_[1])
        last = getattr(self, "felt_last", (None, 0.0))
        if key == last[0] and t - last[1] < HAPTIC_QUIET:
            return
        self.felt_last = (key, t)
        if OPEN_MODE == "click" and (
                (now_[0] == 2 and was[0] != 2)          # the click opened it
                or getattr(self, "click_down", False)   # pressing moves the
                or t - getattr(self, "click_up", 0.0) < CLICK_QUIET):  # fingers
            return
        if now_[0] == 2 and was[0] != 2:
            self.haptics.play(2)          # the windows open
        else:
            self.haptics.play(1)          # another desktop / window

    def tutor_ready(self):
        """The demo has played once: the participant may take over."""
        return bool(self.session and self.session.get("tut") == "watch"
                    and self.demo and self.demo["plays"] >= 1)

    def tick(self):
        now = time.time()
        if self.real_source is not None and self.tutor_ready():
            real = [f for f in self.real_source.snapshot() if f[3] in TOUCHING_STATES]
            if len(real) >= self.need and self.mode != "switcher":
                self.tutorial_try()  # they put their fingers down: their turn
        fingers = [f for f in self.source.snapshot() if f[3] in TOUCHING_STATES]
        logic = {"slingshot": self.logic, "linear": self.linear}.get(self.mode)
        if logic is self.logic and OPEN_MODE == "thumb":
            fingers = self.thumb_grip(fingers, now)
        tr = self.trial
        if logic is None:
            pass  # Option+Tab: keys only
        elif self.countdown(now) is not None or (tr and tr["done_at"]):
            logic.reset()  # no switching between the blocks of a set
        elif logic is self.logic and OPEN_MODE == "lift":
            c = self.lift_aim(fingers, now)
            if c is not None and not logic.active and self.motion:
                self.finish_motion()  # a new gesture cuts the transition short
            logic.update(c, now)
        elif len(fingers) >= self.need:
            if not logic.active and self.motion:
                self.finish_motion()  # a new gesture cuts the transition short
            cx = sum(f[1] for f in fingers) / len(fingers)
            cy = sum(f[2] for f in fingers) / len(fingers)
            # finger count is checked every frame: lifting one finger = release
            logic.update((cx, cy), now)
        else:
            logic.update(None, now)
        self.feel()
        if (self.switcher and not self.demo and self.cg and self.cg_ok
                and not self.cg.option_down()):
            self.switch_commit()  # Option let go (Tk may not report it)
        if now - self.rate_t >= 1.0:
            frames = self.source.frames
            self.rate = (frames - self.rate_frames) / (now - self.rate_t)
            self.rate_t, self.rate_frames = now, frames
        if not self.motion:
            self.update_mru()
        self.last_fingers = fingers
        self.check_trial(now)
        self.draw(fingers, now)
        self.root.after(self.FRAME_MS, self.tick)

    # -- camera ---------------------------------------------------------------
    def world_kind(self):
        """'fan' = the slingshot world, 'row' = desktops in the linear row
        (Linear, Mission Control, Option+Tab)."""
        return "fan" if self.mode == "slingshot" else "row"

    def drag_screens(self, dx):
        """Row offset in desktop widths for a linear drag (rubber band at ends)."""
        s = dx * LINEAR_GAIN
        slot = ROW.index(self.current)
        if (s < 0 and slot == N_ALL - 1) or (s > 0 and slot == 0):
            s = math.copysign(min(0.12, abs(s) * 0.2), s)
        return max(-1.0, min(1.0, s))

    def motion_progress(self, now):
        m = self.motion
        return max(0.0, min(1.0, (now - m["t0"]) / m["dur"]))

    def finish_motion(self):
        self.current, self.motion = self.motion["final"], None

    def world(self, i):
        return fan_world(i) if self.world_kind() == "fan" else linear_world(i)

    def camera(self, g, now):
        """(x, y, zoom): world point at the screen centre; zoom 1 = one desktop."""
        m = self.motion
        if self.world_kind() == "row":
            if m and m["kind"] == "slide":
                q = (now - m["t0"] - SWITCH_LAG) / SWITCH_SLIDE
                t = smoothstep(max(0.0, min(1.0, q)))
                x0, x1 = linear_world(m["from"])[0], linear_world(m["to"])[0]
                return x0 + (x1 - x0) * t, 0.0, 1.0
            if m and m["kind"] == "swipe":
                s = m["s0"] + (m["s1"] - m["s0"]) * swipe_ease(
                    self.motion_progress(now))
            elif (self.mode == "linear" and self.linear.active
                  and self.linear.axis != "y" and self.swipe_ok()):
                s = self.drag_screens(self.linear.dx)
            else:
                s = 0.0
            return (ROW.index(self.current) - s) * (1 + LINE_GAP), 0.0, 1.0
        if m and m["kind"] == "flight":
            # slight zoom-out, curve toward the slingshot at 0,0, zoom back in
            t = smoothstep(self.flight_progress(now))  # after NATIVE_LAG
            p0, p2 = fan_world(m["from"]), fan_world(m["to"])
            k = (1 - FLIGHT_CURVE) / 2
            x, y = bezier(p0, ((p0[0] + p2[0]) * k, (p0[1] + p2[1]) * k), p2, t)
            zmid = max(FLIGHT_ZOOM, self.flight_zoom(g, p0, p2))
            return x, y, zmid ** math.sin(math.pi * t)
        x, y = fan_world(self.current)
        return x, y, 1.0

    @staticmethod
    def flight_zoom(g, p0, p2):
        """Zoom that shows both desktops and the slingshot (FLIGHT_ZOOM = 0)."""
        xs, ys = (p0[0], p2[0], 0.0), (p0[1], p2[1], 0.0)
        aspect = g.H / g.W
        span_x = max(xs) - min(xs) + 1.0
        span_y = max(ys) - min(ys) + aspect
        return min(1.0, 1.0 / span_x, aspect / span_y) * 0.9

    def front_desktop(self, g, now):
        """Desktop nearest the screen centre (names it in the menu bar)."""
        cx, cy, _ = self.camera(g, now)
        return min(ROW, key=lambda i: math.dist(self.world(i), (cx, cy)))

    # -- geometry -------------------------------------------------------------
    def geometry(self):
        W = max(self.cv.winfo_width(), 400)
        H = max(self.cv.winfo_height(), 300)
        R = min(H * 0.46, W * 0.36)  # outer edge of ring 2 (pull = MAX_PULL)
        # S maps pull length to pixels, so the aim point lands in the ring
        # the pull will select
        return types.SimpleNamespace(W=W, H=H, ox=W / 2, oy=H * 0.58, R=R,
                                     S=R / MAX_PULL)

    # v3 menu (screen px): layer-1 nodes on an arc around the slingshot,
    # layer-2 windows fanned out around their desktop
    def node_r(self, g):
        """Distance of the layer-1 nodes (arc: the arc) from the slingshot."""
        if CHILD_LAYOUT == "arc":
            return ARC_RING * g.R * (ICON_RING_SCALE if LOOK == "icons" else 1.0)
        return NODE_RING * g.R

    @staticmethod
    def arc_w(on=False):
        """Thickness of a desktop segment (icons look: thicker)."""
        w = ARC_WIDTH_ON if on else ARC_WIDTH
        return w + (ICON_ARC_EXTRA if LOOK == "icons" else 0.0)

    @staticmethod
    def arc2_w():
        return ARC2_WIDTH + (ICON_ARC_EXTRA if LOOK == "icons" else 0.0)

    def node_xy(self, g, d):
        """Where node d is drawn now (slid aside by the focus; arc: the
        middle of its segment)."""
        shift = (0.0 if CHILD_LAYOUT == "arc"
                 else self.focus.get(d, (1.0, 0.0))[1])
        a = math.radians(MENU[d]["angle"] + shift)
        r = self.node_r(g)
        return g.ox + r * math.cos(a), g.oy - r * math.sin(a)

    def node_extent(self, g, d):
        """Radius of layer-1 node d as drawn now (window nodes start there)."""
        if CHILD_LAYOUT == "arc":
            return self.arc_w(True) / 2 + 2
        return self.node_radius(g) * self.node_scale(d)

    # arc look (CHILD_LAYOUT "arc"): angles in degrees, counterclockwise
    def arc2_r(self, g):
        """Radius of the middle of the window arc (layer 2)."""
        return self.node_r(g) + self.arc_w(True) / 2 + ARC2_GAP + self.arc2_w() / 2

    def arc_target(self, now):
        """Arc: (layout, window arc's left end or None) to show now: the
        gesture's, or while a pick's anim runs the one it was made in."""
        L = self.logic
        if L.active:
            out = L.layout(), (L.arc_left if L.layer == 2 else None)
        elif self.anim("shot", now):
            shot = self.anim("shot", now)
            out = shot[0]["spans"], shot[0]["left"]
        else:
            out = arc_layout(), None
        if LAYOUT_REACH is not None:  # v3.1: never drawn past the rest ends
            hi = 90 + ARC_SPAN / 2 + arc_edge()
            lo = 90 - ARC_SPAN / 2 - arc_edge()
            out = ({d: (min(hi, a0), max(lo, a1)) for d, (a0, a1) in out[0].items()},
                   out[1])
        return out

    def seg_spans(self):
        """Arc: the layer-1 segments as drawn now (eased toward the layout,
        draw_arc_menu steps them)."""
        return self.arc_drawn or arc_layout()

    def step_arc(self, now):
        """Ease the drawn segments and the drawn aim offset (FOCUS_TIME)."""
        L = self.logic
        target, _ = self.arc_target(now)
        dt = 0.0 if self.arc_t is None else min(0.1, now - self.arc_t)
        self.arc_t = now
        k = 1.0 - math.exp(-dt / FOCUS_TIME) if dt else 1.0
        if not self.arc_drawn:
            self.arc_drawn = dict(target)
        else:
            self.arc_drawn = {d: (a0 + (target[d][0] - a0) * k,
                                  a1 + (target[d][1] - a1) * k)
                              for d, (a0, a1) in self.arc_drawn.items()
                              if d in target}
            for d in target:
                self.arc_drawn.setdefault(d, target[d])
        goal = L.offset if L.active else 0.0
        kg = 1.0 - math.exp(-dt / AIM_GLIDE) if dt else 1.0  # a calmer glide
        self.arc_off += (goal - self.arc_off) * kg

    def slices(self, d, e=1.0, spans=None, left=None):
        """[(left, right)] angles of desktop d's window slices: e = 0 inside
        its drawn segment (where the dots are), e = 1 on the window arc,
        SLICE_ANGLE each from `left` (window 1 left)."""
        a0, a1 = (spans or self.seg_spans())[d]
        n = min(len(CHILDREN[d]), CHILD_MAX)
        if left is None:
            left = (a0 + a1) / 2 + n * SLICE_ANGLE / 2
        out = []
        for k in range(n):
            p0, p1 = a0 + (a1 - a0) * k / n, a0 + (a1 - a0) * (k + 1) / n
            b0 = left - SLICE_ANGLE * k
            b1 = b0 - SLICE_ANGLE
            out.append((p0 + (b0 - p0) * e, p1 + (b1 - p1) * e))
        return out

    def arc_point(self, g, r, a):
        a = math.radians(a)
        return g.ox + r * math.cos(a), g.oy - r * math.sin(a)

    def band(self, g, r, a0, a1, width, color, corner=None):
        """Arc look: a thick blunt segment - the ring part between radii
        r -+ width / 2 and angles a0 .. a1 (degrees), corners rounded by
        `corner` px (ref14). Built from Tk's own arc strokes and circles,
        which the system draws smooth (a polygon's edge looked ragged on
        screen, 2026-11-29): a full-length stroke for the middle of the
        band, an outer and an inner half-stroke stopping where the corner
        circles start, and the four corner circles."""
        lo, hi = min(a0, a1), max(a0, a1)
        r_in, r_out = r - width / 2, r + width / 2
        c = min(ARC_CORNER if corner is None else corner, width / 2 - 0.5,
                math.radians(hi - lo) * r_in / 2 - 0.5)
        cv = self.cv

        def stroke(rad, b0, b1, w):
            if b1 - b0 > 0.05 and w > 0.5:
                cv.create_arc(g.ox - rad, g.oy - rad, g.ox + rad, g.oy + rad,
                              start=b0, extent=b1 - b0, style="arc",
                              outline=color, width=w)
        if c < 1.0:
            stroke(r, lo, hi, width)
            return
        stroke(r, lo, hi, width - 2 * c)  # the middle, edge to edge
        d_out = math.degrees(c / (r_out - c))  # where the corner circles sit
        d_in = math.degrees(c / (r_in + c))
        stroke((r + r_out) / 2 - 0.25, lo + d_out, hi - d_out, width / 2 + 0.5)
        stroke((r + r_in) / 2 + 0.25, lo + d_in, hi - d_in, width / 2 + 0.5)
        for rad, d in ((r_out - c, d_out), (r_in + c, d_in)):
            for a in (lo + d, hi - d):
                x, y = self.arc_point(g, rad, a)
                cv.create_oval(x - c, y - c, x + c, y + c, fill=color,
                               outline="")

    def arc_stroke(self, g, r, a0, a1, width, color, round_=True):
        """A stroke along the circle of radius r around the slingshot from
        angle a0 to a1 (round ends unless round_ is False)."""
        lo, hi = min(a0, a1), max(a0, a1)
        cv = self.cv
        cv.create_arc(g.ox - r, g.oy - r, g.ox + r, g.oy + r, start=lo,
                      extent=max(0.1, hi - lo), style="arc", outline=color,
                      width=width)
        if round_:
            for a in (lo, hi):
                x, y = self.arc_point(g, r, a)
                cv.create_oval(x - width / 2, y - width / 2, x + width / 2,
                               y + width / 2, fill=color, outline="")

    def dot_points(self, g, d, x, y, r_, dot):
        """Where the window dots of node d go: close together (DOT_GAP)
        outside it, centred on its outward direction."""
        angs = child_angles(d)
        n = len(angs)
        rr = r_ + dot + 5
        mid = math.radians(sum(angs) / n)
        step = DOT_GAP * dot / rr
        return [(x + rr * math.cos(mid + step * ((n - 1) / 2 - k)),
                 y - rr * math.sin(mid + step * ((n - 1) / 2 - k)))
                for k in range(n)]

    def node_scale(self, d):
        return self.focus.get(d, (1.0, 0.0))[0]

    def step_focus(self, g, aimed, now):
        """Ease every node toward its focus look: the aimed one FOCUS_SCALE
        larger, the others slid away from it by the room it takes (the
        neighbour fully, then FOCUS_FALLOFF of it ...). Drawing only."""
        dt = 0.0 if self.focus_t is None else min(0.1, now - self.focus_t)
        self.focus_t = now
        k = 1.0 - math.exp(-dt / FOCUS_TIME) if dt else 1.0
        grow = math.degrees((FOCUS_SCALE - 1) * self.node_radius(g)
                            / self.node_r(g))
        fi = MENU[aimed]["dir"] if aimed in MENU else None
        for d in SLOTS:
            i = MENU[d]["dir"]
            if fi is None or i == fi:
                big = ARC_FOCUS if CHILD_LAYOUT == "arc" else FOCUS_SCALE
                goal = (big if i == fi else 1.0, 0.0)
            else:  # left of the focus = larger angle: slide further left
                goal = (1.0, math.copysign(grow * FOCUS_FALLOFF ** (abs(i - fi) - 1),
                                           fi - i))
            s, sh = self.focus.get(d, (1.0, 0.0))
            self.focus[d] = (s + (goal[0] - s) * k, sh + (goal[1] - sh) * k)

    def node_radius(self, g):
        """Node radius at rest: NODE_SIZE, but never wider than the room
        between two nodes (with a few px to spare)."""
        gap = self.node_r(g) * math.sin(math.radians(ANGLE_TOLERANCE))
        return max(14.0, min(NODE_SIZE * g.R, gap - 3.0))

    def child_dist(self, g, d):
        """How far desktop d's window nodes sit from its centre: as close as
        they can (CHILD_GAP) without touching it or each other."""
        cr = self.child_radius(g) + 4  # aimed size
        angs = child_angles(d)
        rho = self.node_extent(g, d) + cr + CHILD_GAP
        if len(angs) > 1:
            step = math.radians(abs(angs[0] - angs[1]))
            rho = max(rho, (cr + CHILD_GAP / 2) / math.sin(step / 2))
        return rho

    def row_step(self, g):
        """Row: px between two window nodes."""
        return 2 * (self.child_radius(g) + 4) + CHILD_GAP

    def row_xy(self, g, d, e=1.0):
        """Row: centre of desktop d's window row. Always horizontal; it sits
        just outside the node on its outward side and leans that way by half
        its length, so it clears the other nodes (an end node's row runs
        sideways off the arc, a top node's row lies above it). Kept on
        screen; e < 1 while it comes out of the node."""
        x, y = self.node_xy(g, d)
        n = min(len(CHILDREN[d]), CHILD_MAX)
        half = (n - 1) / 2 * self.row_step(g)
        cr = self.child_radius(g) + 4
        ux, uy = x - g.ox, y - g.oy
        k = math.hypot(ux, uy) or 1.0
        ux, uy = ux / k, uy / k
        lift = self.node_extent(g, d) + CHILD_GAP + cr
        nodes = [(self.node_xy(g, o), self.node_extent(g, o)) for o in SLOTS]
        for _ in range(40):  # move out until every window clears every node
            cx, cy = x + ux * (lift + half * abs(ux)), y + uy * lift
            cx = max(half + cr + 8, min(g.W - half - cr - 8, cx))
            cy = max(64 + cr, cy)  # below the instruction pill
            if all(math.dist((cx + j * self.row_step(g) - half, cy), p) >= r + cr + CHILD_GAP
                   for j in range(n) for p, r in nodes):
                break
            lift += 3
        return x + (cx - x) * e, y + (cy - y) * e

    def child_xy(self, g, d, k, e=1.0):
        """Window k (0..) of desktop d in layer 2; e < 1 while it fans out."""
        if CHILD_LAYOUT == "row":
            cx, cy = self.row_xy(g, d, e)
            n = min(len(CHILDREN[d]), CHILD_MAX)
            return cx + (k - (n - 1) / 2) * self.row_step(g) * e, cy
        x, y = self.node_xy(g, d)
        a = math.radians(child_angles(d)[k])
        r0 = self.node_extent(g, d)
        r = r0 + (self.child_dist(g, d) - r0) * e
        return x + r * math.cos(a), y - r * math.sin(a)

    def child_radius(self, g):
        return max(12.0, min(24.0, self.node_radius(g) * 0.72))

    def sel_xy(self, g, sel, spans=None, left=None):
        d, w = sel
        if CHILD_LAYOUT == "arc":
            spans = spans or self.seg_spans()
            if w is None or not child_angles(d) or left is None:
                a0, a1 = spans[d]
                return self.arc_point(g, self.node_r(g), (a0 + a1) / 2)
            a0, a1 = self.slices(d, 1.0, spans, left)[CHILDREN[d].index(w)]
            return self.arc_point(g, self.arc2_r(g), (a0 + a1) / 2)
        if w is None or not child_angles(d):
            return self.node_xy(g, d)
        k = CHILDREN[d].index(w)
        return self.child_xy(g, d, k)

    def sel_radius(self, g, sel):
        if sel[1] is None:
            return self.node_extent(g, sel[0])
        if CHILD_LAYOUT == "arc":
            return self.arc2_w() / 2
        return self.child_radius(g)

    def aim_point(self, g, magnet=True):
        """(x0, y0, x, y): start of the drawn aim line and its point. Layer 1
        from the slingshot, layer 2 from the parent; pulled toward what is
        aimed by MAGNET (drawing only)."""
        L = self.logic
        if CHILD_LAYOUT == "arc":  # along the drawn aim angle: a straight line
            if L.layer == 2:
                r = self.arc2_r(g)
            else:
                px, py = self.aim_xy(g, L.pull)
                r = math.hypot(px - g.ox, py - g.oy)
            if LOOK == "icons":  # the ring stops short of the number tiles
                edge = (self.arc2_r(g) - self.arc2_w() / 2 if L.layer == 2
                        else self.node_r(g) - self.arc_w(True) / 2)
                r = min(r, edge - 7 * CURSOR_SCALE - 4)  # (2026-12-01)
            ax, ay = self.arc_point(g, r, self.drawn_angle(g, magnet))
            return g.ox, g.oy, ax, ay
        elif L.layer == 2 and CHILD_LAYOUT == "row":
            x0, y0 = self.node_xy(g, L.node)
            cx, cy = self.row_xy(g, L.node)
            n = min(len(CHILDREN[L.node]), CHILD_MAX)
            pos = L.row_start + L.aim2[0] / ROW_STEP
            ax = cx + (pos - (n - 1) / 2) * self.row_step(g)
            half = (n - 1) / 2 * self.row_step(g)
            ax, ay = max(cx - half - 12, min(cx + half + 12, ax)), cy
        elif L.layer == 2:
            x0, y0 = self.node_xy(g, L.node)
            vx, vy = L.aim2
            n = math.hypot(vx, vy)
            k = (min(n * g.S, self.child_dist(g, L.node) * 1.15) / n
                 if n > 1e-9 else 0.0)
            ax, ay = x0 + vx * k, y0 - vy * k
        else:
            x0, y0 = g.ox, g.oy
            ax, ay = self.aim_xy(g, L.pull)
        s = L.sel()
        if magnet and s is not None and MAGNET > 0:
            tx, ty = self.sel_xy(g, s)
            ax, ay = ax + (tx - ax) * MAGNET, ay + (ty - ay) * MAGNET
        return x0, y0, ax, ay

    def drawn_angle(self, g, magnet=True):
        """Arc: the angle the aim is drawn at - the hand's launch angle plus
        the (eased) offset, turned ARC_MAGNET of the way to the middle of
        what it picks. The hand's dot is drawn opposite, so the slingshot
        stays one straight line."""
        L = self.logic
        a = launch_angle(L.pull) + self.arc_off
        s = L.sel()
        if magnet and s is not None and ARC_MAGNET > 0:
            if (SLICE_MAGNET and L.layer == 1 and L.slice is not None
                    and child_angles(s[0])):  # toward the lit window slice
                a0, a1 = self.seg_spans()[s[0]]
                n = min(len(CHILDREN[s[0]]), CHILD_MAX)
                to = a0 - (a0 - a1) * (L.slice + 0.5) / n
            else:
                tx, ty = self.sel_xy(g, s, None, L.arc_left)
                to = math.degrees(math.atan2(g.oy - ty, tx - g.ox))
            a += sdiff(to, a) * ARC_MAGNET
        return a

    def stone_xy(self, g, pull):
        """Pouch position for a pull, kept on screen below the fork."""
        x, y = pull[0] * g.S, -pull[1] * g.S
        k = min(1.0, g.R / max(math.hypot(x, y), 1e-9))
        if y * k > g.H - 30 - g.oy:
            k = (g.H - 30 - g.oy) / y
        return g.ox + x * k, g.oy + y * k

    def aim_xy(self, g, pull):
        """Drawn aim point of a pull: it reaches the nodes at AIM_REACH."""
        k_ = self.node_r(g) / AIM_REACH
        x, y = -pull[0] * k_, pull[1] * k_
        k = min(1.0, g.R / max(math.hypot(x, y), 1e-9))
        return g.ox + x * k, g.oy + y * k

    def anim(self, kind, now):
        """(anim, progress 0..1) of the first running anim of this kind."""
        for a in self.anims:
            p = (now - a["t0"]) / a["dur"]
            if a["kind"] == kind and 0 <= p < 1:
                return a, p
        return None

    # -- drawing --------------------------------------------------------------
    def draw(self, fingers, now):
        self.anims = [a for a in self.anims if now < a["t0"] + a["dur"]]
        if self.motion and now >= self.motion["t0"] + self.motion["dur"]:
            self.finish_motion()
        g = self.geometry()
        if (g.W, g.H) != self.size:
            self.size, self.size_t = (g.W, g.H), now
        if now - self.size_t < RESIZE_HOLD:  # the window is being resized
            self.cv.delete("all")
            self.cv.create_rectangle(0, 0, g.W, g.H, fill=THEME["void"],
                                     outline="")
            self.mc_hits, self.win_hits, self.home_hits = [], [], []
            return
        overlay = self.mode == "slingshot" and (
            self.logic.active or self.anim("shot", now) or self.anim("snap", now)
            or self.anim("pulse", now))
        if not overlay:  # the next gesture starts from the plain arc
            self.focus, self.focus_t = {}, None
            self.arc_drawn, self.arc_t, self.arc_off = None, None, 0.0
        counting = self.countdown(now) is not None
        goal = (THEME["overlay_dim"] if overlay
                else THEME["count_dim"] if counting else 0.0)
        self.dim += (goal - self.dim) * 0.35
        if abs(goal - self.dim) < 0.02:
            self.dim = goal
        self.cv.delete("all")
        p = Painter(self.cv, self.dim)
        p.rect(0, 0, g.W, g.H, THEME["void"])
        cam = self.camera(g, now)
        mc = self.mc_progress(now)
        self.mc_hits, self.win_hits, self.home_hits = [], [], []
        run = self.session_run() if self.session else None
        # Mission Control's demo: the trackpad goes under the windows (on the
        # wallpaper), so its spread windows stay in sight
        self.ghost_under = None  # (2026-11-30: the pad now fades out instead)
        for i in ROW:
            self.draw_desktop(p, g, cam, i, mc, record=i == self.current)
        if run and self.session.get("tut") == "watch":
            self.draw_demo_frame(p, g, now)   # a video being shown
        if run and self.session.get("tut") in ("watch", "try"):
            self.draw_tutor_title(p, g, run)  # under Mission Control's strip
        if mc > 0:
            self.draw_spaces_bar(p, g, now, mc)
        self.draw_dock(p, g, now)
        if (self.session and self.session.get("tut") == "watch"
                and self.ghost_under is None):
            self.draw_ghost_pad(g, now, fingers)  # the demo, large and faint
        if overlay:
            self.draw_nodes(g, now)
            self.draw_slingshot(g, now)
            self.draw_anims(g, now)
        if self.switcher:
            self.draw_switcher(Painter(self.cv), g)
        self.draw_task(Painter(self.cv), g, now, mc)
        self.draw_countdown(Painter(self.cv), g, now)
        if self.session and self.session.get("tut"):
            self.draw_tutorial(Painter(self.cv), g, now, fingers)
        if self.debug:
            self.draw_debug(g, fingers)
        over = self.pointer is not None and any(
            x0 <= self.pointer[0] <= x1 and y0 <= self.pointer[1] <= y1
            for (x0, y0, x1, y1), _ in self.home_hits)
        cursor = "pointinghand" if over else ""
        if cursor != self.cursor:
            self.cv.configure(cursor=cursor)
            self.cursor = cursor

    def flight_progress(self, now):
        """0..1 of a slingshot flight, after its NATIVE_LAG."""
        q = (now - self.motion["t0"] - NATIVE_LAG) / FLIGHT_TIME
        return max(0.0, min(1.0, q))

    def to_screen(self, g, cam, wx, wy):
        cx, cy, z = cam
        return g.W / 2 + (wx - cx) * z * g.W, g.H / 2 - (wy - cy) * z * g.W

    @staticmethod
    def frame_of(i):
        return THEME["home_frame"] if i == HOME else win_frames(1)[0]

    def draw_desktop(self, p, g, cam, i, mc=0.0, record=False):
        """Desktop i where the camera puts it; mc spreads its windows
        (Mission Control). record keeps its window boxes for clicks."""
        z = cam[2]
        sx, sy = self.to_screen(g, cam, *self.world(i))
        w, h = g.W * z, g.H * z
        x0, y0 = sx - w / 2, sy - h / 2
        if x0 > g.W or x0 + w < 0 or y0 > g.H or y0 + h < 0:
            return  # off screen
        self.home_rec = (record and i == HOME and mc == 0.0 and not self.motion
                         and abs(sx - g.W / 2) < 1)  # Home's form clickable
        boxes = self.paint_desktop(p, g, i, x0, y0, w, h, mc,
                                   THEME["mc_wall_dim"] * mc,
                                   self.pointer if mc == 1.0 else None)
        self.home_rec = False
        if record and WINDOWS and i != HOME:
            if mc == 1.0:
                self.mc_hits += [(*b, "win", wid) for b, wid in boxes]
            elif mc == 0.0 and not self.motion and abs(sx - g.W / 2) < 1:
                self.win_hits = boxes

    def paint_desktop(self, p, g, i, x0, y0, w, h, mc=0.0, wall_dim=0.0,
                      pointer=None):
        """Wallpaper and windows of desktop i in the box x0, y0, w, h; mc
        moves them toward Mission Control. Returns [(box, id)], front last."""
        T = THEME
        z = w / g.W
        n = T["wallpaper_bands"] if z > 0.5 else 4
        for k in range(n):
            color = mix(T["wall_top"], T["wall_bottom"], k / max(1, n - 1))
            p.rect(x0, y0 + h * k / n, x0 + w, y0 + h * (k + 1) / n + 1,
                   mix(color, T["shade"], wall_dim))
        if self.ghost_under and i == self.current and abs(w - g.W) < 2:
            self.draw_ghost_pad(*self.ghost_under)
        if WINDOWS and i != HOME:
            own = CHILDREN.get(i, [])
            front = self.front.get(i)
            frames, spread = win_frames(len(own)), expose_frames(len(own))
            app = APPS.get(i)
            size = T["app_name_size"] if app else T["d_numeral_size"]
            boxes = []
            if own and own[0] in EMPTY:  # an empty desktop: its number, faint
                p.text(x0 + w / 2, y0 + h / 2, label(i), T["faint"],
                       T["numeral_size"] * z * 0.8)
                return boxes
            for wid in [x for x in own if x != front] + [x for x in own
                                                          if x == front]:
                k = own.index(wid)
                big, small = (app, None) if app else win_face(wid)
                box = self.paint_window(
                    p, x0, y0, w, h, blend(frames[k], spread[k], mc), frames[k],
                    z, item_title(wid), big, size=size, caption=small,
                    back=wid != front and mc < 1.0, pointer=pointer)
                boxes.append((box, wid))
            return boxes
        frame = blend(self.frame_of(i), T["mc_window_frame"], mc)
        box = self.paint_window(p, x0, y0, w, h, frame, self.frame_of(i), z,
                                title(i), label(i), home=i == HOME,
                                pointer=pointer)
        return [(box, i)]

    def paint_window(self, p, x0, y0, w, h, frame, base, z, name, numeral,
                     size=None, home=False, back=False, pointer=None,
                     caption=None):
        """A window at frame (fractions of the box x0, y0, w, h); base is its
        frame on the desktop, which sets its scale. The window behind is
        darker; outlined when the pointer is over it. Returns its box."""
        T = THEME
        if back:
            p = Painter(self.cv, 1 - (1 - p.dim) * (1 - T["back_dim"]))
        fx0, fy0, fx1, fy1 = frame
        wx0, wy0, wx1, wy1 = x0 + fx0 * w, y0 + fy0 * h, x0 + fx1 * w, y0 + fy1 * h
        z *= (fx1 - fx0) / (base[2] - base[0])  # the window's own scale
        r = T["corner"] * z
        p.rect(wx0, wy0, wx1, wy1, T["window"], r=r)
        if home:
            self.paint_home(p, wx0, wy0, wx1, wy1, z)
        elif not self.clean_view():  # the tutorial's demo: no numbers
            s = (size or T["numeral_size"]) * z
            cx, cy = (wx0 + wx1) / 2, (wy0 + wy1) / 2
            # "Desktop 3" small, the window's number big under it - only when
            # the window is big enough to read it (Mission Control's small
            # thumbnails name their desktop underneath already; there it
            # overlapped the numbers, 2026-12-01 night)
            if caption and s * 0.2 >= 9:
                p.text(cx, cy - s * 0.62, caption, T["caption"], s * 0.2)
                cy += s * 0.12
            p.text(cx, cy, numeral, T["numeral"], s)
        hover = (pointer is not None and wx0 <= pointer[0] <= wx1
                 and wy0 <= pointer[1] <= wy1)
        p.rect(wx0, wy0, wx1, wy1, "", r=r,
               outline=T["mc_hover"] if hover else T["window_edge"],
               width=3 if hover else 1)
        return (wx0, wy0, wx1, wy1)

    def paint_home(self, p, x0, y0, x1, y1, z):
        """Home card: title, the setup form (or the running session) and the
        shortcuts on the left, results on the right. Far away or as a
        thumbnail it is just a house."""
        T = THEME
        if z < HOME_DETAIL_Z:  # zooming or a thumbnail: no stretching form
            s = min(x1 - x0, y1 - y0) * (0.45 if z < 0.3 else 0.18)
            p.house((x0 + x1) / 2, (y0 + y1) / 2, s, T["numeral"], T["window"])
            return
        pad = 40 * z
        x, y, xr, yb = x0 + pad, y0 + pad, x1 - pad, y1 - pad
        p.text(x, y + 12 * z, "Slingshot Lab", T["numeral"], 26 * z,
               anchor="w", bold=True)
        p.text(x, y + 42 * z, "Desktop & window switching study  ·  v3", T["caption"],
               12 * z, anchor="w")
        split = x + (xr - x) * 0.36
        self.paint_status(p, split, xr, y, z)
        y += 84 * z
        if self.session:
            self.paint_running(p, x, y, split - 36 * z, z)
        else:
            self.paint_setup(p, x, y, split - 36 * z, z)
        if not self.session:  # the participant only sees the session
            self.paint_keys(p, x, yb, split - 36 * z, z)
        self.paint_results(p, split, y, xr, z, yb)
        p.text(xr, yb - 14 * z, CREDIT, T["faint"], 11 * z, anchor="e")

    def paint_status(self, p, x, xr, y, z):
        """Version, input, system gestures and the log folder: two columns
        beside the title. The gestures cell turns into a warning (click =
        check again)."""
        T = THEME
        inp = ("Mouse" if self.input_name == "mouse"
               else f"Trackpad  ·  {self.need} fingers")
        cells = [("Version", VERSION), ("Input", inp), ("Gestures", None),
                 ("Logs", "03_lab/logs/v3")]
        cw, lw, row = (xr - x) / 2, 84 * z, 26 * z
        for n, (name, value) in enumerate(cells):
            cx, cy = x + cw * (n % 2), y + row * (n // 2) + row / 2
            self.section(p, cx, cy, name, z)
            vx = cx + lw
            if value is not None:
                p.text(vx, cy, value, T["numeral"], 13 * z, anchor="w")
                continue
            box = (vx - 10 * z, cy - row / 2 + 2, cx + cw - 32 * z,
                   cy + row / 2 - 2)
            if self.gestures:
                p.pill(*box, T["hover"] if self.hovered(box) else T["window"],
                       outline=T["numeral"], width=1.5)
                p.text(vx, cy, "ON  ·  turn off, then click", T["numeral"],
                       12 * z, anchor="w", bold=True)
            else:
                if self.hovered(box):
                    p.pill(*box, T["hover"])
                p.text(vx, cy, "4-finger  ·  off", T["numeral"], 13 * z,
                       anchor="w")
            self.hit(box, ("gestures", None), z)

    def hit(self, box, action, z):
        """Keep a click box of Home's form (only while Home is in front)."""
        if self.home_rec and z > 0.9 and not self.session:
            self.home_hits.append((box, action))

    def hovered(self, box):
        """The pointer is over box of Home's form (clickable right now)."""
        q = self.pointer
        return (self.home_rec and not self.session and q is not None
                and box[0] <= q[0] <= box[2] and box[1] <= q[1] <= box[3])

    def paint_segments(self, p, x, y, xr, h, z, items, chosen, kind):
        """A row of choices [(value, text)]; chosen is filled, the one under
        the pointer lit."""
        T = THEME
        avail, pad = xr - x, 12 * z
        size = int(round(11 * z))
        while True:  # each segment as wide as its (bold) text; smaller text
            # if the row is too short (a small window)
            ws = [self.text_w(t, size) + 2 * pad for _, t in items]
            if sum(ws) <= avail or size <= 8:
                break
            size -= 1
        extra = max(0.0, avail - sum(ws)) / len(items)
        p.pill(x, y, xr, y + h, T["track"], outline=T["window_edge"])
        bx = x
        for (val, text), w in zip(items, ws):
            w += extra
            box = (bx, y, bx + w, y + h)
            on = val == chosen
            if on or self.hovered(box):
                p.pill(bx + 3, y + 3, bx + w - 3, y + h - 3,
                       T["task_bg"] if on else T["hover"])
            p.text(bx + w / 2, y + h / 2, text,
                   T["task_fg"] if on else T["numeral"], size, bold=on)
            self.hit(box, (kind, val), z)
            bx += w

    def text_w(self, text, size):
        """Width in px of bold text at this point size (fonts cached)."""
        f = self.fonts.get(size)
        if f is None:
            f = self.fonts[size] = tkfont.Font(family=FONT, size=size,
                                               weight="bold")
        return f.measure(text)

    def paint_button(self, p, box, text, z, primary=False, enabled=True,
                     action=None):
        T = THEME
        x0, y0, x1, y1 = box
        hov = enabled and self.hovered(box)
        if primary and enabled:
            fill, ink, edge = (T["numeral"] if not hov else T["primary_hover"],
                               T["task_fg"], "")
        else:
            fill, ink, edge = (T["hover"] if hov else T["window"],
                               T["numeral"] if enabled else T["faint"],
                               T["window_edge"])
        p.pill(x0, y0, x1, y1, fill, outline=edge)
        p.text((x0 + x1) / 2, (y0 + y1) / 2, text, ink, 13 * z, bold=primary)
        if action:
            self.hit(box, action, z)

    @staticmethod
    def section(p, x, y, text, z):
        p.text(x, y, text.upper(), THEME["caption"], 10 * z, anchor="w",
               bold=True)

    def paint_setup(self, p, x, y, xr, z):
        """Participant id, session kind, order, module, practice, buttons."""
        T = THEME
        self.section(p, x, y, "Participant", z)
        y += 14 * z
        fh = 46 * z
        box = (x, y, xr, y + fh)
        p.rect(*box, T["track"] if self.typing else
               (T["hover"] if self.hovered(box) else T["track"]), r=12 * z,
               outline=T["numeral"] if self.typing else T["window_edge"],
               width=2 if self.typing else 1)
        caret = self.typing and time.time() % 1.0 < 0.55
        tx = x + 18 * z
        if self.pid:
            p.text(tx, y + fh / 2, self.pid, T["numeral"], 20 * z, anchor="w",
                   bold=True)
            cx = tx + self.text_w(self.pid, int(round(20 * z))) + 3 * z
        else:
            p.text(tx + 6 * z, y + fh / 2, "Student ID or EXT001", T["faint"],
                   15 * z, anchor="w")
            cx = tx
        if caret:  # a line of its own: the text never moves (2026-11-30)
            p.line(cx, y + fh / 2 - 11 * z, cx, y + fh / 2 + 11 * z, T["numeral"],
                   width=max(1, 2 * z))
        self.hit(box, ("id", None), z)
        y += fh + 16 * z
        if not self.pid:
            status = "Type the ID and press Return"
        elif not self.id_ok():
            status = "8 digits, or EXT and 3 digits"
        elif self.registered:
            status = (f"Registered {self.registered['role']}  ·  "
                      f"participant {self.number}")
        elif self.number_new:
            status = f"New  ·  becomes {self.session_kind} participant {self.number}"
        else:
            status = f"{self.session_kind.capitalize()} participant {self.number}"
        p.text(x, y, status, T["numeral"] if self.id_ok() else T["caption"],
               12 * z, anchor="w")
        y += 28 * z
        lw, h, gap = 78 * z, 30 * z, 39 * z
        short = {"linear": "Linear", "mission": "MC",
                 "slingshot": "Slingshot", "switcher": "⌥Tab"}
        rows = [
            ("Variant", [("v3", "v3"), ("v3.1", "v3.1")], self.home_variant,
             "variant", "Core + re-eval (MC · A · B · C)" if self.reeval()
             else "Core + windows (Experiment Day)"),
            ("Session", [(k, k.capitalize()) for k in SESSIONS],
             self.session_kind, "session", None),
            ("Order", [(None, f"Auto ({ORDERS.index(self.auto_order) + 1})")]
             + [(n, str(n)) for n in range(1, len(ORDERS) + 1)],
             self.order_pick, "order",
             self.order_short(short)),
        ]
        for name, items, chosen, kind, note in rows:
            p.text(x, y + h / 2, name, T["caption"], 12 * z, anchor="w")
            self.paint_segments(p, x + lw, y, xr, h, z, items, chosen, kind)
            if note:  # lines of their own under the switches, with air;
                lines = note.split("\n")  # a line too long gets smaller
                room = xr - (x + lw + 8 * z)
                for k, line in enumerate(lines):
                    size = 10 * z
                    while size > 7 * z and self.text_w(line, round(size)) > room:
                        size -= 0.5 * z
                    p.text(x + lw + 8 * z, y + h + (11 + 16 * k) * z, line,
                           T["faint"], size, anchor="w")
                y += h + (28 + 16 * (len(lines) - 1)) * z
            else:
                y += gap
        y += 8 * z
        bh = 44 * z
        mid = x + (xr - x) * 0.5
        ok = self.id_ok() and bool(self.plan)
        self.paint_button(p, (x, y, mid - 6 * z, y + bh), "Start tutorial", z,
                          enabled=ok, action=("tutorial", None))
        self.paint_button(p, (mid + 6 * z, y, xr, y + bh), "Start", z,
                          primary=True, enabled=ok, action=("start", None))
        y += bh + 12 * z
        self.paint_button(p, (x, y, xr, y + 36 * z), "Next participant",
                          z, action=("next", None))

    def paint_running(self, p, x, y, xr, z):
        """The running session, without any times."""
        T = THEME
        self.section(p, x, y, "Session running", z)
        y += 30 * z
        k = ORDERS.index(self.order) + 1
        done = self.session["idx"]
        p.text(x, y, self.participant, T["numeral"], 20 * z, anchor="w",
               bold=True)
        y += 34 * z
        order = self.order_short({t: TECH[t] for t in TECH})
        for text in (f"{self.session_kind.capitalize()} session",
                     f"Order {k}: {order}"):
            p.text(x, y, text, T["caption"], 12 * z, anchor="w", width=xr - x)
            y += 24 * z
        y += 14 * z
        p.text(x, y, f"{done} of {len(self.plan)} blocks done", T["numeral"],
               14 * z, anchor="w", bold=True)
        y += 16 * z
        bw = xr - x
        p.pill(x, y, xr, y + 6 * z, T["track"])
        if done:
            p.pill(x, y, x + bw * done / len(self.plan), y + 6 * z,
                   T["numeral"])

    def paint_keys(self, p, x, yb, xr, z):
        """Shortcut help at the bottom left: two rows of key caps."""
        T = THEME
        keys = [("Space", "Start"), ("Esc", "Stop · quit"), ("H", "Home"),
                ("M", "Technique"), ("T", "Tutorial"), ("D", "Debug")]
        cols, row_h = 2, 28 * z
        y = yb - row_h * 3 + row_h / 2
        self.section(p, x, y - 30 * z, "Shortcuts", z)
        cw = (xr - x) / cols
        for n, (key, desc) in enumerate(keys):
            kx, ky = x + cw * (n % cols), y + row_h * (n // cols)
            kw = max(26 * z, 9 * z * len(key) + 14 * z)
            p.rect(kx, ky - 10 * z, kx + kw, ky + 10 * z, T["keycap"],
                   r=6 * z, outline=T["window_edge"])
            p.text(kx + kw / 2, ky, key, T["numeral"], 10 * z)
            p.text(kx + kw + 8 * z, ky, desc, T["caption"], 11 * z, anchor="w")

    def paint_results(self, p, x, y, xr, z, bottom):
        """Results table: a row per group of the plan summing up its measured
        blocks. The fastest core technique of a finished core is highlighted."""
        T = THEME
        self.section(p, x, y, "Results", z)
        if not self.session:
            self.paint_picker(p, xr, y + 2 * z, z)
        y += 24 * z
        groups = self.groups()
        n_rows = max(1, len(groups))
        head_h, pad = 30 * z, 16 * z
        room = bottom - y - head_h - 64 * z  # rows end above the notes
        row_h = max(30 * z, min(56 * z, room / n_rows))
        big = row_h >= 44 * z
        y1 = y + head_h + row_h * n_rows
        p.rect(x, y, xr, y1, T["table_bg"], r=12 * z, outline=T["window_edge"])
        p.rect(x + 1, y + 1, xr - 1, y + head_h, T["table_head"], r=12 * z)
        p.rect(x + 1, y + head_h - 12 * z, xr - 1, y + head_h, T["table_head"])
        p.line(x, y + head_h, xr, y + head_h, T["window_edge"])
        heads = ["Moves", "Gest. / move", "Total", "Mean / move"]
        name_w = (xr - x) * 0.34
        cols = [x + name_w + (xr - x - name_w - pad) * (k + 1) / len(heads)
                for k in range(len(heads))]  # right edges
        p.text(x + pad, y + head_h / 2, "CONDITION", T["caption"], 10 * z,
               anchor="w", bold=True)
        for cx, head in zip(cols, heads):
            p.text(cx, y + head_h / 2, head.upper(), T["caption"], 10 * z,
                   anchor="e", bold=True)
        if not groups:
            p.text(x + pad, y + head_h + row_h / 2,
                   "Nothing to run: pick a module or another Run option",
                   T["caption"], 12 * z, anchor="w")
        tr, run = self.trial, self.session_run()
        steps, n_all = {}, {}
        for key, _ in groups:
            steps[key] = list(self.results.get(key, []))
            n_all[key] = sum(len(r["seq"]) for r in self.plan
                             if r["group"] == key and not r["practice"])
            if (tr and tr["run"]["group"] == key and not tr["run"]["practice"]
                    and not tr["done_at"]):
                steps[key] += tr["steps"]  # the running block, live
        means = {k: sum(t for t, _ in s) / len(s) for k, s in steps.items() if s}
        core = [k for k, _ in groups if k.startswith("core:")]
        hide = bool(self.session)  # no times while the participant is at it
        best = (min(core, key=means.get) if core and not hide and all(
            len(steps[k]) == n_all[k] for k in core) else None)
        ry = y + head_h
        f1, f2 = (14, 16) if big else (12, 13)
        for n, (key, name) in enumerate(groups):
            cy, s = ry + row_h / 2, steps[key]
            if n:
                p.line(x + pad, ry, xr - pad, ry, T["window_edge"])
            if run and run["group"] == key:
                status = run_label(run)
            elif s and len(s) == n_all[key]:
                status = "done"
            elif s:
                status = "stopped"
            else:
                status = "waiting"
            on = bool(s) or (run and run["group"] == key)
            dy = row_h * 0.17
            p.text(x + pad, cy - dy, name, T["numeral"] if on else T["caption"],
                   f1 * z, anchor="w", bold=True)
            p.text(x + pad, cy + dy + 2 * z, status, T["caption"],
                   (10 if big else 9) * z, anchor="w")
            p.text(cols[0], cy, f"{len(s)} / {n_all[key]}",
                   T["numeral"] if s else T["caption"], f1 * z, anchor="e")
            if not s or hide:
                for cx in cols[1:]:
                    p.text(cx, cy, "–", T["caption"], f1 * z, anchor="e")
            else:
                p.text(cols[1], cy, f"{sum(a for _, a in s) / len(s):.1f}",
                       T["numeral"], f1 * z, anchor="e")
                p.text(cols[2], cy, f"{sum(t for t, _ in s):.1f} s",
                       T["numeral"], f1 * z, anchor="e")
                tx = cols[3]
                if key == best:
                    w, hh = 80 * z, min(15 * z, row_h * 0.42)
                    p.pill(tx - w + 8 * z, cy - hh, tx + 8 * z, cy + hh,
                           T["task_bg"])
                    p.text(tx - w / 2 + 8 * z, cy, f"{means[key]:.2f} s",
                           T["task_fg"], f2 * z, bold=True)
                else:
                    p.text(tx, cy, f"{means[key]:.2f} s", T["numeral"], f2 * z,
                           anchor="e", bold=True)
            ry += row_h
        if self.session:
            hint = "Running  ·  times are shown when the session ends"
        elif self.saved and os.path.exists(self.saved):
            hint = "Saved  logs/v3/main/" + os.path.basename(self.saved)
        elif not self.id_ok():
            hint = "Enter the participant ID to start"
        elif self.gestures:
            hint = "Turn off the 4-finger system gestures first (top right)"
        else:
            hint = "Press Space or Start"
        p.text(x, y1 + 22 * z, hint, T["numeral"] if not self.session
               else T["caption"], 12 * z, anchor="w")
        second = "Re-eval" if self.reeval() else "Windows"
        part = {"all": f"Core + {second.lower()}", "core": "Core",
                "part2": second}[self.kind]
        what = f"{part}  ·  {TECH[self.only]} only" if self.only else part
        moves = sum(len(r["seq"]) for r in self.plan)
        kind = "tutorials" if self.tutorial else "blocks"
        p.text(x, y1 + 44 * z, f"{what}  ·  {len(self.plan)} {kind}, {moves} "
               f"moves  ·  Tutorial first (T)", T["caption"], 11 * z,
               anchor="w")

    def paint_picker(self, p, xr, y, z):
        """One technique only (keys 1-4, again = all), right-aligned at xr;
        the form's Run row picks core / windows (keys 0, 5, 6)."""
        T = THEME
        short = {"linear": "Lin", "mission": "MC", "slingshot": "Sling",
                 "switcher": "⌥Tab"}
        items = [(t, f"{n + 1} {short[t]}") for n, (t, _, _) in enumerate(TECHS)]
        keys = {t: n + 1 for n, (t, _, _) in enumerate(TECHS)}
        w, h = 58 * z, 26 * z
        x = xr - w * len(items)
        p.pill(x, y - h / 2, xr, y + h / 2, T["track"],
               outline=T["window_edge"])
        for key, text in items:
            box = (x, y - h / 2, x + w, y + h / 2)
            on = key == self.only
            if on or self.hovered(box):
                p.pill(x + 3, y - h / 2 + 3, x + w - 3, y + h / 2 - 3,
                       T["task_bg"] if on else T["hover"])
            p.text(x + w / 2, y, text, T["task_fg"] if on else T["caption"],
                   10 * z, bold=on)
            self.hit(box, ("pick", keys[key]), z)
            x += w

    def draw_countdown(self, p, g, now):
        """Card before each block: the technique large, the block, the
        count. A condition's first block also plays its gesture on a small
        trackpad (or the keys) in the card (2026-11-30)."""
        left = self.countdown(now)
        if left is None:
            return
        T, run = THEME, self.session_run()
        n = max(1, math.ceil(left))
        rd = self.ready_demo
        extra = 190 if rd else 0
        cx, cy, r = g.W / 2, g.H / 2, 46
        top = cy - 112 - extra / 2
        p.rect(cx - 190, top, cx + 190, top + 224 + extra, T["window"],
               r=24, outline=T["window_edge"])
        p.text(cx, top + 30, run_label(run), T["caption"], 12)
        p.text(cx, top + 58, run_name(run), T["numeral"], 22, bold=True)
        if rd:
            self.draw_ready_demo(p, g, now, rd, cx, top + 88)
        oy = top + 150 + extra
        self.cv.create_oval(cx - r, oy - r, cx + r, oy + r,
                            outline=T["window_edge"], width=4)
        whole = self.session.get("count_len", COUNTDOWN)
        self.cv.create_arc(cx - r, oy - r, cx + r, oy + r, start=90,
                           extent=359.9 * (left / whole), style="arc",
                           outline=T["numeral"], width=4)
        p.text(cx, oy, str(n), T["numeral"], 40, bold=True)

    def draw_ready_demo(self, p, g, now, rd, cx, y0):
        """The small gesture demo on a Ready card: a trackpad with fingers
        (a short trail), or the two keys for Option+Tab."""
        T, run = THEME, self.session_run()
        pw, ph = 250.0, 160.0
        x0 = cx - pw / 2
        if now - rd["t0"] > rd["span"]:  # again (Slingshot: the other side)
            rd["t0"] = now
            if rd["mirror"]:
                rd["flip"] = not rd["flip"]
            keys = ([(t_, None if pv is None else (-pv[0], pv[1])) for t_, pv in rd["keys"]]
                    if rd["flip"] else rd["keys"])
            rd["pad"].play(keys, now)
            rd["trail"].clear()
        t = now - rd["t0"]
        if run["tech"] == "switcher":
            keys = set()
            for et, name, arg in rd["events"]:
                if et <= t:
                    if name == "opt":
                        keys = keys | {"opt"} if arg else keys - {"opt"}
            tab = any(name == "tab" and 0 <= t - et < 0.22 for et, name, _ in rd["events"])
            left = any(name == "arrow" and arg < 0 and 0 <= t - et < 0.22
                       for et, name, arg in rd["events"])
            right = any(name == "arrow" and arg > 0 and 0 <= t - et < 0.22
                        for et, name, arg in rd["events"])
            for kx, kw, label, on in ((x0 - 25, 100, "⌥ option", "opt" in keys),
                                      (x0 + 83, 60, "tab", tab),
                                      (x0 + 151, 52, "←", left),
                                      (x0 + 211, 52, "→", right)):
                ky = y0 + ph / 2 - 34
                p.rect(kx, ky, kx + kw, ky + 68, T["numeral"] if on else T["keycap"],
                       r=10, outline=T["window_edge"])
                p.text(kx + kw / 2, ky + 34, label, T["window"] if on else T["numeral"],
                       15, bold=on)
            return
        p.rrect(x0, y0, x0 + pw, y0 + ph, 18, fill=T["window"], outline=T["numeral"],
                width=2)
        fingers = [f for f in rd["pad"].snapshot() if f[3] in TOUCHING_STATES]
        pts = [(x0 + 8 + f[1] * (pw - 16), y0 + 8 + (1 - f[2]) * (ph - 16)) for f in fingers]
        rd["trail"].append(pts)
        trail = list(rd["trail"])
        for k, old in enumerate(trail[:-1]):
            fade = (k + 1) / len(trail)
            for x, y in old:
                p.oval(x, y, 3 + 4 * fade, mix(T["window"], T["numeral"], 0.25 * fade))
        for x, y in pts:
            p.oval(x, y, 8, T["numeral"])

    def draw_tutorial(self, p, g, now, fingers):
        """Tutorial (2026-11-30, third layout - kept simple and steady):
        the title on its own, large, at the top left ("Slingshot – Desktop
        Selection", Korean under it, no box); one card of a fixed size for
        what to do now - at the top centre, under the instruction pill
        (Mission Control: at the bottom, its strip opens at the top). In
        it: watching - the current line (Korean, English under it), one at a
        time, then "now try it"; trying - a blinking pointer to the
        instruction and the hint; done - a check mark."""
        T, run = THEME, self.session_run()
        if run is None:
            return
        if self.session.get("tut") == "intro":
            self.draw_intro(p, g, now, fingers)
            return
        if self.session.get("tut") == "concept":
            self.draw_concept(p, g, now)
            return
        tx = tutor_text(run)
        # the card: fixed size, its lines centred in it (each line made
        # smaller if it would not fit)
        cw, ch = min(680.0, g.W - 80), 112.0
        x0 = g.W / 2 - cw / 2
        if run["tech"] == "mission":
            y0 = g.H - 52 - ch
        else:
            y0 = 14 + T["task_h"] + 26 if self.trial else 62
            if self.session.get("tut") == "watch":
                y0 += 34  # under the title, inside the demo's frame
        p.rrect(x0, y0, x0 + cw, y0 + ch, 20, fill=T["window"],
                outline=T["window_edge"], width=1)
        check = None
        if self.session.get("tut") == "watch":
            d = self.demo or {}
            n = len(tx["ko"])  # the line of the part of the play now
            k = min(n - 1, d.get("line", 0))
            lines = [(tx["ko"][k], T["numeral"], 18, True),
                     (tx["en"][k], T["caption"], 18, False)]  # same size (user)
            go_t = d.get("ready_t")
            if d.get("plays", 0) >= 1 and go_t is None:
                d["ready_t"] = go_t = now
        else:
            tr = self.trial
            done = tr and tr["done_at"]
            if done:
                lines = [(TUTOR_DONE[0], T["numeral"], 18, True),
                         (TUTOR_DONE[1], T["caption"], 18, False)]
                check = (now - tr["done_at"]) / 0.6
            else:
                blink = mix(T["numeral"], T["caption"], 0.5 + 0.5 * math.sin(now * 5))
                lines = [(TUTOR_TRY[0], blink, 16, True),
                         (tx["hint"][0], T["numeral"], 15, False),
                         (tx["hint"][1], T["caption"], 15, False)]
        inner = cw - 48 - (40 if check is not None else 0)
        fitted = []
        for text, color, size, bold in lines:  # shrink a line that is too long
            while size > 10 and self.text_w(text, size) > inner:
                size -= 1
            fitted.append((text, color, size, bold))
        total = sum(sz * 1.45 for _, _, sz, _ in fitted)
        y = y0 + (ch - total) / 2
        tx_x = g.W / 2 + (20 if check is not None else 0)
        for text, color, size, bold in fitted:
            p.text(tx_x, y + size * 0.72, text, color, size, bold=bold)
            y += size * 1.45
        if check is not None:
            self.draw_check(x0 + 44, y0 + ch / 2, 16, check, T["numeral"], width=3)
        self.draw_tutor_status(p, g, now, run, y0, ch)
        if self.session.get("tut") == "try":  # their own fingers, small
            self.draw_pad_panel(p, g, now, run, fingers)
        c = self.demo.get("cursor") if self.demo else None
        if c:  # the demo's pointer
            q = ease_out(min(1.0, (now - c["t0"]) / c["dur"]))
            x = c["from"][0] + (c["to"][0] - c["from"][0]) * q
            y = c["from"][1] + (c["to"][1] - c["from"][1]) * q
            clicked = now - self.demo.get("click_t", -9) < 0.25
            self.cv.create_polygon(x, y, x, y + 20, x + 5, y + 15, x + 13, y + 15,
                                   fill=T["numeral"], outline=T["window"], width=1.5)
            if clicked:
                self.cv.create_oval(x - 14, y - 14, x + 14, y + 14,
                                    outline=T["numeral"], width=2)

    def draw_tutor_status(self, p, g, now, run, y0, ch):
        """One pill, just off the card (below it; above it at the bottom for
        Mission Control), saying which phase it is (2026-12-01 night):
        watching - light, a play mark, "just watch"; after one play - dark
        and glowing, "now try it"; their turn - dark, a live dot, "your
        turn"."""
        T = THEME
        tut = self.session.get("tut")
        if tut not in ("watch", "try") or (tut == "try" and self.trial
                                           and self.trial["done_at"]):
            return
        go_t = (self.demo or {}).get("ready_t") if tut == "watch" else None
        if tut == "try":
            ko, en = TUTOR_YOURS
        elif go_t:
            ko, en = TUTOR_GO
        else:
            ko, en = TUTOR_WATCH
        text = f"{ko}  ·  {en}"
        pw_ = self.text_w(text, 15) + 72
        q = min(1.0, (now - go_t) / 0.35) if go_t else 1.0
        ph_ = 40 * (0.6 + 0.4 * ease_out(q))
        py = (y0 - 14 - ph_) if run["tech"] == "mission" else (y0 + ch + 10)
        x0, x1 = g.W / 2 - pw_ / 2, g.W / 2 + pw_ / 2
        cy = py + ph_ / 2
        if go_t:  # their move now: glowing rings, as the instruction pill
            back = Painter(self.cv, self.dim).c(THEME["wall_top"])
            for k in sorted(range(2), key=lambda k: -((now * 0.8 + k * 0.5) % 1.0)):
                qq = (now * 0.8 + k * 0.5) % 1.0
                grow = 3 + 12 * ease_out(qq)
                p.pill(x0 - grow, py - grow, x1 + grow, py + ph_ + grow, "",
                       outline=mix(T["task_bg"], back, 0.35 + 0.65 * qq), width=2)
        if tut == "watch" and not go_t:
            p.pill(x0, py, x1, py + ph_, T["window"], outline=T["window_edge"], width=1)
            ink = T["caption"]
            cx = x0 + 26  # a play mark
            self.cv.create_polygon(cx - 5, cy - 7, cx - 5, cy + 7, cx + 7, cy,
                                   fill=ink, outline="")
        else:
            p.pill(x0, py, x1, py + ph_, T["task_bg"])
            ink = T["task_fg"]
            if tut == "try":  # a live dot
                r = 4.5 + 1.5 * (0.5 + 0.5 * math.sin(now * 4))
                cx = x0 + 26
                self.cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=ink,
                                    outline="")
        if q > 0.5:
            p.text(g.W / 2 + 10, cy, text, ink, 15, bold=True)

    def draw_demo_frame(self, p, g, now):
        """While the demo plays, the screen looks like a video being shown
        (2026-12-01 night): a thick dark frame round it and a play bar along
        its bottom edge with the play's progress. Drawn under the dock and
        the cards."""
        T = THEME
        w = 30
        ink = T["task_bg"]
        self.cv.create_rectangle(w / 2, w / 2, g.W - w / 2, g.H - w / 2,
                                 outline=ink, width=w)
        d = self.demo or {}
        if not d.get("t0"):
            return
        span = d.get("end", 1.0) + DEMO_PAUSE
        q = max(0.0, min(1.0, (now - d["t0"]) / span))
        # along the top edge (at the bottom it ran under the dock's dots)
        x0, x1, y = w + 30, g.W - w - 10, w / 2
        tri = w + 6  # a play mark at the left of the bar
        self.cv.create_polygon(tri, y - 6, tri, y + 6, tri + 10, y,
                               fill=T["task_fg"], outline="")
        track = mix(T["task_fg"], ink, 0.7)
        self.cv.create_line(x0, y, x1, y, fill=track, width=4, capstyle="round")
        self.cv.create_line(x0, y, x0 + (x1 - x0) * q, y, fill=T["task_fg"],
                            width=4, capstyle="round")

    def draw_tutor_title(self, p, g, run):
        """The tutorial's title, large at the top left: "Slingshot – Desktop
        Selection", Korean under it. Drawn before Mission Control's strip,
        which covers it while open (2026-11-30: they clashed)."""
        T = THEME
        tx = tutor_text(run)
        what = ("Window Selection" if run["module"] in ("D", "R")
                else "Desktop Selection")
        dx, dy = (28, 22) if self.session.get("tut") == "watch" else (0, 0)
        p.text(32 + dx, 36 + dy, f"{run_name(run)} – {what}", T["numeral"], 23,
               anchor="w", bold=True)  # (inside the demo's frame)
        p.text(33 + dx, 66 + dy, tx["title"][0], T["caption"], 14, anchor="w")

    def draw_concept(self, p, g, now):
        """After the four fingers (2026-11-30): what desktops and windows
        are. Desktops slide in side by side, windows pop into them, then
        desktop 2 and its window 2 light up under the instruction they
        stand for; the lines come one after another."""
        T = THEME
        t = now - self.session["concept_t0"]
        cw, chh = min(920.0, g.W - 80), 470.0
        x0, y0 = g.W / 2 - cw / 2, g.H / 2 - chh / 2
        p.rrect(x0, y0, x0 + cw, y0 + chh, 24, fill=T["window"], outline=T["window_edge"])
        step = CONCEPT_TIME / len(TUTOR_CONCEPT)
        now_line = min(len(TUTOR_CONCEPT) - 1, int(t / step))
        # the line now, Korean and English alike in size; the one before it
        # stays above, smaller and fainter
        y = y0 + 44
        if now_line > 0:
            ko, en, _ = TUTOR_CONCEPT[now_line - 1]
            p.text(g.W / 2, y, ko, T["faint"], 13)
            p.text(g.W / 2, y + 20, en, T["faint"], 13)
        y += 62
        ko, en, _ = TUTOR_CONCEPT[now_line]
        for text, yy, color, bold in ((ko, y, T["numeral"], True),
                                      (en, y + 28, T["caption"], False)):
            size = 18
            while size > 11 and self.text_w(text, size) > cw - 56:
                size -= 1
            p.text(g.W / 2, yy, text, color, size, bold=bold)
        counts = [1, 2, 0, 3, 1]
        n = len(counts)
        dw, dh, gap = min(140.0, (cw - 80) / n - 18), 88.0, 18.0
        row_w = n * dw + (n - 1) * gap
        dx0, dy0 = g.W / 2 - row_w / 2, y0 + chh - 150
        hi = TUTOR_CONCEPT[now_line][2]  # (desktop, window) to light up
        if hi:  # the instruction it stands for, as the experiment shows it
            text = f"Go to Desktop {hi[0]} – Window {hi[1]}"
            pw = self.text_w(text, 15) + 44
            p.pill(g.W / 2 - pw / 2, dy0 - 52, g.W / 2 + pw / 2, dy0 - 18, T["task_bg"])
            p.text(g.W / 2, dy0 - 35, text, T["task_fg"], 15, bold=True)
        wi = 0
        for k, c in enumerate(counts):
            a = smoothstep(max(0.0, min(1.0, (t - 0.4 - 0.22 * k) / 0.45)))
            if a <= 0:
                continue
            x = dx0 + k * (dw + gap)
            yy = dy0 + 24 * (1 - a)
            focus = bool(hi) and k == hi[0] - 1
            p.rrect(x, yy, x + dw, yy + dh, 10,
                    fill=mix(T["window"], T["wall_top"], a),
                    outline=T["numeral"] if focus else mix(T["window"], T["window_edge"], a),
                    width=3 if focus else 1)
            p.text(x + dw / 2, yy + dh + 16, f"Desktop {k + 1}",
                   T["numeral"] if focus else mix(T["window"], T["caption"], a), 12,
                   bold=focus)
            for j, (fx0, fy0, fx1, fy1) in enumerate(win_frames(c) if c else []):
                b = smoothstep(max(0.0, min(1.0, (t - step - 0.1 - 0.16 * wi - 0.04 * j) / 0.3)))
                wi += 1 if j == c - 1 else 0
                if b <= 0:
                    continue
                cx_, cy_ = x + (fx0 + fx1) / 2 * dw, yy + (fy0 + fy1) / 2 * dh
                hw, hh = (fx1 - fx0) * dw / 2 * b, (fy1 - fy0) * dh / 2 * b
                win_on = focus and j == hi[1] - 1
                p.rrect(cx_ - hw, cy_ - hh, cx_ + hw, cy_ + hh, 4,
                        fill=T["numeral"] if win_on else T["window"],
                        outline=T["window_edge"], width=1)
                if b > 0.8 and focus:
                    p.text(cx_, cy_, str(j + 1), T["window"] if win_on else T["numeral"],
                           11, bold=win_on)

    def draw_intro(self, p, g, now, fingers):
        """The tutorial's first step: a large trackpad in the middle with
        the fingers on it and four dots that fill as they land; when all
        rest there for INTRO_HOLD, a check mark draws itself."""
        T, s = THEME, self.session
        ok = s.get("ok_at")
        pw, ph = 380.0, 240.0
        # the card is as wide as its longest line needs (2026-11-30: the
        # English ran past its edges)
        texts = TUTOR_INTRO + TUTOR_INTRO_OK + TUTOR_SPREAD
        cw = min(g.W - 60, max(pw + 80, max(self.text_w(t, 18) for t in texts) + 64))
        chh = ph + 190
        x0, y0 = g.W / 2 - cw / 2, g.H / 2 - chh / 2
        p.rect(x0, y0, x0 + cw, y0 + chh, T["window"], r=24, outline=T["window_edge"])
        text = TUTOR_INTRO_OK if ok else TUTOR_SPREAD if s.get("tight") else TUTOR_INTRO
        p.text(g.W / 2, y0 + 38, text[0], T["numeral"], 18, bold=True)
        p.text(g.W / 2, y0 + 66, text[1], T["caption"], 18)
        bx, by = g.W / 2 - pw / 2, y0 + 96
        p.rrect(bx, by, bx + pw, by + ph, 22, fill=T["window"], outline=T["numeral"],
                width=2)
        for f in fingers:
            p.oval(bx + 10 + f[1] * (pw - 20), by + 10 + (1 - f[2]) * (ph - 20), 13,
                   T["numeral"])
        need = 4 if self.input_name != "mouse" else 1
        got = min(need, len(fingers)) if not ok else need
        for i in range(need):  # one dot per finger, filled as it lands
            xx = g.W / 2 + (i - (need - 1) / 2) * 22
            yy = by + ph + 34
            if i < got:
                p.oval(xx, yy, 6, T["numeral"])
            else:
                self.cv.create_oval(xx - 6, yy - 6, xx + 6, yy + 6,
                                    outline=T["window_edge"], width=1.5)
        if ok:
            self.draw_check(g.W / 2, by + ph / 2, 34, (now - ok) / 0.7,
                            T["numeral"], width=4)
        elif s.get("since"):  # holding: a ring fills around the middle
            q = min(1.0, (now - s["since"]) / INTRO_HOLD)
            r = 34
            self.cv.create_oval(g.W / 2 - r, by + ph / 2 - r, g.W / 2 + r,
                                by + ph / 2 + r, outline=T["track"], width=4)
            self.cv.create_arc(g.W / 2 - r, by + ph / 2 - r, g.W / 2 + r,
                               by + ph / 2 + r, start=90, extent=-359.9 * q,
                               style="arc", outline=T["numeral"], width=4)

    def wrap(self, text, size, width, bold=False):
        """Lines of text that fit `width` px (split at spaces)."""
        out, line = [], ""
        for word in text.split(" "):
            test = f"{line} {word}".strip()
            if line and self.text_w(test, size) > width:
                out.append(line)
                line = word
            else:
                line = test
        return out + ([line] if line else [])

    def draw_ghost_pad(self, g, now, fingers):
        """Tutorial (2026-11-30): the trackpad with the fingers on it, large
        and faint in the middle of the screen behind the menu (Tk has no
        alpha: its colours are mixed into the dimmed desktop) - where the
        eyes already are. Option+Tab: the two keys instead."""
        T, run = THEME, self.session_run()
        back = Painter(self.cv, self.dim).c(THEME["wall_top"])
        # shown while the demo's fingers are down (or its keys held), faded
        # out FADE s after: it never hides what the demo then shows, e.g.
        # Mission Control's windows being clicked (2026-11-30)
        busy = (bool(fingers) or bool(self.demo_keys)
                or now - max(self.tab_t, self.arrow_t) < 0.3)
        if busy:
            self.ghost_t = now
        vis = 1.0 if busy else max(0.0, 1.0 - (now - getattr(self, "ghost_t", -9)) / 0.5)
        if vis <= 0.02:
            self.pad_trail.clear()
            return
        ink = mix(back, mix(back, T["numeral"], 0.38), vis)
        soft = mix(back, mix(back, T["window"], 0.45), vis)
        cx, cy = g.W / 2, g.H * 0.6
        if run["tech"] == "switcher":
            cy = g.H * 0.78  # below the Option+Tab panel (it opens mid-screen)
            opt = "opt" in self.demo_keys or (not self.demo and self.opt_key)
            tab = now - self.tab_t < 0.22
            arrow = now - self.arrow_t < 0.22
            for kx, kw, label, on in ((cx - 260, 170, "⌥ option", opt),
                                      (cx - 70, 120, "tab", tab),
                                      (cx + 70, 90, "←", arrow and self.arrow_dir < 0),
                                      (cx + 170, 90, "→", arrow and self.arrow_dir > 0)):
                ky = cy - 50
                self.cv.create_rectangle(kx, ky, kx + kw, ky + 100,
                                         fill=ink if on else soft, outline=ink, width=2)
                self.cv.create_text(kx + kw / 2, ky + 50, text=label,
                                    fill=soft if on else ink, font=(FONT, 22, "bold"))
            return
        pw, ph = min(520.0, g.W * 0.42), min(330.0, g.H * 0.42)
        x0, y0 = cx - pw / 2, cy - ph / 2
        # a see-through look (no alpha in Tk): a light tint of what is
        # behind, a soft edge, the fingers darker
        Painter(self.cv).rrect(x0, y0, x0 + pw, y0 + ph, 28,
                               fill=mix(back, T["window"], 0.38 * vis),
                               outline=mix(back, T["numeral"], 0.28 * vis), width=2.5)
        pts = [(x0 + 14 + f[1] * (pw - 28), y0 + 14 + (1 - f[2]) * (ph - 28))
               for f in fingers]
        self.pad_trail.append(pts)
        trail = list(self.pad_trail)
        for k, old in enumerate(trail[:-1]):  # a fading trail
            fade = (k + 1) / len(trail)
            for x, y in old:
                r_ = 5 + 9 * fade
                self.cv.create_oval(x - r_, y - r_, x + r_, y + r_, outline="",
                                    fill=mix(soft, ink, 0.45 * fade))
        for x, y in pts:
            self.cv.create_oval(x - 16, y - 16, x + 16, y + 16, outline="", fill=ink)

    def draw_pad_panel(self, p, g, now, run, fingers):
        """The trackpad with the fingers on it (a trail behind them), or
        for Option+Tab the two keys; the demo's caption under it."""
        T = THEME
        pw, ph = 220, 138
        say = self.demo.get("say") if self.demo else None
        extra = 44 if say else 0
        x0, y1 = 24, g.H - 52
        y0 = y1 - ph - 28 - extra
        cw = pw + 28
        if say:  # room for the caption
            cw = max(cw, self.text_w(say[0], 13) + 34, self.text_w(say[1], 11) + 34)
        p.rect(x0, y0, x0 + cw, y1, T["window"], r=18, outline=T["window_edge"])
        bx, by = x0 + 14, y0 + 14
        if run["tech"] == "switcher":  # the keys instead of the trackpad
            opt = "opt" in self.demo_keys or (not self.demo and self.opt_key)
            tab = now - self.tab_t < 0.22
            for kx, kw, label, on in ((bx + 8, 96, "⌥ option", opt),
                                      (bx + 116, 86, "tab", tab)):
                ky = by + ph / 2 - 32
                p.rect(kx, ky, kx + kw, ky + 64,
                       T["numeral"] if on else T["keycap"], r=10,
                       outline=T["window_edge"])
                p.text(kx + kw / 2, ky + 32, label,
                       T["window"] if on else T["numeral"], 15, bold=on)
        else:
            p.rrect(bx, by, bx + pw, by + ph, 16, fill=T["window"],
                    outline=T["numeral"], width=2)
            pts = [(bx + 8 + f[1] * (pw - 16), by + 8 + (1 - f[2]) * (ph - 16))
                   for f in fingers]
            self.pad_trail.append(pts)
            trail = list(self.pad_trail)
            for k, old in enumerate(trail[:-1]):  # fading trail
                fade = (k + 1) / len(trail)
                for x, y in old:
                    r_ = 3 + 4 * fade
                    p.oval(x, y, r_, mix(T["window"], T["numeral"], 0.25 * fade))
            for x, y in pts:
                p.oval(x, y, 8, T["numeral"])
        if say:
            p.text(x0 + 14, y1 - 34, say[0], T["numeral"], 13, anchor="w", bold=True)
            p.text(x0 + 14, y1 - 16, say[1], T["caption"], 11, anchor="w")

    def draw_check(self, cx, cy, r, t, color, width=2.5):
        """A check mark drawing itself (t 0..1): the circle goes round, then
        the tick is drawn, with a small pop (2026-11-30: done moments)."""
        if t <= 0:
            return
        r *= 1 + 0.12 * math.sin(math.pi * min(1.0, t * 1.4))
        cv = self.cv
        u = min(1.0, t / 0.45)
        cv.create_arc(cx - r, cy - r, cx + r, cy + r, start=90,
                      extent=-359.9 * ease_out(u), style="arc", outline=color,
                      width=width)
        v = max(0.0, min(1.0, (t - 0.4) / 0.5))
        if v <= 0:
            return
        # tick inside the circle, its box centred on the circle's centre
        pts = [(cx - 0.36 * r, cy + 0.02 * r), (cx - 0.1 * r, cy + 0.27 * r),
               (cx + 0.36 * r, cy - 0.23 * r)]
        lens = [math.dist(pts[0], pts[1]), math.dist(pts[1], pts[2])]
        left = ease_out(v) * sum(lens)
        line = [pts[0]]
        for (p0, p1), L_ in zip(zip(pts, pts[1:]), lens):
            if left <= 0:
                break
            q = min(1.0, left / L_)
            line.append((p0[0] + (p1[0] - p0[0]) * q, p0[1] + (p1[1] - p0[1]) * q))
            left -= L_
        if len(line) > 1:
            cv.create_line(*[c for pt in line for c in pt], fill=color,
                           width=width + 0.5, capstyle="round", joinstyle="round")

    def draw_task(self, p, g, now, mc):
        """Instruction of a running block: one short line in a pill, e.g.
        "Go to Desktop 1 – Window 3"; under it the progress with no words
        (2026-11-30): this block's moves as dots (done filled, the current
        one ringed). Done: a check mark draws itself in the pill."""
        tr = self.trial
        if not tr:
            return
        T = THEME
        size = T["task_size"]
        done_at = tr["done_at"]
        main = "Done" if done_at else f"Go to {item_title(self.seq[tr['step']])}"
        y = 14 + g.H * T["mc_bar_h"] * mc
        icon = 28 if done_at else 0
        w, h = self.text_w(main, size) + 2 * T["task_pad"] + icon, T["task_h"]
        run = tr["run"]
        since = now - tr.get("t_start", now)
        if not done_at and (run.get("tutorial") or since < PULSE_TIME):
            # a soft glow pulsing out of the pill: here is what to do
            # (the whole tutorial try, the first PULSE_TIME s of a block)
            back = Painter(self.cv, self.dim).c(THEME["wall_top"])
            for k in sorted(range(2), key=lambda k: -((now * 0.8 + k * 0.5) % 1.0)):
                q = ((now * 0.8 + k * 0.5) % 1.0)  # the bigger halo first
                grow = 3 + 14 * ease_out(q)
                col = mix(T["task_bg"], back, 0.35 + 0.65 * q)
                p.pill(g.W / 2 - w / 2 - grow, y - grow, g.W / 2 + w / 2 + grow,
                       y + h + grow, "", outline=col, width=2)
        p.pill(g.W / 2 - w / 2, y, g.W / 2 + w / 2, y + h, T["task_bg"])
        p.text(g.W / 2 + icon / 2, y + h / 2, main, T["task_fg"], size, bold=True)
        if done_at:
            self.draw_check(round(g.W / 2 - w / 2 + T["task_pad"] + 8),
                            round(y + h / 2), 10, (now - done_at) / 0.6,
                            T["task_fg"], width=2)
        by = y + h + 10
        n, step = len(self.seq), min(tr["step"], len(self.seq))
        r, gap = 2.6, 10
        mx0 = g.W / 2 - (n - 1) * gap / 2
        for k in range(n):  # this block's moves: done filled, current ringed
            mx, my = mx0 + k * gap, by + 2
            if k < step:
                p.oval(mx, my, r, T["task_bg"])
            else:
                self.cv.create_oval(mx - r, my - r, mx + r, my + r,
                                    outline=T["task_bg"] if k == step else T["faint"],
                                    width=1.5 if k == step else 1)

    def draw_spaces_bar(self, p, g, now, mc):
        """Mission Control's strip of desktop thumbnails (the linear order),
        sliding in from the top. Remembers where each one is for clicks."""
        T = THEME
        bh = g.H * T["mc_bar_h"]
        top = -bh * (1 - mc)
        p.rect(0, top, g.W, top + bh, T["mc_bar"])
        gap = 14
        tw = min((g.W * 0.92 - (N_ALL - 1) * gap) / N_ALL,
                 (bh - 46) * g.W / g.H)
        th = tw * g.H / g.W
        x0, y0 = (g.W - N_ALL * tw - (N_ALL - 1) * gap) / 2, top + 16
        front = self.front_desktop(g, now)
        px, py = self.pointer if self.pointer and mc == 1.0 else (-1, -1)
        for i in ROW:
            x1, y1 = x0 + tw, y0 + th
            hover = x0 <= px <= x1 and y0 <= py <= y1 + 20
            if i == front or hover:
                p.rect(x0 - 4, y0 - 4, x1 + 4, y1 + 4, "", r=6, width=2,
                       outline=T["mc_current"] if i == front else T["mc_hover"])
            self.paint_desktop(p, g, i, x0, y0, tw, th)
            p.text((x0 + x1) / 2, y1 + 14, "" if self.clean_view() else title(i),
                   T["numeral"] if i == front or hover else T["caption"], 11)
            self.mc_hits.append((x0, y0, x1, y1 + 20, "desk", i))
            x0 = x1 + gap

    def draw_dock(self, p, g, now):
        """Position strip: the desktops in the linear order, the one in front
        filled. Outside a session the technique is named at the left."""
        T = THEME
        size, gap = T["dock_tile_size"], 8
        y0 = g.H - 16 - size
        front = self.front_desktop(g, now)
        # Home leaving (2026-11-30): its dot rises and fades, the others
        # close the gap, HOME_LEAVE_TIME s
        q = 1.0
        if HOME_DROP_T is not None and HOME not in ROW and HOME in FULL_ROW:
            q = min(1.0, (now - HOME_DROP_T) / HOME_LEAVE_TIME)
        if q < 1.0:
            e = smoothstep(q)
            old = FULL_ROW
            w_old = len(old) * size + (len(old) - 1) * gap
            w_new = N_ALL * size + (N_ALL - 1) * gap
            xo, xn = (g.W - w_old) / 2, (g.W - w_new) / 2
            hk = old.index(HOME)
            hx = xo + hk * (size + gap)
            back = Painter(self.cv, self.dim).c(THEME["wall_top"])
            tile = mix(T["dock_tile"], back, e)
            p.oval(hx + size / 2, y0 + size / 2 - 14 * e, size / 2 * (1 - 0.3 * e), tile)
            p.house(hx + size / 2, y0 + size / 2 - 14 * e, size * 0.42 * (1 - 0.3 * e),
                    mix(T["dock_tile_text"], back, e), tile)
        else:
            xo = xn = (g.W - (N_ALL * size + (N_ALL - 1) * gap)) / 2
        for k, i in enumerate(ROW):
            if q < 1.0:
                ko = FULL_ROW.index(i)
                x = (xo + ko * (size + gap)) + ((xn + k * (size + gap))
                                                - (xo + ko * (size + gap))) * smoothstep(q)
            else:
                x = xn + k * (size + gap)
            on = i == front
            tile = T["dock_tile_on"] if on else T["dock_tile"]
            ink = T["dock_tile_on_text"] if on else T["dock_tile_text"]
            p.oval(x + size / 2, y0 + size / 2, size / 2, tile)
            if i == HOME:
                p.house(x + size / 2, y0 + size / 2, size * 0.42, ink, tile)
            else:
                p.text(x + size / 2, y0 + size / 2, label(i), ink, 12,
                       bold=True)
        if not self.session:
            p.text(24, y0 + size / 2, MODE_NAME[self.mode], T["faint"], 12,
                   anchor="w")

    def draw_switcher(self, p, g):
        """Option+Tab panel: the items, most recent first; the picked one has
        a rounded box and its name below (the Cmd+Tab look)."""
        T, s = THEME, self.switcher
        items = s["items"]
        n, gap, pad = len(items), 12, 18
        size = min(T["switch_tile_size"], (g.W * 0.92 - 2 * pad - (n - 1) * gap) / n)
        w = n * size + (n - 1) * gap + 2 * pad
        h = size + 2 * pad + 30
        x0, y0 = (g.W - w) / 2, g.H / 2 - h / 2
        p.rect(x0, y0, x0 + w, y0 + h, T["switch_bg"], r=22,
               outline=T["switch_edge"])
        for k, it in enumerate(items):
            x, y = x0 + pad + k * (size + gap), y0 + pad
            if k == s["sel"]:
                p.rect(x - 7, y - 7, x + size + 7, y + size + 7, T["switch_sel"],
                       r=16)
            p.rect(x, y, x + size, y + size, T["switch_tile"], r=size * 0.22)
            if it == HOME:
                p.house(x + size / 2, y + size / 2, size * 0.45,
                        T["switch_text"], T["switch_tile"])
            else:
                p.text(x + size / 2, y + size / 2, ilabel(it, bool(WINDOWS)),
                       T["switch_text"], size * 0.3, bold=True)
        sel = items[s["sel"]]
        p.text(g.W / 2, y0 + h - 18, item_title(sel), T["switch_text"], 13)

    def draw_nodes(self, g, now):
        """The v3 menu: layer-1 nodes (the aimed one grows and fills toward
        layer 2) with a dot per window; the open desktop's window nodes
        around it. Arc look / morph: archive/slingshot_lab_v3_arc_morph.py."""
        cv, L = self.cv, self.logic
        shot = None if L.active else self.anim("shot", now)
        if L.active:
            sel = L.sel()
            open_d = L.node if L.layer == 2 else None
        else:
            sel = shot[0]["sel"] if shot else None
            open_d = shot[0]["open"] if shot else None
        self.step_focus(g, sel[0] if sel else None, now)
        cur = self.current_item()
        cur_d = host(cur) if cur is not None else self.current
        if CHILD_LAYOUT == "arc":  # no guide lines but the centre ring
            r = DEAD_ZONE * g.S    # (2026-11-30: aiming starts past it)
            cv.create_oval(g.ox - r, g.oy - r, g.ox + r, g.oy + r,
                           outline=mix(LINE, BG, 0.15), width=1.5)
            if L.active and L.layer == 1 and child_angles(L.node):
                cv.create_text(g.ox, g.oy + OPEN_PULL * g.S + 18,
                               text={"click": "click → windows",
                                     "thumb": "thumb → windows",
                                     "none": ""}.get(
                                   OPEN_MODE, "rest or pull further → windows"),
                               fill=THEME["overlay_hint"], font=(FONT, 12))
        else:
            r = DEAD_ZONE * g.S  # the dead zone: a faint ring
            cv.create_oval(g.ox - r, g.oy - r, g.ox + r, g.oy + r, outline=LINE)
        if OPEN_MODE in ("pull", "both") and CHILD_LAYOUT != "arc":
            r = OPEN_PULL * g.S
            guide = DIM if L.active else LINE
            cv.create_arc(g.ox - r, g.oy - r, g.ox + r, g.oy + r, start=205,
                          extent=130, style="arc", outline=guide, dash=(4, 6))
            if L.active and L.layer == 1 and child_angles(L.node):
                cv.create_text(g.ox, g.oy + r + 18,
                               text="pull past this line → windows",
                               fill=THEME["overlay_hint"], font=(FONT, 12))
        self.dark = []  # dark discs drawn now (the aim turns white on them)
        if CHILD_LAYOUT == "arc":
            self.draw_arc_menu(g, now, sel, open_d, cur_d)
            return
        self.draw_round_nodes(g, now, sel, open_d, cur_d)
        if open_d is not None and child_angles(open_d):
            self.draw_children(g, open_d, CHILDREN[open_d][:CHILD_MAX], sel,
                               self.open_e(now))

    def open_q(self, now, d):
        """0..1: how near layer 2 is to opening on node d - the dwell time
        or the pull (PULL_FILL_FROM .. OPEN_PULL), the nearer of the two for
        'both'; 1 while it is open. Shown as the node filling up."""
        L = self.logic
        if not (L.active and L.node == d and child_angles(d)):
            return 0.0
        if L.layer == 2:
            return 1.0
        if L.layer != 1 or OPEN_MODE in ("click", "thumb", "lift", "none"):
            return 0.0  # click / thumb / lift: nothing fills, the action opens
        q = 0.0
        if OPEN_MODE in ("dwell", "both"):
            q = min(1.0, (now - L.dwell_t0) / DWELL)
        if OPEN_MODE in ("pull", "both") and L.armed:
            lo = OPEN_PULL * PULL_FILL_FROM
            q = max(q, min(1.0, max(0.0, (math.hypot(*L.pull) - lo)
                                    / (OPEN_PULL - lo))))
        return q if q > 0.06 else 0.0

    def open_e(self, now):
        """0..1 of layer 2 fanning out (0.12 s)."""
        L = self.logic
        if L.active and L.layer == 2 and L.t_open is not None:
            return ease_out(min(1.0, (now - L.t_open) / 0.12))
        return 1.0

    def node_picked(self, d, sel, open_d):
        """Node d is drawn full: its layer 2 is open, or a release now
        (or the one just made) picks the desktop itself."""
        if d == open_d:
            return True
        if sel is None or sel[0] != d:
            return False
        return not child_angles(d) or not self.logic.active

    def draw_dots(self, g, d, x, y, r_, aimed, open_d):
        """One dot per window of d; hidden while a layer 2 is open."""
        if open_d is not None or not child_angles(d):
            return
        dot = WINDOW_DOT * (1.15 if aimed else 1.0)
        for dx, dy in self.dot_points(g, d, x, y, r_, dot):
            self.cv.create_oval(dx - dot, dy - dot, dx + dot, dy + dot,
                                fill=FG if aimed else DIM, outline="")

    def draw_round_nodes(self, g, now, sel, open_d, cur_d):
        """A circle per desktop. The aimed one grows; one with windows
        fills as layer 2 nears: a round drop that swells from the side that
        faces the slingshot until it fills the node (2026-11-29; a straight
        fill line looked stiff)."""
        cv = self.cv
        rad = self.node_radius(g)
        for d in SLOTS:
            x, y = self.node_xy(g, d)
            aimed = sel is not None and sel[0] == d
            faded = open_d is not None and d != open_d
            full = self.node_picked(d, sel, open_d)
            q = 0.0 if full or not aimed else self.open_q(now, d)
            r_ = rad * self.node_scale(d)
            # the row of windows may lie over other nodes: they fade far
            fade = 0.85 if CHILD_LAYOUT == "row" else 0.5
            fill = FG if full else (mix(FILL, BG, fade) if faded else FILL)
            edge = (FG if aimed or (d == cur_d and not faded)
                    else mix(LINE, BG, fade) if faded else LINE)
            width = 3 if (d == cur_d and not faded) or (aimed and not full) else 1
            cv.create_oval(x - r_, y - r_, x + r_, y + r_, fill=fill,
                           outline=edge, width=width)
            if full:
                self.dark.append((x, y, r_))
            if q:  # the drop: touches the node inside, on the slingshot side
                ux, uy = x - g.ox, y - g.oy
                n = math.hypot(ux, uy) or 1.0
                rho = (r_ - 1) * ease_out(q) ** 0.8
                bx = x - ux / n * (r_ - 1 - rho)
                by = y - uy / n * (r_ - 1 - rho)
                cv.create_oval(bx - rho, by - rho, bx + rho, by + rho,
                               fill=FG, outline="")
                self.dark.append((bx, by, rho))
            ink = (BG if full or q > 0.55 else
                   mix(DIM, BG, fade - 0.3) if faded else FG)
            cv.create_text(x, y, text=APPS.get(d, str(d))[:5], fill=ink,
                           font=(FONT, int(r_ * 0.62), "bold"))
            self.draw_dots(g, d, x, y, r_, aimed, open_d)

    def icon_tile(self, x, y, size, fill, text, ink, bold=False, outline=None):
        """A number on a small rounded tile, upright like an app icon
        (LOOK "icons"): two rectangles and four corner circles, which Tk
        draws smooth."""
        cv, h = self.cv, size / 2
        r = min(ICON_CORNER, h - 0.5)
        if outline:  # a hairline frame: the same shape 1 px larger first
            self.icon_tile(x, y, size + 2, outline, "", ink)
        cv.create_rectangle(x - h + r, y - h, x + h - r, y + h, fill=fill, outline="")
        cv.create_rectangle(x - h, y - h + r, x + h, y + h - r, fill=fill, outline="")
        for cx, cy in ((x - h + r, y - h + r), (x + h - r, y - h + r),
                       (x - h + r, y + h - r), (x + h - r, y + h - r)):
            cv.create_oval(cx - r, cy - r, cx + r, cy + r, fill=fill, outline="")
        if text:
            cv.create_text(x, y, text=text, fill=ink,
                           font=(FONT, max(8, int(size * 0.52)),
                                 "bold" if bold else "normal"))

    SQUEEZE_DOT = 4.0    # px radius of a squeezed-out segment's dot
    SQUEEZE_CLEAR = 7.0  # px between a dot and the next segment / dot

    def squeezed_dots(self, spans, r0):
        """Arc: {desktop: shown angle} for the segments squeezed to nothing
        (arc_layout). They used to be drawn where they sit - several at the
        same angle, on top of the last visible segment's end (user, 2026-12-01).
        Now they line up outward from that end, a dot and a gap apart.
        Drawing only: arc_layout (and the judging) is unchanged."""
        def visible(d):
            a0, a1 = spans[d]
            return (a0 - ARC_GAP / 2) - (a1 + ARC_GAP / 2) >= 1.5
        shown = [i for i, d in enumerate(SLOTS) if visible(d)]
        if not shown or len(shown) == len(SLOTS):
            return {}
        deg = lambda px: math.degrees(px / max(r0, 1.0))
        first = deg(self.SQUEEZE_DOT + self.SQUEEZE_CLEAR)
        step = deg(2 * self.SQUEEZE_DOT + self.SQUEEZE_CLEAR)
        out = {}
        i0, i1 = shown[0], shown[-1]
        left = spans[SLOTS[i0]][0] - ARC_GAP / 2    # SLOTS go left (large
        for j, i in enumerate(range(i0 - 1, -1, -1)):  # angle) to right
            out[SLOTS[i]] = left + first + j * step
        right = spans[SLOTS[i1]][1] + ARC_GAP / 2
        for j, i in enumerate(range(i1 + 1, len(SLOTS))):
            out[SLOTS[i]] = right - first - j * step
        for i in range(i0, i1 + 1):  # one squeezed between two shown ones
            d = SLOTS[i]
            if i not in shown:
                out[d] = sum(spans[d]) / 2
        return out

    def draw_arc_menu(self, g, now, sel, open_d, cur_d):
        """Arc look (2026-11-29): thick blunt segments (ref14), one per
        desktop with its number inside; the aimed one longer - on opening as
        long as its window arc - its neighbours their own length, the
        farthest down to dots (arc_layout); a light fan behind the aimed
        desktop (ref03); a dot per window outside a segment (the slice under
        the aim larger); a desktop with windows fills from its middle out to
        both ends as layer 2 nears, then its window slices widen out into a
        second ring. No guide lines."""
        cv, L = self.cv, self.logic
        self.step_arc(now)
        spans = self.seg_spans()
        _, left = self.arc_target(now)
        R0, R2 = self.node_r(g), self.arc2_r(g)
        foc = sel[0] if sel is not None else open_d
        if foc is not None:  # light inside the aimed desktop (ref11): a
            a0, a1 = spans[foc]  # glow that fades toward the middle
            if open_d is not None and left is not None:
                n = min(len(CHILDREN[open_d]), CHILD_MAX)
                a0, a1 = max(a0, left), min(a1, left - n * SLICE_ANGLE)
            edge = R0 - self.arc_w(True) / 2 + 1  # tucked under the segment
            inner = DEAD_ZONE * g.S + 4      # down to the centre ring
            if a0 - a1 > ARC_GAP + 1 and edge - inner > 8:
                # thin smooth strokes from the segment to the centre ring,
                # each a shade nearer the dimmed desktop behind (smooth ease:
                # bright by the segment, gone at the ring); the corners at
                # both ends rounded by GLOW_CORNER px
                back = Painter(cv, self.dim).c(THEME["wall_top"])
                depth = edge - inner
                n = max(12, int(depth / 2.5))
                step = depth / n
                b0, b1 = a1 + ARC_GAP / 2, a0 - ARC_GAP / 2
                # from the ring outward, each stroke twice as wide as its
                # step: it covers the previous one's edge, so no seams show
                for k in reversed(range(n)):
                    q = (k + 0.5) / n  # 0 at the segment .. 1 at the ring
                    col = mix(BG, back, smoothstep(min(1.0, q * GLOW_FADE + q * q * (1 - GLOW_FADE))))
                    rad = edge - step * (k + 0.5)
                    off = 0.0  # round the corners: shorten near both ends
                    for dist in (step * (k + 0.5), depth - step * (k + 0.5)):
                        if dist < GLOW_CORNER:
                            c_ = GLOW_CORNER
                            off = max(off, c_ - math.sqrt(max(0.0, c_ * c_ - (c_ - dist) ** 2)))
                    da = math.degrees(off / max(rad, 1.0))
                    if b1 - b0 - 2 * da > 0.2:
                        cv.create_arc(g.ox - rad, g.oy - rad, g.ox + rad, g.oy + rad,
                                      start=b0 + da, extent=b1 - b0 - 2 * da,
                                      style="arc", outline=col,
                                      width=step * 2 + 0.5)
        lit = L.slice if L.active and L.layer == 1 else None
        dot_at = self.squeezed_dots(spans, R0)
        for d in SLOTS:
            a0, a1 = spans[d]
            c = (a0 + a1) / 2
            aimed = sel is not None and sel[0] == d
            faded = open_d is not None and d != open_d
            full = self.node_picked(d, sel, open_d)
            n = min(len(CHILDREN[d]), CHILD_MAX) if child_angles(d) else 0
            q = 0.0 if full or not aimed else self.open_q(now, d)
            width = self.arc_w(aimed or full)
            g0, g1 = a0 - ARC_GAP / 2, a1 + ARC_GAP / 2
            color = (FG if full else mix(FILL, FG, 0.25) if aimed and n
                     else FG if aimed else mix(FILL, LINE, 0.55) if faded
                     else mix(FILL, DIM, 0.35) if d == cur_d else FILL)
            if d in dot_at:  # squeezed out: a dot, clear of the others
                x, y = self.arc_point(g, R0, dot_at[d])
                cv.create_oval(x - 4, y - 4, x + 4, y + 4, fill=color, outline="")
                continue
            self.band(g, R0, g0, g1, width, color)
            if q:  # fills from its middle out to both ends
                h = (g0 - g1) / 2 * ease_out(q)
                self.band(g, R0, c + h, c - h, width, FG,
                          corner=ARC_CORNER if q > 0.95 else 2)
            dark = full or q > 0.5 or (aimed and not n)
            if g0 - g1 > 7 and LOOK == "icons" and d == open_d:
                pass  # opened: its windows' tiles take over (no tile under them)
            elif g0 - g1 > 7 and LOOK == "icons":  # the number on an icon tile
                tx, ty = self.arc_point(g, R0, c)
                size = ICON_SIZE_ON if aimed or full else ICON_SIZE
                if faded:
                    tile, ink = mix(BG, LINE, 0.25), LINE
                elif dark:
                    tile, ink = BG, FG
                else:
                    tile, ink = mix(BG, FILL, 0.15), FG
                self.icon_tile(tx, ty, size, tile, str(d), ink,
                               bold=aimed or full or d == cur_d)
            elif g0 - g1 > 7:
                tx, ty = self.arc_point(g, R0, c)
                cv.create_text(tx, ty, text=str(d),
                               fill=BG if dark else (LINE if faded else FG),
                               font=(FONT, 17 if aimed else 14,
                                     "bold" if aimed or d == cur_d else "normal"))
            if n and d != open_d:  # a dot per window, where its slice is
                dot = WINDOW_DOT * (1.1 if aimed else 0.9)
                rr = R0 + width / 2 + dot + 5
                for k in range(n):
                    on = aimed and lit == k
                    r_ = dot * 1.5 if on else dot
                    x, y = self.arc_point(g, rr + (r_ - dot),
                                          a0 + (a1 - a0) * (k + 0.5) / n)
                    cv.create_oval(x - r_, y - r_, x + r_, y + r_, outline="",
                                   fill=(FG if aimed else mix(LINE, BG, 0.5)
                                         if faded else DIM))
        if open_d is None or left is None or not child_angles(open_d):
            return
        e = self.open_e(now)  # the slices widen out of the segment
        r = R0 + (R2 - R0) * e
        width = self.arc2_w() * (0.6 + 0.4 * e)
        for k, (b0, b1) in enumerate(self.slices(open_d, e, spans, left)):
            w = CHILDREN[open_d][k]
            on = sel == (open_d, w)
            self.band(g, r, b0 - ARC_GAP / 2, b1 + ARC_GAP / 2, width,
                      FG if on else FILL)
            m = (b0 + b1) / 2
            if e > 0.6 and LOOK == "icons":
                x, y = self.arc_point(g, r, m)
                self.icon_tile(x, y, (ICON_SIZE_ON if on else ICON_SIZE) - 2,
                               BG if on else mix(BG, FILL, 0.15), str(k + 1), FG,
                               bold=on)
            elif e > 0.6:
                x, y = self.arc_point(g, r, m)
                cv.create_text(x, y, text=str(k + 1), fill=BG if on else FG,
                               font=(FONT, 15, "bold" if on else "normal"))

    def draw_children(self, g, d, kids, sel, e):
        """Layer 2: the window nodes of desktop d (its front window ringed)."""
        cv = self.cv
        cr = self.child_radius(g) * (0.5 + 0.5 * e)
        front = self.front.get(d)
        for k, w in enumerate(kids):
            cx, cy = self.child_xy(g, d, k, e)
            on = sel == (d, w)
            cr_ = cr + (4 if on else 0)
            cv.create_oval(cx - cr_, cy - cr_, cx + cr_, cy + cr_,
                           fill=FG if on else FILL,
                           outline=FG if on or w == front else LINE,
                           width=2 if w == front else 1)
            if on:
                self.dark.append((cx, cy, cr_))
            cv.create_text(cx, cy, text=str(k + 1), fill=BG if on else FG,
                           font=(FONT, max(8, int(cr_ * 0.8)), "bold"))

    def draw_slingshot(self, g, now):
        """The pull, drawn plainly (2026-11-29, no fork or rubber band): a
        solid line from the centre to the hand (a dot), a dashed line from
        the centre (layer 2: from the desktop) to the aim point. A cancel
        draws the hand dot back to the centre."""
        cv, L = self.cv, self.logic
        ink = FG if L.active and L.sel() is not None else DIM
        hand = None
        if L.active:
            hand = self.stone_xy(g, L.pull)
            if CHILD_LAYOUT == "arc":  # opposite the drawn aim: one line
                k = math.dist(hand, (g.ox, g.oy))
                hand = self.arc_point(g, k, self.drawn_angle(g) + 180)
        else:
            snap = self.anim("snap", now)
            if snap:
                a, p = snap
                x0, y0 = self.stone_xy(g, a["pull"])
                k = 1.0 - ease_out(min(1.0, p / 0.6))
                hand = (g.ox + (x0 - g.ox) * k, g.oy + (y0 - g.oy) * k)
        k_ = CURSOR_SCALE if LOOK == "icons" else 1.0  # icons: a bit larger
        lw = 2 * (1 + (k_ - 1) / 2)
        if hand and math.dist(hand, (g.ox, g.oy)) > 3:
            cv.create_line(g.ox, g.oy, *hand, fill=ink, width=lw,
                           capstyle="round")
            hx, hy = hand
            hr = 6 * k_
            cv.create_oval(hx - hr, hy - hr, hx + hr, hy + hr, fill=ink, outline="")
        if L.active and (L.layer or math.hypot(*L.pull) >= DEAD_ZONE * 0.5):
            x0, y0, ax, ay = self.aim_point(g)
            dark = getattr(self, "dark", [])
            if not (L.layer == 2 and CHILD_LAYOUT == "row"):  # the row: ring only
                cv.create_line(x0, y0, ax, ay, fill=ink, width=lw, dash=(4, 6),
                               capstyle="round")
                for cx, cy, r in dark:  # white where it crosses a dark disc
                    part = segment_in_circle((x0, y0), (ax, ay), (cx, cy), r - 2)
                    if part:
                        cv.create_line(*part[0], *part[1], fill=BG, width=2,
                                       dash=(4, 6), capstyle="round")
            on_dark = any(math.dist((ax, ay), (cx, cy)) < r - 3
                          for cx, cy, r in dark)
            if CHILD_LAYOUT == "arc" and L.layer:  # on a dark segment
                on_dark = L.layer == 2 or (not child_angles(L.node)
                                           and LOOK != "icons")
            ar = 7 * k_
            cv.create_oval(ax - ar, ay - ar, ax + ar, ay + ar,
                           outline=BG if on_dark else ink, width=lw)
        c = FG if L.active else DIM
        cv.create_oval(g.ox - 4, g.oy - 4, g.ox + 4, g.oy + 4, fill=c, outline="")

    def draw_anims(self, g, now):
        """After a pick: the hand's dot flies to it as a ball (with a short
        fading trail), then a ring grows out of it and fades."""
        cv = self.cv
        shot = self.anim("shot", now)
        if not shot:
            return
        a, p = shot
        if CHILD_LAYOUT == "arc":
            x1, y1 = self.sel_xy(g, a["sel"], a["spans"], a["left"])
        else:
            x1, y1 = self.sel_xy(g, a["sel"])
        fly = 0.5  # the first half of the anim is the flight
        if p < fly:
            x0, y0 = self.stone_xy(g, a["pull"])
            for lag, r, fade in ((0.16, 3.5, 0.65), (0.08, 5.0, 0.35),
                                 (0.0, 7.0, 0.0)):
                e = ease_out(max(0.0, p / fly - lag))
                x, y = x0 + (x1 - x0) * e, y0 + (y1 - y0) * e
                cv.create_oval(x - r, y - r, x + r, y + r,
                               fill=mix(FG, BG, fade), outline="")
        q = max(0.0, (p - fly * 0.8) / (1 - fly * 0.8))  # ring on arrival
        if q > 0:
            r = self.sel_radius(g, a["sel"]) + 3 + 12 * ease_out(q)
            cv.create_oval(x1 - r, y1 - r, x1 + r, y1 + r,
                           outline=mix(FG, BG, 0.2 + 0.8 * q),
                           width=1 + 1.5 * (1 - q))

    def draw_debug(self, g, fingers):
        cv = self.cv
        for fid, x, y, _ in fingers:
            fx, fy = x * g.W, (1 - y) * g.H
            cv.create_oval(fx - 14, fy - 14, fx + 14, fy + 14, outline="#ffffff",
                           width=2)
            cv.create_text(fx, fy - 24, fill="#ffffff", font=(FONT, 11),
                           text=f"#{fid}")
        if fingers:
            cx = sum(f[1] for f in fingers) / len(fingers) * g.W
            cy = (1 - sum(f[2] for f in fingers) / len(fingers)) * g.H
            cv.create_line(cx - 12, cy, cx + 12, cy, fill="#ffffff")
            cv.create_line(cx, cy - 12, cx, cy + 12, fill="#ffffff")
        s = self.stats
        rows = [f"mode {self.mode}  ·  input {self.rate:.0f} Hz  ·  "
                f"{len(fingers)} touch",
                f"{len(SPACES)} desktops  ·  {len(WINDOWS) - len(EMPTY)} windows  ·  "
                f"arc {ARC_SPAN:g}°  ·  open {OPEN_MODE}"]
        L = self.logic
        if L.active:
            aimed = L.sel()  # (it was `s`, the stats below: None crashed them)
            rows.append(f"pull {math.hypot(*L.pull):.3f}  ·  "
                        f"launch {launch_angle(L.pull):.0f}°  ·  "
                        f"speed {L.speed:.2f}")
            rows.append(f"layer {L.layer}  ·  aimed {sel_label(aimed) if aimed else '-'}"
                        f"  ·  dwell {time.time() - L.dwell_t0:.2f} s"
                        f"  ·  backs {L.backs}  ·  snaps {L.snaps}")
            if L.layer == 2:
                rows.append(f"layer 2 aim {math.hypot(*L.aim2):.3f}  ·  "
                            f"{math.degrees(math.atan2(L.aim2[1], L.aim2[0])) % 360:.0f}°")
            g_ = self.geometry()  # raw aim (+) and the drawn, magnetised one
            _, _, rx, ry = self.aim_point(g_, magnet=False)
            cv.create_line(rx - 7, ry - 7, rx + 7, ry + 7, fill="#ff3b30", width=2)
            cv.create_line(rx - 7, ry + 7, rx + 7, ry - 7, fill="#ff3b30", width=2)
        if self.linear.active:
            rows.append(f"swipe dx {self.linear.dx:+.3f}  dy {self.linear.dy:+.3f}"
                        f"  axis {self.linear.axis or '-'}")
        rows.append("recent: " + " ".join(label(i) for i in self.mru[:11]))
        rows += [f"#{fid}  x {x:.3f}  y {y:.3f}" for fid, x, y, _ in fingers]
        last = "–" if s["last_ms"] is None else f"{s['last_ms']:.0f} ms"
        rows += [f"{s['select']} selected · {s['cancel']} cancelled · "
                 f"{s['swipe']} swipes · last {last}",
                 "Space start · R new · M mode · H home · Esc quit"]
        top = 16
        cv.create_rectangle(20, top, 400, top + 18 * len(rows) + 16,
                            fill="#000000", outline="#444444")
        cv.create_text(32, top + 8, anchor="nw", fill="#e6e6e6",
                       font=(FONT, 12), text="\n".join(rows))


def blend(a, b, t):
    """Frame a moved toward frame b by t (0..1)."""
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def segment_in_circle(p0, p1, c, r):
    """The part ((x, y), (x, y)) of segment p0-p1 inside circle (c, r), or
    None."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    fx, fy = p0[0] - c[0], p0[1] - c[1]
    a = dx * dx + dy * dy
    if a < 1e-9 or r <= 0:
        return None
    b = 2 * (fx * dx + fy * dy)
    disc = b * b - 4 * a * (fx * fx + fy * fy - r * r)
    if disc <= 0:
        return None
    sq = math.sqrt(disc)
    t0, t1 = max(0.0, (-b - sq) / (2 * a)), min(1.0, (-b + sq) / (2 * a))
    if t1 <= t0:
        return None
    return ((p0[0] + dx * t0, p0[1] + dy * t0), (p0[0] + dx * t1, p0[1] + dy * t1))


def win_frames(n):
    """Frames (x0, y0, x1, y1 of the screen) of n windows on a desktop. Every
    window is a quarter of the screen (WIN_SIZE), whatever their number (at
    most 4 in the experiment): one in the middle, two side by side, three
    = two over one, four = 2 x 2; never overlapping (2026-11-29 pilot:
    overlapping windows were confusing, and two halves looked odd; real
    desktops overlap, the Lab keeps them apart to ease the task)."""
    w, h = WIN_SIZE
    gx, gy = WIN_GAP
    cols = 1 if n <= 1 else 2 if n <= 4 else 3
    rows = math.ceil(max(1, n) / cols)
    top = 0.515 - (rows * h + (rows - 1) * gy) / 2   # block centred
    out = []
    for k in range(max(1, n)):
        r, c = divmod(k, cols)
        in_row = min(cols, n - r * cols) if n > 1 else 1
        left = 0.5 - (in_row * w + (in_row - 1) * gx) / 2  # short row centred
        fx, fy = left + c * (w + gx), top + r * (h + gy)
        out.append((fx, fy, fx + w, fy + h))
    return out


def expose_frames(n):
    """Mission Control: the current desktop's n windows spread out below
    the strip of desktops."""
    if n <= 1:
        return [THEME["mc_window_frame"]]
    if n == 2:
        return [(0.06, 0.34, 0.48, 0.80), (0.52, 0.34, 0.94, 0.80)]
    if n == 3:
        return [(0.03 + 0.32 * k, 0.40, 0.31 + 0.32 * k, 0.76) for k in range(3)]
    rows = math.ceil(n / 2)
    hh = 0.62 / rows
    return [(0.12 + (k % 2) * 0.39, 0.27 + (k // 2) * hh,
             0.49 + (k % 2) * 0.39, 0.27 + (k // 2) * hh + hh - 0.03)
            for k in range(n)]


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Slingshot Lab v3")
    ap.add_argument("--fingers", type=int, default=4,
                    help="finger count that starts a gesture")
    ap.add_argument("--mouse", action="store_true",
                    help="use mouse drag instead of trackpad (any OS)")
    ap.add_argument("--mode", choices=App.MODES, default="slingshot",
                    help="technique at start (M changes it)")
    ap.add_argument("--participant",
                    help="participant id (else typed on Home)")
    ap.add_argument("--session", choices=SESSIONS,
                    help="kind of run, written to the logs: test, pilot, "
                         "main (default: pilot "
                         "for registered ids, else main; Home can change it)")
    ap.add_argument("--order", type=int, choices=range(1, len(ORDERS) + 1),
                    help="technique order 1-4 (else from the running number: "
                         "participants.csv or the number in the id)")
    ap.add_argument("--look", choices=("icons", "classic"),
                    help="menu look: icons (default: number tiles, ring "
                         "cursor) or classic (the Experiment Day look)")
    ap.add_argument("--variant", choices=tuple(VARIANTS),
                    help=f"window-part values: v3 (Experiment Day) or v3.1 "
                         f"(default {VARIANT}; Home's Variant row changes it)")
    ap.add_argument("--open", choices=OPEN_MODES,
                    help=f"how layer 2 opens (default {OPEN_MODE}; O changes it)")
    ap.add_argument("--theme", choices=tuple(PALETTES), default="soft",
                    help="colors: soft (default), light or dark")
    ap.add_argument("--no-tutorial", action="store_true",
                    help="no tutorial before each technique")
    ap.add_argument("--no-practice", action="store_true",
                    help="skip the practice blocks (P turns them back on)")
    ap.add_argument("--lookup", metavar="ID",
                    help="print 'role|number|order|order name|D' of an id "
                         "(role 'unknown' if not registered) and exit")
    args = ap.parse_args()
    if args.lookup:
        pid = args.lookup.strip().upper()
        reg = load_registry()
        n = participant_number(pid, reg)
        o = order_index(n) + 1
        role = reg[pid]["role"] if pid in reg else "unknown"
        print(f"{role}|{n}|{o}|{order_name(o)}|D")
        sys.exit(0)
    if not args.mouse and sys.platform != "darwin":
        sys.exit("Trackpad mode needs macOS. Use --mouse on other systems.")
    if tk is None:
        sys.exit("tkinter is missing. With Homebrew Python: brew install python-tk")
    use_theme(args.theme)
    root = tk.Tk()
    App(root, args)
    root.mainloop()
