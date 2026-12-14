"""실험실 「누가 집행하고 무엇을 재나」 집행률 분석 → data/lab/execution.json

전 부처 세부사업 설명자료(desc/*.json.gz)의 비목별 예산현액·집행·불용으로
집행유형(build_lab_delivery.py와 같은 분류)에 따라 집행 지표가 어떻게 달라지는지 본다.
  - 2026년 7월말 집행률 = 2026 집행액(7월말) / 2026 예산현액
  - 2025년 불용률     = 2025 불용액 / 2025 예산현액
회귀: 지표 ~ 집행유형(기준: 직접) + log(2025 예산현액) + 신규사업 + 소관 고정효과, 소관 단위 군집 표준오차
사용법: python scripts/build_lab_execution.py
"""
import gzip, json, glob, os, re, sys, datetime
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from collections import defaultdict
import numpy as np
from build_lab_delivery import ROOT, SOC, tbl_after, kind_of, num, yn

TYPES = ["직접", "개인급여", "자치단체이전", "민간보조·위탁", "출연", "기타"]


def load():
    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, "desc", "*.json.gz"))):
        d = json.load(gzip.open(f))
        bl = d.get("blocks", [])
        t = tbl_after(bl, ["비목별예산내역", "비목별계획내역"])
        if not t:
            continue
        mix, s = defaultdict(float), defaultdict(float)
        for r in t[1:]:
            m = re.search(r"\((\d{3}-\d{2})\)", r[0])
            if not m or len(r) != 10:
                continue
            v = [num(x) for x in r[1:]]
            w = v[8] if v[8] is not None else v[5]
            if w and w > 0:
                mix[kind_of(m.group(1))] += w
            for k, i in (("cur25", 1), ("ex25", 2), ("un25", 4), ("cur26", 6), ("ex26", 7)):
                if v[i] is not None:
                    s[k] += v[i]
        if not mix or s["cur25"] <= 0:
            continue
        nt = tbl_after(bl, ["사업성격"])
        new = bool(nt and len(nt) >= 2 and yn(dict(zip([h.replace(" ", "") for h in nt[0]], nt[1])).get("신규", "")))
        un = s["un25"] / s["cur25"]
        ex = s["ex25"] / s["cur25"]
        if ex > 1.2 or un < -0.01:
            continue
        pace = s["ex26"] / s["cur26"] if s["cur26"] > 0 else None
        if pace is not None and not (0 <= pace <= 1.2):
            pace = None
        rows.append({"m": d.get("ministry", ""), "t": max(mix, key=mix.get), "soc": d.get("ministry") in SOC,
                     "un": un, "pace": pace, "lsize": float(np.log1p(s["cur25"])), "new": int(new)})
    return rows


def ols_cluster(y, X, g):
    b, *_ = np.linalg.lstsq(X, y, rcond=None)
    e = y - X @ b
    XtXi = np.linalg.pinv(X.T @ X)
    meat = np.zeros((X.shape[1], X.shape[1]))
    for c in np.unique(g):
        s = X[g == c].T @ e[g == c]
        meat += np.outer(s, s)
    G, n, k = len(np.unique(g)), len(y), X.shape[1]
    V = XtXi @ meat @ XtXi * (G / (G - 1)) * ((n - 1) / (n - k))
    return b, np.sqrt(np.clip(np.diag(V), 0, None))


def reg(rows, yk):
    rows = [r for r in rows if r[yk] is not None]
    ms = sorted({r["m"] for r in rows})
    cols = TYPES[1:] + ["lsize", "new"] + ms[1:]
    X = np.array([[1.0] + [float(r["t"] == t) for t in TYPES[1:]] + [r["lsize"], r["new"]] + [float(r["m"] == m) for m in ms[1:]] for r in rows])
    y = np.array([r[yk] for r in rows])
    g = np.array([ms.index(r["m"]) for r in rows])
    b, se = ols_cluster(y, X, g)
    out = {t: {"b": round(float(b[i + 1]), 4), "se": round(float(se[i + 1]), 4)} for i, t in enumerate(TYPES[1:])}
    return {"n": len(rows), "ministries": len(ms), "coef": out}


def med(v):
    v = sorted(x for x in v if x is not None)
    return round(v[len(v) // 2], 4) if v else None


def main():
    rows = load()
    groups = {"사회부처": [r for r in rows if r["soc"]], "그 외 부처": [r for r in rows if not r["soc"]]}
    desc = {gname: {t: {"n": sum(1 for r in g if r["t"] == t and r["pace"] is not None),
                       "pace": med([r["pace"] for r in g if r["t"] == t]),
                       "un": med([r["un"] for r in g if r["t"] == t])} for t in TYPES} for gname, g in groups.items()}
    out = {"built": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d"),
           "types": TYPES, "median": desc,
           "reg": {"pace": {"사회부처": reg(groups["사회부처"], "pace"), "전 부처": reg(rows, "pace")},
                   "un": {"사회부처": reg(groups["사회부처"], "un"), "전 부처": reg(rows, "un")}}}
    dst = os.path.join(ROOT, "data", "lab", "execution.json")
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(len(rows), "사업 →", dst)
    for k in ("pace", "un"):
        for gname, r in out["reg"][k].items():
            print(k, gname, r["n"], {t: f'{c["b"]:+.3f}({c["se"]:.3f})' for t, c in r["coef"].items()})


if __name__ == "__main__":
    main()
