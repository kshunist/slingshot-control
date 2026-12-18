# Slingshot Lab v3 (research prototype)

The study platform behind the CSE333 Final Report (Team 5, UNIST, 2026). It recreates four ways to switch desktops on macOS in one Tk window, so that all of them run with the same timing, layout and logging:

- **Linear swipe** (four fingers left/right, one desktop per swipe)
- **Mission Control** (four fingers up, click a thumbnail; click a window for the window task)
- **Option+Tab** switcher (stands in for Cmd+Tab, which macOS keeps for itself)
- **Hierarchical Slingshot** (pull, aim, shot; click, lift or hold to open a desktop's windows)

Transition times follow measurements of the native macOS animations. The macOS app in the repository root grew out of this prototype.

## Run
Needs macOS, a trackpad and a Python 3.12+ with Tk (Homebrew `python3.14` + `brew install python-tk@3.14`, or python.org). Turn off the system four-finger trackpad gestures first.

```bash
cd lab
./start_v3.command                      # or: python3.14 slingshot_lab_v3.py
python3.14 slingshot_lab_v3.py --mouse --fingers 1   # try it without a trackpad
```

The Home screen sets the participant id, session kind and condition order. Two variants are built in: **v3** (values of the main study) and **v3.1** (the fix tested in the re-evaluation), switched with `--variant`. Every log row carries a hash of all parameter values, so data from different values never mix.

Logs are written to `lab/logs/v3/` (`experiment_log.csv` per movement, `slingshot_log.csv` per gesture). They are ignored by git.

## Tests
```bash
python3.14 tests/test_v3_logic.py       # 50 logic tests
python3.14 tests/test_v3_layout.py      # no overlapping nodes
python3.14 tests/run_v3_session.py --run all   # replays a whole session with fake fingers (opens a window)
```

## Analysis
```bash
python3 -m venv .venv && .venv/bin/pip install pandas scipy statsmodels matplotlib
cd analysis
../.venv/bin/python analyze.py --lab v3 --session main --all-versions --outlier-sd 3
../.venv/bin/python analyze_reeval.py --session main
```
`analyze.py` writes `report.md`, tables and figures (repeated-measures ANOVA, planned comparisons, accuracy, learning) to `analysis/out/`. `analyze_reeval.py` compares the window-task conditions of the re-evaluation within participant.

## Not included
Participant logs, the participant list and the survey data are not published: they hold student ids. The script that merged the study's logs and applied the inclusion rules is left out for the same reason; the rules are described in the report.
