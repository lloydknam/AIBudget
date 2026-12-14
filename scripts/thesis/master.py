"""전 부처(성과보고서 61개 기관) 2025 성과보고서 × 예산프리즘 설명자료 → 세부사업 단위 마스터 데이터"""
import pandas as pd, numpy as np, re, json, gzip, glob, os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(ROOT, 'scripts'))
from build_lab_delivery import tbl_after, kind_of, num, yn

R = os.path.join(ROOT, 'data/lab/perf/all_2025')   # perfparse/parse_report.py 출력 (61개 기관)
OUT = os.path.join(ROOT, 'data/lab/thesis')
os.makedirs(OUT, exist_ok=True)
SOC = None  # None = 전 부처. 보고서 기관명과 설명자료 부처명의 개편 전후 차이는 ALIAS로 맞춘다
ALIAS = {'재정경제부': '기획재정부', '기획예산처': '기획재정부',
         '진실·화해를위한과거사정리위원회': '진실화해를위한과거사정리위원회'}
key = lambda x: re.sub(r'[^가-힣A-Za-z0-9]', '', str(x))
org = lambda s: s.str.replace(r'\s', '', regex=True)

# ---------- 1. 예산프리즘 설명자료 (2027 정부안 기준) ----------
rows = []
for f in sorted(glob.glob(os.path.join(ROOT, 'desc/*.json.gz'))):
    d = json.load(gzip.open(f))
    if SOC is not None and d.get('ministry') not in SOC:
        continue
    if 'blocks' not in d:
        continue
    bl = d['blocks']
    t = tbl_after(bl, ['비목별예산내역', '비목별계획내역'])
    if not t:
        continue
    mix, s = {}, {}
    for r in t[1:]:
        m = re.search(r'\((\d{3}-\d{2})\)', r[0])
        if not m or len(r) != 10:
            continue
        v = [num(x) for x in r[1:]]
        w = v[8] if v[8] is not None else v[5]
        if w and w > 0:
            k = kind_of(m.group(1)); mix[k] = mix.get(k, 0) + w
        for nm, i in (('b25', 0), ('cur25', 1), ('ex25', 2), ('co25', 3), ('un25', 4), ('b26', 5), ('cur26', 6), ('ex26', 7), ('g27', 8)):
            if v[i] is not None:
                s[nm] = s.get(nm, 0) + v[i]
    if not mix:
        continue
    tot = sum(mix.values())
    rec = dict(id=d['id'], 기관=re.sub(r'\s', '', ALIAS.get(d['ministry'], d['ministry'])), 설명부처=d['ministry'], 사업명=d['name'], k=key(d['name']), 집행유형=max(mix, key=mix.get),
               **{'비중_' + a: mix.get(a, 0) / tot for a in ['개인급여', '자치단체이전', '민간보조·위탁', '출연', '직접', '기타']}, **s)
    ft = tbl_after(bl, ['사업지원형태'])
    if ft and len(ft) >= 2:
        row = dict(zip([re.sub(r'\s|/|\(%\)', '', h) for h in ft[0]], ft[1]))
        r_ = num(row.get('국고보조율', ''))
        rec['국고보조율'] = r_ if r_ is not None and 0 < r_ <= 100 else np.nan
    nt = tbl_after(bl, ['사업성격'])
    if nt and len(nt) >= 2:
        rec['신규'] = int(yn(dict(zip([h.replace(' ', '') for h in nt[0]], nt[1])).get('신규', '')))
    it = tbl_after(bl, ['시행주체'])
    rec['시행주체수'] = len({r[2].strip() for r in it[1:] if len(r) >= 3 and r[2].strip()}) if it else np.nan
    rows.append(rec)
desc = pd.DataFrame(rows)
desc = desc.drop_duplicates(['기관', 'k'])

# ---------- 2. 성과보고서 표 ----------
ex = pd.read_csv(f'{R}/execution.csv'); ex['기관'] = org(ex['기관']); ex['k'] = ex['세부사업'].map(key)
ex = ex.drop_duplicates(['기관', 'k', '연도'])
exw = ex.pivot_table(index=['기관', 'k'], columns='연도', values=['예산현액', '결산', '집행률', '예산'], aggfunc='first')
exw.columns = [f'rep_{a}_{int(b)}' for a, b in exw.columns]
exw = exw.reset_index()
nm = ex.groupby(['기관', 'k'])[['세부사업', '단위사업']].first().reset_index()
exw = exw.merge(nm, on=['기관', 'k'])

