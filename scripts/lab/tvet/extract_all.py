import gzip, json, glob, re
def flat(x):
    if isinstance(x, str): return [x]
    if isinstance(x, dict): return [s for v in x.values() for s in flat(v)]
    if isinstance(x, list): return [s for v in x for s in flat(v)]
    return []
def num(s):
    s = str(s).strip().replace(',', '')
    neg = s.startswith('△') or (s.startswith('-') and len(s) > 1)
    s = s.lstrip('△-')
    try: v = float(s)
    except: return None
    return -v if neg else v
out = []
for f in sorted(glob.glob('desc/desc/*.json.gz')):
    d = json.load(gzip.open(f)); bl = d.get('blocks', [])
    rec = {'id': d.get('id') or f.split('/')[-1][:6], 'min': d.get('ministry',''), 'name': d.get('name','')}
    # 총괄표
    for j, b in enumerate(bl):
        if isinstance(b, str) and '총괄표' in b:
            for c in bl[j:j+6]:
                if isinstance(c, dict) and 'tbl' in c and len(c['tbl']) >= 2 and '정부안' in ' '.join(c['tbl'][0]):
                    r = c['tbl'][1]; rec['b26'] = num(r[2]); rec['g27'] = num(r[5]); break
            if 'g27' in rec: break
    # 내역사업 표
    nae = []
    for j, b in enumerate(bl):
        if isinstance(b, str) and re.search(r'기능별\(내역사업별\)\s*(예산|계획)', b):
            for c in bl[j:j+4]:
                if isinstance(c, dict) and 'tbl' in c:
                    t = c['tbl']
                    for row in t[1:]:
                        nm = row[0].strip()
                        if not nm or '합계' in nm: continue
                        lvl = 2 if nm.lstrip().startswith('-') else 1
                        nm2 = nm.lstrip(' ․·•-').strip()
                        b26 = num(row[6]) if len(row) > 6 else None
                        g27 = num(row[-1])
                        nae.append([lvl, nm2, b26, g27])
                    break
            break
    rec['nae'] = nae
    ss = flat(bl)
    ben = next((s for s in ss if '사업 수혜자' in s or '사업수혜자' in s), '')
    rec['ben'] = ben[:200]
    # 사업목적
    pur = ''
    for k, s in enumerate(ss):
        if re.search(r'사업\s*목적', s) and len(s) < 40:
            pur = ' '.join(ss[k+1:k+3])[:300]; break
        if s.strip().startswith('○ 사업목적') or s.strip().startswith('ㅇ 사업목적'):
            pur = s[:300]; break
    rec['pur'] = pur
    rec['acct'] = ''
    for b in bl[:8]:
        if isinstance(b, dict) and 'tbl' in b and len(b['tbl'])>=2 and '소관' in b['tbl'][0]:
            rec['acct'] = ' '.join(b['tbl'][1][3:5]); break
    rec['txt'] = ' '.join(ss)
    out.append(rec)
json.dump(out, open('all.json','w'), ensure_ascii=False)
print(len(out), sum(1 for r in out if r['nae']), sum(1 for r in out if r['ben']), sum(1 for r in out if r['pur']))
