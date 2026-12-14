"""실험 페이지 관계망(옵시디언 그래프 보기와 같은 구조) 데이터 → data/lab/graph.json

노드: 연구(이론·가설·결과) / 분류(부처·집행유형·지표성격) / 시행주체 / 세부사업
연결: 옵시디언 볼트(build_obsidian.py)의 [[링크]]와 같은 규칙
"""
import os, json, math
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
T = os.path.join(ROOT, 'data/lab/thesis')
m = pd.read_csv(f'{T}/master_project.csv')
si = pd.read_csv(f'{T}/master_indicator.csv')
impl = json.load(open(f'{T}/impl_network.json', encoding='utf-8'))
S = json.load(open(os.path.join(ROOT, 'data/lab/thesis.json'), encoding='utf-8'))
DL = json.load(open(os.path.join(ROOT, 'data/lab/delivery.json'), encoding='utf-8'))
dmap = {p['id']: p for p in DL['projects']}
GEN = {'부처 직접', '지방자치단체'}

nodes, idx, edges = [], {}, set()
def node(key, t, n, **kw):
    if key not in idx:
        idx[key] = len(nodes); nodes.append(dict(t=t, n=n, **kw))
    return idx[key]
def edge(a, b):
    if a != b: edges.add((min(a, b), max(a, b)))

# 연구 층
TH = {'목표 게임·톱니 효과': ['가설1 문턱 쏠림', '가설2 목표 톱니'], '탈동조화': ['가설3 성과-예산 환류', '가설5 부처 관행'], '정책수단론': ['가설4 간접 집행과 지표 선택', '가설6 허브 기관']}
HR = {'가설1 문턱 쏠림': ('결과1 100% 쏠림', '지지'), '가설2 목표 톱니': ('결과2 목표 설정', '기각'), '가설3 성과-예산 환류': ('결과3 성과와 예산', '기각'),
      '가설4 간접 집행과 지표 선택': ('결과4 지표 선택', '기각'), '가설5 부처 관행': ('결과4 지표 선택', '첫 근거'), '가설6 허브 기관': ('결과5 연결망', '기각')}
for th, hs in TH.items():
    a = node(('th', th), 'r', '이론 · ' + th, sub='이론')
    for h in hs:
        b = node(('h', h), 'r', h, sub='가설', v=HR[h][1]); edge(a, b)
        c = node(('res', HR[h][0]), 'r', HR[h][0], sub='결과'); edge(b, c)

# 분류 층
for o in DL['ministries']: node(('m', o), 'c', o, sub='부처')
for t in DL['types']: node(('ty', t), 'c', t, sub='집행유형')
for k in ['결과', '과정', '산출', '만족도']: node(('k', k), 'c', k + ('지표' if k != '만족도' else ' 지표'), sub='지표성격')
for o in DL['ministries']: edge(idx[('res', '결과1 100% 쏠림')], idx[('m', o)])
for k in ['결과', '과정', '산출', '만족도']: edge(idx[('res', '결과4 지표 선택')], idx[('k', k)])
for t in DL['types']: edge(idx[('res', '결과4 지표 선택')], idx[('ty', t)])

# 시행주체 차수(전체 사업 기준)
deg = {}
for pid, lst in impl.items():
    for v in lst: deg[v] = deg.get(v, 0) + 1

