"""
중앙관서 성과보고서(HWPX) 파서
사용법:  python3 parse_report.py <hwpx 파일 또는 폴더> <출력폴더>

추출하는 표 (모두 long/tidy 형식 CSV + 통합 xlsx):
  indicators_program.csv  : 별첨3 세부현황 - 프로그램목표 성과지표 (목표/실적/달성률, 3개년)
  indicators_body.csv     : 본문 (2)성과지표 달성현황 표 (4개년)
  target_changes.csv      : 별첨6 성과계획서 변경사항 (프로그램·보조사업 목표치 변경 전/후, 사유)
  subsidy_indicators.csv  : 별첨7 보조사업 성과지표 (목표/실적/달성률)
  execution.csv           : 프로그램별 예산집행 현황 (세부사업×연도: 예산/이월/이전용/현액/결산/집행률)
  feedback.csv            : 내·외부 지적사항 및 조치결과 (전년도 성과보고서/재정사업평가/국회·감사원)
  projects.csv            : 별첨5 프로그램별 사업 설정현황 (회계·코드·예결산·과제번호)
  tables_unclassified.csv : 분류 안 된 표 목록 (서식 차이 점검용)
"""
import sys, os, re, glob, csv
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from hwpx_tables import iter_tables

def norm(s):
    return re.sub(r'\s+', '', s or '')

def num(s):
    """'1,234' '95.7%' '(146,000)' '신규' → (값, 플래그)"""
    if s is None:
        return None, ''
    t = s.strip().replace('，', ',')
    flag = ''
    if re.fullmatch(r'[\(（].*[\)）]', t):
        flag = 'paren'          # 괄호 표기(잠정·추정치 등) — 원문 확인 필요
        t = t[1:-1]
    t = t.replace(',', '').replace('%', '').strip()
    if t in ('', '-', '－', '―'):
        return None, flag or 'blank'
    if '신규' in t:
        return None, 'new'
    try:
        return float(t), flag
    except ValueError:
        return None, 'text:' + s.strip()[:30]

def header_of(grid, max_rows=4):
    return ' '.join(norm(c) for r in grid[:max_rows] for c in r)

def is_divider(row):
    """'전략목표Ⅰ : …' 처럼 한 행 전체가 같은 값인 구분행"""
    vals = {c for c in row}
    return len(vals) == 1

def year_labels(cells):
    out = []
    for c in cells:
        m = re.search(r"(\d{2,4})\s*년", c) or re.fullmatch(r"\s*(20\d{2})\s*", c or "")
        if m:
            y = int(m.group(1)); out.append(y + 2000 if y < 100 else y)
        else:
            out.append(None)
    return out


def strip_lead(grid):
    """머리행(위 3행)이 모두 빈 앞쪽 열은 양식 차이로 생긴 여분 열이라 잘라낸다"""
    k = 0
    ncol = len(grid[0])
    while k < ncol - 2 and all(not norm(r[k]) for r in grid[:min(3, len(grid))]):
        k += 1
    return [r[k:] for r in grid] if k else grid

# ---------- 표 유형별 추출기 ----------

def ex_program_indicators(grid, meta):
    """별첨3: 프로그램목표|성과지표|성과분야|지표유형|측정산식|구분|y1|y2|y3"""
    hdr = grid[0]
    years = year_labels(hdr)
    ycols = [j for j, y in enumerate(years) if y]
    rows, strat, prog = [], '', ''
    for r in grid[1:]:
        if is_divider(r):
            if '전략목표' in r[0]: strat = r[0]
            elif '프로그램목표' in r[0]: prog = r[0]
            continue
        kind = norm(r[5])
        if kind not in ('목표', '실적', '달성률'):
            continue
        for j in ycols:
            v, f = num(r[j])
            rows.append(dict(meta, 전략목표=strat, 프로그램목표=prog, 프로그램=r[0].replace('\n', ' '),
                             성과지표=r[1].replace('\n', ' '), 성과분야=norm(r[2]), 지표유형=norm(r[3]),
                             측정산식=r[4].replace('\n', ' '), 연도=years[j], 구분=kind, 값=v, 원문=r[j], 플래그=f))
    return rows

