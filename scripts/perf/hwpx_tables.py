"""HWPX(한글) 파일에서 표를 2차원 격자로 추출하는 공통 모듈."""
import zipfile, re
from lxml import etree

HP = '{http://www.hancom.co.kr/hwpml/2011/paragraph}'

def _nearest(el, tag):
    a = el.getparent()
    while a is not None and a.tag != tag:
        a = a.getparent()
    return a

def _cell_text(tc, tbl):
    """이 표(tbl)에 직접 속한 텍스트만 모음 (중첩 표 제외). 문단은 줄바꿈으로 구분."""
    paras = []
    for p in tc.iter(HP + 'p'):
        if _nearest(p, HP + 'tbl') is not tbl:
            continue
        s = ''.join(''.join(t.itertext()) for t in p.iter(HP + 't')
                    if _nearest(t, HP + 'p') is p)
        s = s.strip()
        if s:
            paras.append(s)
    return '\n'.join(paras)

def _context_before(tbl, n=3):
    """표 바로 앞 문단 텍스트(표 제목 추정용)."""
    out = []
    p = _nearest(tbl, HP + 'p')
    prev = p.getprevious() if p is not None else None
    while prev is not None and len(out) < n:
        if prev.tag == HP + 'p':
            s = ''.join(''.join(t.itertext()) for t in prev.iter(HP + 't')).strip()
            if s:
                out.append(s)
        prev = prev.getprevious()
    return ' | '.join(reversed(out))

def iter_tables(path):
    """(순번, 표제목추정, grid) 반환. grid는 병합셀을 복제해 채운 list[list[str]]."""
    z = zipfile.ZipFile(path)
    secs = sorted(n for n in z.namelist() if re.match(r'Contents/section\d+\.xml', n))
    idx = 0
    for sec in secs:
        root = etree.fromstring(z.read(sec))
        for tbl in root.iter(HP + 'tbl'):
            R, C = int(tbl.get('rowCnt')), int(tbl.get('colCnt'))
            grid = [[''] * C for _ in range(R)]
            for tc in tbl.iter(HP + 'tc'):
                if _nearest(tc, HP + 'tbl') is not tbl:
                    continue
                a = tc.find(HP + 'cellAddr'); s = tc.find(HP + 'cellSpan')
                r, c = int(a.get('rowAddr')), int(a.get('colAddr'))
                rs, cs = int(s.get('rowSpan')), int(s.get('colSpan'))
                txt = _cell_text(tc, tbl)
                for i in range(r, min(r + rs, R)):
                    for j in range(c, min(c + cs, C)):
                        grid[i][j] = txt
            yield idx, sec, _context_before(tbl), grid
            idx += 1
