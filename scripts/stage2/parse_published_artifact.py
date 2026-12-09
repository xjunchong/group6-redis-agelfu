import os, re, sys, csv
root = sys.argv[1]; out = sys.argv[2]
pat = re.compile(r'^(\S+) (\S+) cache size\s+(\d+),\s+(\d+) req, miss ratio ([\d.]+), throughput ([\d.]+) MQPS, promotion (\d+)')
rows = []
for alg in ['lru','fifo','clock','random_lru','delayfr','age']:
    d = os.path.join(root, alg)
    for f in os.listdir(d):
        p=os.path.join(d,f)
        if not os.path.isfile(p): continue
        for line in open(p, errors='ignore'):
            m = pat.match(line.strip())
            if m:
                path, name, cs, nreq, mr, tp, pr = m.groups()
                rows.append(dict(folder=alg, trace=path, trace_file=os.path.basename(path), algo=name, cache_size=int(cs), n_req=int(nreq), miss_ratio=float(mr), promotions=int(pr)))
with open(out,'w',newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(len(rows), 'rows')
kv = {}
for r in rows:
    if r['folder']=='lru' and ('/twr/' in r['trace'] or 'metaKV' in r['trace'] or 'kv' in r['trace'].lower()):
        kv[r['trace']] = (r['n_req'], r['cache_size'])
for t,(n,c) in sorted(kv.items(), key=lambda x: x[1][0])[:40]:
    print(f"{n:>12} req  cache {c:>9}  {t}")
