"""Defense by position and player-vs-team history. Everything rated for a game uses only earlier games."""
import numpy as np, pandas as pd
GROUP = {'nba': lambda p: {'G':'G','PG':'G','SG':'G','F':'F','SF':'F','PF':'F','GF':'F','C':'C','FC':'C'}.get(p), 'nfl': lambda p: {'QB':'QB','RB':'RB','FB':'RB','WR':'WR','TE':'TE'}.get(p), 'nhl': lambda p: 'D' if p == 'D' else 'F' if p in ('C','L','R','LW','RW','F','W') else None}
WORD = {'nba': {'G':'guards','F':'forwards','C':'centers'}, 'nfl': {'QB':'quarterbacks','RB':'running backs','WR':'wide receivers','TE':'tight ends'}, 'nhl': {'F':'forwards','D':'defensemen'}}
BASE = {'nba': ['pts','reb','ast','tpm','stl','blk'], 'nfl': ['py','cmp','att','ptd','int','ry','car','cy','rec'], 'nhl': ['sog','pts','ast']}
HALF = {'nba': 15, 'nfl': 6, 'nhl': 18}; TIME = {'nba': 'min', 'nhl': 'toi'}
def _roll(v, keys, hl, mp=1):
    """Average of earlier rows in each group, recent ones weighted more. Fast version of shift().ewm().mean()."""
    f = pd.DataFrame({'v': v.astype(float)}); ks = [pd.Series(k).to_numpy() for k in keys]; g = f.groupby(ks, sort=False, dropna=False); f['s'] = g['v'].shift()
    r = f.groupby(ks, sort=False, dropna=False)['s'].ewm(halflife=hl, min_periods=mp).mean(); return pd.Series(r.to_numpy(), index=r.index.get_level_values(-1)).reindex(f.index)
def usual(d, sp, s): return _roll(d[s], [d['pid' if sp != 'nfl' else 'gsis_id']], 8 if sp == 'nfl' else 20, 3)
def add(d, sp):
    """dv_x: how much this opponent raises or lowers stat x for his position (1.0 = average). h_x: his own past results against them, shrunk toward normal."""
    d = d.reset_index(drop=True); d['grp'] = d.pos.map(GROUP[sp]); F = []; tid = d['pid' if sp != 'nfl' else 'gsis_id'].to_numpy(); new = {}
    for s in BASE[sp]:
        u = usual(d, sp, s); ok = u.notna() & ~d.live.astype(bool) & d.grp.notna(); t = pd.DataFrame(dict(t=d.t, gid=d.gid, opp=d.opp, grp=d.grp, y=d[s].where(ok, 0.0).astype(float), u=u.where(ok, 0.0)))
        g = t.dropna(subset=['grp']).groupby(['t','gid','opp','grp'], sort=False)[['y','u']].sum().reset_index().sort_values('t', kind='stable').reset_index(drop=True); K = [g.opp, g.grp]
        a, b = _roll(g.y, K, HALF[sp]), _roll(g.u, K, HALF[sp]); w = g.groupby(['opp','grp'], sort=False).cumcount(); c = w / (w + (4 if sp == 'nfl' else 8)); g['dv'] = (1 + c * ((a / b.replace(0, np.nan)).clip(.4, 1.8) - 1)).fillna(1.0)
        dv = d[['gid','opp','grp']].merge(g[['gid','opp','grp','dv']].drop_duplicates(['gid','opp','grp']), on=['gid','opp','grp'], how='left').dv.fillna(1.0).to_numpy(); r = pd.DataFrame(dict(r=(d[s] - u).where(ok).astype(float), k=tid, o=d.opp)); sh = r.groupby(['k','o'], sort=False).r.shift()
        n = sh.notna().astype(int).groupby([r.k, r.o], sort=False).cumsum(); tot = sh.fillna(0).groupby([r.k, r.o], sort=False).cumsum(); new['dv_'+s], new['dx_'+s], new['h_'+s] = dv, (dv - 1) * u.fillna(0).to_numpy(), (tot / (n + 6)).to_numpy(); F += ['dv_'+s, 'dx_'+s, 'h_'+s]
    return pd.concat([d, pd.DataFrame(new)], axis=1), F
def defense(d, sp, markets, season):
    """This season: how each team holds players at a position, compared with what those players usually do and with the league average. Rank 1 = toughest."""
    s = d[(d.t >= season) & ~d.live.astype(bool)]; u = {b: usual(d, sp, b).loc[s.index] for b in BASE[sp]}; s = s.assign(grp=s.pos.map(GROUP[sp])); out = {}
    for ty, (_, _, cols, _) in markets.items():
        U = sum(u[c] for c in cols); Y = s[cols].sum(axis=1).astype(float); ok = U.notna() & s.grp.notna(); g = pd.DataFrame(dict(opp=s.opp, grp=s.grp, gid=s.gid, y=Y, u=U))[ok].groupby(['grp','opp']).agg(y=('y','sum'), u=('u','sum'), n=('gid','nunique')).reset_index(); g = g[(g.n >= (5 if sp == 'nfl' else 8)) & (g.u > 0)]
        if sp == 'nfl': g = g[g.u / g.n > .3]
        lg = g.groupby('grp')[['y','u']].transform('sum'); g['pct'] = (g.y / g.u) / (lg.y / lg.u) - 1; g = g[np.isfinite(g.pct)]; g['avg'] = g.y / g.n; g['rank'] = g.groupby('grp').pct.rank(method='min')
        for r in g.itertuples(): out[(r.opp, r.grp, ty)] = dict(rank=int(r.rank), of=int((g.grp == r.grp).sum()), pct=float(r.pct), avg=float(r.avg), who=WORD[sp][r.grp])
    return out
class Versus:
    """Every game a player has had against each team, four seasons back."""
    def __init__(s, d, old, markets):
        c = sorted({x for v in markets.values() for x in v[2]}); a = pd.concat([old, d.loc[~d.live.astype(bool), ['pid','opp','t'] + c]], ignore_index=True).drop_duplicates(['pid','opp','t']).sort_values('t', kind='stable'); s.t = a.t.to_numpy('datetime64[ns]'); s.v = {ty: a[v[2]].sum(axis=1).to_numpy(float) for ty, v in markets.items()}; s.g = a.reset_index(drop=True).groupby(['pid','opp']).indices
    def get(s, pid, opp, ty, before):
        i = s.g.get((pid, opp)); 
        if i is None: return []
        b = np.datetime64(pd.Timestamp(before).tz_convert('UTC').tz_localize(None) - pd.Timedelta(hours=3)); i = i[s.t[i] < b][-10:]; return [(str(s.t[k])[:10], float(s.v[ty][k])) for k in i]
def rate(games, line, side): x = [v for _, v in games if v != line]; return (sum((v > line) == (side == 'Over') for v in x) / len(x) if x else None), len(x)
