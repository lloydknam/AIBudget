import json, re, gzip
R = json.load(open('rows.json'))
def flat(x):
    if isinstance(x, str): return [x]
    if isinstance(x, dict): return [s for v in x.values() for s in flat(v)]
    if isinstance(x, list): return [s for v in x for s in flat(v)]
    return []
MON = {'백만원': 1e6, '억원': 1e8, '만원': 1e4, '천원': 1e3, '원': 1}
NUM = r"([\d,]+(?:\.\d+)?)"
TOK = re.compile(NUM + r"\s*(만명|천명|명|인|백만원|억원|만원|천원|원|개월|월|회|일|시간|%|/12|과정|개소|개교|팀|기관)?")
SEP = re.compile(r"\s*(?:\([^()]{0,25}\)\s*)?[×xX\*]\s*")
def f(s): return float(s.replace(',', ''))
def chains(seg):
    # 곱셈식 하나하나를 찾는다: 토큰 × 토큰 × ...
    out = []; i = 0
    while i < len(seg):
        m = TOK.match(seg, i)
        if not m or not m.group(1).strip(',').replace('.', '').replace(',', '').isdigit():
            i += 1; continue
        toks = [m]; j = m.end()
        while True:
            s = SEP.match(seg, j)
            if not s: break
            m2 = TOK.match(seg, s.end())
            if not m2 or not re.match(r"\d", m2.group(1)): break
            toks.append(m2); j = m2.end()
        if len(toks) >= 2: out.append((toks, seg[max(0, toks[0].start()-60):j+10]))
        i = j if len(toks) >= 2 else m.end()
    return out
def parse(toks):
    ppl = None; money = None; mult = 1.0; other = 1.0
    for t in toks:
        v = f(t.group(1)); u = t.group(2) or ''
        if u in ('명', '인', '만명', '천명') and ppl is None: ppl = v * (1e4 if u == '만명' else 1e3 if u == '천명' else 1)
        elif u in MON and money is None: money = v * MON[u]
        elif u == '%': mult *= v / 100
        elif u == '/12': mult *= v / 12
        elif u in ('개월', '월', '회', '일', '시간', '과정', '개소', '개교', '팀', '기관') or u == '':
            other *= v
    if ppl is None or money is None: return None
    total = ppl * money * mult * other
    return dict(p=ppl, unit=money * mult * other, amt=total / 1e6)
BADCTX = re.compile(r"인건비|연봉|급여|채용|직원|수상|상금|수당\s*\(?직원|강사료|위원|자문|회의|출장|여비|급식비|숙박")
PLAN = re.compile(r"(?:지원|훈련|교육|참여|양성|선발|수혜|이용|목표|모집|배출|수료)\s*(?:인원|대상|규모|목표)?\s*[:：]?\s*(?:약\s*)?([\d,]+(?:\.\d+)?)\s*(만|천)?\s*명")
cache = {}
def info(pid):
    if pid in cache: return cache[pid]
    d = json.load(gzip.open(f'desc/desc/{pid}.json.gz')); ss = flat(d['blocks'])
    C = []
    for s in ss:
        for seg in re.split(r" / |\n", s):
            if BADCTX.search(seg): continue
            for toks, ctx in chains(seg):
                p = parse(toks)
                if p: p['txt'] = ctx.strip(); C.append(p)
    P = []
    for s in ss:
        if re.search(r"’27|'27|‘27|2027|27년", s):
            for seg in re.split(r" / |\n", s):
                if not re.search(r"’27|'27|‘27|2027|27년", seg): continue
                for m in PLAN.finditer(seg):
                    v = f(m.group(1)) * (1e4 if m.group(2) == '만' else 1e3 if m.group(2) == '천' else 1)
                    P.append(dict(p=v, txt=seg.strip()[:160]))
    cache[pid] = (C, P); return C, P
stats = {'calc': 0, 'sum': 0, 'plan': 0}
for r in R:
    r['bene'] = r['unit'] = r['bsrc'] = r['bnote'] = None
    if not r['g27']: continue
    T = r['g27'] * 100
    C, P = info(r['id'])
    hit = [c for c in C if abs(c['amt'] - T) <= 0.05 * T and c['p'] >= 5]
    if hit:
        c = hit[0]; r.update(bene=c['p'], unit=c['unit'], bsrc='산출식', bnote=c['txt'][:200]); stats['calc'] += 1; continue
    if r['level'] == '세부사업':
        seen = {}; 
        for c in C:
            if c['p'] >= 5: seen[(round(c['p']), round(c['unit']))] = c
        tot = sum(c['amt'] for c in seen.values()); ppl = sum(c['p'] for c in seen.values())
        if seen and 0.85 * T <= tot <= 1.1 * T:
            r.update(bene=ppl, unit=tot * 1e6 / ppl, bsrc='산출식 합산', bnote=' | '.join(c['txt'][:80] for c in seen.values())[:300]); stats['sum'] += 1; continue
    # 2027 계획 인원 문장 (내역 이름이 문장에 들어 있으면 우선)
    key = re.sub(r"\s", "", r['item'])[:6]
    cand = [x for x in P if key and key in re.sub(r"\s", "", x['txt'])] or (P if r['level'] == '세부사업' else [])
    if cand:
        x = max(cand, key=lambda z: z['p'])
        r.update(bene=x['p'], unit=T * 1e6 / x['p'], bsrc='계획인원(예산÷인원)', bnote=x['txt']); stats['plan'] += 1
json.dump(R, open('rows_b.json', 'w'), ensure_ascii=False, indent=0)
print(stats, sum(1 for r in R if r['bene']), 'of', len(R))
