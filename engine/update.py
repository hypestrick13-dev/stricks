"""One live cycle: fetch, rate, check, record, settle, publish. Safe to run as often as you like."""
import json, math, pathlib, sys, traceback, numpy as np, pandas as pd
from . import features as FT, model as M, sources as S, ledger as L, picks as K, matchup as MU, safe as SF, books as B, alerts as AL, tds as TD
from .backtest import OUT, RULE, train_mask
HOURS = {'nba': 40, 'nhl': 40, 'nfl': 24*8}; PAY = {2: 3, 3: 6}
def upcoming(sp, games, props, people, tb):
    G = {g['id']: g for g in games}; rows = []
    for gid, pid in {(p['gid'], p['pid']) for p in props}:
        g, w = G[gid], people.get(pid)
        if not w: continue
        side = 'home' if w['team'] == g['home']['id'] else 'away'; o = g['away' if side == 'home' else 'home']
        if sp != 'nfl': rows.append(dict(gid=gid, pid=pid, name=w['name'], pos=w['pos'], team=g[side]['ab'], opp=o['ab'], t=pd.Timestamp(g['start']), home=float(side == 'home')))
        else:
            gm, gs = tb['games'].get(gid), tb['ids'].get(pid)
            if gm and gs: rows.append(dict(game_id=gm['game_id'], gsis_id=gs, name=w['name'], pos=w['pos'], team=gm[side + '_team']))
    return pd.DataFrame(rows)
def nfl_tables():
    g, p = S.table('nfl', 'games.csv'), S.table('nfl', 'players.csv'); g = g[(g.season == 2026) & g.espn.notna()]; p = p[p.espn_id.notna() & p.gsis_id.notna()]
    return dict(games={str(int(r.espn)): r._asdict() for r in g.itertuples()}, ids={str(int(a)): b for a, b in zip(p.espn_id, p.gsis_id)})
def clean(o):
    if isinstance(o, dict): return {k: clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)): return [clean(v) for v in o]
    if isinstance(o, (float, np.floating)): return round(float(o), 4) if math.isfinite(o) else None
    if isinstance(o, np.integer): return int(o)
    return o
LOG = {'nhl': ['sog','pts','ast','g','toi'], 'nba': ['pts','reb','ast','tpm','stl','blk','min','fga','use','st'], 'nfl': ['py','cmp','att','ptd','int','ry','car','cy','rec','tgt','ay','snap','ts']}
SPLIT = {'nba': ['pts','reb','ast','tpm','stl','blk','min'], 'nhl': ['sog','pts','ast','g','toi'], 'nfl': ['py','cmp','att','ptd','int','ry','car','cy','rec','snap']}
PLAYS = {'nba': ('min', 18), 'nhl': ('toi', 13), 'nfl': ('snap', .35)}                     # playing time that makes a missing teammate matter
NO, MAYBE = ('out','doubtful','injured reserve','suspension','physically unable to perform'), ('questionable','day-to-day','game time decision')
def teammates(d, sp, pid, team, roster):
    """This season's averages with and without teammates: every regular who is out or might be tonight, and in the NBA his three busiest teammates ("key"). Any split shows how many games it rests on."""
    s = d[(d.team == team) & (d.t >= FT.SEASON[sp]) & ~d.live]; mine = s[s.pid == pid]; c, least = PLAYS[sp]; out = []
    load = s['use'] if sp == 'nba' else s.toi if sp == 'nhl' else s.att + s.car + s.tgt
    g = s.assign(load_=load)[s.pid.isin(roster) & (s.pid != pid)].groupby('pid').agg(name=('name','last'), u=('load_','mean'), m=(c,'mean'), n=('gid','count')).sort_values('u', ascending=False)
    top = list(g[g.n >= 5].index[:3]) if sp == 'nba' else []; st = {k: (roster[k].get('injury') or 'Active').lower() for k in g.index}
    gone = [k for k in g.index if st[k] in NO + MAYBE and g.n[k] >= 3 and g.m[k] >= least]; gone = sorted(gone, key=lambda k: st[k] in MAYBE)[:4]
    for k in top + [k for k in gone if k not in top]:
        his = set(s[s.pid == k].gid); w = mine.gid.isin(his); a, b = mine[w], mine[~w]; need = 1 if k in gone else 3; z = lambda q: {x: q[x].mean() for x in SPLIT[sp]}
        out.append(dict(pid=k, name=roster[k]['name'], status=roster[k].get('injury'), key=k in top, tonight='out' if k in gone and st[k] in NO else 'maybe' if k in gone else None, playedLast=bool(len(mine) and mine.gid.iloc[-1] in his), withN=len(a), withoutN=len(b), **({'avg': dict(w=z(a), wo=z(b))} if min(len(a), len(b)) >= need else {})))
    return out
