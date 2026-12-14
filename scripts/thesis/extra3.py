"""추가 분석 3종 → data/lab/thesis_extra3.json (+ 수작업 라벨 표본 data/lab/label_sample.csv)
1 다항식 반사실 벙칭(excess mass): 1%p 구간 빈도를 포아송 다항식으로 맞추고, 임계 구간을 제외한 나머지로 반사실을 만든다.
   창 너비·다항 차수 민감도, 지표 부트스트랩 CI.
2 다중과제 주의 분산: 기관별 지표 수와 달성률 평균·분산의 관계(기관 단위 OLS, HC1; Spearman).
3 지표 성격 규칙 교정: '법률·자율'의 '률/율' 오분류를 막는 규칙 v2를 만들고, 층화 표본을 뽑아 사람이 판정할 수 있게 내보낸다."""
import pandas as pd, numpy as np, json, os, re
import statsmodels.api as sm
import statsmodels.formula.api as smf
from scipy import stats

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
O = os.path.join(ROOT, 'data/lab/thesis')
si = pd.read_csv(f'{O}/master_indicator.csv')
R = {}
rng = np.random.default_rng(2026)

# 1. 다항식 반사실 벙칭 ------------------------------------------------------
ach = pd.to_numeric(si['달성률'], errors='coerce').dropna()
ach = ach[(ach >= 70) & (ach < 140)]
edges = np.arange(70, 141, 1)

def excess(values, lo, hi, deg):
    cnt, _ = np.histogram(values, bins=edges)
    mids = edges[:-1] + 0.5
    x = (mids - 105) / 35.0
    keep = ~((mids >= lo) & (mids < hi))
    X = np.column_stack([x ** k for k in range(deg + 1)])
    fit = sm.GLM(cnt[keep], X[keep], family=sm.families.Poisson()).fit()
    cf = np.exp(X @ fit.params)
    win = ~keep
    obs_w, cf_w = cnt[win].sum(), cf[win].sum()
    return dict(obs=int(obs_w), cf=round(float(cf_w), 2), excess=round(float(obs_w - cf_w), 2),
                ratio=round(float(obs_w / cf_w), 2))

base = excess(ach.values, 100, 106, 5)
boot = []
for _ in range(300):
    b = rng.choice(ach.values, size=len(ach), replace=True)
    boot.append(excess(b, 100, 106, 5)['ratio'])
ci = np.percentile(boot, [2.5, 97.5]).round(2).tolist()
sens = []
for lo, hi in [(100, 102), (100, 104), (100, 106), (100, 108), (99, 106)]:
    for deg in [3, 5, 7]:
        r = excess(ach.values, lo, hi, deg)
        sens.append(dict(window=f'{lo}~{hi}%', degree=deg, **r))
R['bunching'] = dict(main=base, ratio_ci95=ci, sensitivity=sens)

# 2. 다중과제 주의 분산 --------------------------------------------------------
si['기관'] = si['기관'].astype(str).str.replace(r'\s', '', regex=True)
org = si.groupby('기관').agg(n=('rate_c', 'size'), mean=('rate_c', 'mean'), sd=('rate_c', 'std'),
                             short=('달성', lambda x: float((x == 0).mean())))
org = org[org['n'] >= 3].copy()
org['log_n'] = np.log(org['n'])
m1 = smf.ols('sd ~ log_n', data=org).fit(cov_type='HC1')
m2 = smf.ols('mean ~ log_n', data=org).fit(cov_type='HC1')
rho_sd = stats.spearmanr(org['n'], org['sd'])
rho_short = stats.spearmanr(org['n'], org['short'])
R['multitask'] = dict(n_orgs=int(len(org)), min_n=3,
                      b_sd_logn=round(float(m1.params['log_n']), 3), p_sd=float(m1.pvalues['log_n']),
                      b_mean_logn=round(float(m2.params['log_n']), 3), p_mean=float(m2.pvalues['log_n']),
                      spearman_n_sd=round(float(rho_sd.statistic), 3), p_spearman_sd=float(rho_sd.pvalue),
                      spearman_n_short=round(float(rho_short.statistic), 3), p_spearman_short=float(rho_short.pvalue))

# 3. 지표 성격 규칙 교정 + 표본 내보내기 ------------------------------------------
def ind_kind_v2(x):
    x = str(x)
    if '만족도' in x:
        return '만족도'
    if re.search(r'(공정률|집행률|신청률|참여율|참여 ?비율|지원 ?비율|처리율|이행률|가입률|충족률|구축률|완료율|가동률|이용률)', x):
        return '과정'
    if re.search(r'((?<!법)률|(?<!자)율|비율|변화|증가|감소|개선|점수|지수|수준|격차)', x):
        return '결과'
    return '산출'
si['성격_v1'] = si['성과지표'].astype(str).map(lambda x: '결과' if re.search(r'(률|율|비율|변화|증가|감소|개선|점수|지수|수준|격차)', x) and not re.search(r'(공정률|집행률|신청률|참여율|참여 ?비율|지원 ?비율|처리율|이행률|가입률|충족률|구축률|완료율|가동률|이용률|만족도)', x) else ('만족도' if '만족도' in x else ('과정' if re.search(r'(공정률|집행률|신청률|참여율|참여 ?비율|지원 ?비율|처리율|이행률|가입률|충족률|구축률|완료율|가동률|이용률)', x) else '산출')))
si['성격_v2'] = si['성과지표'].astype(str).map(ind_kind_v2)
changed = si[si['성격_v1'] != si['성격_v2']]
R['rule_fix'] = dict(n_total=int(len(si)), n_changed=int(len(changed)),
                     changed_examples=changed[['성과지표', '성격_v1', '성격_v2']].head(12).values.tolist(),
                     kind_counts_v2=si['성격_v2'].value_counts().to_dict())
# 층화 표본 (v2 기준 클래스별 + 교정 대상 전부): 사람이 판정할 파일
samp = []
for k in ['결과', '과정', '산출', '만족도']:
    pool = si[si['성격_v2'] == k]
    samp.append(pool.sample(min(30, len(pool)), random_state=7))
samp.append(changed.sample(min(20, len(changed)), random_state=7) if len(changed) else si.head(0))
S = pd.concat(samp).drop_duplicates(subset=['성과지표'])[['성과지표', '측정방법', '성격_v1', '성격_v2']].reset_index(drop=True)
S.insert(0, 'id', range(1, len(S) + 1))
S.to_csv(os.path.join(ROOT, 'data/lab/label_sample.csv'), index=False, encoding='utf-8-sig')
R['label_sample_n'] = int(len(S))

out = os.path.join(ROOT, 'data/lab/thesis_extra3.json')
json.dump(R, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=float)
print(json.dumps({k: R[k] for k in ['bunching', 'multitask', 'rule_fix', 'label_sample_n']}, ensure_ascii=False, default=float)[:4000])
