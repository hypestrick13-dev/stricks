"""Walk-forward test on real DraftKings lines. Each week is rated by models trained only on earlier weeks."""
import json, os, sys, math, pathlib, numpy as np, pandas as pd
from . import features as FT, model as M, sources as S
OUT = pathlib.Path(os.environ.get('STRICKS_OUT', pathlib.Path(__file__).parent.parent / 'web/public/data')); RULE = 0.03
def train_mask(sp, d, ty):
    m = (d.n >= 3) & ~d.live
    return m & (d[FT.NEED[ty]] > (8 if FT.NEED[ty] == 'att_8' else 1)) if sp == 'nfl' else m
def score(sp, hist, d, F):
    P = []
    for g in hist['games']:
        if g['k'] != sp: continue
        for p in g['p']: P.append((g['id'], p[0], p[1], p[5], p[6], p[7], p[2], p[3], p[4], p[8] <= g['start']))
    P = pd.DataFrame(P, columns='gid pid ty line ao au cl cao cau pre'.split()); P = P[P.line.notna()]; P = P[P.line % 1 != 0]
    if sp != 'nfl': P['mk'] = [M.no_vig(a, b) for a, b in zip(P.ao, P.au)]; P['o'], P['u'] = P.ao.map(M.to_dec), P.au.map(M.to_dec)
    else: P['mk'], P['o'], P['u'] = .48, 1 + 100/110, 1 + 100/110
    P = P.dropna(subset=['mk']); X = d[F].to_numpy(float); t0 = pd.Timestamp({'nba': '2026-10-01', 'nfl': '2026-09-01', 'nhl': '2026-10-01'}[sp], tz='UTC'); weeks = pd.date_range(t0, d.t.max() + pd.Timedelta('8D'), freq='7D'); out = []
    loc = pd.Series(np.arange(len(d)), index=d.gid + '|' + d.pid); loc = loc[~loc.index.duplicated()]
    for ty, (_, _, cols, yd) in FT.MARKETS[sp].items():
        y = d[cols].sum(axis=1).to_numpy(float); q = P[P.ty == ty].copy(); q['row'] = (q.gid + '|' + q.pid).map(loc); q = q.dropna(subset=['row']); q['row'] = q.row.astype(int); q['n'] = d.n.to_numpy()[q.row]; q = q[q.n >= FT.MIN_GAMES[sp]]
        if len(q) < 100: continue
        q['t'], q['y'] = d.t.to_numpy()[q.row], y[q.row]; q['t'] = pd.to_datetime(q.t, utc=True); mask = train_mask(sp, d, ty).to_numpy()
        for a, b in zip(weeks[:-1], weeks[1:]):
            te = q[(q.t >= a) & (q.t < b)]
            if not len(te): continue
            tr = np.where((d.t < a).to_numpy() & mask)[0]; m = M.Ridge().fit(X[tr], y[tr]); dp = M.spread_fit(m.predict(X[tr]), y[tr], yd); mu = m.predict(X[te.row]); 
            te = te.assign(sdp=[dp]*len(te)); out.append(te.assign(mu=mu, mp=[M.chances(a_, dp, yd, l)[0] for a_, l in zip(mu, te.line)], wk=(a - t0).days // 7))
    r = pd.concat(out).sort_values('t').reset_index(drop=True); r['win'] = (r.y > r.line) * 1; r['p'] = np.nan
    for w in sorted(r.wk.unique()):
        tr = r[r.wk < w]
        if len(tr) >= 1500: s = r.wk == w; r.loc[s, 'p'] = M.blend(M.fit_blend(tr.mk.to_numpy(), tr.mp.to_numpy(), tr.win.to_numpy()), r.mk[s].to_numpy(), r.mp[s].to_numpy())
    return r, M.fit_blend(r.mk.to_numpy(), r.mp.to_numpy(), r.win.to_numpy())
def bets(e, col, th):
    eo, eu = e[col]*e.o - 1, (1-e[col])*e.u - 1; s = np.maximum(eo, eu) >= th; z = e[s].copy(); z['side'] = np.where((eo >= eu)[s], 'Over', 'Under'); ov = z.side == 'Over'
    z['ps'] = np.where(ov, z[col], 1-z[col]); z['hit'] = np.where(ov, z.win, 1-z.win); z['pl'] = z.hit*np.where(ov, z.o, z.u) - 1; return z
def summary(z):
    if not len(z): return dict(n=0)
    m = z.pl.mean(); gs = (z.pl - m).groupby(z.gid).sum(); c = z.pl.cumsum(); mv = z[z.pre & z.cl.notna() & (z.cl != z.line)]
    return dict(n=int(len(z)), hit=round(float(z.hit.mean()), 4), roi=round(float(m), 4), margin=round(1.96*math.sqrt(float((gs**2).sum()))/len(z), 4), units=round(float(z.pl.sum()), 1), drawdown=round(float((c.cummax().clip(lower=0) - c).max()), 1), clv=round(float(((mv.cl > mv.line) == (mv.side == 'Over')).mean()), 3) if len(mv) >= 30 else None, clvN=int(len(mv)))
def later(r, sp):
    """Same rule, but priced at the last line posted before tip-off instead of the opener."""
    e = r[r.p.notna() & r.pre & r.cl.notna()].copy(); e = e[e.cl % 1 != 0]; e['mk'] = [M.no_vig(a, b) for a, b in zip(e.cao, e.cau)]; e['o'], e['u'] = e.cao.map(M.to_dec), e.cau.map(M.to_dec); e = e.dropna(subset=['mk','o','u'])
    if len(e) < 500: return None
    yd = {t: v[3] for t, v in FT.MARKETS[sp].items()}; e['mp'] = [M.chances(m, d, yd[t], l)[0] for m, d, t, l in zip(e.mu, e.sdp, e.ty, e.cl)]; e['win'] = (e.y > e.cl) * 1
    e['p'] = np.nan
    for w in sorted(e.wk.unique()): tr = r[r.wk < w]; s = e.wk == w; e.loc[s, 'p'] = M.blend(M.fit_blend(tr.mk.to_numpy(), tr.mp.to_numpy(), tr.win.to_numpy()), e.mk[s].to_numpy(), e.mp[s].to_numpy())
    e['line'] = e.cl; return dict(props=len(e), market=round(float(((e.mk-e.win)**2).mean()), 5), blend=round(float(((e.p-e.win)**2).mean()), 5), qualifying=summary(bets(e, 'p', RULE)))
def report(sp, r, b):
    e = r.dropna(subset=['p']).reset_index(drop=True); z = bets(e, 'p', RULE); br = lambda c: round(float(((e[c]-e.win)**2).mean()), 5); lab = FT.MARKETS[sp]; mk = []
    for ty, x in e.groupby('ty'): w = z[z.ty == ty]; mk.append(dict(ty=int(ty), label=lab[ty][0], n=len(x), model=round(float(((x.p-x.win)**2).mean()), 5), market=round(float(((x.mk-x.win)**2).mean()), 5), bets=summary(w)))
    cal = [dict(lo=round(a, 2), n=int(len(x)), said=round(float(x.pp.mean()), 4), hit=round(float(x.w.mean()), 4)) for a in np.arange(.5, .85, .05) for x in [pd.DataFrame(dict(pp=np.maximum(e.p, 1-e.p), w=np.where(e.p >= .5, e.win, 1-e.win))).query('pp>=@a and pp<@a+.05')] if len(x) >= 40]
    day = z.groupby(z.t.dt.tz_convert('America/New_York').dt.strftime('%Y-%m-%d')).pl.sum().cumsum()
    return dict(sport=sp, scored=len(e), props=len(r), games=int(e.gid.nunique()), first=str(e.t.min().date()), last=str(e.t.max().date()), priced=sp != 'nfl', rule=RULE, brier=dict(market=br('mk'), stats=br('mp'), blend=br('p')), blend=[round(float(v), 4) for v in b],
        qualifying=summary(z), lastLine=later(r, sp) if sp != 'nfl' else None, everyModelBet=summary(bets(e, 'mp', 0)), byMarket=mk, calibration=cal, curve=[[a, round(float(v), 2)] for a, v in day.items()])
def main(path):
    hist = json.load(open(path)); OUT.mkdir(parents=True, exist_ok=True); rep = {}
    for sp in ('nba', 'nfl', 'nhl'):
        d, F = S.load_features(sp); r, b = score(sp, hist, d, F); rep[sp] = report(sp, r, b); x = rep[sp]; print(sp, x['lastLine'], x['scored'], x['brier'], x['qualifying'], x['blend'])
        for m in x['byMarket']: print('  ', m['label'], m['n'], m['model'], m['market'], m['bets'].get('n'), m['bets'].get('roi'))
    json.dump(dict(version=M.VERSION, generated=pd.Timestamp.now('UTC').isoformat(timespec='seconds'), sports=rep), open(OUT/'backtest.json', 'w'))
if __name__ == '__main__': main(sys.argv[1])
