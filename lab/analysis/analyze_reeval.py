"""Re-evaluation analysis (v31-plan 3.2-3.3, 2026-12-01).

Reads the re-eval rows (module R) of Slingshot Lab v3's experiment_log and
compares, within participant, the four window-task conditions:
    mission = Mission Control, v3 = Slingshot v3 (Experiment Day values),
    v3.1 = Slingshot v3.1 (the fix, opened by a click),
    lift = Slingshot v3.1 opened by lifting one finger (from 2026-12-03,
           participants' suggestion; it replaced seq in the session),
    seq = Slingshot to the desktop, then a click on the window (sequential;
          only the sessions before 2026-12-03 have it).

Participants fall in three groups (reported apart, v31-plan 3.3):
    new     = not in Experiment Day, not on the team  (main result)
    expday  = did the 11/30 Experiment Day (main session, core / D rows)
    team    = in participants.csv (admin / pilot)     (reported apart)
"main" below = new + expday.

Run (from 03_lab/analysis):
    .venv/bin/python analyze_reeval.py                    # session main
    .venv/bin/python analyze_reeval.py --session pilot    # team trials
Options: --log FILE (more than one allowed; default logs/v3/experiment_log.csv
and experiment_log_m2.csv), --outlier-sd 3 (slow outliers out, as Experiment
Day), --out DIR.

Output (out/reeval_<session>/): report.md, cells.csv (participant x
condition), id_map.csv (student id <-> P number: team only, never share).
"""
import argparse
import csv
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
LOGS = HERE.parent / "logs" / "v3"
CONDS = ["mission", "v3", "v3.1", "lift", "seq"]
NAME = {"mission": "MC", "v3": "Slingshot v3", "v3.1": "Slingshot v3.1 (click)",
        "lift": "Slingshot v3.1 (lift a finger)", "seq": "Sequential (desktop → click)"}
PAIRS = [("v3.1", "v3", "the fix: v3.1 − v3"),
         ("lift", "v3.1", "the new opening: lift − click"),
         ("v3.1", "mission", "v3.1 click − MC"),
         ("lift", "mission", "v3.1 lift − MC"),
         ("v3", "mission", "v3 − MC (Experiment Day gap)"),
         ("v3.1", "seq", "one gesture − sequential (v3.1 − seq; sessions before 12/3)")]
# success criteria fixed before the study (v31-plan 3.3)
ERR_MAX, OPEN_MAX = 0.05, 1.2


def team_ids() -> set:
    path = HERE.parent / "participants.csv"
    if not path.exists():
        return set()
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines()
             if ln.strip() and not ln.lstrip().startswith("#")]
    return {r["id"].strip().upper() for r in csv.DictReader(lines)
            if (r.get("role") or "").strip() in ("admin", "pilot")}


def ci95(x):
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return np.nan, np.nan
    h = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
    return x.mean() - h, x.mean() + h


def fmt(v, f=".2f"):
    return "" if v is None or (isinstance(v, float) and np.isnan(v)) else format(v, f)


def table(rows, cols):
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows]
    return "\n".join(out)


