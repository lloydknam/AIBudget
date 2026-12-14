"""전 부처 자료에 추가로 적용한 분석 방법 8가지 → data/lab/thesis_extra.json
1 베니포드 법칙(첫자리), 2 달성률 100% 밀도 불연속(McCrary형), 3 목표 재설정 회귀불연속(RD),
4 혼합효과 모형(기관 무작위절편), 5 분위수 회귀, 6 랜덤포레스트 + 교차검증 + 순열중요도,
7 지표 성격 규칙 재현성(TF-IDF 문자 n-gram, Cohen's κ), 8 경험적 베이즈 수축 + 부처 간 분산비율(ICC)"""
import pandas as pd, numpy as np, json, re, os, warnings
from scipy import stats
import statsmodels.formula.api as smf
import statsmodels.api as sm
warnings.filterwarnings('ignore')
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
O = os.path.join(ROOT, 'data/lab/thesis')
m = pd.read_csv(f'{O}/master_project.csv')
si = pd.read_csv(f'{O}/master_indicator.csv')
body = pd.read_csv(os.path.join(ROOT, 'data/lab/perf/all_2025/indicators_body.csv'))
body['기관'] = body['기관'].str.replace(r'\s', '', regex=True)
R = {}
rng = np.random.default_rng(11)

# 1. 베니포드 법칙: 보고된 실적값의 첫자리 분포
v = pd.to_numeric(si['실적'], errors='coerce').dropna()
v = v[v > 0]
first = v.map(lambda x: int(str(f'{x:.10g}').lstrip('0.').replace('.', '')[0]))
obs = np.array([(first == d).sum() for d in range(1, 10)])
exp_p = np.log10(1 + 1 / np.arange(1, 10))
exp = exp_p * obs.sum()
chi = stats.chisquare(obs, exp)
R['benford'] = dict(n=int(obs.sum()), chi2=round(float(chi.statistic), 2), p=float(chi.pvalue),
                    obs=(obs / obs.sum()).round(3).tolist(), exp=exp_p.round(3).tolist())
# 달성률 자체의 첫자리는 목표 설정 방식에 따라 달라지므로 참고용으로 같이 본다
r100 = si['달성률'].dropna()
d1 = r100.map(lambda x: int(str(f'{x:.10g}').lstrip('0.').replace('.', '')[0]) if x > 0 else 0)
R['benford']['rate_first_digit_share'] = (d1.value_counts(normalize=True).sort_index()).round(3).to_dict()

# 2. 100% 밀도 불연속: 90~110% 구간을 1%p 빈으로 나눠 좌우 선형적합의 경계 점프
r = si['달성률'].dropna().values
edges = np.arange(90, 111, 1.0)
cnt, _ = np.histogram(r, edges); x = edges[:-1] + .5
def jump(c):
    L, Rr = x < 100, x >= 100
    bl = np.polyfit(x[L] - 100, c[L], 1); br = np.polyfit(x[Rr] - 100, c[Rr], 1)
    return (br[1] - bl[1]) / max(bl[1], 1e-9)
j0 = jump(cnt)
boot = []
for _ in range(500):
    rb = rng.choice(r, size=len(r), replace=True)
    cb, _ = np.histogram(rb, edges); boot.append(jump(cb))
R['density'] = dict(jump_ratio=round(float(j0), 3), ci=[round(float(np.percentile(boot, 2.5)), 3), round(float(np.percentile(boot, 97.5)), 3)],
                    p_two_sided=round(float(2 * min((np.array(boot) <= 0).mean(), (np.array(boot) >= 0).mean())), 4),
                    left_count=int(cnt[x < 100].sum()), right_count=int(cnt[x >= 100].sum()), bins=cnt.tolist())

# 3. 회귀불연속: 전년 실적이 목표를 넘었는지(gap=0)에 따라 다음 목표 변화율이 점프하는가
b = body[body['구분'].isin(['목표', '실적'])].dropna(subset=['값']).copy()
b['ik'] = b['기관'] + '|' + b['성과지표'].astype(str).map(lambda s: re.sub(r'[^가-힣A-Za-z0-9]', '', s))
pv = b.pivot_table(index=['ik', '연도'], columns='구분', values='값', aggfunc='first').reset_index().sort_values(['ik', '연도'])
pv['T_prev'] = pv.groupby('ik')['목표'].shift(); pv['A_prev'] = pv.groupby('ik')['실적'].shift()
pv = pv.dropna(subset=['목표', 'T_prev', 'A_prev'])
pv = pv[(pv['T_prev'] > 0) & (pv['A_prev'] > 0) & (pv['목표'] > 0)].copy()
pv['dT'] = np.log(pv['목표'] / pv['T_prev']); pv['gap'] = np.log(pv['A_prev'] / pv['T_prev'])
pv = pv[(pv['dT'].abs() < 1) & (pv['gap'].abs() < 1)]
pv['기관'] = pv['ik'].str.split('|').str[0]
pv['above'] = (pv['gap'] >= 0).astype(int)
rd = {}
for h in [0.10, 0.15, 0.25]:
    s = pv[pv['gap'].abs() <= h].copy(); s['g'] = s['gap']
    f = smf.wls('dT ~ above + g + above:g', data=s).fit(cov_type='HC1')
    rd[f'h={h}'] = dict(n=int(f.nobs), jump=round(float(f.params['above']), 4), se=round(float(f.bse['above']), 4), p=round(float(f.pvalues['above']), 4))
