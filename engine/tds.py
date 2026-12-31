"""Anytime touchdowns (NFL). A yes/no bet with no over/under pair, so it has its own model, its own list and its own record.
Nothing here feeds Play of the Day, slips or the prop picks. `python -m engine.tds` retrains and retests it (walk-forward) and writes tds.json."""
import json, pathlib, numpy as np, pandas as pd
from . import sources as S, ledger as L
FILE = pathlib.Path(__file__).parent / 'tds.json'; POS = ['QB', 'RB', 'WR', 'TE']; WHO = dict(QB='quarterbacks', RB='running backs', WR='wide receivers', TE='tight ends')
TD = ['rushing_tds', 'receiving_tds', 'special_teams_tds', 'fumble_recovery_tds', 'def_tds']      # a thrown touchdown does not count for the passer
F = ['l8', 'l25', 'litt', 'opp_a', 'home', 'tmtd', 'car2', 'car8', 'tgt2', 'tgt8', 'ry_8', 'cy_8', 'snap_2', 'snap_8'] + ['p_' + p for p in POS] + [f'{p}_{k}' for p in POS for k in ('car2', 'tgt2')]
MIN_GAMES = 5; WINDOW = pd.Timedelta(hours=6)          # each player's chance and price are saved once, this close to kickoff
def _rate(d, groups, half, base, k=6):
    """Share of earlier games with a touchdown, recent ones counting more, pulled toward normal for his position."""
    w = .5 ** (1 / half); y = d.hit.to_numpy(float); hit, seen = np.zeros(len(d)), np.zeros(len(d))
    for ix in groups.indices.values():
        a = b = 0.
        for i in ix:
            hit[i], seen[i] = a, b
            if y[i] == y[i]: a, b = a * w + y[i], b * w + 1
    return (hit + k * base) / (seen + k)
def features(weeks, snaps, games, players, base, upcoming=None):
    """One row per player per game. Every number uses only games before that one."""
    d = pd.concat(weeks, ignore_index=True); d['td'] = d[TD].fillna(0).sum(axis=1); d = d.rename(columns=dict(player_id='gsis_id', player_display_name='name', position='pos', carries='car', targets='tgt', rushing_yards='ry', receiving_yards='cy'))
    d['pos'] = d.pos.replace('FB', 'RB'); d = d[d.pos.isin(POS)][['game_id', 'gsis_id', 'name', 'pos', 'team', 'td', 'car', 'tgt', 'ry', 'cy']]; d[['car', 'tgt', 'ry', 'cy']] = d[['car', 'tgt', 'ry', 'cy']].fillna(0)
    sn = pd.concat(snaps).merge(players[['pfr_id', 'gsis_id']].dropna(), left_on='pfr_player_id', right_on='pfr_id')[['game_id', 'gsis_id', 'offense_pct']].rename(columns=dict(offense_pct='snap')).drop_duplicates(['game_id', 'gsis_id'])
    d = d.merge(sn, on=['game_id', 'gsis_id'], how='left'); d['live'] = False
    if upcoming is not None and len(upcoming): u = upcoming.copy(); u['live'] = True; d = pd.concat([d[~d.game_id.isin(u.game_id)], u], ignore_index=True)
    g = games.assign(t=pd.to_datetime(games.gameday + ' ' + games.gametime.fillna('13:00')).dt.tz_localize('America/New_York').dt.tz_convert('UTC'))
    a = g.assign(team=g.home_team, opp=g.away_team, home=1., sp=g.spread_line); b = g.assign(team=g.away_team, opp=g.home_team, home=0., sp=-g.spread_line)
    d = d.merge(pd.concat([a, b])[['game_id', 'season', 'team', 'opp', 'home', 'sp', 'total_line', 't']], on=['game_id', 'team']).sort_values(['t', 'game_id', 'gsis_id'], kind='stable').reset_index(drop=True); d['live'] = d.live.astype(bool)
    d['hit'] = (d.td > 0).where(~d.live).astype(float); d['itt'] = d.total_line / 2 + d.sp / 2; gp = d.groupby('gsis_id', sort=False); d['n'] = gp.cumcount(); past = lambda s, h: s.shift().ewm(halflife=h, min_periods=1).mean()
    for k in ('car', 'tgt', 'ry', 'cy', 'snap'):
        for h in (2, 8): d[f'{k}_{h}'] = gp[k].transform(past, h)
    B = d.pos.map(base['rate']).to_numpy(float); lg = lambda p: np.log(p / (1 - p)); d['l8'], d['l25'] = lg(_rate(d, gp, 8, B)), lg(_rate(d, gp, 25, B)); d['litt'] = np.log(d.itt.clip(8, 40))
    t = d.groupby(['t', 'game_id', 'team', 'opp', 'live', 'pos'], sort=False).td.sum().unstack('pos').reindex(columns=POS).fillna(0).reset_index().sort_values(['t', 'game_id'], kind='stable')
    t.loc[t.live, POS] = np.nan; t['tt'] = t[POS].sum(axis=1, min_count=1); t['tmtd'] = t.groupby('team').tt.transform(past, 8)
    for p in POS: t['al_' + p] = t.groupby('opp')[p].transform(past, 8) - base['allowed'][p]
    d = d.merge(t[['game_id', 'team', 'tmtd'] + ['al_' + p for p in POS]], on=['game_id', 'team'], how='left'); d['opp_a'] = 0.
    for p in POS: d['p_' + p] = (d.pos == p) * 1.; d['opp_a'] += d['p_' + p] * d['al_' + p].fillna(0)
    for k in ('car', 'tgt'):
        for h in (2, 8): d[f'{k}{h}'] = np.log1p(d[f'{k}_{h}'])
        for p in POS: d[f'{p}_{k}2'] = d['p_' + p] * d[k + '2'].fillna(0)
    return d