def ranks(d, sp):
    s = d[(d.t >= FT.SEASON[sp]) & ~d.live]; base = ['pts','reb','ast','tpm','stl','blk'] if sp == 'nba' else ['sog','pts','ast'] if sp == 'nhl' else ['py','cmp','att','ptd','int','ry','car','cy','rec']; g = s.groupby(['gid','opp'])[base].sum().groupby('opp').mean(); r = g.rank(); return {o: {b: dict(avg=g.loc[o, b], rank=int(r.loc[o, b]), of=len(g)) for b in base} for o in g.index}
def correlations(d, sp):
    """How much two results move together, measured on past games after removing each player's own average."""
    s = d[~d.live & (d.n >= 10)].copy(); mk = FT.MARKETS[sp]
    if sp == 'nba': s = s[s.min5 > 18]
    elif sp == 'nfl': s = s[s.pos.isin(['QB','RB','WR','TE'])]
    Z = {}
    for t, v in mk.items():
        y = s[v[2]].sum(axis=1); 
        if sp == 'nfl': ok = s[FT.NEED[t]] > (8 if FT.NEED[t] == 'att_8' else 2); y = y.where(ok)
        g = y.groupby(s.pid); Z[t] = (y - g.transform('mean')) / g.transform('std').replace(0, np.nan)
    z = pd.DataFrame(Z).assign(gid=s.gid, pid=s.pid, team=s.team); same = z[list(mk)].corr(min_periods=200); out = dict(same={}, team={}, opp={})
    for a in mk:
        for b in mk:
            if a < b and same.loc[a, b] == same.loc[a, b]: out['same'][f'{a}|{b}'] = same.loc[a, b]
    sums, sq, cnt = z.groupby(['gid','team'])[list(mk)].sum(min_count=1), None, z.groupby(['gid','team'])[list(mk)].count()
    m = z.merge(z, on='gid', suffixes=('_a','_b')); m = m[m.pid_a != m.pid_b]; m = m.sample(min(len(m), 400000), random_state=1); tm = m.team_a == m.team_b
    for lab, q in (('team', m[tm]), ('opp', m[~tm])):
        for a in mk:
            for b in mk:
                if a <= b:
                    x = q[[f'{a}_a', f'{b}_b']].dropna()
                    if len(x) >= 500: out[lab][f'{a}|{b}'] = float(np.corrcoef(x.iloc[:, 0], x.iloc[:, 1])[0, 1])
    return out
def cand(r):
    ov = r['side'] == 'Over'; return dict(sport=r['sport'], ty=r['ty'], line=r['line'], side=r['side'], key=r.get('key', ''), gid=r['gid'], pid=r['pid'], prob=r['prob'], l10=r['l10'], l20=r['l20'], vs=r['vs']['rate'] or 0, vsn=r['vs']['n'], steady=r['steady'], model=r['modelOver'] if ov else 1-r['modelOver'], market=r['market'] if ov else 1-r['market'], dec=M.to_dec(r['over'] if ov else r['under']) if r['priced'] else None)
