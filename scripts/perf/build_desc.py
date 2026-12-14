"""예산프리즘 세부사업 설명자료(desc/*.json.gz) → 사업 특성·비목 테이블"""
import gzip, json, glob, re, sys, csv, os
SRC = sys.argv[1]; OUT = sys.argv[2]
def num(s):
    s = str(s).replace(',', '').strip()
    try: return float(s)
    except: return None
def tbl_after(blocks, key):
    hit = False
    keys = key if isinstance(key, (list, tuple)) else [key]
    for b in blocks:
        if isinstance(b, str):
            bb = b.replace(' ', '')
            if any(k in bb for k in keys) and len(bb) < 40:
                hit = True
            elif not bb.startswith('('):
                hit = False
        elif hit and isinstance(b, dict) and 'tbl' in b:
            return b['tbl']
    return None
proj, items, impl = [], [], []
for f in sorted(glob.glob(os.path.join(SRC, '*.json.gz'))):
    d = json.load(gzip.open(f)); bl = d.get('blocks', [])
    rec = dict(id=d.get('id'), 소관=d.get('ministry', ''), 사업명=d.get('name', ''))
    t = tbl_after(bl, '코드·명칭')
    if t and len(t) >= 3:
        for k, i in zip(['분야', '부문', '프로그램', '단위사업', '세부사업'], range(1, 6)):
            rec[k + '코드'] = t[1][i].strip() if i < len(t[1]) else ''
            rec[k] = t[2][i].strip() if i < len(t[2]) else ''
    t = tbl_after(bl, '사업기본정보')
    if t and len(t) >= 2:
        rec.update(실국=t[1][1] if len(t[1]) > 1 else '', 회계=t[1][3] if len(t[1]) > 3 else '')
    t = tbl_after(bl, '사업지원형태')
    if t and len(t) >= 2:
        for h, v in zip(t[0], t[1]):
            h = re.sub(r'\s|/|\(%\)', '', h)
            rec['지원_' + h] = v.strip()
    t = tbl_after(bl, '사업성격')
    if t and len(t) >= 2:
        for h, v in zip(t[0], t[1]):
            rec['성격_' + re.sub(r'\s|/', '', h)] = v.strip()
    t = tbl_after(bl, '시행주체')
    if t:
        for r in t[1:]:
            if len(r) >= 3:
                impl.append(dict(id=rec['id'], 내역사업=r[0], 소관=r[1], 시행주체=r[2]))
        rec['시행주체목록'] = ' | '.join(sorted({r[2].strip() for r in t[1:] if len(r) >= 3}))
    t = tbl_after(bl, ['비목별예산내역', '비목별계획내역'])
    if t:
        hdr = [h.replace(' ', '') for h in t[0]]
        for r in t[1:]:
            nm = r[0].lstrip('․·○ ').strip()
            m = re.search(r'\((\d{3}-\d{2})\)', nm)
            if not m: continue
            row = dict(id=rec['id'], 비목=nm, 비목코드=m.group(1))
            STD = ['y25_예산', 'y25_현액', 'y25_집행', 'y25_이월', 'y25_불용', 'y26_예산', 'y26_현액', 'y26_집행', 'y27_정부안']
            if len(r) == 10:
                for h, v in zip(STD, r[1:]):
                    row[h] = num(v)
            else:
                for h, v in zip(hdr[1:], r[1:]):
                    row['raw_' + h] = num(v)
            items.append(row)
    proj.append(rec)
os.makedirs(OUT, exist_ok=True)
for name, rows in [('desc_projects', proj), ('desc_items', items), ('desc_impl', impl)]:
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(os.path.join(OUT, name + '.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
        w = csv.DictWriter(fh, fieldnames=keys); w.writeheader(); w.writerows(rows)
print(len(proj), len(items), len(impl))
