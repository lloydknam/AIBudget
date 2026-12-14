"""추가 분석 4종 → data/lab/thesis_extra2.json
1 위약 검정: 100% 말고 다른 기준선(90~110)에서도 같은 점프가 나오는지
2 부처 집중도: 지표 수·예산(2025)의 허핀달 지수(HHI)와 지니계수
3 둥근 수 쏠림: 목표치가 10·50의 배수에 몰리는지 (무작위 말자리 기준선과 이항검정)
4 시계열(2023→2024→2025 집행률): 집행률의 지속성과 2027 증감과의 관계 (2025 보고서 3개년 표)"""
import pandas as pd, numpy as np, json, os
from scipy import stats
import statsmodels.formula.api as smf

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
O = os.path.join(ROOT, 'data/lab/thesis')
si = pd.read_csv(f'{O}/master_indicator.csv')
mp = pd.read_csv(f'{O}/master_project.csv')
R = {}

# 1. 위약 검정 --------------------------------------------------------------
ach = pd.to_numeric(si['달성률'], errors='coerce').dropna()
def jump(c):
    inside = int(((ach >= c) & (ach < c + 1)).sum())
    nb = [int(((ach >= c + k) & (ach < c + k + 1)).sum()) for k in list(range(-5, 0)) + list(range(1, 6))]
    base = np.mean(nb)
    ratio = inside / base if base > 0 else np.nan
    p = stats.poisson.sf(inside - 1, base) if base > 0 else np.nan   # 이웃 평균을 기대치로 한 단측 검정
    return dict(cutoff=c, inside=inside, neighbour_mean=round(float(base), 2),
                ratio=round(float(ratio), 2), p=float(p))
R['placebo'] = [jump(c) for c in [85, 90, 95, 100, 105, 110, 115]]

# 2. 집중도 -------------------------------------------------------------------
def hhi(shares): return float(np.sum(np.square(shares)))
def gini(x):
    x = np.sort(np.asarray(x, float)); n = len(x)
    if n == 0 or x.sum() == 0: return np.nan
    return float((2 * np.sum((np.arange(1, n + 1)) * x) / (n * x.sum())) - (n + 1) / n)
cnt = si.groupby('기관').size()
sh_cnt = cnt / cnt.sum()
bud = mp.groupby('설명부처')['b25'].sum().dropna()
bud = bud[bud > 0]
sh_bud = bud / bud.sum()
R['concentration'] = dict(
    org_n_indicator=int(cnt.size), hhi_indicator=round(hhi(sh_cnt), 4), top5_indicator=round(float(sh_cnt.sort_values(ascending=False)[:5].sum()), 3),
    ministry_n_budget=int(bud.size), hhi_budget=round(hhi(sh_bud), 4), gini_budget=round(gini(bud.values), 3),
    top5_budget=round(float(sh_bud.sort_values(ascending=False)[:5].sum()), 3),
    top5_budget_names=list(sh_bud.sort_values(ascending=False)[:5].index),
    # 기준: 지표가 전 기관에 균등 배분되었을 때 HHI = 1/N
    hhi_uniform_indicator=round(1 / cnt.size, 4), hhi_uniform_budget=round(1 / bud.size, 4))

# 3. 둥근 수 ------------------------------------------------------------------
tg = pd.to_numeric(si['목표'], errors='coerce').dropna()
tg_int = tg[(tg == tg.round()) & (tg > 0)]
def round_test(x, mod, expect):
    k = int((x % mod == 0).sum()); n = len(x)
    b = stats.binomtest(k, n, expect, alternative='greater')
    return dict(n=n, k=k, share=round(k / n, 3), expected=expect, p=float(b.pvalue))
R['round_numbers'] = dict(
    target_int_mult10=round_test(tg_int, 10, 0.10),
    target_int_mult50=round_test(tg_int, 50, 0.02),
    # 대조군: 실적값의 10배수 비율 (실적은 목표 설정 영향을 덜 받음)
    actual_int_mult10=round_test(pd.to_numeric(si['실적'], errors='coerce').dropna().pipe(lambda s: s[(s == s.round()) & (s > 0)]), 10, 0.10))

# 4. 시계열 (3개년 집행률) -----------------------------------------------------
t = mp[['설명부처', 'rep_집행률_2023', 'rep_집행률_2024', 'rep_집행률_2025', 'g27', 'b25']].copy()
for c in ['rep_집행률_2023', 'rep_집행률_2024', 'rep_집행률_2025', 'g27']:
    t[c] = pd.to_numeric(t[c], errors='coerce')
t = t.dropna(subset=['rep_집행률_2023', 'rep_집행률_2024', 'rep_집행률_2025'])
t = t[(t[['rep_집행률_2023', 'rep_집행률_2024', 'rep_집행률_2025']] <= 200).all(axis=1)]
r24_25 = float(t[['rep_집행률_2024', 'rep_집행률_2025']].corr().iloc[0, 1])
r23_25 = float(t[['rep_집행률_2023', 'rep_집행률_2025']].corr().iloc[0, 1])
low = lambda col: t[col] < 80
persist = float(((low('rep_집행률_2024')) & (low('rep_집행률_2025'))).sum() / max(1, low('rep_집행률_2024').sum()))
R['timeseries'] = dict(n_projects=int(len(t)), corr_2024_2025=round(r24_25, 3), corr_2023_2025=round(r23_25, 3),
                       median_2023=round(float(t['rep_집행률_2023'].median()), 1),
                       median_2024=round(float(t['rep_집행률_2024'].median()), 1),
                       median_2025=round(float(t['rep_집행률_2025'].median()), 1),
                       share_low_2024=round(float(low('rep_집행률_2024').mean()), 3),
                       share_low_2025=round(float(low('rep_집행률_2025').mean()), 3),
                       persist_low_2024_to_2025=round(persist, 3))
# g27은 2027 금액 수준이므로 A11과 같은 정의: 로그 증감률 = ln(1+2027) - ln(1+2026)
g = mp[['rep_집행률_2024', 'rep_집행률_2025', 'g27', 'b26', '설명자료연결']].copy()
for c in ['rep_집행률_2024', 'rep_집행률_2025', 'g27', 'b26']:
    g[c] = pd.to_numeric(g[c], errors='coerce')
g = g[(g['설명자료연결'] == True) & (g['b26'] > 0) & g['g27'].notna()
      & g['rep_집행률_2024'].notna() & g['rep_집행률_2025'].notna()
      & (g['rep_집행률_2024'] <= 200) & (g['rep_집행률_2025'] <= 200)].copy()
g['dln27'] = np.log1p(g['g27'].clip(lower=0)) - np.log1p(g['b26'])
lo, hi = g['dln27'].quantile([.01, .99])
g['g27w'] = g['dln27'].clip(lo, hi)
m = smf.ols('g27w ~ rep_집행률_2024 + rep_집행률_2025', data=g).fit(cov_type='HC1')
R['timeseries_2027'] = dict(n=int(m.nobs), b_exec2024=round(float(m.params['rep_집행률_2024']), 4), p_exec2024=float(m.pvalues['rep_집행률_2024']),
                            b_exec2025=round(float(m.params['rep_집행률_2025']), 4), p_exec2025=float(m.pvalues['rep_집행률_2025']),
                            r2=round(float(m.rsquared), 4))

out = os.path.join(ROOT, 'data/lab/thesis_extra2.json')
json.dump(R, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1, default=float)
print(json.dumps(R, ensure_ascii=False, indent=1, default=float)[:3000])