def daily(res, now):
    """Play of the Day and slips for today's games. The play locks at noon Eastern (or 2 hours before the first game) and never changes after that."""
    ny = lambda t: pd.Timestamp(t).tz_convert('America/New_York'); G = {g['id']: g for r in res.values() for g in r['games'] if g['state'] == 'pre' and pd.Timestamp(g['start']) > now + pd.Timedelta(minutes=5)}; P = {p['key']: p for r in res.values() for p in r['props'] if 'l10' in p and p['gid'] in G and not p['blocked']}
    days = sorted({ny(G[p['gid']]['start']).strftime('%Y-%m-%d') for p in P.values()}); today = ny(now).strftime('%Y-%m-%d'); locked = {x['day']: x for x in L.read('potd.jsonl')}; saved = {x['day'] for x in L.read('slips.jsonl')}
    day = today if today in days or today in locked and any(ny(G[g]['start']).strftime('%Y-%m-%d') == today for g in G) else (days[0] if days else today); cs = [cand(p) for p in P.values() if ny(G[p['gid']]['start']).strftime('%Y-%m-%d') == day]
    name = lambda p: res[p['sport']]['players'][p['pid']]['name']; leg = lambda p: dict(key=p['key'], sport=p['sport'], name=name(p), label=FT.MARKETS[p['sport']][p['ty']][0], line=p['line'], side=p['side'], price=p['over'] if p['side'] == 'Over' else p['under'], prob=p['prob'], l10=p['l10'], l20=p['l20'], start=G[p['gid']]['start'], proj=p['proj'], vs=dict(opp=p['vs']['opp'], rate=p['vs']['rate'], n=p['vs']['n']), **{'def': p.get('def')}, time=p['role']['recent'], usual=p['role']['usual'], photo=res[p['sport']]['players'][p['pid']]['photo'], game=f"{G[p['gid']]['away']['ab']} @ {G[p['gid']]['home']['ab']}")
    first = min((pd.Timestamp(G[c['gid']]['start']) for c in cs), default=None); ready = day == today and first is not None and (ny(now).hour >= 12 or first - now < pd.Timedelta(hours=2)); ts = now.isoformat(timespec='seconds'); b, n = K.best(cs), K.nfl_look([cand(p) for p in P.values()])
    if ready and day not in locked and b: x = dict(leg(P[b['key']]), day=day, ts=ts); L.append('potd.jsonl', [clean(x)]); locked[day] = x
    low = lambda c: dict(leg(P[c['key']]), x=c['x'], posted=P[c['key']]['line'], line=c['x'] - .5, side='Over', price=None, prob=c['prob'], l10=c['l10'], l20=c['l20'], vs=dict(opp=P[c['key']]['vs']['opp'], rate=c['vs'], n=c['vsn']))
    ladder = [dict(key=c['key'], gid=c['gid'], pid=c['pid'], steady=c['steady'], rungs=P[c['key']].get('rungs') or []) for c in cs]; S_ = {k: [dict(prob=q, legs=[low(c) for c in x]) for q, x in SF.slips(ladder, k)] for k in (2, 3)}
    if ready and day not in saved and (S_[2] or S_[3]): L.append('slips.jsonl', [clean(dict(day=day, ts=ts, slips=S_[2] + S_[3]))])
    each = {sp: leg(P[z['key']]) for sp in ('nba', 'nhl') for z in [K.best([c for c in cs if c['sport'] == sp])] if z}
    if n: each['nfl'] = leg(P[n['key']])
    play = locked.get(day) or (leg(P[b['key']]) if b else None); cur = {p['key']: p for r in res.values() for p in r['props']}; live = {g['id'] for r in res.values() for g in r['games'] if g['state'] == 'pre'}
    if play and day in locked and play['key'].split('|')[0] in live:
        c = cur.get(play['key']); alert = 'This line was taken down. Check the news before playing it.' if c is None else c['blocked'][0] + '.' if c.get('blocked') else f"The line has moved from {play['line']} to {c['line']}." if c['line'] != play['line'] else None; play = dict(play, alert=alert)
    return dict(day=day, today=day == today, locked=day in locked, play=play, each=each, two=S_[2], three=S_[3], singles=[leg(P[c['key']]) for c in K.singles(cs)], checked={sp: sum(c['sport'] == sp for c in cs) for sp in res}, strong=sum(K.strong(c) for c in cs))
