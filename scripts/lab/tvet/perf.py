import json, re, gzip
R = json.load(open('rows_b.json'))
NUMP = r"([\d,]+(?:\.\d+)?)\s*(만|천)?\s*명"
KW = r"참여|지원|훈련|교육|수료|수혜|이용|양성|배출|실시|선발|이수|연계|취업|파견|배치|발급"
A1 = re.compile(r"(?:" + KW + r")[^,/·()]{0,14}?" + NUMP)
A2 = re.compile(NUMP + r"\s*(?:\([^)]{0,20}\))?\s*(?:" + KW + ")")
def tofl(m, g=1):
    v = float(m.group(g).replace(',', '')); u = m.group(g + 1)
    return v * (1e4 if u == '만' else 1e3 if u == '천' else 1)
cache = {}
def perf(pid):
    if pid in cache: return cache[pid]
    d = json.load(gzip.open(f'desc/desc/{pid}.json.gz')); bl = d['blocks']; res = {}
    for j, b in enumerate(bl):
        if isinstance(b, str) and '사업추진 경과 및 실적' in b:
            for c in bl[j:j+3]:
                if isinstance(c, dict) and 'tbl' in c:
                    for row in c['tbl'][1:]:
                        if len(row) >= 2: res[row[0].strip()] = ' '.join(row[1:]).strip()
                    break
            break
    cache[pid] = res; return res
for r in R:
    p = perf(r['id'])
    y = next((k for k in ['2025년', '2025', "'25년"] if k in p), None)
    txt = p.get(y, '') if y else ''
    r['perf25'] = re.sub(r"\s+", " ", txt)[:400]
    r['ppl25'] = None
    if txt and (r['level'] == '세부사업' or re.sub(r"\s", "", r['item'])[:5] in re.sub(r"\s", "", txt)):
        seg = txt
        if r['level'] == '내역사업':
            k = re.sub(r"\s", "", r['item'])[:5]; i = re.sub(r"\s", "", txt).find(k)
        m = A1.search(seg) or A2.search(seg)
        if m:
            r['ppl25'] = tofl(m, 1); r['ppl25_txt'] = seg[max(0, m.start()-30): m.end()+10]
json.dump(R, open('rows_c.json', 'w'), ensure_ascii=False, indent=0)
print(sum(1 for r in R if r['perf25']), 'with 2025 text;', sum(1 for r in R if r['ppl25']), 'with 2025 headcount')
for r in R[:400]:
    if r['ppl25'] and not r['bene']: print(r['id'], r['item'][:22], f"{r['g27'] or 0:.0f}억", f"{r['ppl25']:,.0f}", '|', r['ppl25_txt'][:90])
