"""예산 데이터(설명자료·보고서 집행표) ↔ 성과보고서 지표 관계 분석. 결과는 out/results.json 과 표 CSV."""
import pandas as pd, numpy as np, json, re, warnings
import statsmodels.formula.api as smf
from scipy import stats
warnings.filterwarnings('ignore')
import os
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
O = os.path.join(ROOT, 'data/lab/thesis')
m = pd.read_csv(f'{O}/master_project.csv')
si = pd.read_csv(f'{O}/master_indicator.csv')
body = pd.read_csv(os.path.join(ROOT, 'data/lab/perf/social_2025/indicators_body.csv')); body['기관'] = body['기관'].str.replace(r'\s', '', regex=True)
RES = {}


def coef_table(fit, prefix):
    out = {}
    for k in fit.params.index:
        if k.startswith(prefix):
            out[k] = dict(b=round(float(fit.params[k]), 4), se=round(float(fit.bse[k]), 4), p=round(float(fit.pvalues[k]), 4))
    return out


# ---------- A1. 두 자료의 정합성: 보고서 2025 결산 vs 설명자료 2025 집행액 ----------
x = m.dropna(subset=['rep_결산_2025', 'ex25'])
x = x[(x['rep_결산_2025'] > 0) & (x['ex25'] > 0)]
rel = (x['ex25'] / x['rep_결산_2025'] - 1).abs()
RES['A1'] = dict(n=len(x), within1pct=round(float((rel < .01).mean()), 3), within5pct=round(float((rel < .05).mean()), 3),
                 spearman=round(float(stats.spearmanr(x['rep_결산_2025'], x['ex25']).statistic), 4))

# ---------- A2. 달성률 100% 문턱 쏠림 (bunching) ----------
r = si['달성률']
bins = np.arange(70, 141, 1.0)
cnt, _ = np.histogram(r, bins=bins)
mid = bins[:-1] + .5
excl = (mid >= 97) & (mid < 106)                       # 쏠림 창
X = np.vstack([np.ones_like(mid), (mid - 100), (mid - 100) ** 2, (mid - 100) ** 3]).T
beta = np.linalg.lstsq(X[~excl], cnt[~excl], rcond=None)[0]
cf = X @ beta
above = excl & (mid >= 100); below = excl & (mid < 100)
excess = cnt[above].sum() - cf[above].sum(); missing = cf[below].sum() - cnt[below].sum()
# 부트스트랩 신뢰구간
rng = np.random.default_rng(7); boots = []
for _ in range(500):
    rb = rng.choice(r.values, size=len(r), replace=True)
    cb, _ = np.histogram(rb, bins=bins)
    bb = np.linalg.lstsq(X[~excl], cb[~excl], rcond=None)[0]
    boots.append((cb[above].sum() - (X @ bb)[above].sum()) / max((X @ bb)[above].sum(), 1e-9))
b95_100 = int(((r >= 95) & (r < 100)).sum()); b100_105 = int(((r >= 100) & (r < 105)).sum())
RES['A2'] = dict(n=int(len(r)), achieved=round(float((r >= 100).mean()), 3), b95_100=b95_100, b100_105=b100_105,
                 binom_p=float(stats.binomtest(b100_105, b95_100 + b100_105, .5, alternative='greater').pvalue),
                 excess_ratio=round(float(excess / cf[above].sum()), 2), excess_ci=[round(float(np.percentile(boots, 2.5)), 2), round(float(np.percentile(boots, 97.5)), 2)],
                 missing_below=round(float(missing), 1), excess_above=round(float(excess), 1),
                 hist=dict(mid=mid.tolist(), cnt=cnt.tolist(), cf=[round(float(v), 2) for v in cf]),
                 by_org={k: dict(n=int(len(g)), ach=round(float((g >= 100).mean()), 3), b95=int(((g >= 95) & (g < 100)).sum()), b100=int(((g >= 100) & (g < 105)).sum()))
                         for k, g in si.groupby('기관')['달성률']})