def sport(sp, now, bt, hist_lines):
    tb = nfl_tables() if sp == 'nfl' else None; games = S.games(sp, now); up = [g for g in games if g['state'] == 'pre' and now < pd.Timestamp(g['start']) < now + pd.Timedelta(hours=HOURS[sp])]; got = pd.Timestamp.now('UTC').isoformat(timespec='seconds')
    props = [p for r in S.pool(lambda g: S.props(sp, g['id']), up) for p in r]; teams = {t['id'] for g in up for t in (g['home'], g['away'])}; people = {}
    for tid, r in zip(teams, S.pool(lambda t: S.roster(sp, t), teams)): people.update({k: {**v, 'team': tid} for k, v in r.items()})
    if sp == 'nhl': S.resolve_nhl(games, people)
    u = upcoming(sp, up, props, people, tb); d, F = S.load_features(sp, u if len(u) else None); done = d[~d.live]; X = d[F].to_numpy(float); live = {(a, b): i for i, a, b, v in zip(range(len(d)), d.gid, d.pid, d.live) if v}
    models, info = {}, bt['sports'][sp]; good = {m['ty'] for m in info['byMarket'] if m['n'] >= 1000 and m['model'] <= m['market']}
    for ty, (_, _, cols, yd) in FT.MARKETS[sp].items(): y = d[cols].sum(axis=1).to_numpy(float); tr = np.where(train_mask(sp, d, ty))[0]; m = M.Ridge().fit(X[tr], y[tr]); models[ty] = (m, M.spread_fit(m.predict(X[tr]), y[tr], yd))
    lastbox = done.t.max(); stale = (now - lastbox) > pd.Timedelta(days=9 if sp == 'nfl' else 5); G = {g['id']: g for g in up}; rows, players = [], {}; b = np.array(info['blend']); rk = ranks(d, sp); mates = {}; guard = MU.defense(d, sp, FT.MARKETS[sp], FT.SEASON[sp]); V = MU.Versus(d, S.old_games(sp), FT.MARKETS[sp]); past = {}; ys = {ty: done[v[2]].sum(axis=1).to_numpy(float) for ty, v in FT.MARKETS[sp].items()}
    for pid, ix in done.reset_index(drop=True).groupby('pid').indices.items(): past[pid] = {ty: y[ix] for ty, y in ys.items()}
    for p in props:
        i, w = live.get((p['gid'], p['pid'])), people.get(p['pid']); lab, short, cols, yd = FT.MARKETS[sp][p['ty']]; g = G[p['gid']]
        if not w: continue
        r = dict(**{k: p[k] for k in ('gid','pid','ty','line','over','under','open','openOver','openUnder','changed')}, sport=sp); why = []; mk = M.no_vig(p['over'], p['under']); r['priced'] = mk is not None; r['market'] = mk if mk is not None else .48
        x = d.iloc[i] if i is not None else None; n = int(x.n) if x is not None else 0
        if x is None or n < FT.MIN_GAMES[sp]: why.append(f'Only {n} games of history (needs {FT.MIN_GAMES[sp]})')
        if x is not None and n >= 3:
            m, dp = models[p['ty']]; mu = float(m.predict(X[[i]])[0]); ov, push = M.chances(mu, dp, yd, p['line']); mp = ov/(1-push) if push < 1 else .5; f = float(M.blend(b, np.array([r['market']]), np.array([mp]))[0]); sd = M.sd_of(mu, dp, yd)
            r.update(proj=mu, disp=dp, sd=sd, lo=max(0, mu-1.28*sd), hi=mu+1.28*sd, modelOver=mp, p=f, push=push, drivers=m.why(X[i], F))
            o, un = M.to_dec(p['over']), M.to_dec(p['under'])
            if r['priced']:
                eo, eu = (f*o + (1-f)*0 - 1)*(1-push), ((1-f)*un - 1)*(1-push); side = 'Over' if eo >= eu else 'Under'; r.update(side=side, ev=max(eo, eu), need=1/(o if side == 'Over' else un), prob=f if side == 'Over' else 1-f)
                if r['ev'] < RULE: why.append('Payout is too small for the estimated chance')
            else: side = 'Over' if f >= .5 else 'Under'; r.update(side=side, ev=None, need=None, prob=max(f, 1-f)); why.append("No price in the free feed, so the payout can't be checked")
            if abs(mp - r['market']) > .2: why.append('Model and market disagree too much, which usually means missing news')
            if sp == 'nba':
                if x.min5 < 18 or (x.minsd or 0) > 7.5: why.append(f'Minutes are hard to predict (about {x.min5:.0f}, swinging by {x.minsd:.0f})')
            elif sp == 'nhl':
                if x.toi3 < 12 or (x.toisd or 0) > 4: why.append(f'Ice time is hard to predict (about {x.toi3:.0f} min, swinging by {x.toisd:.0f})')
            elif x.snap_2 == x.snap_2 and x.snap_8 == x.snap_8 and abs(x.snap_2 - x.snap_8) > .15: why.append('His share of snaps has been changing')
            a, b_, c_ = dict(nba=(x.get('min2'), x.get('min15'), x.get('minsd')), nhl=(x.get('toi1'), x.get('toi12'), x.get('toisd')), nfl=(x.get('snap_2'), x.get('snap_8'), None))[sp]; r['role'] = dict(recent=a, usual=b_, sd=c_, starter=x.st5 if sp == 'nba' else None, rest=x.rest, b2b=bool(x.get('b2b')))
            v = past.get(p['pid'], {}).get(p['ty'], np.array([])); hit = lambda k: float(np.mean((v[-k:] > p['line']) == (side == 'Over'))) if len(v) >= min(k, 10) else 0.0
            steady = {'nba': lambda: x.min5 >= 24 and x.minsd <= 7, 'nhl': lambda: x.toi3 >= 15 and x.toisd <= 3.2, 'nfl': lambda: abs(x.snap_2 - x.snap_8) < .15}[sp]() and (sp == 'nfl' or x.rest < 9)
            r.update(l10=hit(10), l20=hit(20), steady=bool(steady)); gm = V.get(p['pid'], x.opp, p['ty'], g['start']); q_, n_ = MU.rate(gm, p['line'], side); r['vs'] = dict(opp=x.opp, games=gm, rate=q_, n=n_); r['def'] = guard.get((x.opp, MU.GROUP[sp](x.pos), p['ty']))
            r['rungs'] = [dict(x=k, prob=q, l10=float(np.mean(v[-10:] >= k)), l20=float(np.mean(v[-20:] >= k)), vs=float(np.mean([z >= k for _, z in gm])) if gm else 0, vsn=len(gm)) for k, q in SF.ladder(sp, p['ty'], f, dp, p['line'], mu) if .72 < q < .96] if len(v) >= 20 and r['steady'] else []
        if w.get('injury') and w['injury'].lower() != 'active': why.append(f"Listed as {w['injury']}")
        if p['ty'] not in good and sp != 'nfl': why.append(f"Model hasn't beaten the market on {lab} in testing")
        if stale: why.append(f'Box scores are only current to {lastbox:%b %d}')
        if x is not None and p['pid'] not in mates: mates[p['pid']] = teammates(d, sp, p['pid'], x.team, {k: v for k, v in people.items() if v['team'] == w['team']})
        if sp == 'nba' and x is not None:
            for q in (q for q in mates[p['pid']] if q['key']):
                s = (q['status'] or 'Active').lower()
                if s in ('out','doubtful') and q['playedLast']: why.append(f"{q['name']} is newly {s}, which the model doesn't include")
                elif s not in ('active','out','doubtful'): why.append(f"Depends on {q['name']} ({q['status']})")
        block = [w_ for w_ in why if not w_.startswith(('Payout', 'No price', "Model hasn't", 'Minutes are', 'Ice time is'))]; r['blocked'] = block
        if 'l10' in r: r['strong'] = not block and K.strong(cand(r))
        r['reasons'], r['qualifies'] = why, not why and 'p' in r; key = f"{p['gid']}|{p['pid']}|{p['ty']}"; r['key'] = key; r['moves'] = [[a['ts'], a['line'], a['over'], a['under']] for a in hist_lines.get(key, [])][-40:]; rows.append(r)
        if p['pid'] not in players and x is not None:
            z = done[done.pid == p['pid']].tail(40)
            players[p['pid']] = dict(name=w['name'], pos=w['pos'], photo=w['photo'], injury=w['injury'], injuryDate=w['injuryDate'], team=w['team'], sport=sp, mates=mates.get(p['pid'], []), log=[[t.strftime('%Y-%m-%d'), o, int(h), *[None if v != v else round(float(v), 3) for v in vs]] for t, o, h, *vs in z[['t','opp','home'] + LOG[sp]].itertuples(index=False)], gameIds=list(z.gid))
    side_ab = {t: a for g in up for t, a in ((g['home']['id'], g['home']['ab']), (g['away']['id'], g['away']['ab']))}
    extra = {}
    if sp == 'nfl':                                             # its own list: if it fails, the props still go out
        try: extra['tds'] = TD.board(up, people, tb, B.touchdowns(), B.norm, B.day); TD.record(extra['tds'], now); TD.settle(now, tb)
        except Exception as e: extra.update(tds=extra.get('tds', []), tdError=str(e)[:200]); traceback.print_exc()
    return dict(**extra, games=[g for g in games if g['state'] != 'post' and pd.Timestamp(g['start']) < now + pd.Timedelta(hours=HOURS[sp])], props=rows, players=players, ranks=rk, corr=correlations(d, sp), fetched=got, boxThrough=lastbox.isoformat(), injuries=[dict(pid=k, name=v['name'], pos=v['pos'], team=side_ab.get(v['team']), status=v['injury'], date=v['injuryDate'], sport=sp) for k, v in people.items() if v.get('injury') and v['injury'].lower() != 'active']), done
