"""Stage 2: parse our cachesim logs, join them with the authors' published per-trace rows, write CSVs."""
import csv, glob, os, re, sys

raw_dir, pub_csv, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
os.makedirs(out_dir, exist_ok=True)
pat = re.compile(r'(\S+) (\S+) cache size\s+(\d+),\s+(\d+) req, miss ratio ([\d.]+), throughput ([\d.]+) MQPS, promotion (\d+)')

ours = []
for f in sorted(glob.glob(os.path.join(raw_dir, '*.log'))):
    txt = open(f, errors='ignore').read()
    m = pat.search(txt)
    w = re.search(r'wall=([\d.]+)', txt)
    if not m:
        print('NO RESULT LINE in', os.path.basename(f)); continue
    path, name, cs, nreq, mr, tp, pr = m.groups()
    ours.append(dict(trace=os.path.basename(path).split('.')[0], algo=name, cache_size=int(cs), n_req=int(nreq),
                     miss_ratio=float(mr), throughput_mqps=float(tp), promotions=int(pr),
                     wall_s=float(w.group(1)) if w else '', log=os.path.basename(f)))
with open(os.path.join(out_dir, 'reproduced_raw.csv'), 'w', newline='') as fh:
    wr = csv.DictWriter(fh, fieldnames=list(ours[0])); wr.writeheader(); wr.writerows(ours)

# Aggregate repeated runs (Random-LRU uses a time-based RNG seed) into mean and sample SD.
import statistics as st
groups = {}
for r in ours:
    groups.setdefault((r['trace'], r['algo']), []).append(r)
agg = []
for (t, a), rs in groups.items():
    mrs = [x['miss_ratio'] for x in rs]; prs = [x['promotions'] for x in rs]
    agg.append(dict(trace=t, algo=a, cache_size=rs[0]['cache_size'], n_req=rs[0]['n_req'], runs=len(rs),
                    miss_ratio=st.mean(mrs), miss_ratio_sd=st.stdev(mrs) if len(mrs) > 1 else 0.0,
                    promotions=round(st.mean(prs)), throughput_mqps=st.mean(x['throughput_mqps'] for x in rs)))
ours = sorted(agg, key=lambda r: (r['trace'], r['algo']))

pub = {}
for row in csv.reader(open(pub_csv)):
    trace, folder, name, cs, nreq, mr, pr = row
    pub[(trace.split('.')[0], name)] = (int(cs), int(nreq), float(mr), int(pr))

lru_ours = {r['trace']: r for r in ours if r['algo'] == 'LRU'}
lru_pub = {t: v for (t, n), v in pub.items() if n == 'LRU'}
comp = []
for r in ours:
    p = pub.get((r['trace'], r['algo']))
    lo, lp = lru_ours.get(r['trace']), lru_pub.get(r['trace'])
    comp.append(dict(
        trace=r['trace'], algo=r['algo'], cache_size=r['cache_size'], n_req=r['n_req'], runs=r['runs'],
        req_match=(p[1] == r['n_req']) if p else '',
        mr_reproduced=round(r['miss_ratio'], 4), mr_reproduced_sd=round(r['miss_ratio_sd'], 5), mr_published=p[2] if p else '',
        mr_abs_diff=round(r['miss_ratio'] - p[2], 4) if p else '',
        promo_reproduced=r['promotions'], promo_published=p[3] if p else '',
        promo_rel_diff_pct=round(100 * (r['promotions'] - p[3]) / p[3], 2) if p and p[3] else '',
        rel_mr_vs_lru_reproduced=round(r['miss_ratio'] / lo['miss_ratio'], 4) if lo else '',
        rel_promo_vs_lru_reproduced=round(r['promotions'] / lo['promotions'], 4) if lo and lo['promotions'] else '',
        rel_mr_vs_lru_published=round(p[2] / lp[2], 4) if p and lp else '',
        rel_promo_vs_lru_published=round(p[3] / lp[3], 4) if p and lp and lp[3] else ''))
with open(os.path.join(out_dir, 'published_vs_reproduced.csv'), 'w', newline='') as fh:
    wr = csv.DictWriter(fh, fieldnames=list(comp[0])); wr.writeheader(); wr.writerows(comp)

for c in comp:
    print(f"{c['trace']:<10} {c['algo']:<18} MR rep {c['mr_reproduced']:.4f} pub {c['mr_published'] if c['mr_published']=='' else format(c['mr_published'],'.4f'):>6} | "
          f"promo rep {c['promo_reproduced']:>11} pub {c['promo_published']!s:>11} ({c['promo_rel_diff_pct']!s:>6}%) | relLRU MR {c['rel_mr_vs_lru_reproduced']} promo {c['rel_promo_vs_lru_reproduced']}")