def load(args):
    files = [Path(f) for f in args.log] if args.log else [
        f for f in (LOGS / "experiment_log.csv", LOGS / "experiment_log_m2.csv")
        if f.exists()]
    d = pd.concat([pd.read_csv(f, dtype=str) for f in files], ignore_index=True)
    d = d.drop_duplicates()
    # Experiment Day = a main session of the v3 set (core + windows) before
    # the re-eval: its windows rows (module D, only in v3 sets) or core rows
    # before 2026-12-01. A v3.1 session has core rows too (core + re-eval),
    # so "any main core row" would count every new participant (2026-12-01)
    t = pd.to_numeric(d.time, errors="coerce")
    cut = pd.Timestamp("2026-12-01", tz="Asia/Seoul").timestamp()
    old = (d.session == "main") & ((d.module == "D")
                                   | ((d.module == "core") & (t < cut)))
    expday = set(d[old].participant)
    r = d[(d.module == "R") & (d.session == args.session) & (d.practice == "0")].copy()
    if r.empty:
        raise SystemExit(f"no re-eval rows (module R, session {args.session}) in "
                         + ", ".join(map(str, files)))
    r["cond"] = r.group.str[2:]
    for c in ("time_s", "open_s", "errors", "cancels", "time"):
        r[c] = pd.to_numeric(r[c], errors="coerce")
    team = team_ids()
    r["pgroup"] = np.where(r.participant.str.upper().isin(team), "team",
                           np.where(r.participant.isin(expday), "expday", "new"))
    first = r.groupby("participant").time.min().sort_values()
    pid = {s: f"P{i + 1}" for i, s in enumerate(first.index)}
    r["pid"] = r.participant.map(pid)
    # where the wrong picks went: another desktop (next to the target's or
    # further), or another window of the right desktop
    def wrong(row):
        goal = str(row["to"]).split(".")[0]
        toks = str(row["path"]).split()[:-1]
        desks = [t.split(".")[0] for t in toks]
        other = [x for x in desks if x != goal]
        near = [x for x in other if x.isdigit() and goal.isdigit()
                and abs(int(x) - int(goal)) == 1]
        return pd.Series({"wrong_desk": bool(other), "near_desk": bool(near)})
    r[["wrong_desk", "near_desk"]] = r.apply(wrong, axis=1)
    notes = [f"logs: {', '.join(f.name for f in files)}",
             f"rows: {len(r)}, participants: {r.participant.nunique()}"]
    if args.outlier_sd:
        g = r.groupby(["participant", "cond"]).time_s
        cut = g.transform("mean") + args.outlier_sd * g.transform("std")
        out = r.time_s > cut
        notes.append(f"slow outliers out (participant × condition mean + "
                     f"{args.outlier_sd:g} SD): {int(out.sum())} rows "
                     f"({out.mean() * 100:.1f}%) — time only, errors keep all rows")
        r["time_t"] = r.time_s.where(~out)
    else:
        r["time_t"] = r.time_s
    vers = r.groupby("cond").agg(version=("version", lambda s: " ".join(sorted(set(s)))),
                                 open_mode=("open_mode", lambda s: " ".join(sorted(set(s)))))
    return r, pid, notes, vers


def cells(r):
    g = r.groupby(["pid", "pgroup", "cond"])
    c = g.agg(n=("time_s", "size"), time=("time_t", "mean"),
              err=("errors", lambda s: (s > 0).mean()),
              cancel=("cancels", lambda s: (s > 0).mean()),
              wrong_desk=("wrong_desk", "mean"), near_desk=("near_desk", "mean"),
              open_s=("open_s", "mean")).reset_index()
    return c


def summary(c, who):
    rows = []
    for k in CONDS:
        x = c[c.cond == k]
        if x.empty:
            continue
        lo, hi = ci95(x.time)
        rows.append({"condition": NAME[k], "n": len(x),
                     "time (s)": fmt(x.time.mean()), "95% CI": f"[{fmt(lo)}, {fmt(hi)}]",
                     "errors %": fmt(x.err.mean() * 100, ".1f"),
                     "cancels %": fmt(x.cancel.mean() * 100, ".1f"),
                     "wrong desktop %": fmt(x.wrong_desk.mean() * 100, ".1f"),
                     "next desktop %": fmt(x.near_desk.mean() * 100, ".1f"),
                     "to expansion (s)": fmt(x.open_s.mean())})
    return f"**{who}**\n\n" + table(rows, ["condition", "n", "time (s)", "95% CI",
                                           "errors %", "cancels %", "wrong desktop %",
                                           "next desktop %", "to expansion (s)"])


def compare(c, dv, label, scale=1.0, unit="s"):
    w = c.pivot(index="pid", columns="cond", values=dv)
    rows = []
    for a, b, what in PAIRS:
        if a not in w or b not in w:
            continue
        x = w[[a, b]].dropna()
        diff = (x[a] - x[b]) * scale
        n = len(diff)
        row = {"comparison": what, "n": n, f"mean diff ({unit})": fmt(diff.mean() if n else np.nan)}
        if n >= 2:
            lo, hi = ci95(diff)
            sd = diff.std(ddof=1)
            t, p = stats.ttest_rel(x[a], x[b]) if sd > 0 else (np.nan, np.nan)
            try:
                wp = stats.wilcoxon(diff).pvalue if n >= 5 and (diff != 0).any() else np.nan
            except ValueError:
                wp = np.nan
            row.update({"95% CI": f"[{fmt(lo)}, {fmt(hi)}]",
                        "dz": fmt(diff.mean() / sd if sd > 0 else np.nan),
                        "paired t p": fmt(p, ".3f"), "Wilcoxon p": fmt(wp, ".3f"),
                        "better for a": f"{int((diff < 0).sum())} / {n}"})
        rows.append(row)
    return (f"**{label}** (a − b < 0 = a is better)\n\n"
            + table(rows, ["comparison", "n", f"mean diff ({unit})", "95% CI", "dz",
                           "paired t p", "Wilcoxon p", "better for a"]))