def record(res, now, hist):
    ts = now.isoformat(timespec='seconds'); day = now.tz_convert('America/New_York').strftime('%Y-%m-%d'); new, seen = [], set()
    for sp, r in res.items():
        for p in r['props']:
            seen.add(p['key']); h = hist.get(p['key'], []); c = dict(ts=ts, key=p['key'], line=p['line'], over=p['over'], under=p['under'])
            if not h or [h[-1][k] for k in ('line','over','under')] != [c['line'], c['over'], c['under']]: new.append(c); p['moves'].append([ts, p['line'], p['over'], p['under']])
    live = {g['id'] for r in res.values() for g in r['games'] if g['state'] == 'pre'}; pulled = [k for k, h in hist.items() if k.split('|')[0] in live and k not in seen and h[-1]['line'] is not None]
    new += [dict(ts=ts, key=k, line=None, over=None, under=None) for k in pulled]; L.append(f'lines/{day}.jsonl', new)
    ev = {x['key'] for f in L.files('evaluations/')[-10:] for x in L.read(f)}; pk = {x['key'] for x in L.read('picks.jsonl')}; row = lambda p: dict(ts=ts, key=p['key'], sport=p['sport'], line=p['line'], over=p['over'], under=p['under'], market=p['market'], proj=p['proj'], modelOver=p['modelOver'], p=p['p'], side=p['side'], expMin=p['role']['recent'] if p['sport'] == 'nba' else None, model=M.VERSION, start=next(g['start'] for g in res[p['sport']]['games'] if g['id'] == p['gid']), name=res[p['sport']]['players'][p['pid']]['name'])
    rated = [p for r in res.values() for p in r['props'] if 'p' in p and p['pid'] in r['players']]
    L.append(f'evaluations/{day}.jsonl', [clean(row(p)) for p in rated if p['key'] not in ev]); L.append('picks.jsonl', [clean(dict(row(p), ev=p['ev'], units=1)) for p in rated if p['qualifies'] and p['key'] not in pk]); return pulled