# 세부사업: 설명자료 사업 전체(성과지표 있는 사업 표시)
mi = m.set_index('id')
ind_by = si.dropna(subset=['id']).groupby('id')
for pid, p in dmap.items():
    rep = mi.loc[pid] if pid in mi.index else None
    has = pid in ind_by.groups
    kw = dict(sub='세부사업', m=p['m'], ty=p['t'], amt=round(p['amt'] / 100), id=pid, f=1 if has else 0)
    if rep is not None:
        if not pd.isna(rep['rep_집행률_2025']): kw['ex'] = round(float(rep['rep_집행률_2025']), 1)
        if not pd.isna(rep['평균달성률']): kw['ach'] = round(float(rep['평균달성률']), 1)
    a = node(('p', pid), 'p', p['n'], **kw)
    edge(a, idx[('m', p['m'])]); edge(a, idx[('ty', p['t'])])
    if has:
        g = ind_by.get_group(pid)
        for k in g['지표성격'].unique(): edge(a, idx[('k', k)])
        nodes[a]['k'] = int(len(g)); nodes[a]['near'] = int(((g['달성률'] >= 100) & (g['달성률'] < 105)).sum())
    for v in impl.get(pid, []):
        if v in GEN or deg[v] < 2: continue          # 일반 표기·사업 1개짜리 기관은 그래프에서 생략(볼트에는 있음)
        b = node(('i', v), 'i', v, sub='시행주체', d=deg[v], hub=1 if deg[v] >= S['A16']['hub_cut'] else 0); edge(a, b)
for t in S['A16']['top'][:10]:
    if ('i', t['n']) in idx: edge(idx[('res', '결과5 연결망')], idx[('i', t['n'])])

out = dict(built=S['meta']['built'], nodes=nodes, edges=sorted(edges),
           note='세부사업은 2027 예산안 설명자료 기준. 시행주체는 사업 2개 이상 맡은 기관만, 부처 직접·지방자치단체 일반 표기는 제외.')
