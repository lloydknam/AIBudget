"""data/raw/budget_web.json (재정상세통계 세부사업 총지출) 의 국회 확정액을 data/budget.json 에 채운다.

- 기존 사업 ID(B00001…)는 그대로 둔다. 사업 설명자료(desc/)·내역사업·집행 연결이 ID·이름에 묶여 있어서다.
- 연결 기준: (소관, 정규화 세부사업명). 기획예산처 일괄계상 '사업명(원부처)' 표기는 괄호를 떼고 비교 (import_browser.py 와 같음).
- 금액 단위는 정부안 합계를 기존 budget.json 과 비교해 10의 거듭제곱으로 맞춘다 (억원).
- 국회에서 새로 생긴 사업(정부안 0, 확정액 있음)은 뒤에 새 ID로 붙인다.
  단, 여유자금운용·회계기금간거래처럼 총지출 밖 프로그램(기존 budget.json 에 한 번도 없는 프로그램이면서
  정부안이 있는 미연결 항목이 속한 프로그램)에 속한 것은 넣지 않는다.
- 정부안 금액이 기존과 다르면(원자료가 내부거래 포함 총계인 경우 등) 기존 정부안 + 국회 증감분(확정−정부안)으로 둔다.
  원자료 정부안이 0이면 짝이 틀린 것으로 보고 확정액을 비워 둔다(None).
- 원자료 정부안과 기존 정부안이 맞는 사업이 95% 미만이면 단위·연결이 틀린 것으로 보고 중단한다.
- 확정액 합계가 0이면(아직 미반영) 아무것도 바꾸지 않는다.

사용법: python scripts/apply_confirmed.py [연도] [budget.json 경로]   (기본 2027, data/budget.json)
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


def k_in(p, index, used):
    return (p["ministry"], norm(p["name"])) in used


def main(year="2027", budget_path=None):
    global BUDGET
    BUDGET = Path(budget_path) if budget_path else BUDGET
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

    # 원자료가 총계 기준이라 국회 증감분도 부풀려지는 사업: 공식 국회 증감액으로 덮어쓴다 (억원)
    #   국고채이자상환: 원자료 증감 △1.7조(총계) vs 실제 △8,500억 — 국회예산정책처 「2027년도 예산안 국회 심의 결과」 표5
    OVERRIDE_DELTA = {("재정경제부", norm("국고채이자상환(개인투자용국채포함)")): -8500.0} if year == "2027" else {}

    # 3) 기존 사업과 연결
    index = {}
    for p in projects:
        if year not in p["years"]:
            continue
        index.setdefault((p["ministry"], norm(p["name"])), []).append(p)   # 일괄계상 괄호는 import_browser 가 이미 뗌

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
            if w["gov"] == 0:
                y["na"] = None
                continue
            # 원자료가 총계 기준(내부거래 포함)이라 정부안이 다른 사업: 국회 증감분만 기존 정부안에 더한다
            delta = OVERRIDE_DELTA.get(k, eok(w["na"]) - eok(w["gov"]))
            y["na"] = round(max(0.0, (y.get("gov") or 0) + delta), 1)
            p["na_adjusted"] = True
            hit += 1
            continue
        y["na"] = eok(w["na"])
        hit += 1
    if hit and len(gov_diff) / (hit + len(gov_diff)) > 0.05:
        sys.exit(f"정부안이 맞지 않는 사업이 {len(gov_diff)}개로 너무 많음 → 단위·연결 확인 필요, 변경하지 않음")

    # 4) 짝을 못 찾은 기존 사업(원자료에 이름이 없거나 원자료 정부안이 0): 확정 단계에서 이름이 바뀐 경우가 있어
    #    같은 소관·프로그램에서 정부안 금액이 같은 미연결 원자료 항목이 딱 하나면 그것과 연결한다.
    #    그래도 없으면 확정 0 (국회 전액 삭감)으로 둔다.
    loose = [p for k, ps in index.items() if k not in used for p in ps] + \
            [p for k, ps in index.items() if k in used for p in ps if p["years"][year].get("na") is None]
    free = {k: w for k, w in web.items() if k not in used and w["gov"] > 0}
    renamed, unmatched_old = [], []
    for p in loose:
        g = p["years"][year].get("gov") or 0
        cand = [k for k, w in free.items() if k[0] == p["ministry"] and abs(eok(w["gov"]) - g) <= 0.15
                and w["meta"]["program"] == p.get("program")]
        if g > 0 and len(cand) == 1:
            k = cand[0]; w = free.pop(k); used.add(k)
            p["years"][year]["na"] = eok(w["na"])
            if w["name"] != p["name"]:
                p["aka"] = sorted(set(p.get("aka", [])) | {w["name"]})
            renamed.append((p["name"], w["name"]))
        elif p["years"][year].get("na") is None and k_in(p, index, used):
            continue                       # 원자료 정부안이 0인 사업은 확정액을 비워 둔다
        else:
            p["years"][year]["na"] = 0.0
            unmatched_old.append(p)

    # 5) 원자료에만 있는 사업: 정부안 0·확정만 있으면 국회 신규로 추가, 정부안도 있으면 보고만
    added, skipped = [], []
    known_pgm = {(p["ministry"], p.get("program")) for p in projects}
    odd = [(k, w) for k, w in web.items() if k not in used and w["gov"] != 0]
    outside = {(k[0], w["meta"]["program"]) for k, w in odd} - known_pgm   # 총지출 밖 프로그램
    next_id = max(int(p["id"][1:]) for p in projects) + 1
    for k, w in web.items():
        if k in used or w["gov"] != 0 or w["na"] == 0:
            continue
        if (k[0], w["meta"]["program"]) in outside:
            skipped.append((k, eok(w["na"])))
            continue
        p = {"name": w["name"], "ministry": k[0], **w["meta"],
             "years": {year: {"gov": eok(w["gov"]), "na": eok(w["na"])}}, "exec": {}, "docs": [], "id": f"B{next_id:05d}"}
        if w["pooled"]:
            p["pooled_from"] = w["pooled"]
        p["years"][year]["gov"] = None          # 정부안에 없던 사업
        p["added_by_na"] = True
        projects.append(p); added.append(p); next_id += 1

    t = data["totals"].setdefault(year, {})
    t["gov"] = round(sum((p["years"].get(year) or {}).get("gov") or 0 for p in projects))
    t["na"] = round(sum((p["years"].get(year) or {}).get("na") or 0 for p in projects))
    data["na_source"] = raw["source"]
    data["na_fetched_at"] = raw["fetched_at"]
    BUDGET.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    print(f"{year} 국회 확정 반영: 연결 {hit}개, 원자료에 없어 확정 0 처리 {len(unmatched_old)}개 {[p['name'] for p in unmatched_old][:5]}, "
          f"국회 신규 추가 {len(added)}개 ({sum(p['years'][year]['na'] for p in added)/10000:,.1f}조)")
    print(f"  확정 단계 명칭 변경으로 연결 {len(renamed)}개 {renamed[:8]}")
    print(f"  총지출 밖 항목이라 넣지 않음: 정부안 있는 미연결 {len(odd)}개, 국회 신규 {len(skipped)}개 {skipped[:5]}")
    print(f"  정부안 금액이 기존과 다른 사업 {len(gov_diff)}개" + (f" (예: {gov_diff[:5]})" if gov_diff else ""))
    print(f"  합계: 정부안 {t['gov']/10000:,.1f}조, 국회 확정 {t['na']/10000:,.1f}조, 국회 증감 {(t['na']-t['gov'])/10000:+,.1f}조")


if __name__ == "__main__":
    main(*(sys.argv[1:3] or ["2027"]))
