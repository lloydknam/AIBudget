"""열린재정 재정상세통계 「세부사업 예산편성현황(총지출)」 → data/raw/budget_web.json

Open API(openapi.openfiscaldata.go.kr)는 해외·클라우드 IP에서 막히지만,
재정상세통계 화면 조회(gridDataLoad.do)는 GitHub Actions에서도 열린다. 인증키 불필요.

받은 행을 (연도, 소관, 회계, 분야, 부문, 프로그램, 단위사업, 세부사업, 지출구분) 단위로 합산해 저장한다.
금액 열:
  gov  Y_YY_MEDI_KCUR_AMT      정부안
  prev Y_PREY_FIRST_KCUR_AMT   전년도 본예산
  na   Y_YY_DFN_MEDI_KCUR_AMT  국회 확정 (확정 전에는 0)
금액 단위는 원자료 그대로 둔다 (apply_confirmed.py 에서 기존 budget.json 과 맞춰 환산).

사용법: python scripts/fetch_budget_web.py [연도 ...]   (기본 2026 2027)
"""
import json, os, re, sys, datetime, urllib.request, http.cookiejar
from collections import defaultdict

ROOT = os.path.join(os.path.dirname(__file__), "..")
OUT = os.path.join(ROOT, "data", "raw", "budget_web.json")
BASE = "https://www.openfiscaldata.go.kr"
NAME = "세부사업예산편성현황총지출"
PAGE = 100000
SKIP = re.compile(r"^(PAGE_TOT_CNT|PAGE_ROW_NUM|RN|ROW_NUM|RNUM)$")
KEYS = ["FSCL_YY", "OFFC_NM", "FSCL_NM", "FLD_NM", "SECT_NM", "PGM_NM", "ACTV_NM", "SACTV_NM", "FIN_DE_EP_NM"]
AMT = {"gov": "Y_YY_MEDI_KCUR_AMT", "prev": "Y_PREY_FIRST_KCUR_AMT", "na": "Y_YY_DFN_MEDI_KCUR_AMT"}

jar = http.cookiejar.CookieJar()
op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
op.addheaders = [("User-Agent", "Mozilla/5.0 (aibudget budget fetch)"), ("Referer", BASE + "/op/ko/sd/UOPKOSDA01")]


def post(path, body, timeout=600):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with op.open(req, timeout=timeout) as r:
        raw = r.read().decode("utf-8", "replace")
    if raw.lstrip().startswith("<"):
        raise RuntimeError("JSON 대신 HTML 응답 (접속 차단 가능성): " + re.sub(r"<[^>]+>|\s+", " ", raw)[:160])
    return json.loads(raw)


def norm(s):
    return re.sub(r"[^0-9A-Za-z가-힣]", "", re.sub(r"\(OPEN API\)", "", s or ""))


def num(v):
    try:
        return float(str(v).replace(",", "") or 0)
    except ValueError:
        return 0.0


def main(years):
    op.open(BASE + "/op/ko/sd/UOPKOSDA01", timeout=60).read()
    cat = post("/op/ko/sd/dtsStats/selectScolSrchList.do", {"opKoSdDtsStatsDVO": {"searchKeyword": "", "opeDtFrom": "", "opeDtTo": "",
                "dtaLoadPrdCd": "", "ofdMngOgNm": "", "ognSysNm": "", "rlsSvIxNm": ""}})
    cat = cat if isinstance(cat, list) else next(v for v in cat.values() if isinstance(v, list))
    hit = [c for c in cat if norm(c.get("odtNm")) == NAME]
    print("후보:", [(c.get("odtNm"), c.get("rlsSvIxNm")) for c in hit])
    if not hit:
        sys.exit(f"목록에서 '{NAME}' 통계를 찾지 못함")
    c = hit[0]
    seq = (re.search(r"S-(\d+)", c.get("rlsSvIxNm") or "") or [None, "1"])[1]
    ds = post("/op/ko/sd/dtsStats/selectSrvDtlInfoList.do", {"opKoSdDtsStatsDVO": {"odtId": c["odtId"]}})["selectSrvDtlInfo"]["dsId"]
    print(f"{c['odtNm']} odtId={c['odtId']} dsId={ds} seq={seq}")

    agg = defaultdict(lambda: {k: 0.0 for k in AMT})
    seen, page, total = 0, 1, None
    uniq, dup = set(), 0          # 같은 행이 여러 번 내려오는 경우가 있어(세부사업당 3배 등) 완전히 같은 행은 한 번만 센다
    raw_sum = defaultdict(float)
    while True:
        body = {"odtId": c["odtId"], "dsId": ds, "rlsSvTyCd": "S", "odtSvSeq": seq, "totalCnt": str(total or 0), "pageIndex": str(page),
                "pageSize": str(PAGE), "pageTotCnt": "0", "traDataFextNm": "DATA", "selectWon": "", "decimalPointLevel": "0", "odtNm": ""}
        rows = post("/op/fa/sm/service/preview/rowSheet/gridDataLoad.do", body)
        if not rows:
            break
        total = int(rows[0].get("PAGE_TOT_CNT") or 0) or total
        if page == 1:
            print("행 키:", sorted(rows[0].keys()))
        for r in rows:
            if str(r.get("FSCL_YY")) not in years:
                continue
            raw_sum[str(r.get("FSCL_YY"))] += num(r.get(AMT["gov"]))
            sig = tuple(sorted((k, str(v)) for k, v in r.items() if not SKIP.search(k)))
            if sig in uniq:
                dup += 1
                continue
            uniq.add(sig)
            a = agg[tuple(str(r.get(k) or "") for k in KEYS)]
            for k, col in AMT.items():
                a[k] += num(r.get(col))
        seen += len(rows)
        print(f"  {page}쪽 {len(rows):,}행 (누적 {seen:,}/{total or '?'})")
        if len(rows) < PAGE or (total and seen >= total):
            break
        page += 1

    rows = [list(k) + [round(v["gov"]), round(v["prev"]), round(v["na"])] for k, v in agg.items()]
    rows.sort()
    out = {"source": f"열린재정 재정상세통계 · 세부사업 예산편성현황(총지출) (odtId {c['odtId']})",
           "fetched_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "columns": KEYS + ["gov", "prev", "na"], "total_rows": seen, "dup_rows": dup, "rows": rows}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    json.dump(out, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"완전히 같은 중복 행 {dup:,}개 제외 (남은 행 {len(uniq):,}개)")
    for y in years:
        print(f"{y}: 중복 제외 전 정부안 합계 {raw_sum[y]:,.0f}")
        g = sum(r[-3] for r in rows if r[0] == y)
        n = sum(r[-1] for r in rows if r[0] == y)
        print(f"{y}: 묶음 {sum(1 for r in rows if r[0] == y):,}개, 정부안 합계 {g:,.0f}, 국회확정 합계 {n:,.0f}")


if __name__ == "__main__":
    main(sys.argv[1:] or ["2026", "2027"])