json.dump(out, open(os.path.join(ROOT, 'data/lab/graph.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
from collections import Counter
print(len(nodes), len(edges), Counter(n['t'] for n in nodes), os.path.getsize(os.path.join(ROOT, 'data/lab/graph.json')) // 1024, 'KB')

# ---------- Tidy Tree ① 예산·성과 구조: 사회부처 → 부처 → 집행유형 → 세부사업 → 성과지표 ----------
pname = {p['id']: p['n'] for p in DL['projects']}
tree = dict(n='전 부처 61개 기관', c=[])
for o in [x for x in DL['ministries'] if (si['기관'] == x).any()]:
    on = dict(n=o, c=[]); tree['c'].append(on)
    so = si[si['기관'] == o].copy(); so['ty'] = so['집행유형'].fillna('집행유형 미연결')
    for ty in [t for t in DL['types'] + ['집행유형 미연결'] if (so['ty'] == t).any()]:
        tn = dict(n=ty, c=[]); on['c'].append(tn)
        st = so[so['ty'] == ty]
        for (pid, k), g in st.groupby([st['id'].fillna(''), 'k'], sort=False):
            pn = dict(n=pname.get(pid) or g['세부사업'].iloc[0], c=[])
            if pid: pn['id'] = pid
            for _, r in g.iterrows():
                pn['c'].append(dict(n=str(r['성과지표']), r=round(float(r['달성률']), 1), k=r['지표성격']))
            tn['c'].append(pn)

# ---------- Tidy Tree ② 연구 구조: 질문 → 가설(이론) → 근거 ----------
A2, A3, A6, A12, A11, A15, A16 = S['A2'], S['A3'], S['A6'], S['A12'], S['A11'], S['A15'], S['A16']
od = {r['l']: r for r in A11['odds']}; bd = {r['l']: r for r in A11['budget']}
h1 = next(r for r in A16['by_hub'] if r['hub'] == 1); h0 = next(r for r in A16['by_hub'] if r['hub'] == 0)
down = [r for r in S['A14'] if r['ch'] == '하향']; resc = sum(1 for r in down if r['ar'] < 100 and r['r'] >= 100)
H = lambda n, th, v, ev: dict(n=n, th=th, v=v, c=[dict(n=e) for e in ev])
rtree = dict(n='정부 성과관리에서 무엇을 성과로 측정하는가', c=[
    dict(n='① 무엇을 재나', c=[
        H('가설4 간접 집행 → 산출·만족도 지표', '정책수단론', '기각', [f"집행유형 × 지표 성격 χ² p = {A12['type_p']:.2f}", f"자치단체이전의 결과지표 사용 오즈비 {od['자치단체이전 (vs 그 외 유형)']['est']:.2f} (p = {od['자치단체이전 (vs 그 외 유형)']['p']:.2f})"]),
        H('가설5 지표 구성은 부처 관행을 따른다', '탈동조화', '첫 근거', [f"부처 × 지표 성격 χ²({A12['df']}) = {A12['chi2']}, p = {A12['p']}", f"크라메르 V {A12['cramer_v']:.2f} (집행유형은 {A12['type_cramer_v']:.2f})"]),
        H('가설6 허브 기관은 보고 행태를 바꾼다', '정책수단론', '기각', [f"달성 비율 허브 경유 {h1['ach'] * 100:.0f}% · 그 외 {h0['ach'] * 100:.0f}% (p = {A16['logit_ach']['hub']['p']:.2f})", f"100~105% 비율 {h1['near'] * 100:.0f}% · {h0['near'] * 100:.0f}% (p = {A16['logit_near']['hub']['p']:.2f})"])]),
    dict(n='② 어떻게 보고하나', c=[
        H('가설1 달성률이 100% 바로 위에 몰린다', '목표 게임', '지지', [f"95~100% {A2['b95_100']}개 : 100~105% {A2['b100_105']}개", f"100~106% 실제/기대 {A2['excess_ratio']}배 (95% {A2['excess_ci'][0]}~{A2['excess_ci'][1]})", f"부처 {len(A2['by_org'])}곳 자료"]),
        H('가설2 목표는 비대칭 톱니로 움직인다', '목표 게임', '기각', [f"초과분 반영 {A3['coef']['gap_pos']['b']:.2f} · 미달분 {A3['coef']['gap_neg']['b']:.2f} (비대칭 p = {A3['asym_p']:.4f})", f"부처 하나씩 뺀 추정 범위: 초과분 {min(v['pos'] for v in A3['leave_one_out'].values()):.2f}~{max(v['pos'] for v in A3['leave_one_out'].values()):.2f} · 미달분 {min(v['neg'] for v in A3['leave_one_out'].values()):.2f}~{max(v['neg'] for v in A3['leave_one_out'].values()):.2f}", f"전년 초과 후 새 목표 < 전년 실적 {A3['target_below_prev_actual'] * 100:.0f}%", f"연중 하향 {len(down)}개 중 {resc}개가 하향으로 '달성'"]),
        H('결과·과정 지표는 덜 달성된다', '목표 게임', '부분 지지', [f"과정지표 달성 오즈비 {od['과정지표 (vs 산출)']['est']:.2f} (p = {od['과정지표 (vs 산출)']['p']:.3f})", f"결과지표 {od['결과지표 (vs 산출)']['est']:.2f} (p = {od['결과지표 (vs 산출)']['p']:.3f})"])]),
    dict(n='③ 무엇이 예산으로 이어지나', c=[
        H('가설3 성과를 달성한 사업의 예산이 는다', '탈동조화', '기각', [f"평균 달성률 +10%p → 2027 증감 {bd['평균 달성률 +10%p']['est']:+.1f}% (p = {bd['평균 달성률 +10%p']['p']:.2f})", f"미달 지표 있음 → {bd['미달 지표 있음']['est']:+.1f}% (p = {bd['미달 지표 있음']['p']:.2f})", f"집행률 +10%p → {bd['2025 집행률 +10%p · 전 사업']['est']:+.1f}% (p = {bd['2025 집행률 +10%p · 전 사업']['p']:.3f})"]),
        H('탐색: 불용이 난 사업도 달성을 보고한다', '탈동조화', '탐색', [f"불용률 × 평균 달성률 ρ = {A15['rho']} (p = {A15['p']:.3f})", f"불용 0% 제외 ρ = {A15['rho_pos']}"])])])
out['tree'] = tree; out['rtree'] = rtree
json.dump(out, open(os.path.join(ROOT, 'data/lab/graph.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
nl = sum(len(p['c']) for o in tree['c'] for t in o['c'] for p in t['c'])
print('tree leaves', nl, 'size', os.path.getsize(os.path.join(ROOT, 'data/lab/graph.json')) // 1024, 'KB')