si = pd.read_csv(f'{R}/subsidy_indicators.csv'); si['기관'] = org(si['기관']); si['k'] = si['세부사업'].map(key)
si = si[si['달성률'].notna() & si['성과지표'].notna()].copy()
# 실적이 숫자가 아닌 지표(집계중·정산중·이관·미확정 등)는 보고서에 달성률 0으로 적혀 있어도 '미달'이 아니라 결측으로 뺀다
si = si[si['실적'].notna()].copy()
si['ik'] = si['성과지표'].map(key)


def ind_kind(x):
    x = str(x)
    if '만족도' in x:
        return '만족도'
    if re.search(r'(공정률|집행률|신청률|참여율|참여 ?비율|지원 ?비율|처리율|이행률|가입률|충족률|구축률|완료율|가동률|이용률)', x):
        return '과정'
    if re.search(r'((?<!법)률|(?<!자)율|비율|변화|증가|감소|개선|점수|지수|수준|격차)', x):   # v2: 법률·자율 오분류 교정
        return '결과'
    return '산출'


si['지표성격'] = si['성과지표'].map(ind_kind)
si['달성'] = (si['달성률'] >= 100).astype(int)
si['근소초과'] = ((si['달성률'] >= 100) & (si['달성률'] < 105)).astype(int)
si['rate_c'] = si['달성률'].clip(upper=200)

ch = pd.read_csv(f'{R}/target_changes.csv'); ch['기관'] = org(ch['기관'])
ch = ch[ch['수준'] == '보조사업'].copy(); ch['k'] = ch['세부사업'].map(key); ch['ik'] = ch['지표_후'].map(key)
ch = ch[ch['목표_전'].notna() & ch['목표_후'].notna()]
ch['목표변경'] = np.select([ch['목표_후'] < ch['목표_전'], ch['목표_후'] > ch['목표_전']], ['하향', '상향'], '유지')
ch['변경률'] = ch['목표_후'] / ch['목표_전'] - 1
si = si.merge(ch[['기관', 'k', 'ik', '목표변경', '변경률', '수정사유']].drop_duplicates(['기관', 'k', 'ik']), on=['기관', 'k', 'ik'], how='left')

agg = si.groupby(['기관', 'k']).agg(지표수=('달성률', 'size'), 평균달성률=('rate_c', 'mean'), 미달지표=('달성', lambda x: (x == 0).sum()),
                                   근소초과비중=('근소초과', 'mean'), 결과지표비중=('지표성격', lambda x: (x == '결과').mean())).reset_index()

# ---------- 3. 병합 ----------
m = exw.merge(desc, on=['기관', 'k'], how='left', suffixes=('', '_d')).merge(agg, on=['기관', 'k'], how='left')
m['설명자료연결'] = m['id'].notna()
m['성과지표연결'] = m['지표수'].notna()
# 지표 단위 자료에도 집행유형·예산 붙이기
sid = si.merge(desc[['기관', 'k', 'id', '집행유형', 'cur25', 'b26', 'g27', '국고보조율', '시행주체수', '신규']], on=['기관', 'k'], how='left') \
        .merge(exw[['기관', 'k', 'rep_집행률_2025', 'rep_예산현액_2025']], on=['기관', 'k'], how='left')

m.to_csv(f'{OUT}/master_project.csv', index=False, encoding='utf-8-sig')
sid.to_csv(f'{OUT}/master_indicator.csv', index=False, encoding='utf-8-sig')
desc.to_csv(f'{OUT}/desc_social.csv', index=False, encoding='utf-8-sig')
print('설명자료 사업', len(desc), '| 보고서 집행표 사업', len(exw), '| 설명자료 연결', int(m['설명자료연결'].sum()), '| 성과지표 연결', int(m['성과지표연결'].sum()))
print('지표', len(si), '| 지표-집행유형 연결', int(sid['집행유형'].notna().sum()), '| 지표-목표변경 연결', int(si['목표변경'].notna().sum()))
print(m.groupby('기관')[['설명자료연결', '성과지표연결']].agg(['sum', 'size']).to_string())