# ---------- A3. 목표 설정의 톱니(ratchet): 프로그램 성과지표 4개년 ----------
b = body[body['구분'].isin(['목표', '실적'])].dropna(subset=['값'])
b['ik'] = b['기관'] + '|' + b['성과지표'].astype(str).map(lambda s: re.sub(r'[^가-힣A-Za-z0-9]', '', s))
pv = b.pivot_table(index=['ik', '연도'], columns='구분', values='값', aggfunc='first').reset_index().sort_values(['ik', '연도'])
pv['T_prev'] = pv.groupby('ik')['목표'].shift(); pv['A_prev'] = pv.groupby('ik')['실적'].shift()
pv = pv.dropna(subset=['목표', 'T_prev', 'A_prev'])
pv = pv[(pv['T_prev'] > 0) & (pv['A_prev'] > 0) & (pv['목표'] > 0)]
pv['dT'] = np.log(pv['목표'] / pv['T_prev'])
pv['gap'] = np.log(pv['A_prev'] / pv['T_prev'])
pv = pv[(pv['dT'].abs() < 1) & (pv['gap'].abs() < 1)]
pv['gap_pos'] = pv['gap'].clip(lower=0); pv['gap_neg'] = pv['gap'].clip(upper=0)
pv['기관'] = pv['ik'].str.split('|').str[0]
f3 = smf.ols('dT ~ gap_pos + gap_neg + C(연도) + C(기관)', data=pv).fit(cov_type='HC1')
wt = f3.wald_test('gap_pos = gap_neg', scalar=True)
# 목표 대비 전년 실적: 목표가 전년 실적보다 낮게 잡힌 비율
pv['below_prev_actual'] = (pv['목표'] < pv['A_prev']).astype(int)
RES['A3'] = dict(n=int(len(pv)), indicators=int(pv['ik'].nunique()), coef=coef_table(f3, 'gap'), asym_p=round(float(wt.pvalue), 4),
                 target_below_prev_actual=round(float(pv.loc[pv['gap'] > 0, 'below_prev_actual'].mean()), 3),
                 n_prev_over=int((pv['gap'] > 0).sum()))

# ---------- A4. 성과계획서 목표치 변경과 달성 ----------
c = si[si['목표변경'].notna()].copy()
tab = c.groupby('목표변경')['달성률'].agg(n='size', 달성비율=lambda x: (x >= 100).mean(), 중앙값='median', 근소초과=lambda x: ((x >= 100) & (x < 105)).mean()).round(3)
c['down'] = (c['목표변경'] == '하향').astype(int); c['up'] = (c['목표변경'] == '상향').astype(int)
f4 = smf.logit('달성 ~ down + up + C(기관)', data=c).fit(disp=0)
RES['A4'] = dict(table=tab.reset_index().to_dict('records'), logit=coef_table(f4, 'down') | coef_table(f4, 'up'), n=int(len(c)),
                 reasons_down=c.loc[c['down'] == 1, '수정사유'].fillna('').str[:60].value_counts().head(6).to_dict())

# ---------- A5. 성과 → 예산 환류: 2027 정부안 증감을 무엇이 설명하나 ----------
p = m[m['설명자료연결'] & (m['b26'] > 0) & (m['g27'].notna())].copy()
p['dln27'] = np.log1p(p['g27'].clip(lower=0)) - np.log1p(p['b26'])
p = p[p['dln27'].abs() < 3]
p['lsize'] = np.log1p(p['b26'])
p['exec25'] = p['rep_집행률_2025'].clip(upper=110) / 100
p['miss'] = (p['미달지표'] > 0).astype(float)
p['ach'] = p['평균달성률'].clip(upper=150) / 100
p['집행유형'] = pd.Categorical(p['집행유형'], categories=['직접', '개인급여', '자치단체이전', '민간보조·위탁', '출연', '기타'])
f5a = smf.ols('dln27 ~ exec25 + lsize + C(집행유형) + C(기관)', data=p.dropna(subset=['exec25'])).fit(cov_type='HC1')
q = p.dropna(subset=['exec25', 'ach'])
f5b = smf.ols('dln27 ~ exec25 + miss + lsize + C(집행유형) + C(기관)', data=q).fit(cov_type='HC1')
f5c = smf.ols('dln27 ~ exec25 + ach + lsize + C(집행유형) + C(기관)', data=q).fit(cov_type='HC1')
RES['A5'] = dict(all=dict(n=int(f5a.nobs), r2=round(f5a.rsquared, 3), coef=coef_table(f5a, 'exec25') | coef_table(f5a, 'C(집행유형)')),
                 with_perf_miss=dict(n=int(f5b.nobs), r2=round(f5b.rsquared, 3), coef=coef_table(f5b, 'exec25') | coef_table(f5b, 'miss')),
                 with_perf_ach=dict(n=int(f5c.nobs), r2=round(f5c.rsquared, 3), coef=coef_table(f5c, 'exec25') | coef_table(f5c, 'ach')),
                 median_dln27=round(float(p['dln27'].median()), 4))
