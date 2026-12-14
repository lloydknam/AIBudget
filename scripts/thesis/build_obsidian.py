"""사회부처 예산–성과 자료를 옵시디언 볼트(노트 + [[링크]])로 내보낸다.

python3 scripts/thesis/build_obsidian.py <출력폴더>
노트 종류: 연구(이론·가설·결과) / 부처 / 집행유형 / 지표성격 / 세부사업 / 성과지표 / 시행주체
"""
import os, re, sys, json, shutil
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, 'obsidian_vault')
T = os.path.join(ROOT, 'data/lab/thesis')
m = pd.read_csv(f'{T}/master_project.csv')
si = pd.read_csv(f'{T}/master_indicator.csv')
dd = pd.read_csv(f'{T}/desc_social.csv')
impl = json.load(open(f'{T}/impl_network.json', encoding='utf-8'))
S = json.load(open(os.path.join(ROOT, 'data/lab/thesis.json'), encoding='utf-8'))
DL = json.load(open(os.path.join(ROOT, 'data/lab/delivery.json'), encoding='utf-8'))

shutil.rmtree(OUT, ignore_errors=True)
for d in ['00 연구', '01 부처', '02 집행유형', '03 지표성격', '10 세부사업', '11 성과지표', '12 시행주체', '.obsidian']:
    os.makedirs(os.path.join(OUT, d), exist_ok=True)

used = set()
def fname(name, suffix=''):
    """옵시디언이 막는 문자를 바꾸고 이름이 겹치면 꼬리를 붙인다."""
    b = re.sub(r'[\\/:*?"<>|#^\[\]]', '·', str(name)).strip().strip('.') or '무제'
    b = re.sub(r'\s+', ' ', b)[:90]
    n = b if not suffix else f'{b} ({suffix})'
    k, i = n, 2
    while k in used:
        k = f'{n} {i}'; i += 1
    used.add(k)
    return k

