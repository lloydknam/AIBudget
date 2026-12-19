"""AIBudget → AIBudgetCopy 분석용 데이터 내보내기.

사용: python3 scripts/export_copy.py <AIBudgetCopy 폴더>
앱 파일은 건드리지 않고, 공개 데이터만 CSV(UTF-8 BOM)로 뽑는다.
"""
import csv, glob, gzip, json, os, re, sys
from datetime import datetime, timezone

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "../AIBudgetCopy", "data")
os.makedirs(OUT, exist_ok=True)

def w(name, header, rows):
    with open(os.path.join(OUT, name), "w", newline="", encoding="utf-8-sig") as f:
        cw = csv.writer(f); cw.writerow(header); n = 0
        for r in rows: cw.writerow(r); n += 1
    print(f"{name:28s} {n:>7,} rows  {os.path.getsize(os.path.join(OUT, name))/1e6:6.1f} MB")
    return n

def num(s):
    s = str(s).strip().replace(",", "")
    neg = s.startswith("△") or (s.startswith("-") and len(s) > 1)
    s = s.lstrip("△-")
    try: v = float(s)
    except ValueError: return None
    return -v if neg else v

def flat(x):
    if isinstance(x, str): return [x]
    if isinstance(x, dict): return [s for v in x.values() for s in flat(v)]
    if isinstance(x, list): return [s for v in x for s in flat(v)]
    return []

B = json.load(open(os.path.join(SRC, "data/budget.json"), encoding="utf-8"))
P = B["projects"]

# 1) 세부사업 목록
w("projects.csv", ["id", "부처", "회계기금", "분야", "부문", "프로그램", "단위사업", "세부사업"],
  ([p["id"], p["ministry"], p["fund"], p["field"], p["sector"], p["program"], p["activity"], p["name"]] for p in P))

# 2) 세부사업 예산 (긴 표): 연도 × 기준
def budget_rows():
    for p in P:
        for y in sorted(p["years"]):
            v = p["years"][y]
            for basis, label in (("gov", "정부안"), ("na", "국회확정")):
                if v.get(basis) is not None:
                    yield [p["id"], int(y), label, round(v[basis], 1)]
w("budget.csv", ["id", "연도", "기준", "금액_억원"], budget_rows())

# 3) 단위사업 결산
def settle_rows():
    for u in B["units"]:
        for y in sorted(u["years"]):
            v = u["years"][y]
            yield [u["ministry"], u["program"], u["activity"], "·".join(u.get("funds", [])), int(y),
                   v.get("cur"), v.get("spent"), v.get("carry"), v.get("unused"), v.get("rate")]
w("settlement_unit.csv", ["부처", "프로그램", "단위사업", "회계기금", "연도", "예산현액_억원", "지출액_억원", "이월액_억원", "불용액_억원", "집행률_pct"], settle_rows())

# 4) 세부사업 설명자료 (2027 정부안 기준)
summ, items, texts = [], [], []
for f in sorted(glob.glob(os.path.join(SRC, "desc/*.json.gz"))):
    d = json.load(gzip.open(f, "rt", encoding="utf-8")); bl = d.get("blocks", []); pid = d.get("id")
    r = {"id": pid, "부처": d.get("ministry", ""), "사업명": d.get("name", "")}
    for b in bl:
        if isinstance(b, dict) and "tbl" in b and len(b["tbl"]) >= 2:
            h, v = b["tbl"][0], b["tbl"][1]
            hs = " ".join(h)
            if "소관" in h and "회계" in hs and "실국" not in r:
                r["실국"] = v[1] if len(v) > 1 else ""; r["과팀"] = v[2] if len(v) > 2 else ""
            if "신규" in h and "계속" in h and "신규" not in r:
                r["신규"] = v[0]; r["예타대상"] = v[3] if len(v) > 3 else ""; r["총사업비관리"] = v[4] if len(v) > 4 else ""
            if "직접" in h and "보조" in h and "지원형태" not in r:
                r["지원형태"] = "·".join(k for k, x in zip(h[:5], v[:5]) if x.strip().upper() == "Y")
                r["국고보조율"] = v[5].strip() if len(v) > 5 else ""
            if "정부안" in hs and "결산" in hs and "정부안" not in r:
                r["결산_2025"] = num(v[1]); r["본예산_2026"] = num(v[2]); r["정부안"] = num(v[5]) if len(v) > 5 else None
    ss = flat(bl)
    r["수혜자"] = re.sub(r"^[○ㅇ□\s]*사업\s*수혜자\s*[:：]?\s*", "", next((s.strip() for s in ss if re.search(r"사업\s*수혜자", s)), ""))[:300]
    # 1) 사업목적·내용 절: 내역사업마다 '사업목적' 다음 줄, '사업내용' 다음 줄을 모은다
    pur, con = [], []
    st = next((k for k, x in enumerate(ss) if re.match(r"\s*1\)\s*사업\s*목적", x)), None)
    if st is not None:
        en = next((k for k in range(st + 1, len(ss)) if re.match(r"\s*2\)\s*사업", ss[k])), min(len(ss), st + 200))
        for k in range(st + 1, en - 1):
            lab = ss[k].strip()
            if lab == "사업목적": pur.append(ss[k + 1])
            elif lab == "사업내용": con.append(ss[k + 1])
    else:   # 서식이 다른 설명자료: "○ 사업목적 ..." 한 줄
        pur = [x for x in ss if x.strip().startswith(("○ 사업목적", "ㅇ 사업목적", "□ 사업목적"))][:1]
    clean = lambda xs, n: re.sub(r"\s+", " ", " / ".join(dict.fromkeys(x.strip() for x in xs if x.strip()))).strip()[:n]
    r["사업목적"] = clean(pur, 500); r["사업내용"] = clean(con, 800)
    summ.append(r)
    for j, b in enumerate(bl):
        if isinstance(b, str) and re.search(r"기능별\(내역사업별\)\s*(예산|계획)", b):
            for c in bl[j:j + 4]:
                if isinstance(c, dict) and "tbl" in c:
                    for row in c["tbl"][1:]:
                        nm = row[0].strip()
                        if not nm or "합계" in nm: continue
                        items.append([pid, 2 if nm.startswith("-") else 1, nm.lstrip(" ․·•-").strip(),
                                      num(row[6]) if len(row) > 6 else None, num(row[-1])])
                    break
            break
    texts.append({"id": pid, "text": re.sub(r"\s+", " ", " ".join(ss))})