def criteria(c):
    x = c.groupby("cond").mean(numeric_only=True)
    if "v3.1" not in x.index:
        return "(no v3.1 data)"
    v = x.loc["v3.1"]
    lines = [f"- v3.1 errors ≤ {ERR_MAX * 100:.0f}%: {v.err * 100:.1f}% → "
             f"{'met' if v.err <= ERR_MAX else 'not met'}",
             f"- v3.1 next-desktop errors near 0: {v.near_desk * 100:.1f}%",
             f"- v3.1 time to expansion ≤ {OPEN_MAX} s: {fmt(v.open_s)} s → "
             f"{'met' if v.open_s <= OPEN_MAX else 'not met'}"]
    for k in ("v3", "mission"):
        if k in x.index:
            ok = v.time <= x.loc[k].time
            lines.append(f"- v3.1 time ≤ {NAME[k]}: {v.time:.2f} vs {x.loc[k].time:.2f} s → "
                         f"{'met' if ok else 'not met'}")
    return "\n".join(lines)


def positions(r):
    """Mean time by place in the order (learning / fatigue across the session)."""
    r = r.copy()
    r["pos"] = r.apply(lambda q: str(q["order"]).split().index(q["cond"]) + 1
                       if q["cond"] in str(q["order"]).split() else np.nan, axis=1)
    p = r.groupby(["pid", "pos"]).time_t.mean().groupby("pos").mean()
    return table([{"position": int(k), "time (s)": fmt(v)} for k, v in p.items()],
                 ["position", "time (s)"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", default="main")
    ap.add_argument("--log", action="append")
    ap.add_argument("--outlier-sd", type=float, default=3.0)
    ap.add_argument("--out")
    args = ap.parse_args()
    r, pid, notes, vers = load(args)
    out = Path(args.out) if args.out else HERE / "out" / f"reeval_{args.session}"
    out.mkdir(parents=True, exist_ok=True)
    c = cells(r)
    c.to_csv(out / "cells.csv", index=False)
    pd.DataFrame({"participant": list(pid), "pid": list(pid.values())}).merge(
        r.groupby("participant").pgroup.first().reset_index()).to_csv(
        out / "id_map.csv", index=False)
    main_c = c[c.pgroup != "team"]
    groups = c.groupby("pgroup").pid.nunique().to_dict()
    md = ["# Re-evaluation: v3 vs v3.1 click vs v3.1 lift (+ MC; sequential before 12/3)", "",
          *[f"- {n}" for n in notes],
          f"- participants by group: {groups} (main = new + expday)", "",
          "Conditions (version, opening):", "",
          table([{"condition": NAME[k], "version": vers.loc[k, "version"],
                  "opening": vers.loc[k, "open_mode"]} for k in CONDS if k in vers.index],
                ["condition", "version", "opening"]), "",
          "## 1. Means (participant means, then mean over participants)", ""]
    for who, cc in (("main (new + Experiment Day)", main_c),
                    ("new only", c[c.pgroup == "new"]),
                    ("Experiment Day only", c[c.pgroup == "expday"]),
                    ("team (apart)", c[c.pgroup == "team"])):
        if not cc.empty:
            md += [summary(cc, who), ""]
    md += ["## 2. Within-participant comparisons (main)", "",
           compare(main_c, "time", "time"), "",
           compare(main_c, "err", "error rate", 100, "%-points"), "",
           "## 3. Success criteria (main, fixed before the study, v31-plan 3.3)", "",
           criteria(main_c), "",
           "## 4. Time by place in the order (main)", "", positions(r[r.pgroup != "team"]), "",
           "Notes: n is small; report effect sizes and CIs, significance is not "
           "required (project guidelines). Unfavourable results are reported as they are."]
    (out / "report.md").write_text("\n".join(md), encoding="utf-8")
    print(f"wrote {out / 'report.md'}")


if __name__ == "__main__":
    main()