def write(folder, name, props, body):
    fm = ['---']
    for k, v in props.items():
        if v is None or (isinstance(v, float) and pd.isna(v)):
            continue
        if isinstance(v, list):
            fm.append(f'{k}:'); fm += [f'  - {json.dumps(x, ensure_ascii=False)}' for x in v]
        elif isinstance(v, (int, float)):
            fm.append(f'{k}: {round(v, 3) if isinstance(v, float) else v}')
        else:
            fm.append(f'{k}: {json.dumps(str(v), ensure_ascii=False)}')
    fm.append('---')
    with open(os.path.join(OUT, folder, name + '.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(fm) + '\n\n' + body.strip() + '\n')

L = lambda n: f'[[{n}]]'
num = lambda x, d=1: '-' if x is None or pd.isna(x) else f'{x:,.{d}f}'

# ---------- 분류 노드 ----------
class _Min(dict):
    def __missing__(self, k):  # 보고서 기관명(공백 없는 이름)도 같은 규칙으로 약칭, 한 번만 이름을 정한다
        self[k] = fname(k)
        return self[k]
MIN = _Min({o: fname(o) for o in DL['ministries']})
TYP = {t: fname(t, '집행유형') for t in DL['types']}
KIND = {k: fname(k + '지표' if k != '만족도' else '만족도 지표') for k in ['결과', '과정', '산출', '만족도']}

# ---------- 시행주체 ----------
proj_of = {}
for pid, lst in impl.items():
    for v in lst:
        proj_of.setdefault(v, []).append(pid)
IMP = {v: fname(v, '시행주체') if v in MIN or v in TYP else fname(v) for v in proj_of}

# ---------- 세부사업 (설명자료 1,247 + 보고서에만 있는 사업) ----------
PRJ = {}
dmap = {p['id']: p for p in DL['projects']}
for _, r in dd.iterrows():
    PRJ[('id', r['id'])] = fname(r['사업명'], r['기관'] if (dd['사업명'] == r['사업명']).sum() > 1 else '')
rep_only = m[m['id'].isna()]
for _, r in rep_only.iterrows():
    PRJ[('k', r['기관'], r['k'])] = fname(r['세부사업'], '보고서')
def pkey(r):
    return ('id', r['id']) if isinstance(r['id'], str) else ('k', r['기관'], r['k'])

# ---------- 성과지표 ----------
for _, r in si.iterrows():
    key = pkey(r)
    pn = PRJ.get(key)
    nm = fname(r['성과지표'], '')
    band = '미달' if r['달성률'] < 100 else '100~105%' if r['달성률'] < 105 else '105% 이상'
    tags = ['성과지표', f'달성/{band}'.replace('~', '-').replace('%', '').replace(' ', '')]
    if isinstance(r.get('목표변경'), str) and r['목표변경'] in ('상향', '하향'): tags.append(f'목표{r["목표변경"]}')
    body = f"""# {r['성과지표']}

- 부처: {L(MIN[r['기관']])}
- 세부사업: {L(pn) if pn else r['세부사업'] + ' (연결 안 됨)'}
- 지표 성격(자동 분류): {L(KIND[r['지표성격']])}
- 집행유형: {L(TYP[r['집행유형']]) if isinstance(r['집행유형'], str) else '미연결'}
- 2025 목표 {r['목표']} → 실적 {r['실적']} · 달성률 **{num(r['달성률'])}%** ({band})
- 연중 목표 수정: {r['목표변경'] if isinstance(r['목표변경'], str) else '-'}{'' if pd.isna(r.get('변경률')) else f" ({r['변경률'] * 100:+.1f}%)"}
"""
    if isinstance(r.get('수정사유'), str): body += f"- 수정 사유: {r['수정사유'][:200]}\n"
    if isinstance(r.get('측정방법'), str): body += f"\n## 측정 방법\n{r['측정방법'][:600]}\n"
    body += f"\n관련: {L('결과1 달성률 100% 쏠림')}{', ' + L('결과2 목표 설정') if isinstance(r['목표변경'], str) else ''}, {L('결과4 지표 선택과 달성')}\n"
    write('11 성과지표', nm, dict(부처=r['기관'], 지표성격=r['지표성격'], 달성률=float(r['달성률']), 목표=str(r['목표']), 실적=str(r['실적']), tags=tags), body)
    si.loc[_, '_note'] = nm

# ---------- 세부사업 노트 ----------
mi = m.set_index('id')
for key, nm in PRJ.items():
    if key[0] == 'id':
        d = dd[dd['id'] == key[1]].iloc[0]; org = d['기관']; t = d['집행유형']; title = d['사업명']
        rep = mi.loc[key[1]] if key[1] in mi.index else None
        imps = impl.get(key[1], [])
        inds = si[si['id'] == key[1]]
        dl = dmap.get(key[1], {})
        mix = dl.get('mix', {})
    else:
        rep = m[(m['기관'] == key[1]) & (m['k'] == key[2])].iloc[0]; org = key[1]; t = None; title = rep['세부사업']; imps = []
        inds = si[(si['기관'] == key[1]) & (si['k'] == key[2]) & si['id'].isna()]; mix = {}
    exec25 = None if rep is None else rep['rep_집행률_2025']
    g27 = None
    if rep is not None and not pd.isna(rep.get('g27')) and rep.get('b26', 0) and rep['b26'] > 0:
        g27 = (rep['g27'] / rep['b26'] - 1) * 100
    body = f"# {title}\n\n- 부처: {L(MIN[org])}\n- 집행유형: {L(TYP[t]) if isinstance(t, str) else '미연결(설명자료 없음)'}\n"
    if mix: body += '- 비목 구성: ' + ', '.join(f'{k} {v * 100:.0f}%' for k, v in sorted(mix.items(), key=lambda x: -x[1]) if v >= .01) + '\n'
    if imps: body += '- 시행주체: ' + ', '.join(L(IMP[v]) for v in imps) + '\n'
    if rep is not None: body += f"- 2025 집행률 {num(exec25)}%"
    if g27 is not None: body += f" · 2027 정부안 증감 {g27:+.1f}%"
    if rep is not None and not pd.isna(rep.get('평균달성률')): body += f" · 성과지표 평균 달성률 {num(rep['평균달성률'])}%"
    body += '\n'
    if len(inds):
        body += '\n## 성과지표\n' + '\n'.join(f"- {L(x['_note'])} · {num(x['달성률'])}%" for _, x in inds.iterrows()) + '\n'
    if isinstance(key[1], str) and key[0] == 'id':
        body += f"\n[예산프리즘에서 보기](https://lloydknam.github.io/AIBudget/index.html#explore/{key[1]})\n"
    tags = ['세부사업'] + ([f'집행유형/{t}'.replace('·', '-')] if isinstance(t, str) else []) + (['성과지표있음'] if len(inds) else [])
    write('10 세부사업', nm, dict(부처=org, 집행유형=t if isinstance(t, str) else None, 집행률_2025=None if exec25 is None or pd.isna(exec25) else float(exec25),
                               증감_2027=None if g27 is None else float(g27), tags=tags), body)

# ---------- 시행주체 노트 ----------
id2note = {k[1]: v for k, v in PRJ.items() if k[0] == 'id'}
hubs = {t['n'] for t in S['A16']['top']}
for v, pids in proj_of.items():
    orgs = sorted({dmap[p]['m'] for p in pids if p in dmap})
    body = f"# {v}\n\n- 맡은 전 부처 세부사업 {len(pids)}개 · 부처: {', '.join(L(MIN[o]) for o in orgs)}\n"
    if len(pids) >= S['A16']['hub_cut'] and v not in ('부처 직접', '지방자치단체'): body += f"- 허브 기관(사업 {S['A16']['hub_cut']}개 이상) · {L('결과5 시행주체 연결망')}\n"
    body += '\n## 사업\n' + '\n'.join(f'- {L(id2note[p])}' for p in pids if p in id2note) + '\n'
    tags = ['시행주체'] + (['허브'] if len(pids) >= S['A16']['hub_cut'] and v not in ('부처 직접', '지방자치단체') else [])
    write('12 시행주체', IMP[v], dict(사업수=len(pids), tags=tags), body)

# ---------- 분류 노트 ----------
for o in sorted(set(MIN.keys()) | set(si['기관']) | set(dd['기관'])):
    nm = MIN[o]
    ps = dd[dd['기관'] == o]; n_ind = int((si['기관'] == o).sum()); b = S['A2']['by_org'].get(o, {})
    kinds = S['A12']['by_org'].get(o, {})
    body = f"# {o}\n\n- 설명자료 세부사업 {len(ps)}개 · 보조사업 성과지표 {n_ind}개\n- 달성 비율 {b.get('ach', 0) * 100:.0f}% · 95~100% {b.get('b95')}개 대 100~105% {b.get('b100')}개\n"
    body += '- 지표 성격: ' + ', '.join(f"{L(KIND[k])} {kinds.get(k, 0)}" for k in KIND) + '\n'
    body += '- 집행유형별 사업 수: ' + ', '.join(f'{L(TYP[t])} {int((ps["집행유형"] == t).sum())}' for t in TYP) + '\n'
    body += f"\n관련: {L('결과1 달성률 100% 쏠림')}, {L('가설5 부처 관행')}\n"
    write('01 부처', nm, dict(tags=['부처']), body)
for t, nm in TYP.items():
    ps = dd[dd['집행유형'] == t]; x = S['A6']['crosstab'].get(t, {})
    body = f"# {t}\n\n- 전 부처 세부사업 {len(ps)}개\n- 보조사업 지표 성격: " + ', '.join(f"{L(KIND[k])} {x.get(k, 0)}" for k in KIND) + f"\n\n관련: {L('가설4 간접 집행과 지표 선택')}, {L('결과4 지표 선택과 달성')}\n"
    write('02 집행유형', nm, dict(tags=['집행유형']), body)
for k, nm in KIND.items():
    v = S['A7']['by_kind'][k]
    body = f"# {nm}\n\n- 지표 {v['n']}개 · 달성 {v['ach'] * 100:.1f}% · 100~105% {v['near'] * 100:.1f}%\n- 지표명 낱말로 자동 분류한 1차 값(수작업 검증 전)\n\n관련: {L('결과4 지표 선택과 달성')}\n"
    write('03 지표성격', nm, dict(tags=['지표성격']), body)

# ---------- 연구 노트 (이론·가설·결과) ----------
R = '00 연구'
write(R, '연구 지도', dict(tags=['연구']), f"""# 정부 성과관리에서 무엇을 성과로 측정하는가

사회정책 과제의 집행 구조와 성과 측정 · 전 부처 61개 기관 2025회계연도 성과보고서 × 2027 예산안 설명자료

## 이론
- {L('이론 목표 게임과 톱니 효과')}
- {L('이론 탈동조화')}
- {L('이론 정책수단론')}

## 가설 → 결과
- {L('가설1 문턱 쏠림')} → {L('결과1 달성률 100% 쏠림')} (지지)
- {L('가설2 목표 톱니')} → {L('결과2 목표 설정')} (부처를 하나씩 빼도 비대칭은 유의하지 않음)
- {L('가설3 성과-예산 환류')} → {L('결과3 성과와 예산')} (기각: 성과도 집행률도 2027 증감을 설명하지 못함)
- {L('가설4 간접 집행과 지표 선택')} → {L('결과4 지표 선택과 달성')} (기각)
- {L('가설5 부처 관행')} → {L('결과4 지표 선택과 달성')} (첫 근거)
- {L('가설6 허브 기관')} → {L('결과5 시행주체 연결망')} (기각)

## 분류
부처: {', '.join(L(v) for v in MIN.values())}
집행유형: {', '.join(L(v) for v in TYP.values())}
지표 성격: {', '.join(L(v) for v in KIND.values())}

실험 페이지: https://lloydknam.github.io/AIBudget/lab/delivery.html
""")
write(R, '이론 목표 게임과 톱니 효과', dict(tags=['이론']), f"""# 목표 게임과 톱니 효과

대리인이 평가 목표를 '딱 넘길 만큼' 맞추고(문턱 효과), 올해 실적이 내년 목표를 끌어올리는 것을 피하려 실적을 조절하는(톱니 효과) 행태.

- 검토할 문헌: Weitzman(1980) 톱니 원리, Bevan·Hood(2006) 영국 공공부문 목표 게임
- 방법: Saez(2010)·Chetty 외(2011) 문턱 쏠림 추정
- 연결: {L('가설1 문턱 쏠림')}, {L('가설2 목표 톱니')}
""")
write(R, '이론 탈동조화', dict(tags=['이론']), f"""# 탈동조화(decoupling)

조직이 제도적 요구에 형식적으로 순응하면서 실제 활동과는 분리시키는 현상. 성과보고서가 '목표 충족 보고'로 작동하고 예산이 이를 보지 않는다면 탈동조화의 사례.

- 검토할 문헌: Meyer·Rowan(1977)
- 연결: {L('가설3 성과-예산 환류')}, {L('가설5 부처 관행')}
""")
write(R, '이론 정책수단론', dict(tags=['이론']), f"""# 정책수단론(집행의 간접성)

보조금·위탁·출연처럼 제3자를 거치는 간접 수단일수록 정부가 결과를 통제·측정하기 어렵다는 관점.

- 검토할 문헌: Salamon(2002) 정부의 도구
- 연결: {L('가설4 간접 집행과 지표 선택')}, {L('가설6 허브 기관')}
""")
A2, A3, A4, A12, A16, A11 = S['A2'], S['A3'], S['A4'], S['A12'], S['A16'], S['A11']
hyp = [
 ('가설1 문턱 쏠림', '이론 목표 게임과 톱니 효과', '달성률이 100% 바로 위에 비정상적으로 몰린다.', '결과1 달성률 100% 쏠림'),
 ('가설2 목표 톱니', '이론 목표 게임과 톱니 효과', '전년 초과 달성은 다음 목표를 크게 올리고, 미달은 덜 내린다(비대칭).', '결과2 목표 설정'),
 ('가설3 성과-예산 환류', '이론 탈동조화', '성과지표를 달성한 사업일수록 다음 예산이 늘어난다.', '결과3 성과와 예산'),
 ('가설4 간접 집행과 지표 선택', '이론 정책수단론', '간접 집행 사업일수록 결과 대신 산출·만족도 지표를 쓴다.', '결과4 지표 선택과 달성'),
 ('가설5 부처 관행', '이론 탈동조화', '지표 구성은 집행구조보다 부처의 관행을 따른다.', '결과4 지표 선택과 달성'),
 ('가설6 허브 기관', '이론 정책수단론', '여러 사업을 맡는 허브 공공기관을 거치는 사업은 보고 행태가 다르다.', '결과5 시행주체 연결망'),
]
for h, th, txt, res in hyp:
    write(R, h, dict(tags=['가설']), f"# {h}\n\n{txt}\n\n- 이론: {L(th)}\n- 결과: {L(res)}\n- 지도: {L('연구 지도')}\n")
odds = {r['l']: r for r in A11['odds']}; bud = {r['l']: r for r in A11['budget']}
write(R, '결과1 달성률 100% 쏠림', dict(tags=['결과']), f"""# 결과1 달성률 100% 쏠림

- 지표 {A2['n']}개 중 달성 {A2['achieved'] * 100:.1f}%
- 95~100% {A2['b95_100']}개 대 100~105% {A2['b100_105']}개 (이항검정 p < 1e-25)
- 100~106% 구간 실제/기대 {A2['excess_ratio']}배 (부트스트랩 95% {A2['excess_ci'][0]}~{A2['excess_ci'][1]})
- 부처별 달성 분포 기록: {', '.join(L(MIN[o]) for o in A2['by_org'])}
- 가설: {L('가설1 문턱 쏠림')} → 지지
""")
write(R, '결과2 목표 설정', dict(tags=['결과']), f"""# 결과2 목표 설정

- 초과분 반영 {A3['coef']['gap_pos']['b']:.2f}, 미달분 반영 {A3['coef']['gap_neg']['b']:.2f} (비대칭 p = {A3['asym_p']})
- 전년 초과 {A3['n_prev_over']}건의 {A3['target_below_prev_actual'] * 100:.0f}%는 새 목표를 전년 실적보다 낮게
- 문화체육관광부를 빼면 초과분 {A3['leave_one_out']['문화체육관광부']['pos']:.2f}, 미달분 {A3['leave_one_out']['문화체육관광부']['neg']:.2f} (비대칭 p = {A3['leave_one_out']['문화체육관광부']['asym_p']}) → 비대칭은 한 부처의 관행
- 연중 하향 지표 {len([r for r in S['A14'] if r['ch'] == '하향'])}개 중 {sum(1 for r in S['A14'] if r['ch'] == '하향' and r['ar'] < 100 and r['r'] >= 100)}개는 원래 목표 미달인데 내린 목표로 '달성' (태그 #목표하향)
- 가설: {L('가설2 목표 톱니')} → 기각(비대칭 p = {S['A3']['asym_p']}) (→ {L('가설5 부처 관행')})
""")
b = bud['2025 집행률 +10%p · 전 사업']; a = bud['평균 달성률 +10%p']
write(R, '결과3 성과와 예산', dict(tags=['결과']), f"""# 결과3 성과와 예산

- 2025 집행률 +10%p → 2027 정부안 {b['est']:+.1f}% (95% {b['lo']}~{b['hi']}, p = {b['p']}) (61개 기관 기준; 집행률 계수 95% 구간이 0을 포함)
- 부처별 집행률 계수: {', '.join(f"{k} {v['b']:+.2f} (p = {v['p']})" for k, v in S['A5']['by_org'].items())}
- 평균 달성률 +10%p → {a['est']:+.1f}% (p = {a['p']}), 미달 지표 유무도 무관
- 집행률–달성률 순위상관 {S['A8']['spearman']} (p = {S['A8']['p']})
- 불용률–달성률 ρ = {S['A15']['rho']} (탐색 결과, 불용 0% 제외해도 {S['A15']['rho_pos']})
- 가설: {L('가설3 성과-예산 환류')} → 기각
""")
o = odds
write(R, '결과4 지표 선택과 달성', dict(tags=['결과']), f"""# 결과4 지표 선택과 달성

- 집행유형 × 지표 성격: χ²({A12['type_df']}) = {A12['type_chi2']}, p = {A12['type_p']}, V = {A12['type_cramer_v']} → {L('가설4 간접 집행과 지표 선택')} 기각
- 부처 × 지표 성격: χ²({A12['df']}) = {A12['chi2']}, p = {A12['p']}, V = {A12['cramer_v']} → {L('가설5 부처 관행')} 첫 근거
- 달성 오즈비(산출 = 1): 결과 {o['결과지표 (vs 산출)']['est']} (p = {o['결과지표 (vs 산출)']['p']}), 과정 {o['과정지표 (vs 산출)']['est']} (p = {o['과정지표 (vs 산출)']['p']}), 만족도 {o['만족도 지표 (vs 산출)']['est']}
- 지표 성격: {', '.join(L(v) for v in KIND.values())}
""")
h1 = next(r for r in A16['by_hub'] if r['hub'] == 1); h0 = next(r for r in A16['by_hub'] if r['hub'] == 0)
write(R, '결과5 시행주체 연결망', dict(tags=['결과']), f"""# 결과5 시행주체 연결망

- 사업 {A16['projects']}개 × 기관 {A16['nodes']}곳, 연결 {A16['edges']}개
- 허브(사업 {A16['hub_cut']}개 이상) {A16['hubs']}곳: {', '.join(L(IMP[t['n']]) for t in A16['top'][:10])} …
- 달성 비율 허브 경유 {h1['ach'] * 100:.0f}% vs 그 외 {h0['ach'] * 100:.0f}% (p = {A16['logit_ach']['hub']['p']}), 100~105% {h1['near'] * 100:.0f}% vs {h0['near'] * 100:.0f}% (p = {A16['logit_near']['hub']['p']})
- 가설: {L('가설6 허브 기관')} → 기각
- 그래프 보기에서 '12 시행주체' 폴더와 #허브 태그로 걸러 보면 연결망이 보인다.
""")

# ---------- 그래프 색 ----------
def rgb(h): return int(h.lstrip('#'), 16)
groups = [('path:"00 연구"', '#facc15'), ('path:"01 부처"', '#eb6263'), ('path:"02 집행유형"', '#e76624'), ('path:"03 지표성격"', '#d28e05'),
          ('path:"12 시행주체"', '#00a888'), ('path:"11 성과지표"', '#9887ef'), ('path:"10 세부사업"', '#338ced')]
json.dump({"colorGroups": [{"query": q, "color": {"a": 1, "rgb": rgb(c)}} for q, c in groups], "showTags": False, "showAttachments": False,
           "hideUnresolved": True, "showOrphans": True, "nodeSizeMultiplier": 1, "lineSizeMultiplier": 0.6, "centerStrength": 0.5,
           "repelStrength": 12, "linkStrength": 1, "linkDistance": 120},
          open(os.path.join(OUT, '.obsidian', 'graph.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
write('.', '읽어보기', dict(tags=['연구']), f"""# 읽어보기

옵시디언에서 이 폴더를 볼트로 열면 됩니다(볼트 열기 → 폴더를 볼트로 열기).

- 시작: {L('연구 지도')}
- 그래프 보기 색: 노랑 = 연구(이론·가설·결과), 빨강 = 부처, 주황 = 집행유형, 겨자 = 지표 성격, 초록 = 시행주체, 보라 = 성과지표, 파랑 = 세부사업
- 노트 수가 많아 전체 그래프는 무겁습니다. 필터에 `path:"00 연구" OR path:"01 부처" OR path:"12 시행주체"`처럼 폴더를 골라 보거나, 노트 하나를 열고 로컬 그래프를 쓰는 편이 읽기 좋습니다.
- 태그: #허브 #목표하향 #목표상향 #달성/미달 #달성/100-105 #성과지표있음
- 자료: 열린재정 공개 2025회계연도 성과보고서(61개 기관), 2027년 예산안 세부사업 설명자료. 지표 성격은 자동 분류한 1차 값입니다.
- 다시 만들기: AIBudget 레포 `python3 scripts/thesis/build_obsidian.py <폴더>`
""")
n = sum(len(fs) for _, _, fs in os.walk(OUT))
print('notes', n, '→', OUT)