cols = ["id", "부처", "사업명", "실국", "과팀", "신규", "예타대상", "총사업비관리", "지원형태", "국고보조율",
        "결산_2025", "본예산_2026", "정부안", "수혜자", "사업목적", "사업내용"]
w("desc_summary.csv", [c if c not in ("결산_2025", "본예산_2026", "정부안") else c.replace("정부안", "정부안_2027") + "_백만원" for c in cols],
  ([r.get(c, "") for c in cols] for r in summ))
w("desc_items.csv", ["id", "수준", "내역사업", "예산_2026_백만원", "정부안_2027_백만원"], items)
with gzip.open(os.path.join(OUT, "desc_text.jsonl.gz"), "wt", encoding="utf-8") as g:
    for t in texts: g.write(json.dumps(t, ensure_ascii=False) + "\n")
print(f"{'desc_text.jsonl.gz':28s} {len(texts):>7,} rows  {os.path.getsize(os.path.join(OUT, 'desc_text.jsonl.gz'))/1e6:6.1f} MB")

# 5) 2025회계연도 성과보고서 (전 부처) — 세부사업 이름으로 id를 붙인다
key = lambda s: re.sub(r"[^0-9A-Za-z가-힣]", "", s or "")
idmap = {}
mp = os.path.join(SRC, "data/lab/thesis/master_project.csv")
if os.path.exists(mp):
    for r in csv.DictReader(open(mp, encoding="utf-8-sig")):
        if r.get("id"): idmap[(r["기관"], key(r["세부사업"]))] = r["id"]
byname = {}
for p in P: byname.setdefault((p["ministry"], key(p["name"])), p["id"])
def pid_of(org, name):
    return idmap.get((org, key(name))) or byname.get((org, key(name))) or ""

PERF = os.path.join(SRC, "data/lab/perf/all_2025")
spec = {"execution.csv": "perf_execution.csv", "subsidy_indicators.csv": "perf_project_indicators.csv",
        "indicators_program.csv": "perf_program_indicators.csv", "indicators_body.csv": "perf_body_indicators.csv",
        "target_changes.csv": "perf_target_changes.csv"}
for src, dst in spec.items():
    rows = list(csv.DictReader(open(os.path.join(PERF, src), encoding="utf-8-sig")))
    hdr = [h for h in rows[0].keys() if h != "파일"]
    has = "세부사업" in hdr
    out = []
    for r in rows:
        out.append(([pid_of(r["기관"], r["세부사업"])] if has else []) + [r[h] for h in hdr])
    n = w(dst, (["id"] if has else []) + hdr, out)
    if has: print(f"   id 연결 {sum(1 for o in out if o[0]):,}/{n:,}")

meta = {
    "name": "클사무관의 예산 프리즘 공개 데이터 (AIBudgetCopy)",
    "version": sys.argv[2] if len(sys.argv) > 2 else "dev",
    "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    "sources": {
        "budget": {"desc": B["source"], "fetched_at": B["fetched_at"]},
        "budget_na": {"desc": B.get("na_source"), "fetched_at": B.get("na_fetched_at")},
        "settlement": {"desc": B.get("exec_source"), "years": B.get("exec_years")},
        "desc": "2027년 예산안 세부사업설명자료 (각 부처, 2026년 9월 국회 제출본)",
        "perf": "2025회계연도 각 부처 성과보고서 (2026년 국회 제출본)",
    },
    "units": {"budget.csv": "억원", "settlement_unit.csv": "억원", "desc_*": "백만원"},
    "key": "id — 세부사업 ID (예: B00230). 모든 세부사업 단위 표를 잇는 열쇠",
}
json.dump(meta, open(os.path.join(OUT, "meta.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print("meta.json written")
