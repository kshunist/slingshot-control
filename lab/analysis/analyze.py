"""Slingshot Lab 실험 로그 분석 (H1–H3, 정확도, 학습, 순서 효과).

사용법 (03_lab/analysis 에서):
    .venv/bin/python analyze.py --session main        # Lab v2 본 실험 (기본 --lab v2)
    .venv/bin/python analyze.py --session pilot       # v2 파일럿
    .venv/bin/python analyze.py --lab v1 --session pilot --version v1-badbba   # v1 로그
    .venv/bin/python analyze.py --lab v3 --session main   # Lab v3 (11/30 Experiment Day)

Lab v3 (--lab v3, logs/v3/experiment_log.csv, 2026-11-29): 세션 = 핵심(core, 4기법,
데스크탑 8개, 창 고르기 없음, Slingshot = node 호 layer 1) → D(창 전환, Mission Control
vs Slingshot, 데스크탑 8개에 창 0·1·1·1·1·2·3·4). H1–H3는 핵심 행으로(거리 등급
near 1–2 / mid 3–4 / far 5–8). D는 10절: 목표 종류(다른 데스크탑 / 다른 데스크탑의 창 /
같은 데스크탑의 창) × 기법, Slingshot의 창 개수·expansion 시간·뒤로 가기.

Lab v2 (logs/v2/experiment_log.csv): 핵심(module core) = 4기법 Linear · Mission
Control · Option+Tab · Slingshot, H1–H3는 핵심 행으로. 모듈 F(Slingshot만, 한 링에
데스크탑 6·8·10개)는 10절에서 따로: 개수 효과 + 같은 10개의 한 링 vs 두 링(핵심).
되돌아가기 이동(return = 1, A→B→A)은 11절에서 기법별로.

결과: out/<세션>_<version>/
    report.md        가설별 결과 + 보고서에 붙일 영어 문장
    tables/*.csv     참가자 × 조건(× 거리·블록) 평균
    fig_*.pdf/png    포스터·보고서용 그림 (흑백, 오차 막대 = 참가자 평균의 95% CI)
    id_map.csv       학번 ↔ P번호 대응표 (팀 내부용, 팀 밖 공유 금지)

집계 규칙 (00_shared/project-guidelines.md 4.2절):
    연습 블록 제외 → 이동 하나하나가 아니라 참가자 × 조건(× 요인) 평균으로 검정.
    거리 등급: near 1–2, mid 3–5, far 6+ 칸 (블록마다 3·3·2).
설문(TLX·SUS·선호)은 구글 폼 응답 CSV가 생기면 따로 붙입니다.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import logging

import matplotlib

matplotlib.use("Agg")
logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
logging.getLogger("fontTools").setLevel(logging.ERROR)
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from statsmodels.stats.power import TTestPower
from statsmodels.tools.sm_exceptions import ConvergenceWarning
import warnings

warnings.filterwarnings("ignore", category=ConvergenceWarning)  # huge dz: n/a
from scipy import stats

HERE = Path(__file__).resolve().parent
LOGS = {"v1": HERE.parent / "logs" / "v1" / "experiment_log.csv",   # moved here 2026-11-29
        "v2": HERE.parent / "logs" / "v2" / "experiment_log.csv",
        "v3": HERE.parent / "logs" / "v3" / "experiment_log.csv"}

COND = ["linear", "mission", "slingshot"]          # v2: configure() adds switcher
COND_LABEL = {"linear": "Linear swipe", "mission": "Mission Control", "slingshot": "Slingshot",
              "switcher": "Option+Tab"}
COND_SHORT = {"linear": "L", "mission": "M", "slingshot": "S", "switcher": "O"}
DIST = ["near", "mid", "far"]
PAIRS = [("slingshot", "linear"), ("slingshot", "mission"), ("mission", "linear")]
N_ORDERS = 6                                       # v1: 6 orders, v2/v3: 4 (Latin square)
DIST_BINS = [0, 2, 5, np.inf]                      # near 1–2 / mid 3–5 / far 6+ (v1, v2)
DIST_TICKS = ["Near\n(1–2)", "Mid\n(3–5)", "Far\n(6+)"]
FAR_TXT = "6+ spaces"

# Half Report 그림 3과 같은 흑백 스타일 (색 대신 회색 농도 + 선 모양 + 표식)
STYLE = {
    "linear": dict(color="0.55", linestyle="-", marker="s", linewidth=1.6),
    "mission": dict(color="0.30", linestyle="--", marker="^", linewidth=1.6),
    "switcher": dict(color="0.45", linestyle=":", marker="D", linewidth=1.6),
    "slingshot": dict(color="0.0", linestyle="-", marker="o", linewidth=2.4),
}


def configure(lab: str):
    """v2, v3: 4 techniques; planned comparisons S−L (H1), S−M (H3), S−O, M−L.
    v3: 8 desktops in a row (1–4, Home, 5–8), so far = 5+ slots."""
    global COND, PAIRS, N_ORDERS, DIST_BINS, DIST_TICKS, FAR_TXT
    if lab == "v3":
        DIST_BINS = [0, 2, 4, np.inf]
        DIST_TICKS = ["Near\n(1–2)", "Mid\n(3–4)", "Far\n(5+)"]
        FAR_TXT = "5+ spaces"
    if lab in ("v2", "v3"):
        COND = ["linear", "mission", "switcher", "slingshot"]
        PAIRS = [("slingshot", "linear"), ("slingshot", "mission"),
                 ("slingshot", "switcher"), ("mission", "linear")]
        N_ORDERS = 4


# ---------------------------------------------------------------- 형식 도우미
def p_thr(p: float) -> str:
    """수업 보고 형식: p 기준값 .05 .01 .005 .001 .0005 .0001."""
    if np.isnan(p):
        return "p = n/a"
    for t in (0.0001, 0.0005, 0.001, 0.005, 0.01, 0.05):
        if p < t:
            return f"p < {str(t)[1:]}"
    return "p > .05"


def f_str(F: float, d1: float, d2: float, p: float) -> str:
    d1s = f"{d1:g}" if float(d1).is_integer() else f"{d1:.2f}"
    d2s = f"{d2:g}" if float(d2).is_integer() else f"{d2:.2f}"
    if F < 1:
        return f"F({d1s}, {d2s}) = {F:.2f}, ns"
    return f"F({d1s}, {d2s}) = {F:.2f}, {p_thr(p)}"


def ci95(x) -> tuple[float, float]:
    x = np.asarray(x, float)
    x = x[~np.isnan(x)]
    if len(x) < 2:
        return (np.nan, np.nan)
    h = stats.t.ppf(0.975, len(x) - 1) * x.std(ddof=1) / np.sqrt(len(x))
    return (x.mean() - h, x.mean() + h)


def md_table(df: pd.DataFrame, floatfmt: str = ".2f") -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            cells.append(format(v, floatfmt) if isinstance(v, (float, np.floating)) and not np.isnan(v) else ("" if isinstance(v, float) and np.isnan(v) else str(v)))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


# ---------------------------------------------------------------- 데이터
def load(args) -> tuple[pd.DataFrame, pd.DataFrame, list[str], pd.DataFrame]:
    raw = pd.read_csv(args.log, dtype={"participant": str})
    notes = [f"원본 `{Path(args.log).name}`: {len(raw)}행, 참가자 {raw.participant.nunique()}명"]
    d = raw[raw.session.isin(args.session)]
    if d.empty:
        sys.exit(f"session {args.session} 행이 없습니다. 있는 값: {sorted(raw.session.unique())}")
    if args.all_versions:  # e.g. v3 main: early participants on older builds
        version = "+".join(sorted(set(d.version)))
        notes.append(f"모든 version 포함: {sorted(set(d.version))}")
    else:
        version = args.version or d.version.value_counts().idxmax()
        other = sorted(set(d.version) - {version})
        if other:
            notes.append(f"다른 version 행 제외: {other}")
        d = d[d.version == version]
    n_prac = int((d.practice == 1).sum())
    d = d[d.practice == 0].copy()
    notes.append(f"session {'+'.join(args.session)}, version {version}: 측정 {len(d)}행 (연습 {n_prac}행 제외)")
    if args.outlier_sd:  # slow outliers: time_s > mean + k·SD within participant × module × condition
        cell = ["participant", "condition"] + (["module"] if "module" in d.columns else [])
        g = d.groupby(cell)[args.dv]
        cut = g.transform("mean") + args.outlier_sd * g.transform("std")
        out_rows = d[d[args.dv] > cut]
        d = d[~(d[args.dv] > cut)].copy()
        notes.append(f"이상값 제외 (참가자 × 조건 평균 + {args.outlier_sd:g} SD 초과): {len(out_rows)}행 "
                     f"({len(out_rows) / (len(d) + len(out_rows)) * 100:.1f}%)"
                     + (", " + ", ".join(f"{r.condition} {r[args.dv]:.1f}s" for _, r in
                                          out_rows.sort_values(args.dv, ascending=False).head(5).iterrows())
                        + (" …" if len(out_rows) > 5 else "") if len(out_rows) else ""))
    mod = pd.DataFrame()
    if "module" in d.columns:  # v2: H1–H3 on the core, modules apart
        mod = d[d.module != "core"].copy()
        d = d[d.module == "core"].copy()
        notes.append(f"핵심(core) {len(d)}행, 모듈 {len(mod)}행 ("
                     + ", ".join(f"{m} {k}" for m, k in mod.module.value_counts().items()) + ")"
                     if len(mod) else f"핵심(core) {len(d)}행, 모듈 행 없음")

    # 학번 → P번호 (첫 세션 시각 순)
    # (core + modules: a participant may have module rows only, e.g. v3 D-only, 2026-12-01)
    both = pd.concat([d, mod]) if len(mod) else d
    first = both.groupby("participant").time.min().sort_values()
    pid = {s: f"P{i + 1}" for i, s in enumerate(first.index)}
    core_ids = set(d.participant)
    id_map = pd.DataFrame({"participant": list(pid), "pid": list(pid.values()),
                           "order": [both[both.participant == s].order.iloc[0] for s in pid],
                           "core": [s in core_ids for s in pid]})
    if not id_map.core.all():
        notes.append(f"모듈만 포함된 참가자: {list(id_map[~id_map.core].pid)} (핵심 분석에서 제외)")
    d["pid"] = d.participant.map(pid)
    if len(mod):
        mod["pid"] = mod.participant.map(pid)
        mod = mod[mod.pid.notna()]

    d["dist_class"] = pd.cut(d.distance, DIST_BINS, labels=DIST)
    order_list = d.order.str.split()
    d["position"] = [o.index(c) + 1 for o, c in zip(order_list, d.condition)]
    plen = d.path.fillna("").astype(str).str.split().str.len()
    minimal = np.where(d.condition == "linear", d.distance, 1)
    d["extra_visits"] = (plen - minimal).clip(lower=0)
    d["first_move"] = d.step == 1

    # 참가자마다 모든 칸이 있는지 확인
    counts = d.groupby(["pid", "condition"]).size().unstack(fill_value=0)
    short = counts[(counts.reindex(columns=COND, fill_value=0) == 0).any(axis=1)]
    if len(short):
        notes.append(f"**경고**: 조건이 빠진 참가자 {list(short.index)} → 해당 분석에서 제외")
        d = d[~d.pid.isin(short.index)]
    return d, id_map, notes + [f"version = **{version}**"], mod


def cell_means(d, dv, by):
    return d.groupby(["pid", *by], observed=True)[dv].mean().reset_index()


def balanced(agg, dv, factors):
    """모든 칸이 있는 참가자만 남김 (반복측정 ANOVA는 균형 자료 필요)."""
    need = int(np.prod([agg[f].nunique() for f in factors]))
    ok = agg.groupby("pid")[dv].count()
    return agg[agg.pid.isin(ok[ok == need].index)]


# ---------------------------------------------------------------- 검정
def _contrast(k: int) -> np.ndarray:
    """k 수준의 정규직교 대비 (k × (k−1)), 모든 열이 상수 벡터와 직교."""
    q, _ = np.linalg.qr(np.column_stack([np.ones(k), np.eye(k)[:, : k - 1]]))
    return q[:, 1:]


NAMES = {"condition": "Technique", "dist_class": "Distance", "block": "Block", "position": "Position",
         "units": "Unit count", "ret": "Return move", "target": "Target", "windows": "Window count"}


def rm_anova(agg, dv, within) -> list[dict]:
    """1·2원 반복측정 ANOVA (대비 변환 방식). 효과마다 오차항 = 효과 × 참가자.
    Greenhouse–Geisser ε와 보정 p, 부분 η²(ηp²)를 함께 계산."""
    agg = balanced(agg, dv, within)
    subs = sorted(agg.pid.unique())
    n = len(subs)
    if n < 2:
        return []
    levels = [sorted(agg[f].unique(), key=lambda v: (DIST.index(v) if v in DIST else COND.index(v) if v in COND
                                                     else TARGET.index(v) if v in TARGET else v)) for f in within]
    piv = agg.pivot_table(index="pid", columns=within, values=dv, observed=True)
    piv = piv.reindex(index=subs, columns=pd.MultiIndex.from_product(levels) if len(within) > 1 else levels[0])
    Y = piv.to_numpy(float)                    # n × 칸 수
    ks = [len(l) for l in levels]
    ones = [np.ones((k, 1)) / np.sqrt(k) for k in ks]
    cons = [_contrast(k) for k in ks]
    effects = []
    if len(within) == 1:
        effects.append((NAMES.get(within[0], within[0]), cons[0]))
    else:
        effects += [(NAMES.get(within[0], within[0]), np.kron(cons[0], ones[1])),
                    (NAMES.get(within[1], within[1]), np.kron(ones[0], cons[1])),
                    (f"{NAMES.get(within[0], within[0])} × {NAMES.get(within[1], within[1])}", np.kron(cons[0], cons[1]))]
    out = []
    for name, C in effects:
        Z = Y @ C                               # n × df
        df1 = C.shape[1]
        zbar = Z.mean(axis=0)
        ss_eff = n * float(zbar @ zbar)
        ss_err = float(((Z - zbar) ** 2).sum())
        df2 = df1 * (n - 1)
        F = (ss_eff / df1) / (ss_err / df2) if ss_err > 0 else np.inf
        p = float(stats.f.sf(F, df1, df2))
        tot = ss_eff + ss_err
        row = dict(source=name, F=F, df1=df1, df2=df2, p=p,
                   eta=ss_eff / tot if tot > 0 else float("nan"))
        if df1 > 1:
            S = np.cov(Z, rowvar=False)
            eps = float(np.trace(S) ** 2 / (df1 * np.trace(S @ S))) if np.trace(S @ S) > 0 else 1.0
            eps = min(1.0, max(eps, 1 / df1))
            row.update(eps=eps, p_gg=float(stats.f.sf(F, df1 * eps, df2 * eps)))
        out.append(row)
    return out


def anova_lines(rows) -> list[str]:
    if not rows:
        return ["(참가자가 2명 미만이라 검정 생략)"]
    lines = []
    for r in rows:
        gg = f"; Greenhouse–Geisser ε = {r['eps']:.2f}, p = {r['p_gg']:.3f}" if "p_gg" in r else ""
        lines.append(f"- {r['source']}: {f_str(r['F'], r['df1'], r['df2'], r['p'])} "
                     f"(p = {r['p']:.3f}, ηp² = {r['eta']:.2f}{gg})")
    return lines


def paired(wide: pd.DataFrame, a: str, b: str, k: int = 1) -> dict:
    x = wide[[a, b]].dropna()
    diff = x[a] - x[b]
    n = len(diff)
    if n < 2:
        return dict(a=a, b=b, n=n, diff=diff.mean() if n else np.nan, lo=np.nan, hi=np.nan, t=np.nan, p=np.nan, p_adj=np.nan, dz=np.nan)
    t, p = stats.ttest_rel(x[a], x[b])
    lo, hi = ci95(diff)
    sd = diff.std(ddof=1)
    return dict(a=a, b=b, n=n, diff=diff.mean(), lo=lo, hi=hi, t=t, p=p,
                p_adj=min(1.0, p * k), dz=diff.mean() / sd if sd > 0 else np.nan)


def pair_table(rows) -> pd.DataFrame:
    return pd.DataFrame([{
        "비교": f"{COND_SHORT[r['a']]} − {COND_SHORT[r['b']]}", "n": r["n"],
        "평균 차(초)": r["diff"], "95% CI": f"[{r['lo']:.2f}, {r['hi']:.2f}]",
        "t": r["t"], "p (Bonf.)": r["p_adj"], "dz": r["dz"]} for r in rows])


def n_for_power(dz: float) -> str:
    if np.isnan(dz) or dz == 0:
        return "n/a"
    try:
        n = TTestPower().solve_power(effect_size=abs(dz), alpha=0.05, power=0.8, alternative="two-sided")
        return "n/a" if np.isnan(n) else f"{int(np.ceil(n))}"
    except Exception:
        return "n/a"


# ---------------------------------------------------------------- 그림
def setup_fonts():
    plt.rcParams.update({
        "font.family": "sans-serif",
        "font.sans-serif": ["Helvetica", "Helvetica Neue", "Arial", "DejaVu Sans"],
        "font.size": 9, "axes.titlesize": 9, "axes.labelsize": 9,
        "xtick.labelsize": 8, "ytick.labelsize": 8, "legend.fontsize": 8,
        "pdf.fonttype": 42, "ps.fonttype": 42,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": "0.35", "axes.linewidth": 0.8,
        "xtick.color": "0.35", "ytick.color": "0.35",
        "axes.grid": True, "axes.grid.axis": "y", "grid.color": "0.88", "grid.linewidth": 0.6,
    })


def line_figure(agg, dv, xcol, xlevels, xlabels, xlabel, ylabel, path, n):
    fig, ax = plt.subplots(figsize=(3.6, 2.6))
    xs = np.arange(len(xlevels))
    offs = {c: (k - (len(COND) - 1) / 2) * 0.05 for k, c in enumerate(COND)}
    ends = []
    for c in COND:
        sub = agg[agg.condition == c]
        m, lo, hi = [], [], []
        for lv in xlevels:
            v = sub[sub[xcol] == lv][dv].values
            m.append(v.mean() if len(v) else np.nan)
            a, b = ci95(v)
            lo.append(a), hi.append(b)
        m, lo, hi = map(np.array, (m, lo, hi))
        st = STYLE[c]
        yerr = np.vstack([m - lo, hi - m]) if n >= 2 else None
        ax.errorbar(xs + offs[c], m, yerr=yerr, color=st["color"], linestyle=st["linestyle"],
                    marker=st["marker"], markersize=5, linewidth=st["linewidth"], capsize=2.5,
                    elinewidth=0.8, label=COND_LABEL[c], markeredgecolor="white", markeredgewidth=0.6)
        ends.append((m[-1], c))
    ax.set_ylim(bottom=0)
    # 오른쪽 끝 직접 이름표 (겹치면 위아래로 벌림)
    ends.sort()
    ymin, ymax = ax.get_ylim()
    gap = (ymax - ymin) * 0.075
    placed = []
    for y, c in ends:
        if np.isnan(y):
            continue
        if placed and y - placed[-1] < gap:
            y = placed[-1] + gap
        placed.append(y)
        ax.text(xs[-1] + 0.18, y, COND_LABEL[c], va="center", fontsize=7.5, color="0.15")
    ax.set_xlim(-0.3, len(xlevels) - 1 + 0.9)
    ax.set_xticks(xs, xlabels)
    ax.set_xlabel(xlabel)
    ax.set_ylabel(ylabel)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=len(COND), frameon=False,
              handlelength=2.0, columnspacing=1.0, fontsize=7)
    note = "Error bars: 95% CI of participant means" if n >= 2 else "n = 1 (no error bars)"
    fig.text(0.99, 0.01, f"{note}, n = {n}", ha="right", va="bottom", fontsize=6.5, color="0.4")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(path.with_suffix(".pdf"))
    fig.savefig(path.with_suffix(".png"), dpi=300)
    plt.close(fig)


# ---------------------------------------------------------------- v2 절
def v2_sections(d, mod, dv, out, n) -> list[str]:
    """10. F: layer-1 unit count (one ring) / 11. return moves."""
    R = []
    R += ["## 10. 모듈 F: 한 링(layer 1)의 단위 개수", ""]
    f = mod[(mod.module == "F") & (mod.condition == "slingshot")] if len(mod) else pd.DataFrame()
    if f.empty:
        R += ["(F 행 없음)", ""]
    else:
        f = f.copy()
        f["spaces"] = f.spaces.astype(int)
        counts = sorted(f.spaces.unique())
        pf = cell_means(f, dv, ["spaces"])
        pf.to_csv(out / "tables" / f"F_{dv}_by_spaces.csv", index=False)
        acc = f.groupby(["pid", "spaces"]).agg(err=("errors", "sum"), can=("cancels", "sum"),
                                                moves=(dv, "size")).reset_index()
        acc["error_pct"] = 100 * acc.err / acc.moves
        acc["cancel_pct"] = 100 * acc.can / acc.moves
        rows = []
        for k in counts:
            v = pf[pf.spaces == k][dv]
            lo, hi = ci95(v)
            a = acc[acc.spaces == k]
            rows.append({"단위 개수": k, "간격(°)": 180 / (k - 1), "평균(초)": v.mean(),
                         "95% CI": f"[{lo:.2f}, {hi:.2f}]", "오류율 %": a.error_pct.mean(),
                         "취소율 %": a.cancel_pct.mean(), "참가자": v.size})
        R += ["Slingshot, 데스크탑 6·8·10개가 모두 한 링에(당기는 길이 무관). 개수마다 측정 블록 2개.", "",
              md_table(pd.DataFrame(rows)), ""]
        R += [f"반복측정 ANOVA (단위 개수, DV = {dv}):", ""]
        R += anova_lines(rm_anova(pf.rename(columns={"spaces": "units"}), dv, ["units"]))
        for col, name in [("error_pct", "오류율"), ("cancel_pct", "취소율")]:
            w = acc.pivot(index="pid", columns="spaces", values=col).dropna()
            if len(w) >= 2 and w.values.std() > 0 and w.shape[1] >= 3:
                chi, p = stats.friedmanchisquare(*[w[c] for c in w.columns])
                R.append(f"- {name} Friedman: χ²({w.shape[1] - 1}) = {chi:.2f}, p = {p:.3f}")
        ws = pf.pivot(index="pid", columns="spaces", values=dv)
        if len(counts) >= 2:
            pr = paired(ws, counts[-1], counts[0])
            R.append(f"- {counts[-1]}개 − {counts[0]}개: {pr['diff']:+.2f}초, 95% CI [{pr['lo']:.2f}, {pr['hi']:.2f}], "
                     f"t({pr['n'] - 1}) = {pr['t']:.2f}, p = {pr['p']:.3f}")
        # same ten desktops: one ring (F, 10) vs two rings (core Slingshot)
        core10 = cell_means(d[d.condition == "slingshot"], dv, [])
        f10 = cell_means(f[f.spaces == 10], dv, [])
        both = core10.merge(f10, on="pid", suffixes=("_two", "_one"))
        if len(both) >= 2:
            diff = both[f"{dv}_one"] - both[f"{dv}_two"]
            lo, hi = ci95(diff)
            t, p = stats.ttest_rel(both[f"{dv}_one"], both[f"{dv}_two"])
            R.append(f"- 데스크탑 10개, 한 링(F) − 두 링(핵심 Slingshot): {diff.mean():+.2f}초, 95% CI [{lo:.2f}, {hi:.2f}], "
                     f"t({len(both) - 1}) = {t:.2f}, p = {p:.3f} (블록 순서가 다르므로 참고: 핵심이 늘 먼저)")
        R.append("")
        # figure: time by unit count
        fig, ax = plt.subplots(figsize=(3.0, 2.4))
        m = [pf[pf.spaces == k][dv].mean() for k in counts]
        cis = [ci95(pf[pf.spaces == k][dv]) for k in counts]
        yerr = np.array([[mm - c[0] for mm, c in zip(m, cis)], [c[1] - mm for mm, c in zip(m, cis)]]) if n >= 2 else None
        ax.errorbar(range(len(counts)), m, yerr=yerr, color="0.0", marker="o", linewidth=2.0, capsize=2.5,
                    markeredgecolor="white", markeredgewidth=0.6)
        ax.set_xticks(range(len(counts)), [f"{k}\n({180 / (k - 1):.0f}°)" for k in counts])
        ax.set_xlabel("Units on one ring (spacing)")
        ax.set_ylabel("Completion time (s)" if dv == "time_s" else "Selection time (s)")
        ax.set_ylim(bottom=0)
        fig.text(0.99, 0.01, f"Slingshot only, n = {n}", ha="right", va="bottom", fontsize=6.5, color="0.4")
        fig.tight_layout(rect=(0, 0.03, 1, 1))
        fig.savefig(out / f"fig_F_{dv}_by_units.pdf")
        fig.savefig(out / f"fig_F_{dv}_by_units.png", dpi=300)
        plt.close(fig)
        R += [f"- 그림 `fig_F_{dv}_by_units.pdf/png`", ""]

    R += return_section(d, dv, out)
    return R


def return_section(d, dv, out) -> list[str]:
    """11. return moves (A→B→A) per technique, Option+Tab recency rank."""
    R = []
    R += ["## 11. 되돌아가기 이동 (A→B→A, Option+Tab 최근 순위 1)", "",
          "블록마다 8이동 중 2개가 두 단계 전 항목으로 돌아갑니다. Option+Tab은 이때 Tab 한 번이면 되므로 기법별로 나눠 봅니다.", ""]
    if "return" in d.columns:
        pr = cell_means(d, dv, ["condition", "return"])
        pr.to_csv(out / "tables" / f"{dv}_by_condition_return.csv", index=False)
        g = pr.groupby(["condition", "return"])[dv].mean().unstack().reindex(index=COND)
        g.columns = ["다른 이동" if c == 0 else "되돌아가기" for c in g.columns]
        g = g.reset_index().rename(columns={"condition": "조건"})
        g["조건"] = g["조건"].map(COND_LABEL)
        R += [md_table(g), ""]
        R += anova_lines(rm_anova(pr.rename(columns={"return": "ret"}), dv, ["condition", "ret"]))
        if "mru_rank" in d.columns:
            sw = d[d.condition == "switcher"].copy()
            sw["rank"] = pd.to_numeric(sw.mru_rank, errors="coerce")
            sw = sw.dropna(subset=["rank"])
            if len(sw):
                sw["rank_class"] = pd.cut(sw["rank"], [-1, 1, 3, 99], labels=["1", "2–3", "4+"])
                rt = sw.groupby("rank_class", observed=True).agg(평균=(dv, "mean"), 이동수=(dv, "size")).reset_index()
                R += ["", "Option+Tab: 목표의 최근 순위별 시간 (이동 단위, 참고)", "",
                      md_table(rt.rename(columns={"rank_class": "순위", "평균": "평균(초)", "이동수": "이동 수"})), ""]
    R.append("")
    return R


# ---------------------------------------------------------------- v3 절
TARGET = ["desktop", "other_window", "same_window"]
TARGET_LABEL = {"desktop": "Desktop", "other_window": "Window, other desktop",
                "same_window": "Window, same desktop"}
TARGET_KO = {"desktop": "다른 데스크탑", "other_window": "다른 데스크탑의 창",
             "same_window": "같은 데스크탑의 창"}


def v3_windows(mod, dv, out, n) -> list[str]:
    """10. D (windows): Mission Control vs Slingshot by target kind; Slingshot
    by window count, expansion time and backs."""
    R = ["## 10. 창 전환 (D): Mission Control vs Slingshot", ""]
    w = mod[mod.module == "D"].copy() if len(mod) else pd.DataFrame()
    if w.empty:
        return R + ["(D 행 없음)", ""]
    w["n_win"] = pd.to_numeric(w.n_windows, errors="coerce").fillna(0).astype(int)
    w["target"] = np.where(w.n_win <= 1, "desktop",
                           np.where(w.distance == 0, "same_window", "other_window"))
    techs = [c for c in ("mission", "slingshot") if c in set(w.condition)]
    R += ["목표 종류: **다른 데스크탑**(창 0–1개인 데스크탑 = 데스크탑만 고르면 됨), "
          "**다른 데스크탑의 창**(창 2–4개인 데스크탑의 창), **같은 데스크탑의 창**(지금 데스크탑의 다른 창). "
          "Slingshot은 창을 고를 때 layer 2를 펼침(expansion).", ""]

    # overall MC vs Slingshot
    pw = cell_means(w, dv, ["condition"])
    pw.to_csv(out / "tables" / f"D_{dv}_by_condition.csv", index=False)
    wide = pw.pivot(index="pid", columns="condition", values=dv).reindex(columns=techs)
    rows = []
    for c in techs:
        v = wide[c].dropna()
        lo, hi = ci95(v)
        rows.append({"조건": COND_LABEL[c], "평균(초)": v.mean(), "95% CI": f"[{lo:.2f}, {hi:.2f}]",
                     "참가자": v.size})
    R += [md_table(pd.DataFrame(rows)), ""]
    if len(techs) == 2:
        pr = paired(wide, "slingshot", "mission")
        if pr["n"] >= 2:
            R += [f"- Slingshot − MC: {pr['diff']:+.2f}초, 95% CI [{pr['lo']:.2f}, {pr['hi']:.2f}], "
                  f"t({pr['n'] - 1}) = {pr['t']:.2f}, p = {pr['p']:.3f}, dz = {pr['dz']:.2f} "
                  f"(80% 검정력 필요 n = {n_for_power(pr['dz'])})", ""]

    # technique × target kind
    pt = cell_means(w, dv, ["condition", "target"])
    pt.to_csv(out / "tables" / f"D_{dv}_by_condition_target.csv", index=False)
    g = pt.groupby(["condition", "target"])[dv].mean().unstack().reindex(index=techs, columns=TARGET)
    g.columns = [TARGET_KO[c] for c in g.columns]
    g = g.reset_index().rename(columns={"condition": "조건"})
    g["조건"] = g["조건"].map(COND_LABEL)
    R += ["목표 종류별 평균(초):", "", md_table(g), "",
          f"반복측정 ANOVA (Technique × Target, DV = {dv}; 모든 칸이 있는 참가자만):", ""]
    R += anova_lines(rm_anova(pt, dv, ["condition", "target"])) + [""]
    for t in TARGET:
        ww = pt[pt.target == t].pivot(index="pid", columns="condition", values=dv)
        if set(techs) <= set(ww.columns) and len(techs) == 2:
            pr = paired(ww, "slingshot", "mission", k=len(TARGET))
            if pr["n"] >= 2:
                R.append(f"- {TARGET_KO[t]}: Slingshot − MC {pr['diff']:+.2f}초, 95% CI [{pr['lo']:.2f}, {pr['hi']:.2f}], "
                         f"t({pr['n'] - 1}) = {pr['t']:.2f}, Bonferroni p = {pr['p_adj']:.3f}")
    R.append("")

    # accuracy
    acc = w.groupby(["pid", "condition"]).agg(err=("errors", "sum"), can=("cancels", "sum"),
                                               act=("actions", "mean"), moves=(dv, "size")).reset_index()
    acc["error_pct"] = 100 * acc.err / acc.moves
    acc["cancel_pct"] = 100 * acc.can / acc.moves
    acc.to_csv(out / "tables" / "D_accuracy_by_condition.csv", index=False)
    R += ["정확도와 동작 수:", "", md_table(pd.DataFrame([{
        "조건": COND_LABEL[c], "오류율 %": acc[acc.condition == c].error_pct.mean(),
        "취소율 %": acc[acc.condition == c].cancel_pct.mean(),
        "이동당 동작 수": acc[acc.condition == c].act.mean()} for c in techs])), ""]

    # learning: technique × block (time, errors, cancels) — 2026-12-01, poster Fig. 6
    pb = cell_means(w, dv, ["condition", "block"])
    ab = w.groupby(["pid", "condition", "block"]).agg(err=("errors", "sum"), can=("cancels", "sum"),
                                                      moves=(dv, "size")).reset_index()
    pb = pb.merge(ab.assign(error_pct=100 * ab.err / ab.moves, cancel_pct=100 * ab.can / ab.moves)
                  [["pid", "condition", "block", "error_pct", "cancel_pct"]], on=["pid", "condition", "block"])
    pb.to_csv(out / "tables" / f"D_{dv}_by_condition_block.csv", index=False)
    bt = pb.groupby(["condition", "block"])[[dv, "error_pct", "cancel_pct"]].mean()
    R += ["블록별 (시간 초 / 오류율 % / 취소율 %):", "",
          md_table(pd.DataFrame([{"조건": COND_LABEL[c], **{
              f"블록 {b}": f"{bt.loc[(c, b), dv]:.2f} / {bt.loc[(c, b), 'error_pct']:.1f} / "
                           f"{bt.loc[(c, b), 'cancel_pct']:.1f}"
              for b in sorted(pb.block.unique()) if (c, b) in bt.index}} for c in techs])), "",
          "Technique × Block (시간):", ""]
    R += anova_lines(rm_anova(pb, dv, ["condition", "block"])) + [""]

    # Slingshot: window count, expansion, backs
    s = w[(w.condition == "slingshot") & (w.target != "desktop")].copy()
    if len(s):
        s["open_s"] = pd.to_numeric(s.open_s, errors="coerce")
        for col in ("backs", "snap_changes"):
            s[col] = pd.to_numeric(s[col], errors="coerce")
        ps = s.groupby(["pid", "n_win"]).agg(t=(dv, "mean"), open=("open_s", "mean"),
                                             backs=("backs", "mean"), snaps=("snap_changes", "mean"),
                                             err=("errors", "mean")).reset_index()
        ps.to_csv(out / "tables" / f"D_slingshot_{dv}_by_windows.csv", index=False)
        tab = ps.groupby("n_win").agg(평균초=("t", "mean"), expansion까지=("open", "mean"),
                                      뒤로=("backs", "mean"), 붙은노드변경=("snaps", "mean"),
                                      오류=("err", "mean"), 참가자=("pid", "nunique")).reset_index()
        tab["n_win"] = tab.n_win.astype(str)
        tab["참가자"] = tab["참가자"].astype(str)
        tab = tab.rename(columns={"n_win": "창 개수", "평균초": "평균(초)", "expansion까지": "expansion까지(초)",
                                  "뒤로": "뒤로/이동", "붙은노드변경": "노드 변경/이동", "오류": "오류/이동"})
        R += ["Slingshot, 창 목표만: 데스크탑의 창 개수별 (expansion까지 = 지시~layer 2가 펼쳐진 시각, "
              "뒤로 = layer 1로 돌아간 횟수):", "", md_table(tab), ""]
        R += anova_lines(rm_anova(ps.rename(columns={"n_win": "windows", "t": dv}), dv, ["windows"])) + [""]
        opened = s.open_s.notna().mean()
        R.append(f"- 창 목표 중 layer 2를 펼친 이동 {100 * opened:.0f}%, "
                 f"expansion 방식 {', '.join(sorted(set(s.open_mode.astype(str))))}")
        R.append("")

    # figure: time by target kind, MC vs Slingshot
    fig, ax = plt.subplots(figsize=(3.4, 2.5))
    xs = np.arange(len(TARGET))
    for k, c in enumerate(techs):
        st = STYLE[c]
        m = [pt[(pt.condition == c) & (pt.target == t)][dv].mean() for t in TARGET]
        cis = [ci95(pt[(pt.condition == c) & (pt.target == t)][dv]) for t in TARGET]
        yerr = (np.array([[a - lo for a, (lo, _) in zip(m, cis)], [hi - a for a, (_, hi) in zip(m, cis)]])
                if n >= 2 else None)
        ax.errorbar(xs + (k - 0.5) * 0.08, m, yerr=yerr, color=st["color"], linestyle=st["linestyle"],
                    marker=st["marker"], markersize=5, linewidth=st["linewidth"], capsize=2.5,
                    elinewidth=0.8, label=COND_LABEL[c], markeredgecolor="white", markeredgewidth=0.6)
    ax.set_xticks(xs, ["Desktop", "Window,\nother desktop", "Window,\nsame desktop"])
    ax.set_ylabel("Completion time (s)" if dv == "time_s" else "Selection time (s)")
    ax.set_ylim(bottom=0)
    ax.legend(loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, frameon=False, fontsize=7)
    fig.text(0.99, 0.01, f"Windows part, n = {n}", ha="right", va="bottom", fontsize=6.5, color="0.4")
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    fig.savefig(out / f"fig_D_{dv}_by_target.pdf")
    fig.savefig(out / f"fig_D_{dv}_by_target.png", dpi=300)
    plt.close(fig)
    R += [f"- 그림 `fig_D_{dv}_by_target.pdf/png`: 목표 종류별 시간, MC vs Slingshot", ""]

    return R


# ---------------------------------------------------------------- 본체
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lab", choices=["v1", "v2", "v3"], default="v2", help="어느 Lab의 로그 (기본 v2)")
    ap.add_argument("--log", default=None, help="기본: --lab의 experiment_log.csv")
    ap.add_argument("--session", nargs="+", default=["pilot"], help="pilot / main / tune / test (여러 개 가능)")
    ap.add_argument("--version", default=None, help="기본: 가장 많은 version")
    ap.add_argument("--all-versions", action="store_true",
                    help="version이 달라도 모두 포함 (v3 main: 사용자 결정 2026-11-30)")
    ap.add_argument("--dv", default="time_s", choices=["time_s", "select_s"])
    ap.add_argument("--margin", type=float, default=0.2, help="H3 비열등 허용 차이(초)")
    ap.add_argument("--outlier-sd", type=float, default=0,
                    help="참가자 × 조건 평균 + k·SD보다 느린 이동 제외 (예: 3, 기본 0 = 제외 없음)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    configure(args.lab)
    args.log = args.log or str(LOGS[args.lab])

    d, id_map, notes, mod = load(args)
    dv = args.dv
    version = "all-versions" if args.all_versions else d.version.iloc[0]
    out = Path(args.out) if args.out else HERE / "out" / f"{args.lab}_{'+'.join(args.session)}_{version}"
    (out / "tables").mkdir(parents=True, exist_ok=True)
    id_map.to_csv(out / "id_map.csv", index=False)
    n = d.pid.nunique()
    R = []  # report lines
    R += [f"# Slingshot Lab 분석 결과 ({'+'.join(args.session)}, {version})", "",
          f"> 자동 생성: `analysis/analyze.py`. DV = `{dv}` (초). 검정은 참가자 × 조건(× 요인) 평균으로. "
          f"참가자 {n}명이면 오차 자유도가 작아 p값보다 **효과 크기와 95% CI**를 먼저 봅니다.", ""]
    R += ["## 0. 데이터", ""] + [f"- {x}" for x in notes]
    R += [f"- 참가자 {n}명, 조건 순서: " + ", ".join(
        f"{r.pid} = {'→'.join(COND_SHORT[c] for c in r.order.split())}" for r in id_map[id_map.core].itertuples()), ""]

    # ---- 1. 기술 통계
    pc = cell_means(d, dv, ["condition"])
    wide = pc.pivot(index="pid", columns="condition", values=dv).reindex(columns=COND)
    wide.to_csv(out / "tables" / f"{dv}_by_condition.csv")
    desc = []
    for c in COND:
        v = wide[c].dropna()
        lo, hi = ci95(v)
        trials = d[d.condition == c][dv]
        desc.append({"조건": COND_LABEL[c], "평균": v.mean(), "SD": v.std(ddof=1) if len(v) > 1 else np.nan,
                     "95% CI": f"[{lo:.2f}, {hi:.2f}]", "중앙값(이동)": trials.median(), "이동 수": len(trials)})
    pcd = cell_means(d, dv, ["condition", "dist_class"])
    pcd.to_csv(out / "tables" / f"{dv}_by_condition_distance.csv", index=False)
    grid = pcd.groupby(["condition", "dist_class"], observed=True)[dv].mean().unstack().reindex(index=COND, columns=DIST)
    gtab = grid.reset_index().rename(columns={"condition": "조건"})
    gtab["조건"] = gtab["조건"].map(COND_LABEL)
    fastest = wide.idxmin(axis=1).value_counts()
    R += ["## 1. 기술 통계", "", "SD·CI는 참가자 평균 사이 값입니다.", "", md_table(pd.DataFrame(desc)), "",
          "거리 등급별 평균(초):", "", md_table(gtab), "",
          "가장 빠른 조건(참가자 수): " + ", ".join(f"{COND_LABEL[c]} {k}명" for c, k in fastest.items()), ""]

    # ---- 2. H1 + H2 (Technique × Distance)
    R += ["## 2. H1·H2: Technique × Distance 반복측정 ANOVA", ""]
    a2 = rm_anova(pcd, dv, ["condition", "dist_class"])
    R += anova_lines(a2) + [""]
    R += [f"거리 등급마다 사후 비교 (대응 t, 등급 안 {len(PAIRS)}쌍 Bonferroni):", ""]
    h1_far = None
    for dc in DIST:
        w = pcd[pcd.dist_class == dc].pivot(index="pid", columns="condition", values=dv)
        rows = [paired(w, a, b, k=len(PAIRS)) for a, b in PAIRS]
        if dc == "far":
            h1_far = rows[0]
        R += [f"**{dc}**", "", md_table(pair_table(rows)), ""]

    # H2: 참가자마다 time ~ distance 기울기
    slopes = []
    for (p, c), g in d.groupby(["pid", "condition"]):
        if g.distance.nunique() > 1:
            slopes.append({"pid": p, "condition": c, "slope": np.polyfit(g.distance, g[dv], 1)[0]})
    sl = pd.DataFrame(slopes).pivot(index="pid", columns="condition", values="slope").reindex(columns=COND)
    sl.to_csv(out / "tables" / f"{dv}_slope_by_condition.csv")
    srows = []
    for c in COND:
        v = sl[c].dropna()
        lo, hi = ci95(v)
        t, p = stats.ttest_1samp(v, 0) if len(v) > 1 else (np.nan, np.nan)
        srows.append({"조건": COND_LABEL[c], "칸당 기울기(초)": v.mean(), "95% CI": f"[{lo:.3f}, {hi:.3f}]",
                      "0과 비교 p": p})
    sp = paired(sl, "linear", "slingshot")
    R += ["**H2 보조: 참가자별 회귀 `time ~ distance`의 기울기**", "", md_table(pd.DataFrame(srows), ".3f"), "",
          f"- Linear − Slingshot 기울기 차: {sp['diff']:.3f}초/칸, 95% CI [{sp['lo']:.3f}, {sp['hi']:.3f}], "
          f"t({sp['n'] - 1}) = {sp['t']:.2f}, p = {sp['p']:.3f}", ""]

    # ---- 3. H3 비열등성 + 동작 수
    R += ["## 3. H3: Slingshot vs Mission Control", ""]
    x = wide[["slingshot", "mission"]].dropna()
    diff = x.slingshot - x.mission
    if len(diff) >= 2:
        lo90, hi90 = stats.t.interval(0.90, len(diff) - 1, loc=diff.mean(), scale=stats.sem(diff))
        verdict = ("비열등 성립 (90% CI 상한 < 허용 차이)" if hi90 < args.margin else "비열등 미확인 (90% CI 상한 ≥ 허용 차이)")
        R += [f"- 차이 (Slingshot − MC): {diff.mean():.2f}초, 90% CI [{lo90:.2f}, {hi90:.2f}], 허용 차이 +{args.margin:.2f}초 → **{verdict}**",
              "  - TOST 한쪽 검정(α = .05)과 같음: 90% CI 상한이 허용 차이보다 작으면 'Slingshot이 MC보다 허용 차이 이상 느리지 않다'."]
    pa = cell_means(d, "actions", ["condition"])
    R += ["", "이동당 동작 수 (actions):", ""] + anova_lines(rm_anova(pa, "actions", ["condition"]))
    wa = pa.pivot(index="pid", columns="condition", values="actions").reindex(columns=COND)
    R += ["", md_table(pd.DataFrame([{"조건": COND_LABEL[c], "평균 동작 수": wa[c].mean()} for c in COND])), ""]

    # ---- 4. 정확도
    R += ["## 4. 정확도", "",
          "- 오류율 = errors 합 / 이동 수, 취소율 = cancels 합 / 이동 수 (참가자별 %).",
          "- 추가 방문 = path 길이 − 최소 길이(Linear는 거리, MC·Slingshot은 1). 목표가 아닌 공간에 잘못 내린 횟수(overshoot 포함).", ""]
    acc = d.groupby(["pid", "condition"]).agg(err=("errors", "sum"), can=("cancels", "sum"),
                                               extra=("extra_visits", "mean"), moves=(dv, "size")).reset_index()
    acc["error_pct"] = 100 * acc.err / acc.moves
    acc["cancel_pct"] = 100 * acc.can / acc.moves
    acc.to_csv(out / "tables" / "accuracy_by_condition.csv", index=False)
    arows = []
    for c in COND:
        s = acc[acc.condition == c]
        arows.append({"조건": COND_LABEL[c], "오류율 %": s.error_pct.mean(), "취소율 %": s.cancel_pct.mean(),
                      "이동당 추가 방문": s.extra.mean()})
    R += [md_table(pd.DataFrame(arows)), ""]
    for col, name in [("error_pct", "오류율"), ("cancel_pct", "취소율")]:
        w = acc.pivot(index="pid", columns="condition", values=col).reindex(columns=COND).dropna()
        if len(w) >= 2 and w.values.std() > 0:
            try:
                chi, p = stats.friedmanchisquare(*[w[c] for c in COND])
                R.append(f"- {name} Friedman: χ²({len(COND) - 1}) = {chi:.2f}, p = {p:.3f}")
            except ValueError:
                R.append(f"- {name} Friedman: 계산 불가(값이 모두 같음)")
    R.append("")

    # ---- 5. 학습 (Technique × Block)
    R += ["## 5. 학습 곡선: Technique × Block", ""]
    pb = cell_means(d, dv, ["condition", "block"])
    pb.to_csv(out / "tables" / f"{dv}_by_condition_block.csv", index=False)
    R += anova_lines(rm_anova(pb, dv, ["condition", "block"]))
    btab = pb.groupby(["condition", "block"])[dv].mean().unstack().reindex(index=COND)
    btab.columns = [f"블록 {b}" for b in btab.columns]
    btab = btab.reset_index().rename(columns={"condition": "조건"})
    btab["조건"] = btab["조건"].map(COND_LABEL)
    R += ["", md_table(btab), ""]

    # ---- 6. 순서 효과
    R += ["## 6. 순서 효과", ""]
    pp = cell_means(d, dv, ["position"])
    R += [f"조건을 몇 번째로 했는지(1–{len(COND)}번째)에 따른 시간 — 조건과 섞여 있으므로 {N_ORDERS}가지 순서가 고르게 채워졌을 때 의미가 있습니다.", ""]
    R += anova_lines(rm_anova(pp, dv, ["position"]))
    R += ["", md_table(pp.groupby("position")[dv].mean().reset_index().astype({"position": str}).rename(columns={"position": "순서 위치", dv: "평균(초)"})), ""]
    ocount = id_map[id_map.core].order.value_counts()
    R.append(f"- 순서별 참가자 수: " + ", ".join(f"{'→'.join(COND_SHORT[c] for c in o.split())} {k}명" for o, k in ocount.items())
             + f" ({N_ORDERS}가지 중 {len(ocount)}가지). 순서 집단(between) 검정은 순서마다 2명 이상일 때 추가합니다.")
    R.append("")

    # ---- 7. 민감도: 블록 첫 이동 제외
    R += ["## 7. 민감도 분석: 블록 첫 이동(카운트다운 직후) 제외", ""]
    d2 = d[~d.first_move]
    w2 = cell_means(d2, dv, ["condition"]).pivot(index="pid", columns="condition", values=dv).reindex(columns=COND)
    R += [md_table(pd.DataFrame([{"조건": COND_LABEL[c], "전체": wide[c].mean(), "첫 이동 제외": w2[c].mean(),
                                  "첫 이동만": d[d.first_move & (d.condition == c)][dv].mean()} for c in COND])), ""]
    R += anova_lines(rm_anova(cell_means(d2, dv, ["condition"]), dv, ["condition"])) + [""]

    # ---- 8. 조건 주효과 + 효과 크기 → 본 실험 인원
    R += ["## 8. 조건 주효과와 본 실험 인원 계산", ""]
    R += anova_lines(rm_anova(pc, dv, ["condition"]))
    if len(wide.dropna()) >= 2:
        w_all = wide.dropna()
        chi, p = stats.friedmanchisquare(*[w_all[c] for c in COND])
        R.append(f"- Friedman (비모수 대안): χ²({len(COND) - 1}) = {chi:.2f}, p = {p:.3f}")
    rows = [paired(wide, a, b, k=len(PAIRS)) for a, b in PAIRS]
    t = pair_table(rows)
    t["80% 검정력 필요 n"] = [n_for_power(r["dz"]) for r in rows]
    R += ["", md_table(t), "",
          "- 필요 n = 대응 t(양측 α = .05, 검정력 .80)에서 이 효과 크기(dz)를 잡는 데 필요한 참가자 수. "
          "참가자가 적을 때 dz는 크게 흔들리므로 참고만 합니다.", ""]

    # ---- 9. 보고서용 영어 문장
    R += ["## 9. 보고서용 문장 (초안, 숫자 확인 후 사용)", ""]
    m = wide.mean()
    s_vs_l = 100 * (1 - m.slingshot / m.linear)
    s_vs_m = 100 * (1 - m.slingshot / m.mission)
    main_eff = next((r for r in rm_anova(pc, dv, ["condition"])), None)
    inter = next((r for r in a2 if "×" in r["source"]), None)
    o_txt = f"{m.switcher:.2f} s for Option+Tab, " if "switcher" in COND else ""
    R.append(f"- Mean {'completion' if dv == 'time_s' else 'selection'} time was {m.slingshot:.2f} s for Slingshot, "
             f"{m.mission:.2f} s for Mission Control, {o_txt}and {m.linear:.2f} s for Linear swipe "
             f"({s_vs_l:.0f}% less than Linear swipe and {s_vs_m:.0f}% less than Mission Control)"
             + (f"; the effect of technique was {'significant' if main_eff['p'] < .05 else 'not significant'} "
                f"({f_str(main_eff['F'], main_eff['df1'], main_eff['df2'], main_eff['p'])})." if main_eff else "."))
    if inter:
        R.append(f"- The Technique × Distance interaction was {'significant' if inter['p'] < .05 else 'not significant'} "
                 f"({f_str(inter['F'], inter['df1'], inter['df2'], inter['p'])}): time increased by "
                 f"{sl.linear.mean():.2f} s per space for Linear swipe and {sl.slingshot.mean():+.2f} s per space for Slingshot.")
    if h1_far and not np.isnan(h1_far["t"]):
        R.append(f"- For far moves ({FAR_TXT}), Slingshot was {-h1_far['diff']:.2f} s faster than Linear swipe "
                 f"(95% CI [{-h1_far['hi']:.2f}, {-h1_far['lo']:.2f}], t({h1_far['n'] - 1}) = {abs(h1_far['t']):.2f}, "
                 f"Bonferroni-corrected {p_thr(h1_far['p_adj'])}).")
    R.append("")

    setup_fonts()
    if args.lab == "v2":
        R += v2_sections(d, mod, dv, out, n)
    elif args.lab == "v3":
        R += v3_windows(mod, dv, out, n) + return_section(d, dv, out)

    # ---- 그림
    line_figure(pcd, dv, "dist_class", DIST, DIST_TICKS,
                "Distance (spaces)", "Completion time (s)" if dv == "time_s" else "Selection time (s)",
                out / f"fig_{dv}_by_distance", n)
    line_figure(pb, dv, "block", sorted(pb.block.unique()), [f"{b}" for b in sorted(pb.block.unique())],
                "Measured block", "Completion time (s)" if dv == "time_s" else "Selection time (s)",
                out / f"fig_{dv}_by_block", n)
    R += ["## 그림", "", f"- `fig_{dv}_by_distance.pdf/png`: 거리 등급별 시간 (포스터·보고서 그림 3 후보)",
          f"- `fig_{dv}_by_block.pdf/png`: 블록별 학습 곡선", ""]

    (out / "report.md").write_text("\n".join(R), encoding="utf-8")
    print(f"→ {out}/report.md  (참가자 {n}명, 측정 {len(d)}행)")


if __name__ == "__main__":
    main()
