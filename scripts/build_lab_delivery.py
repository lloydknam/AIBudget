"""실험실 「누가 집행하고 무엇을 재나」 자료 → data/lab/delivery.json

입력
  desc/*.json.gz                        세부사업 설명자료 (사업 지원형태, 시행주체, 비목별 예산)
  data/lab/perf/gender_2025_*.csv       성과보고서 파싱 샘플 (scripts/perf/parse_report.py 결과)
집행유형: 2027 정부안 비목 금액이 가장 큰 쪽
  개인급여  310 보전금, 320-03 연금지급금, 320-04 보험금, 320-06 구호및교정비 (개인에게 바로 가는 현금)
  자치단체이전 330 / 민간보조·위탁 320-01·02·07·08 / 출연 350·360
  기타      340 해외이전, 320-05 이차보전, 450·460·470 융자·출자·예치
  직접      그 밖의 인건비·운영비·자산취득 등 (320-09 고용부담금 포함)
사용법: python scripts/build_lab_delivery.py
"""
import gzip, json, glob, os, re, csv, datetime
from collections import defaultdict

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SOC = ["보건복지부", "고용노동부", "교육부", "성평등가족부", "국가보훈부", "질병관리청", "문화체육관광부", "기후에너지환경부"]
TYPES = ["개인급여", "자치단체이전", "민간보조·위탁", "출연", "직접", "기타"]
MAP3 = {"310": "개인급여", "330": "자치단체이전", "350": "출연", "360": "출연",
        "340": "기타", "450": "기타", "460": "기타", "470": "기타"}
MAP5 = {"320-03": "개인급여", "320-04": "개인급여", "320-06": "개인급여", "320-01": "민간보조·위탁", "320-02": "민간보조·위탁",
        "320-07": "민간보조·위탁", "320-08": "민간보조·위탁", "320-05": "기타", "320-09": "직접"}


def kind_of(code5):
    return MAP5.get(code5) or MAP3.get(code5[:3]) or ("민간보조·위탁" if code5.startswith("320") else "직접")


def num(s):
    s = str(s).replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def tbl_after(blocks, keys):
    hit = False
    for b in blocks:
        if isinstance(b, str):
            bb = b.replace(" ", "")
            if any(k in bb for k in keys) and len(bb) < 40:
                hit = True
            elif not bb.startswith("("):
                hit = False
        elif hit and isinstance(b, dict) and "tbl" in b:
            return b["tbl"]
    return None


def yn(v):
    return str(v).strip().upper().startswith("Y")


def projects():
    out = []
    for f in sorted(glob.glob(os.path.join(ROOT, "desc", "*.json.gz"))):
        d = json.load(gzip.open(f))
        # 전 부처 범위 (SOC는 사회부처 비교군 표시용으로만 쓴다)
        bl = d.get("blocks", [])
        if not d.get("ministry") or "blocks" not in d:
            continue
        p = {"id": d.get("id"), "m": d["ministry"], "n": d.get("name", "")}
        t = tbl_after(bl, ["코드·명칭"])
        if t and len(t) >= 3:
            p["pg"] = t[2][3].strip() if len(t[2]) > 3 else ""
            p["un"] = t[2][4].strip() if len(t[2]) > 4 else ""
        t = tbl_after(bl, ["사업지원형태"])
        if t and len(t) >= 2:
            row = dict(zip([re.sub(r"\s|/|\(%\)", "", h) for h in t[0]], t[1]))
            p["form"] = [k for k in ("직접", "출자", "출연", "보조", "융자") if yn(row.get(k, ""))]
            r = num(row.get("국고보조율", ""))
            if r is not None:
                p["rate"] = r
        t = tbl_after(bl, ["시행주체"])
        if t:
            p["impl"] = sorted({r[2].strip() for r in t[1:] if len(r) >= 3 and r[2].strip()})[:6]
        t = tbl_after(bl, ["비목별예산내역", "비목별계획내역"])
        mix = defaultdict(float)
        if t:
            for r in t[1:]:
                m = re.search(r"\((\d{3}-\d{2})\)", r[0])
                if not m or len(r) != 10:
                    continue
                v = num(r[9])
                if v is None:
                    v = num(r[6])
                if v and v > 0:
                    mix[kind_of(m.group(1))] += v
        tot = sum(mix.values())
        if tot <= 0:
            continue
        p["amt"] = round(tot)                                    # 백만원, 2027 정부안(없으면 2026 예산)
        p["mix"] = {k: round(v / tot, 4) for k, v in mix.items()}
        p["t"] = max(mix, key=mix.get)
        out.append(p)
    return out


def perf_sample(projs):
    """성평등가족부 2025 성과보고서 보조사업 지표 ↔ 세부사업 집행유형 (사업명 일치)"""
    path = os.path.join(ROOT, "data", "lab", "perf", "gender_2025_subsidy.csv")
    if not os.path.exists(path):
        return []
    key = lambda s: re.sub(r"[^가-힣A-Za-z0-9]", "", str(s))
    by = {key(p["n"]): p for p in projs if p["m"] == "성평등가족부"}
    rows = []
    for r in csv.DictReader(open(path, encoding="utf-8-sig")):
        ind = r["성과지표"]
        if "만족도" in ind:
            kind = "만족도"
        elif any(k in ind for k in ("상용직", "자립", "효과성", "위기수준", "학업복귀", "가정복귀")):
            kind = "결과"
        elif any(k in ind for k in ("률", "비율")):
            kind = "과정·비율"
        else:
            kind = "산출"
        p = by.get(key(r["세부사업"]))
        rows.append({"biz": r["세부사업"], "ind": ind, "kind": kind,
                     "target": num(r["목표"]), "actual": num(r["실적"]), "rate": num(r["달성률"]),
                     "flag": r.get("플래그", ""), "t": p["t"] if p else None, "id": p["id"] if p else None})
    return rows


def main():
    projs = projects()
    out = {"built": datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).strftime("%Y-%m-%d"),
           "basis": "2027년 예산안 세부사업 설명자료 비목별 내역 (2027 정부안, 없으면 2026 예산)",
           "unit": "백만원", "ministries": sorted({p["m"] for p in projs}), "social_core": SOC, "types": TYPES,
           "projects": projs, "perf": perf_sample(projs)}
    dst = os.path.join(ROOT, "data", "lab", "delivery.json")
    json.dump(out, open(dst, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(len(projs), "사업,", len(out["perf"]), "지표 →", dst, os.path.getsize(dst) // 1024, "KB")


if __name__ == "__main__":
    main()