def settle(done, now, hist):
    have = {x['key'] for f in L.files('results/') for x in L.read(f)}; out = {}
    for f in L.files('evaluations/')[-21:]:
        for e in L.read(f):
            if e['key'] in have or pd.Timestamp(e['start']) > now: continue
            gid, pid, ty = e['key'].split('|'); d = done[e['sport']]
            if gid not in d['games']: continue
            cols = FT.MARKETS[e['sport']][int(ty)][2]; b = d['box'].get((gid, pid)); y = None if b is None else sum(b[c] for c in cols); h = [x for x in hist.get(e['key'], []) if x['line'] is not None and x['ts'] <= e['start']]; c = h[-1] if h else None
            out.setdefault(e['start'][:10], []).append(clean(dict(key=e['key'], actual=y, minutes=(b.get('min') or b.get('toi')) if b else None, closeLine=c and c['line'], closeOver=c and c['over'], closeUnder=c and c['under'], settled=now.isoformat(timespec='seconds'))))
    for k, v in out.items(): L.append(f'results/{k}.jsonl', v)
def grade(e, a, side=None):
    if a is None: return 'void'
    return 'push' if a == e['line'] else 'win' if (a > e['line']) == ((side or e['side']) == 'Over') else 'loss'
def performance():
    R = {x['key']: x for f in L.files('results/') for x in L.read(f)}; ev = [x for f in L.files('evaluations/') for x in L.read(f)]; picks = []
    for x in L.read('picks.jsonl'):
        r = R.get(x['key']); s = grade(x, r['actual']) if r else 'pending'; o = M.to_dec(x['over'] if x['side'] == 'Over' else x['under']); pl = {'win': o-1, 'loss': -1}.get(s, 0); clv = None
        if r and r['closeLine'] is not None:
            clv = (r['closeLine'] - x['line']) * (1 if x['side'] == 'Over' else -1); a, b = M.no_vig(x['over'], x['under']), M.no_vig(r['closeOver'], r['closeUnder'])
            if clv == 0 and a and b: clv = round((b-a) * (1 if x['side'] == 'Over' else -1), 4)
        picks.append(dict({k: x[k] for k in ('ts','key','sport','name','line','side','over','under','p','ev','start','model','proj')}, label=FT.MARKETS[x['sport']][int(x['key'].split('|')[2])][0], result=s, actual=r and r['actual'], pl=round(pl, 3), clv=clv, closeLine=r and r['closeLine']))
    G = [(x, grade(x, R[x['key']]['actual'])) for x in ev if x['key'] in R]; G = [(x, g) for x, g in G if g in ('win','loss')]; B = lambda f: round(float(np.mean([(f(x) - ((g == 'win') == (x['side'] == 'Over')))**2 for x, g in G])), 5) if G else None
    cal = [dict(lo=round(a, 2), n=len(q), said=round(float(np.mean([max(x['p'], 1-x['p']) for x, _ in q])), 4), hit=round(float(np.mean([g == 'win' for x, g in q])), 4)) for a in np.arange(.5, .9, .05) for q in [[(x, g) for x, g in G if a <= max(x['p'], 1-x['p']) < a+.05]] if q]
    late = [(x, g, R[x['key']]['minutes'] - x['expMin']) for x, g in G if x.get('expMin') and R[x['key']].get('minutes') is not None]; causes = []
    for lab, f in (('Played 6+ fewer minutes than expected', lambda m: m <= -6), ('Minutes close to expected', lambda m: abs(m) < 6), ('Played 6+ more minutes than expected', lambda m: m >= 6)):
        q = [(x, g) for x, g, m in late if f(m)]
        if q: causes.append(dict(label=lab, n=len(q), hit=round(float(np.mean([g == 'win' for _, g in q])), 4), said=round(float(np.mean([max(x['p'], 1-x['p']) for x, _ in q])), 4)))
    bad = [m for m in map(L.verify, ['picks.jsonl', 'potd.jsonl', 'slips.jsonl', 'prices.jsonl', *L.files('evaluations/'), *L.files('results/'), *L.files('lines/'), *L.files('tds/'), 'td_results.jsonl']) if m]
    res_ = lambda l: grade(l, R[l['key']]['actual']) if l['key'] in R else 'pending'; potd = [dict(x, result=res_(x), actual=R.get(x['key'], {}).get('actual')) for x in L.read('potd.jsonl')]; slips = []
    for x in L.read('slips.jsonl'):
        for s in x['slips']: g = [res_(l) for l in s['legs']]; slips.append(dict(day=x['day'], prob=s['prob'], legs=[dict(l, result=z) for l, z in zip(s['legs'], g)], result='loss' if 'loss' in g else 'pending' if 'pending' in g else 'win' if set(g) == {'win'} else 'void'))
    prices = [dict(x, result=res_(x)) for x in L.read('prices.jsonl')]
    return dict(tds=TD.performance(), potd=potd, slips=slips, prices=prices, picks=picks, evaluated=len(ev), graded=len(G), brier=dict(blend=B(lambda x: x['p']), market=B(lambda x: x['market'])), calibration=cal, causes=causes, record='intact' if not bad else bad)