def ex_body_indicators(grid, meta, ctx):
    """본문 (2) 성과지표 달성현황: 성과지표|측정산식|구분(목표/실적/달성률)|연도열 — 앞쪽 빈 열이 있는 양식도 머리행 이름으로 찾는다"""
    hdr = grid[0]
    h = [norm(c) for c in hdr]
    years = year_labels(hdr)
    ycols = [j for j, y in enumerate(years) if y]
    ci = next((j for j, c in enumerate(h) if '성과지표' in c), 0)
    cm = next((j for j, c in enumerate(h) if '측정' in c), ci + 1)
    kcol = next((j for j, c in enumerate(h) if '달성률' in c), cm + 1)
    rows = []
    for r in grid[1:]:
        kind = norm(r[kcol])
        if kind not in ('목표', '실적', '달성률', '달성률(%)'):
            continue
        for j in ycols:
            v, f = num(r[j])
            rows.append(dict(meta, 성과지표=r[ci].replace('\n', ' '), 측정산식=r[cm].replace('\n', ' '),
                             연도=years[j], 구분=kind.replace('(%)', ''), 값=v, 원문=r[j], 플래그=f))
    return rows

def ex_target_changes_program(grid, meta):
    rows = []
    for r in grid[3:]:
        if is_divider(r) or len(r) < 11:
            continue
        b0, _ = num(r[7]); b1, _ = num(r[8])
        rows.append(dict(meta, 수준='프로그램', 프로그램=r[0].replace('\n', ' '), 세부사업='',
                         예산_전=num(r[1])[0], 예산_후=num(r[2])[0],
                         지표_전=r[3].replace('\n', ' '), 지표_후=r[5].replace('\n', ' '),
                         목표_전=b0, 목표_후=b1, 지표분야=norm(r[9]), 수정사유=r[10].replace('\n', ' ')))
    return rows

def ex_target_changes_subsidy(grid, meta):
    rows = []
    for r in grid[2:]:
        if is_divider(r) or len(r) < 9:
            continue
        rows.append(dict(meta, 수준='보조사업', 프로그램=r[0].replace('\n', ' '), 세부사업=r[1].replace('\n', ' '),
                         예산_전=num(r[2])[0], 예산_후=num(r[3])[0],
                         지표_전=r[4].replace('\n', ' '), 지표_후=r[5].replace('\n', ' '),
                         목표_전=num(r[6])[0], 목표_후=num(r[7])[0], 지표분야='',
                         수정사유=r[8].replace('\n', ' ')))
    return rows

def ex_subsidy(grid, meta):
    """별첨7: 열 위치가 부처마다 달라(앞에 빈 열 등) 머리행 이름으로 열을 찾는다"""
    h = [norm(c) for c in grid[0]]
    def col(*keys, last=False):
        idx = [j for j, c in enumerate(h) if any(k in c for k in keys)]
        return (idx[-1] if last else idx[0]) if idx else None
    cp, cb, ci, cm = col('프로그램'), col('세부사업'), col('성과지표'), col('측정')
    ct, ca, cr = col('목표치', last=True), col('실적치', last=True), col('달성률', last=True)
    if None in (cb, ci, ct, ca, cr):
        return []
    rows = []
    for r in grid[1:]:
        if is_divider(r) or norm(r[ci]) == norm(r[cb]):
            continue
        t, ft = num(r[ct]); a, fa = num(r[ca]); pr, fp = num(r[cr])
        rows.append(dict(meta, 프로그램=r[cp].replace('\n', ' ') if cp is not None else '', 세부사업=r[cb].replace('\n', ' '),
                         성과지표=r[ci].replace('\n', ' '), 측정방법=r[cm].replace('\n', ' ') if cm is not None else '',
                         목표=t, 실적=a, 달성률=pr, 실적원문=r[ca], 플래그='|'.join(x for x in (ft, fa, fp) if x)))
    return rows

