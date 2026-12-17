import json, re, gzip
from mapping import M, CAT
A = {r['id']: r for r in json.load(open('all.json'))}
B = {p['id']: p for p in json.load(open('/home/claude/aibudget/data/budget.json'))['projects']}
EDU = re.compile(r"교육|훈련|연수|양성|역량|학습|아카데미|강좌|배움|문해|리터러시|교실|캠프|멘토|인재|직업|자격|직무|실습|스쿨|일경험|인턴|체험|지도자")
BAD = re.compile(r"(?<!교)직원|공무원|기본경비|인건비")
def flat(x):
    if isinstance(x, str): return [x]
    if isinstance(x, dict): return [s for v in x.values() for s in flat(v)]
    if isinstance(x, list): return [s for v in x for s in flat(v)]
    return []
def norm(s): return re.sub(r"\s|/", "", s)
rows = []
for pid, (cat, scope) in M.items():
    r = A.get(pid)
    if not r: print('missing', pid); continue
    b = B.get(pid, {}).get('years', {})
    na27 = b.get('2027', {}).get('na'); gov27b = b.get('2027', {}).get('gov'); b26b = b.get('2026', {}).get('gov')
    base = dict(id=pid, cat=CAT[cat], min=r['min'], proj=r['name'])
    if scope == 'A':
        rows.append(dict(base, level='세부사업', item=r['name'], b26=(r.get('b26') or 0)/100 if r.get('b26') is not None else b26b,
                         g27=(r.get('g27') or 0)/100 if r.get('g27') is not None else gov27b, na27=na27))
        continue
    taken_parent = False; open_children = False
    for lvl, nm, v26, v27 in r['nae']:
        n = norm(nm)
        if lvl == 1: taken_parent = False; open_children = False
        elif taken_parent: continue
        if BAD.search(n): continue
        ok = (EDU.search(n) is not None) if scope == 'K' else any(norm(k) in n for k in scope)
        if lvl == 2 and open_children: ok = True
        if not ok: continue
        if v26 is None and v27 is None:
            if lvl == 1: open_children = True   # 소제목: 하위 내역 전부
            continue
        if lvl == 1: taken_parent = True
        rows.append(dict(base, level='내역사업', item=nm.replace(' / ', ' ').strip(), b26=(v26 or 0)/100 if v26 is not None else None,
                         g27=(v27 or 0)/100 if v27 is not None else None, na27=None))
json.dump(rows, open('rows.json', 'w'), ensure_ascii=False, indent=0)
import collections
print(len(rows), collections.Counter(x['level'] for x in rows))
miss = [pid for pid, (c, s) in M.items() if s != 'A' and not any(x['id'] == pid for x in rows)]
print('filter matched nothing:', len(miss))
for pid in miss: print('  ', pid, A[pid]['name'], '|', ' / '.join(n[1][:20] for n in A[pid]['nae'][:8]))