# 집행률 구간별 2027 증감 중앙값
p['exec_bin'] = pd.cut(p['exec25'], [0, .8, .9, .95, .99, 2], labels=['<80%', '80–90%', '90–95%', '95–99%', '99%+'])
RES['A5']['by_exec'] = p.groupby('exec_bin')['dln27'].agg(n='size', med='median').round(4).reset_index().astype({'exec_bin': str}).to_dict('records')
q['miss_l'] = q['miss'].map({0.0: '전 지표 달성', 1.0: '미달 지표 있음'})
RES['A5']['by_miss'] = q.groupby('miss_l')['dln27'].agg(n='size', med='median').round(4).reset_index().to_dict('records')

# ---------- A6. 집행구조 → 지표 선택 ----------
s6 = si.dropna(subset=['집행유형', 'cur25']).copy()
s6 = s6[s6['cur25'] > 0]; s6['lsize'] = np.log1p(s6['cur25'])
s6['결과'] = (s6['지표성격'] == '결과').astype(int); s6['만족'] = (s6['지표성격'] == '만족도').astype(int)
s6['type3'] = s6['집행유형'].map(lambda t: t if t in ('자치단체이전', '민간보조·위탁') else '기타·직접·출연·급여')
s6['type3'] = pd.Categorical(s6['type3'], categories=['기타·직접·출연·급여', '자치단체이전', '민간보조·위탁'])
f6a = smf.logit('결과 ~ C(type3) + lsize + C(기관)', data=s6).fit(disp=0)
f6b = smf.logit('만족 ~ C(type3) + lsize + C(기관)', data=s6).fit(disp=0)
RES['A6'] = dict(n=int(len(s6)), crosstab=pd.crosstab(s6['집행유형'], s6['지표성격']).to_dict('index'),
                 logit_result=coef_table(f6a, 'C(type3)'), logit_satis=coef_table(f6b, 'C(type3)'),
                 overall=s6['지표성격'].value_counts(normalize=True).round(3).to_dict(),
                 all_kind=si['지표성격'].value_counts().to_dict())

# ---------- A7. 지표 성격·집행구조와 달성 ----------
f7 = smf.logit('달성 ~ C(지표성격, Treatment("산출")) + C(type3) + lsize + C(기관)', data=s6).fit(disp=0)
RES['A7'] = dict(n=int(len(s6)), logit=coef_table(f7, 'C('),
                 by_kind=si.groupby('지표성격')['달성률'].agg(n='size', ach=lambda x: (x >= 100).mean(), near=lambda x: ((x >= 100) & (x < 105)).mean()).round(3).to_dict('index'))

# ---------- A8. 집행률 ↔ 달성률 ----------
z = m.dropna(subset=['rep_집행률_2025', '평균달성률'])
RES['A8'] = dict(n=int(len(z)), spearman=round(float(stats.spearmanr(z['rep_집행률_2025'], z['평균달성률']).statistic), 3),
                 p=round(float(stats.spearmanr(z['rep_집행률_2025'], z['평균달성률']).pvalue), 4))