def ex_execution(grid, meta, ctx):
    """프로그램 예산집행 현황: 머리행 이름으로 열을 찾는다 (구분=연도 열 앞에 여분 열이 있는 양식 대응)"""
    h = [norm(c) for c in grid[0]]
    def col(key, default=None):
        return next((j for j, c in enumerate(h) if key in c), default)
    cy, cu, cs = col('구분', 0), col('단위사업'), col('세부사업')
    cb = next((j for j, c in enumerate(h) if c == '예산'), None)
    cc, cx, cv, ce, cr = col('전년'), col('전용'), col('현액'), col('결산'), col('집행률')
    if None in (cu, cs, cv, ce):
        return []
    rows = []
    for r in grid[1:]:
        if '소계' in norm(r[cu]) or '소계' in norm(r[cy]) or '합계' in norm(r[cy]):
            continue
        y = year_labels([r[cy]])[0]
        if not y:
            continue
        g = lambda j: num(r[j])[0] if j is not None else None
        rows.append(dict(meta, 연도=y, 단위사업=r[cu].replace('\n', ''), 세부사업=r[cs].replace('\n', ''),
                         예산=g(cb), 전년이월=g(cc), 이전용=g(cx), 예산현액=g(cv), 결산=g(ce), 집행률=g(cr)))
    return rows

def ex_feedback(grid, meta, ctx):
    rows = []
    for r in grid[1:]:
        src = norm(r[1]).replace('」', '')
        src = '재정사업평가' if src.startswith('재정사업') else src
        rows.append(dict(meta, 맥락=ctx[-60:], 출처=src, 지적사항=r[2], 조치=r[3],
                         지적없음=('해당' in norm(r[2]) and '없' in norm(r[2]))))
    return rows

def ex_projects(grid, meta, ctx):
    rows = []
    h = [norm(c) for c in grid[0]]
    def col(key):
        return next((j for j, c in enumerate(h) if key in c), None)
    cb, cs = col('예산'), col('결산')
    for r in grid[1:]:
        if not re.fullmatch(r'\d+', norm(r[0])):
            continue
        rows.append(dict(meta, 회계=norm(r[0]), 계정=norm(r[1]), 분야=norm(r[2]), 부문=norm(r[3]),
                         프로그램코드=norm(r[4]), 프로그램명=r[5].replace('\n', ''),
                         단위사업코드=norm(r[7]), 단위사업명=r[8].replace('\n', ''),
                         세부사업코드=norm(r[10]), 세부사업명=r[11].replace('\n', ''),
                         예산=num(r[cb])[0] if cb else None, 결산=num(r[cs])[0] if cs else None,
                         과제번호=r[14].replace('\n', ' '), 비고=r[15].replace('\n', ' ') if len(r) > 15 else ''))
    return rows

# ---------- 분류기 ----------

def classify(grid, ctx):
    h = header_of(grid, 3)
    if '지표유형' in h and '측정산식' in h and '성과분야' in h:
        return 'program_ind'
    if '목표치변경' in h and '수정사유' in h and '지표분야' in h:
        return 'chg_prog'
    if '목표치변경' in h and '수정사유' in h and '세부사업' in h:
        return 'chg_sub'
    if '실적치' in h and '달성률' in h and '세부사업' in h:
        return 'subsidy'
    if '예산현액' in h and '집행률' in h:
        return 'execution'
    if '지적사항' in h and '개선사항' in h:
        return 'feedback'
    if '세부사업명' in h and '과제번호' in h:
        return 'projects'
    if any('성과지표' == norm(c) or norm(c).startswith('성과지표') for c in grid[0][:4]) and '측정산식' in h and '달성률' in h and '지표유형' not in h:
        return 'body_ind'
    return None

