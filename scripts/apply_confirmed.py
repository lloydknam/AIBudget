"""data/raw/budget_web.json (재정상세통계 세부사업 총지출) 의 국회 확정액을 data/budget.json 에 채운다.

- 기존 사업 ID(B00001…)는 그대로 둔다. 사업 설명자료(desc/)·내역사업·집행 연결이 ID·이름에 묶여 있어서다.
- 연결 기준: (소관, 정규화 세부사업명). 기획예산처 일괄계상 '사업명(원부처)' 표기는 괄호를 떼고 비교 (import_browser.py 와 같음).
- 금액 단위는 정부안 합계를 기존 budget.json 과 비교해 10의 거듭제곱으로 맞춘다 (억원).
- 국회에서 새로 생긴 사업(정부안 0, 확정액 있음)은 뒤에 새 ID로 붙인다.
- 확정액 합계가 0이면(아직 미반영) 아무것도 바꾸지 않는다.

사용법: python scripts/apply_confirmed.py [연도]   (기본 2027)
"""
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw" / "budget_web.json"
BUDGET = ROOT / "data" / "budget.json"
POOLED = "기획예산처"
SUFFIX = re.compile(r"\(([가-힣]{1,10}(?:부|처|청|위|원|실))\)$")


def norm(s):
    s = re.sub(r"[\sㆍ·・‧∙]", "", s or "")
    return s.replace("（", "(").replace("）", ")")


def key_of(ministry, name):
    name = (name or "").strip()
    pooled = None
    if ministry == POOLED:
        m = SUFFIX.search(name)
        if m:
            pooled, name = m.group(1), name[: m.start()]
    return (ministry, norm(name)), name, pooled


def main(year="2027"):
    raw = json.loads(RAW.read_text(encoding="utf-8"))
    data = json.loads(BUDGET.read_text(encoding="utf-8"))
    cols = raw["columns"]
    rows = [dict(zip(cols, r)) for r in raw["rows"]]
    by_year = defaultdict(list)
    for r in rows:
        by_year[r["FSCL_YY"]].append(r)
    cur = by_year.get(year, [])
    if not cur:
        sys.exit(f"{year} 원자료 없음")

    # 1) 원자료를 (소관, 정규화 사업명) 으로 합산
    web = {}
    for r in cur:
        k, name, pooled = key_of(r["OFFC_NM"], r["SACTV_NM"])
        w = web.setdefault(k, {"gov": 0.0, "na": 0.0, "name": name, "pooled": pooled, "meta": None, "big": -1})
        w["gov"] += r["gov"]; w["na"] += r["na"]
        if r["gov"] + r["na"] > w["big"]:     # 금액이 가장 큰 행의 분류를 대표로
            w["big"] = r["gov"] + r["na"]
            w["meta"] = {"fund": r["FSCL_NM"], "field": r["FLD_NM"], "sector": r["SECT_NM"],
                         "program": r["PGM_NM"], "activity": r["ACTV_NM"]}

    na_total = sum(w["na"] for w in web.values())
    if na_total <= 0:
        print(f"{year} 국회 확정액이 아직 0 → 변경 없음")
        return

    # 2) 단위 맞추기: 기존 정부안 합계(억원) 대비 원자료 정부안 합계
    projects = data["projects"]
    old_gov = sum((p["years"].get(year) or {}).get("gov") or 0 for p in projects)
    web_gov = sum(w["gov"] for w in web.values())
    div = 10 ** round(math.log10(web_gov / old_gov))
    print(f"단위: 원자료 / {div:,} = 억원 (정부안 합계 원자료 {web_gov/div:,.0f}억 vs 기존 {old_gov:,.0f}억)")
    eok = lambda v: round(v / div, 1)

    # 3) 기존 사업과 연결
    index = {}
    for p in projects:
        if year not in p["years"]:
            continue
        name = p["name"]
        if p.get("pooled_from"):
            name = name  # import_browser 가 이미 괄호를 뗀 이름을 저장함
        index.setdefault((p["ministry"], norm(name)), []).append(p)

    hit = miss_gov = 0
    gov_diff = []
    used = set()
    for k, w in web.items():
        ps = index.get(k)
        if not ps:
            continue
        used.add(k)
        p = ps[0]
        if len(ps) > 1:
            print(f"  중복 연결 {k}: {[x['id'] for x in ps]} → {p['id']}에 반영")
        y = p["years"][year]
        if abs((y.get("gov") or 0) - eok(w["gov"])) > 0.15:
            gov_diff.append((p["id"], p["name"], y.get("gov"), eok(w["gov"])))
        y["na"] = eok(w["na"])
        hit += 1

    # 4) 기존 사업 중 원자료에 없는 것: 확정 0 으로 둔다 (국회에서 전액 삭감 또는 명칭 변경)
    unmatched_old = [p for k, ps in index.items() if k not in used for p in ps]
    for p in unmatched_old:
        p["years"][year]["na"] = 0.0

    # 5) 원자료에만 있는 사업: 정부안 0·확정만 있으면 국회 신규로 추가, 정부안도 있으면 보고만
    added, odd = [], []
    next_id = max(int(p["id"][1:]) for p in projects) + 1
    for k, w in web.items():
        if k in used or (w["gov"] == 0 and w["na"] == 0):
            continue
        if w["gov"] != 0:
            odd.append((k, eok(w["gov"]), eok(w["na"])))
        p = {"name": w["name"], "ministry": k[0], **w["meta"],
             "years": {year: {"gov": eok(w["gov"]), "na": eok(w["na"])}}, "exec": {}, "docs": [], "id": f"B{next_id:05d}"}
        if w["pooled"]:
            p["pooled_from"] = w["pooled"]
        if w["gov"] == 0:
            p["added_by_na"] = True
        projects.append(p); added.append(p); next_id += 1

    t = data["totals"].setdefault(year, {})
    t["gov"] = round(sum((p["years"].get(year) or {}).get("gov") or 0 for p in projects))
    t["na"] = round(sum((p["years"].get(year) or {}).get("na") or 0 for p in projects))
    data["na_source"] = raw["source"]
    data["na_fetched_at"] = raw["fetched_at"]
    BUDGET.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    print(f"{year} 국회 확정 반영: 연결 {hit}개, 원자료에 없어 확정 0 처리 {len(unmatched_old)}개, 새로 추가 {len(added)}개 "
          f"(국회 신규 {sum(1 for p in added if p.get('added_by_na'))}개)")
    print(f"  정부안 금액이 기존과 다른 사업 {len(gov_diff)}개" + (f" (예: {gov_diff[:5]})" if gov_diff else ""))
    if odd:
        print(f"  정부안이 있는데 기존에 없던 사업 {len(odd)}개 (예: {odd[:5]})")
    print(f"  합계: 정부안 {t['gov']/10000:,.1f}조, 국회 확정 {t['na']/10000:,.1f}조, 국회 증감 {(t['na']-t['gov'])/10000:+,.1f}조")


if __name__ == "__main__":
    main(*(sys.argv[1:2] or ["2027"]))