def _fit(X, y, l2=20.):
    med = np.nanmedian(X, axis=0); X = np.where(np.isfinite(X), X, med); m, s = X.mean(0), X.std(0) + 1e-9; Z = np.c_[np.ones(len(X)), (X - m) / s]; b = np.zeros(Z.shape[1]); R = np.eye(len(b)) * l2; R[0, 0] = 0
    for _ in range(30): q = 1 / (1 + np.exp(-Z @ b)); b = b + np.linalg.solve((Z * (q * (1 - q))[:, None]).T @ Z + R, Z.T @ (y - q) - R @ b)
    return dict(med=med.tolist(), m=m.tolist(), s=s.tolist(), b=b.tolist())
def chance(w, X): X = np.where(np.isfinite(X), X, w['med']); return 1 / (1 + np.exp(-(w['b'][0] + (X - np.array(w['m'])) / np.array(w['s']) @ np.array(w['b'][1:]))))
def calibration(p, y, step=.1):
    out = []
    for a in np.arange(0, .9, step):
        k = (p >= a) & (p < a + step)
        if k.sum() >= 40: out.append(dict(lo=round(float(a), 2), n=int(k.sum()), said=round(float(p[k].mean()), 4), hit=round(float(y[k].mean()), 4)))
    return out
def train(years=(2022, 2023, 2024, 2025, 2026), test_from=2025):
    def get(kind, y):
        p = S.CACHE / f'{kind}_{y}.csv'
        if not p.exists(): p.write_bytes(S._open(S.NV + f"{'stats_player' if kind.startswith('stats') else 'snap_counts'}/{kind}_{y}.csv", 180).read())
        return pd.read_csv(p, low_memory=False)
    wk, sn = [get('stats_player_week', y) for y in years], [get('snap_counts', y) for y in years]; g, pl = S.table('nfl', 'games.csv'), S.table('nfl', 'players.csv'); early = pd.concat(wk[:2]); early['pos'] = early.position.replace('FB', 'RB'); early['td'] = early[TD].fillna(0).sum(axis=1); early = early[early.pos.isin(POS)]; teams = early.groupby(['game_id', 'team']).ngroups
    base = dict(rate={p: float((early[early.pos == p].td > 0).mean()) for p in POS}, allowed={p: float(early[early.pos == p].td.sum() / teams) for p in POS})
    d = features(wk, sn, g, pl, base); X, y = d[F].to_numpy(float), d.hit.to_numpy(float); ok = (d.n >= 3).to_numpy(); week = ((d.t - d.t.min()).dt.days // 7).to_numpy(); p = np.full(len(d), np.nan)
    for w in sorted(set(week[(d.season >= test_from).to_numpy()])): tr = (week < w) & ok; p[week == w] = chance(_fit(X[tr], y[tr]), X[week == w])
    # The live app only loads the last two seasons, so the newest season is also rated that way, by weights that never saw it.
    s = features(wk[-2:], sn[-2:], g, pl, base); s = s[(s.season == years[-1]) & (s.n >= MIN_GAMES)]; q = chance(_fit(X[ok & (d.season < years[-1]).to_numpy()], y[ok & (d.season < years[-1]).to_numpy()]), s[F].to_numpy(float))
    e = (d.season >= test_from).to_numpy() & (d.n >= MIN_GAMES).to_numpy(); br = lambda a, b: round(float(((a - b) ** 2).mean()), 5); naive = d.l25.map(lambda v: 1 / (1 + np.exp(-v))).to_numpy(); top = pd.DataFrame(dict(p=p[e], y=y[e], day=d.t[e].dt.strftime('%Y-%m-%d'))).sort_values('p', ascending=False).groupby('day').head(5)
    test = dict(n=int(e.sum()), first=str(d.t[e].min().date()), last=str(d.t[e].max().date()), brier=br(p[e], y[e]), naive=br(naive[e], y[e]), live=dict(n=len(s), brier=br(q, s.hit.to_numpy())), top5=dict(n=len(top), said=round(float(top.p.mean()), 4), hit=round(float(top.y.mean()), 4)), calibration=calibration(p[e], y[e]))
    FILE.write_text(json.dumps(dict(base=base, features=F, weights=_fit(X[ok], y[ok]), test=test), separators=(',', ':'))); return test
def defense(d):
    """Touchdowns each team has given up to a position this season. Rank 1 = toughest."""
    s = d[(d.season == d.season.max()) & ~d.live]; n = s.groupby('opp').game_id.nunique(); out = {}
    for p in POS:
        a = (s[s.pos == p].groupby('opp').td.sum().reindex(n.index).fillna(0) / n)[n >= 5]
        for o, r in a.rank(method='min').items(): out[(o, p)] = dict(rank=int(r), of=len(a), avg=float(a[o]), pct=float(a[o] / a.mean() - 1) if a.mean() else 0., who=WHO[p])
    return out
def tables(): return [S.table('nfl', f'stats_player_week_{s}.csv') for s in (2025, 2026)], [S.table('nfl', f'snap_counts_{s}.csv') for s in (2025, 2026)], S.table('nfl', 'games.csv'), S.table('nfl', 'players.csv')
def board(up, people, tb, quotes, norm, day):
    """up: games not started. people: rosters by ESPN id. quotes: Kalshi's (name, day) -> yes price. Returns the list, best chance first."""
    J = json.loads(FILE.read_text()); who, seen = {}, {}; now = {}
    for g in up:
        for pid, w in people.items():
            side = 'home' if w['team'] == g['home']['id'] else 'away' if w['team'] == g['away']['id'] else None
            if side and w['pos'] in POS + ['FB']: k = (norm(w['name']), day(g['start'])); seen[k] = seen.get(k, 0) + 1; who[k] = (g, pid, w, side)
    rows = []
    for k in quotes:
        if seen.get(k) != 1: continue                   # not on a roster, or two players share the name: skip rather than guess
        g, pid, w, side = who[k]; gm, gs = tb['games'].get(g['id']), tb['ids'].get(pid)
        if gm and gs and (w.get('injury') or '').lower() not in ('out', 'injured reserve', 'suspension'): rows.append(dict(game_id=gm['game_id'], gsis_id=gs, name=w['name'], pos='RB' if w['pos'] == 'FB' else w['pos'], team=gm[side + '_team'])); now[(gm['game_id'], gs)] = (k, g, pid, w)
    if not rows: return []
    d = features(*tables(), J['base'], pd.DataFrame(rows)); dv = defense(d); u = d[d.live & (d.n >= MIN_GAMES)]; past = {k: v for k, v in d[~d.live].groupby('gsis_id')}; out = []; p = chance(J['weights'], u[F].to_numpy(float))
    for r, pr in zip(u.itertuples(), p):
        k, g, pid, w = now[(r.game_id, r.gsis_id)]; q = quotes[k]; h = past[r.gsis_id]; hit = h.hit.to_numpy(); this = h[h.season == r.season]; vs = h[h.opp == r.opp].hit
        out.append(dict(key=f"{g['id']}|{pid}|td", gid=g['id'], pid=pid, name=w['name'], pos=r.pos, photo=w['photo'], injury=w['injury'], team=w['team'], start=g['start'], prob=float(pr), dec=q['dec'], mid=q['mid'], spread=q['spread'], size=q['size'], book=q['b'],
            l10=dict(h=int(hit[-10:].sum()), n=len(hit[-10:])), l20=dict(h=int(hit[-20:].sum()), n=len(hit[-20:])), season=dict(td=int(this.td.sum()), n=len(this)), car=r.car_2, tgt=r.tgt_2, itt=r.itt, vs=dict(opp=r.opp, rate=float(vs.mean()) if len(vs) else None, n=len(vs)), log=[[t.strftime('%Y-%m-%d'), o, int(v)] for t, o, v in h[['t', 'opp', 'td']].tail(20).itertuples(index=False)], **{'def': dv.get((r.opp, r.pos))}))
    return sorted(out, key=lambda x: (-x['prob'], x['key']))
def record(rows, now):
    """Saves each chance and price once before the game, then what happened, so this can be judged on real prices."""
    have = {x['key'] for f in L.files('tds/') for x in L.read(f)}; day = now.tz_convert('America/New_York').strftime('%Y-%m-%d')
    L.append(f'tds/{day}.jsonl', [dict(ts=now.isoformat(timespec='seconds'), key=r['key'], name=r['name'], start=r['start'], prob=round(r['prob'], 4), mid=r['mid'], dec=round(r['dec'], 4) if r['dec'] else None) for r in rows if r['key'] not in have and pd.Timedelta(0) < pd.Timestamp(r['start']) - now <= WINDOW])
def settle(now, tb):
    done = {x['key'] for x in L.read('td_results.jsonl')}; todo = [x for f in L.files('tds/')[-30:] for x in L.read(f) if x['key'] not in done and pd.Timestamp(x['start']) + pd.Timedelta(hours=5) < now]
    if not todo: return
    wk, sn, _, pl = tables(); w = wk[-1]; score = dict(zip(zip(w.game_id, w.player_id), w[TD].fillna(0).sum(axis=1))); s = sn[-1].merge(pl[['pfr_id', 'gsis_id']].dropna(), left_on='pfr_player_id', right_on='pfr_id'); on = set(zip(s.game_id, s.gsis_id)); ready = set(w.game_id) & set(sn[-1].game_id); out = []
    for x in todo:
        gid, pid, _ = x['key'].split('|'); g, i = (tb['games'].get(gid) or {}).get('game_id'), tb['ids'].get(pid)
        if g in ready: k = (g, i); out.append(dict(key=x['key'], td=int(score[k]) if k in score else 0 if k in on else None, settled=now.isoformat(timespec='seconds')))
    L.append('td_results.jsonl', out)
def performance():
    R = {x['key']: x['td'] for x in L.read('td_results.jsonl')}; g = [(x['prob'], x['mid'], float(R[x['key']] > 0)) for f in L.files('tds/') for x in L.read(f) if R.get(x['key']) is not None]; m = [x for x in g if x[1]]
    b = lambda a, i: round(float(np.mean([(x[i] - x[2]) ** 2 for x in a])), 5) if a else None
    return dict(n=len(g), hit=round(float(np.mean([x[2] for x in g])), 4) if g else None, said=round(float(np.mean([x[0] for x in g])), 4) if g else None, priced=len(m), stricks=b(m, 0), kalshi=b(m, 1), test=json.loads(FILE.read_text())['test'])
if __name__ == '__main__': print(json.dumps(train(), indent=1))
