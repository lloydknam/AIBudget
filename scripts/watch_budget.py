"""2027 예산 국회 확정 감시 (열린재정 Open API TotalExpenditure5)

열린재정 Open API는 해외·클라우드 IP에서 막혀 있어 한국 IP(사용자 PC)에서 실행한다.
  python scripts/watch_budget.py            # 확인만 (data/watch_state.json 갱신)
  python scripts/watch_budget.py --notify   # 확정 금액이 새로 잡히면 data/update_notice.json 생성

감시 기준: 2027 행의 국회 확정 금액(Y_YY_DFN_MEDI_KCUR_AMT) 합계.
  - 0 → 아직 미반영, 0 초과 → 확정 반영됨 (처음 감지된 날 알림 파일 생성)
감시 결과는 data/watch_state.json에 남고, 알림은 index.html 상단 배너로 뜬다.
데이터 반영(import_browser.py → build.py)은 기존 절차대로 수동 실행한다.
"""
import json, os, sys, time, datetime, urllib.request, urllib.parse

ROOT = os.path.join(os.path.dirname(__file__), "..")
STATE = os.path.join(ROOT, "data", "watch_state.json")
NOTICE = os.path.join(ROOT, "data", "update_notice.json")
API = "https://openapi.openfiscaldata.go.kr/TotalExpenditure5"
YEAR = "2027"
NUM = lambda x: int(x or 0)


def page(i, size=5):
    q = urllib.parse.urlencode({"Type": "json", "pIndex": i, "pSize": size, "FSCL_YY": YEAR,
                                "BDG_FND_DIV_CD": "0", "ANEXP_INQ_STND_CD": "1"})
    req = urllib.request.Request(f"{API}?{q}", headers={"User-Agent": "Mozilla/5.0 (aibudget watch)"})
    with urllib.request.urlopen(req, timeout=60) as r:
        j = json.loads(r.read().decode("utf-8", "replace"))
    if isinstance(j, str):          # 응답이 JSON 문자열로 한 번 더 감싸인 경우
        j = json.loads(j)
    return j["TotalExpenditure5"]


def scan():
    head = page(1)
    total = head[0]["head"][0]["list_total_count"]
    gov = dfn = dfn_rows = rows = 0
    pages = (total + 4) // 5
    for i in range(1, pages + 1):
        body = page(i)
        for r in body[1].get("row", []):
            rows += 1
            gov += NUM(r.get("Y_YY_MEDI_KCUR_AMT"))
            d = NUM(r.get("Y_YY_DFN_MEDI_KCUR_AMT"))
            dfn += d
            dfn_rows += 1 if d else 0
        time.sleep(0.2)
    return {"rows": rows, "list_total": total, "gov_total_천원": gov, "confirmed_total_천원": dfn,
            "confirmed_rows": dfn_rows}


def main():
    notify = "--notify" in sys.argv
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="minutes")
    prev = json.load(open(STATE, encoding="utf-8")) if os.path.exists(STATE) else {}
    cur = scan()
    state = {"checked_at": now, **cur, "was_confirmed": bool(prev.get("confirmed_total_천원")) or prev.get("was_confirmed", False)}
    confirmed_now = cur["confirmed_total_천원"] > 0
    print(json.dumps(state, ensure_ascii=False, indent=2))
    json.dump(state, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    if notify and confirmed_now and not prev.get("was_confirmed") and not os.path.exists(NOTICE):
        notice = {"kind": "2027-confirmed", "detected_at": now,
                  "message": "2027년 예산 국회 확정 금액이 열린재정에 올라왔습니다. 데이터 반영이 필요합니다.",
                  "confirmed_total_억원": round(cur["confirmed_total_천원"] / 1e5)}
        json.dump(notice, open(NOTICE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        print("알림 생성:", NOTICE)


if __name__ == "__main__":
    main()