# ---------- A9. 세부사업 변수 상관행렬 (Spearman) ----------
mm = m.copy()
mm['예산규모(log)'] = np.log1p(mm['rep_예산현액_2025'])
mm['예산증가 23→25'] = np.log1p(mm['rep_예산현액_2025']) - np.log1p(mm['rep_예산현액_2023'])
mm['집행률 2025'] = mm['rep_집행률_2025']
mm['집행률 3년평균'] = mm[['rep_집행률_2023', 'rep_집행률_2024', 'rep_집행률_2025']].mean(axis=1)
mm['불용률 2025'] = mm['un25'] / mm['cur25']
mm['2027 증감(log)'] = np.log1p(mm['g27'].clip(lower=0)) - np.log1p(mm['b26'])
mm['평균 달성률'] = mm['평균달성률']; mm['지표 수'] = mm['지표수']
mm['국고보조율'] = mm['국고보조율']; mm['시행주체 수'] = mm['시행주체수']
mm['이전형 비중'] = mm[['비중_자치단체이전', '비중_민간보조·위탁', '비중_출연']].sum(axis=1, min_count=1)
cols = ['예산규모(log)', '예산증가 23→25', '집행률 2025', '집행률 3년평균', '불용률 2025', '이전형 비중', '시행주체 수', '평균 달성률', '2027 증감(log)']
cm = mm[cols].corr(method='spearman').round(3)
nn = {a: {b_: int(mm[[a, b_]].dropna().shape[0]) for b_ in cols} for a in cols}
pv9 = {a: {b_: (round(float(stats.spearmanr(mm[[a, b_]].dropna()[a], mm[[a, b_]].dropna()[b_]).pvalue), 4) if a != b_ and nn[a][b_] > 10 else None) for b_ in cols} for a in cols}
RES['A9'] = dict(cols=cols, r=cm.values.tolist(), n=nn, p=pv9)

# ---------- A10. 사업 유형(집행구조) 군집: 비목 구성 k-means ----------
from sklearn.cluster import KMeans
dd = pd.read_csv(f'{O}/desc_social.csv')
F = dd[[c for c in dd.columns if c.startswith('비중_')]].fillna(0).values
km = KMeans(n_clusters=5, n_init=20, random_state=3).fit(F)
dd['군집'] = km.labels_
prof = dd.groupby('군집')[[c for c in dd.columns if c.startswith('비중_')]].mean().round(2)
prof['사업수'] = dd.groupby('군집').size()
RES['A10'] = dict(profile=prof.reset_index().to_dict('records'), inertia=round(float(km.inertia_), 2))

# ---------- 페이지용 지표 목록·메타 ----------
_k = si.copy()
RES['ind'] = [dict(o=r['기관'], b=str(r['세부사업']), i=str(r['성과지표']), tg=None if pd.isna(r['목표']) else str(r['목표']), ac=None if pd.isna(r['실적']) else str(r['실적']),
                   r=None if pd.isna(r['달성률']) else round(float(r['달성률']), 1), k=r['지표성격'], t=None if pd.isna(r['집행유형']) else r['집행유형'],
                   ch=None if pd.isna(r['목표변경']) else r['목표변경']) for _, r in _k.iterrows()]
RES['meta'] = dict(built=pd.Timestamp.now(tz='Asia/Seoul').strftime('%Y-%m-%d'), projects=int(len(m)), linked=int(m['id'].notna().sum()),
                   indicators=int(len(si)), ind_linked=int(si['id'].notna().sum()), desc_projects=int(len(dd)))
json.dump(RES, open(os.path.join(ROOT, 'data/lab/thesis.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'), default=float)
for k in ['A1', 'A2', 'A3', 'A4', 'A5', 'A6', 'A7', 'A8']:
    v = {kk: vv for kk, vv in RES[k].items() if kk not in ('hist',)}
    print(k, json.dumps(v, ensure_ascii=False, default=float)[:1500])
print('A9'); print(cm.to_string())
print('A10'); print(prof.to_string())