def parse_file(path):
    base = os.path.basename(path)
    out = {k: [] for k in ('program_ind', 'body_ind', 'chg', 'subsidy', 'execution', 'feedback', 'projects', 'unclassified')}
    # 메타: 표지에서 부처·회계연도
    import zipfile
    z = zipfile.ZipFile(path)
    prv = z.read('Preview/PrvText.txt').decode('utf-8', 'ignore') if 'Preview/PrvText.txt' in z.namelist() else ''
    m_y = re.search(r'(20\d{2})\s*회계연도', prv)
    m_o = re.search(r'[\(（]\s*([^\)）]{2,20}?)\s*[\)）]', prv)
    meta = dict(파일=base, 회계연도=int(m_y.group(1)) if m_y else None,
                기관=(m_o.group(1).strip() if m_o else os.path.splitext(base)[0]))
    cur_prog = ''
    for i, sec, ctx, g in iter_tables(path):
        if len(g) == 1 and norm(g[0][0]).startswith('프로그램목표'):
            cur_prog = norm(g[0][0]).replace('프로그램목표', '')   # 본문 프로그램 구간 표지
        g = strip_lead(g)
        k = classify(g, ctx)
        m = dict(meta, 표번호=i, 본문프로그램=cur_prog if k in ('body_ind', 'execution', 'feedback') else '')
        if k == 'program_ind': out['program_ind'] += ex_program_indicators(g, m)
        elif k == 'body_ind': out['body_ind'] += ex_body_indicators(g, m, ctx)
        elif k == 'chg_prog': out['chg'] += ex_target_changes_program(g, m)
        elif k == 'chg_sub': out['chg'] += ex_target_changes_subsidy(g, m)
        elif k == 'subsidy': out['subsidy'] += ex_subsidy(g, m)
        elif k == 'execution': out['execution'] += ex_execution(g, m, ctx)
        elif k == 'feedback': out['feedback'] += ex_feedback(g, m, ctx)
        elif k == 'projects': out['projects'] += ex_projects(g, m, ctx)
        elif len(g) > 3 and len(g[0]) > 3:
            out['unclassified'].append(dict(meta, 표번호=i, 크기=f'{len(g)}x{len(g[0])}',
                                            앞문단=ctx[-80:], 머리행=' / '.join(c[:15] for c in g[0][:8])))
    return out

NAMES = dict(program_ind='indicators_program', body_ind='indicators_body', chg='target_changes',
             subsidy='subsidy_indicators', execution='execution', feedback='feedback',
             projects='projects', unclassified='tables_unclassified')

def main(src, outdir):
    files = sorted(glob.glob(os.path.join(src, '**', '*.hwpx'), recursive=True)) if os.path.isdir(src) else [src]
    os.makedirs(outdir, exist_ok=True)
    allrows = {k: [] for k in NAMES}
    log = []
    for f in files:
        try:
            o = parse_file(f)
            for k in o: allrows[k] += o[k]
            log.append((os.path.basename(f), 'ok', {k: len(v) for k, v in o.items()}))
        except Exception as e:
            log.append((os.path.basename(f), 'ERROR', str(e)[:200]))
    for k, name in NAMES.items():
        rows = allrows[k]
        if not rows:
            continue
        keys = list(dict.fromkeys(kk for r in rows for kk in r))
        with open(os.path.join(outdir, name + '.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
            w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(rows)
    try:
        import pandas as pd
        with pd.ExcelWriter(os.path.join(outdir, 'performance_reports.xlsx')) as xw:
            for k, name in NAMES.items():
                if allrows[k]:
                    pd.DataFrame(allrows[k]).to_excel(xw, sheet_name=name[:31], index=False)
    except ImportError:
        pass
    for l in log:
        print(*l)

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else 'out')