def main():
    now = pd.Timestamp.now('UTC'); bt = json.load(open(OUT/'backtest.json')); res, done, errs, hist = {}, {}, [], {}
    for f in L.files('lines/')[-10:]:
        for x in L.read(f): hist.setdefault(x['key'], []).append(x)
    for sp in ('nba', 'nfl', 'nhl'):
        try:
            res[sp], d = sport(sp, now, bt, hist); keep = sorted({c for v in FT.MARKETS[sp].values() for c in v[2]} | ({'min'} if sp == 'nba' else {'toi'} if sp == 'nhl' else {'snap'})); q = d[d.t > now - pd.Timedelta(days=25)]; done[sp] = dict(games=set(q.gid), box={(a, b): dict(zip(keep, v)) for a, b, *v in q[['gid','pid'] + keep].itertuples(index=False)})
        except Exception as e: errs.append(dict(sport=sp, error=str(e)[:300])); traceback.print_exc()
    if not res: sys.exit('Nothing could be updated; the last published data was left alone.')
    pulled = record(res, now, hist); plays = daily(res, now); shops = B.attach(res, plays, now); B.enrich(res, plays); B.log(res, now); AL.build(res, plays, hist, now, OUT); settle(done | {s: dict(games=set(), box={}) for s in ('nba','nfl','nhl') if s not in done}, now, hist)
    put = lambda n, o: (OUT/n).write_text(json.dumps(clean(o), separators=(',', ':'), ensure_ascii=False), encoding='utf-8')
    put('board.json', dict(generated=now.isoformat(timespec='seconds'), version=M.VERSION, rule=RULE, sports=res, daily=plays, shops=shops, best=[dict(key=p['key'], **q) for p, q in B.best(res)], tests=json.loads((pathlib.Path(__file__).parent / 'picktest.json').read_text()), errors=errs, pulled=[k for k in pulled], files=S.fetched, markets={sp: {t: dict(label=v[0], short=v[1], cols=v[2], yards=v[3]) for t, v in m.items()} for sp, m in FT.MARKETS.items()}, logCols=LOG)); put('performance.json', performance()); recent = {x['key']: x['actual'] for f in L.files('results/')[-10:] for x in L.read(f)}; put('results.json', recent)
    for sp, r in res.items(): print(sp, len(r['games']), 'games', len(r['props']), 'props', sum(p['qualifies'] for p in r['props']), 'qualify')
if __name__ == '__main__': main()