R['rd'] = dict(panel_n=int(len(pv)), bandwidths=rd)

# 4. 혼합효과 모형: 2027 증감 ~ 집행률 + (1|기관)
p = m[m['설명자료연결'] & (m['b26'] > 0) & m['g27'].notna()].copy()
p['dln27'] = np.log1p(p['g27'].clip(lower=0)) - np.log1p(p['b26'])
p = p[p['dln27'].abs() < 3]
p['lsize'] = np.log1p(p['b26']); p['exec25'] = p['rep_집행률_2025'].clip(upper=110) / 100
p = p.dropna(subset=['exec25', '집행유형'])
mm = smf.mixedlm('dln27 ~ exec25 + lsize', p, groups=p['기관']).fit(reml=True)
vg = float(mm.cov_re.iloc[0, 0]); ve = float(mm.scale)
R['mixed'] = dict(n=int(mm.nobs), groups=int(p['기관'].nunique()), b_exec=round(float(mm.params['exec25']), 4),
                  se=round(float(mm.bse['exec25']), 4), p=round(float(mm.pvalues['exec25']), 4),
                  icc_org=round(vg / (vg + ve), 4))

# 5. 분위수 회귀
q = {}
for tau in [0.25, 0.5, 0.75]:
    f = smf.quantreg('dln27 ~ exec25 + lsize', p).fit(q=tau)
    q[str(tau)] = dict(b=round(float(f.params['exec25']), 4), p=round(float(f.pvalues['exec25']), 4))
R['quantile'] = dict(n=int(len(p)), exec25=q)

# 6. 랜덤포레스트: 교차검증 R², 순열 중요도
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import KFold, cross_val_score
from sklearn.inspection import permutation_importance
feat = ['exec25', 'lsize', '비중_자치단체이전', '비중_민간보조·위탁', '비중_출연', '시행주체수', '신규', '국고보조율']
X = p[feat].copy(); X['국고보조율'] = X['국고보조율'].fillna(X['국고보조율'].median())
X['시행주체수'] = X['시행주체수'].fillna(X['시행주체수'].median()); X = X.fillna(0)
y = p['dln27'].values
rf = RandomForestRegressor(n_estimators=300, min_samples_leaf=5, random_state=7, n_jobs=2)
cv = cross_val_score(rf, X, y, cv=KFold(5, shuffle=True, random_state=7), scoring='r2')
rf.fit(X, y)
pi = permutation_importance(rf, X, y, n_repeats=10, random_state=7, n_jobs=2)
imp = sorted(zip(feat, pi.importances_mean.round(4).tolist()), key=lambda t: -t[1])
R['rf'] = dict(n=int(len(y)), cv_r2_mean=round(float(cv.mean()), 3), cv_r2_sd=round(float(cv.std()), 3), importance=imp)

# 7. 지표 성격 규칙의 재현성: 규칙 라벨을 문자 n-gram 로지스틱으로 학습해 5-fold 예측과 κ 비교
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import cross_val_predict, StratifiedKFold
from sklearn.metrics import cohen_kappa_score, accuracy_score
t = si.dropna(subset=['성과지표', '지표성격']).copy()
vec = TfidfVectorizer(analyzer='char_wb', ngram_range=(2, 3), min_df=2)
Xt = vec.fit_transform(t['성과지표'].astype(str))
clf = LogisticRegression(max_iter=2000, C=2.0)
pred = cross_val_predict(clf, Xt, t['지표성격'], cv=StratifiedKFold(5, shuffle=True, random_state=7))
kap = cohen_kappa_score(t['지표성격'], pred)
dis = t.loc[t['지표성격'].values != pred, ['성과지표', '지표성격']].copy(); dis['예측'] = pred[t['지표성격'].values != pred]
R['text_check'] = dict(n=int(len(t)), accuracy=round(float(accuracy_score(t['지표성격'], pred)), 3), kappa=round(float(kap), 3),
                       examples=dis.head(8).values.tolist())

# 8. 경험적 베이즈 수축(부처별 달성 비율) + 부처 간 분산비율(선형확률모형 ICC)
g = si.groupby('기관')['달성'].agg(['sum', 'count']).reset_index()
pbar = g['sum'].sum() / g['count'].sum()
var_between = max(np.var(g['sum'] / g['count'], ddof=1) - pbar * (1 - pbar) / g['count'].mean(), 1e-6)
k0 = pbar * (1 - pbar) / var_between - 1
g['raw'] = g['sum'] / g['count']
g['eb'] = (g['sum'] + pbar * k0) / (g['count'] + k0)
g = g[g['count'] >= 5].sort_values('eb')
R['eb'] = dict(prior_mean=round(float(pbar), 3), prior_strength=round(float(k0), 1), n_orgs=int(len(g)),
               table=g.round(3).to_dict('records')[:5] + g.round(3).to_dict('records')[-5:])
lm = smf.mixedlm('달성 ~ 1', si.dropna(subset=['기관', '달성']), groups=si.dropna(subset=['기관', '달성'])['기관']).fit()
vg2 = float(lm.cov_re.iloc[0, 0]); ve2 = float(lm.scale)
R['eb']['icc_achievement'] = round(vg2 / (vg2 + ve2), 4)

json.dump(R, open(os.path.join(ROOT, 'data/lab/thesis_extra.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=float)
print(json.dumps({k: (v if k not in ('eb', 'text_check') else '...') for k, v in R.items()}, ensure_ascii=False, default=float)[:3000])
