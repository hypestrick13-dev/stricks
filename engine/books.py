"""Prices from other places, matched to our props. Kalshi and Polymarket publish theirs openly.
PrizePicks, Underdog and the other sportsbooks come from The Odds API, only if the user added a free key (keys.json)."""
import concurrent.futures as cf, json, os, pathlib, re, time, unicodedata, urllib.parse, pandas as pd
from . import features as FT, safe as SF, model as M, sources as S, ledger as L
KALSHI = {'nba': {1: 'KXNBAPTS', 3: 'KXNBAREB', 2: 'KXNBAAST', 4: 'KXNBA3PT', 90: 'KXNBAPRA', 88: 'KXNBAPR', 87: 'KXNBAPA', 89: 'KXNBARA', 5: 'KXNBASTL', 6: 'KXNBABLK'}, 'nhl': {1: 'KXNHLPTS', 2: 'KXNHLAST'},
          'nfl': {8: 'KXNFLPASSYDS', 9: 'KXNFLPASSCOMP', 16: 'KXNFLPASSATT', 10: 'KXNFLPASSTDS', 15: 'KXNFLPASSINT', 12: 'KXNFLRSHYDS', 11: 'KXNFLRSHATT', 13: 'KXNFLRECYDS', 14: 'KXNFLREC', 20: 'KXNFLRRYDS'}}
POLY = {'nba': ('10345', {'points': 1, 'rebounds': 3, 'assists': 2, 'threes': 4, 'steals': 5, 'blocks': 6}), 'nhl': ('10346', {}), 'nfl': ('12185', {'passing_yards': 8, 'rushing_yards': 12, 'receiving_yards': 13, 'receptions': 14})}
ODDS = {'nba': ('basketball_nba', {1: 'player_points', 3: 'player_rebounds', 2: 'player_assists', 4: 'player_threes', 90: 'player_points_rebounds_assists', 88: 'player_points_rebounds', 87: 'player_points_assists', 89: 'player_rebounds_assists'}),
        'nhl': ('icehockey_nhl', {1: 'player_points', 2: 'player_assists', 42: 'player_shots_on_goal'}),
        'nfl': ('americanfootball_nfl', {8: 'player_pass_yds', 9: 'player_pass_completions', 16: 'player_pass_attempts', 10: 'player_pass_tds', 12: 'player_rush_yds', 11: 'player_rush_attempts', 13: 'player_reception_yds', 14: 'player_receptions', 20: 'player_rush_reception_yds'})}
ASK = ['prizepicks', 'underdog', 'pick6', 'parlayplay', 'fanduel', 'betmgm', 'betrivers', 'espnbet', 'hardrockbet', 'novig']     # 10 places count as one region, so one credit per stat
NAMES = dict(prizepicks='PrizePicks', underdog='Underdog', pick6='Pick6', parlayplay='ParlayPlay', fanduel='FanDuel', betmgm='BetMGM', betrivers='BetRivers', espnbet='theScore Bet', hardrockbet='Hard Rock', novig='Novig')
APPS = {'PrizePicks', 'Underdog', 'Pick6', 'ParlayPlay'}       # pay by the slip, so a leg has no price of its own
KEYS = pathlib.Path(__file__).parent.parent / 'keys.json'; MON = dict(JAN=1, FEB=2, MAR=3, APR=4, MAY=5, JUN=6, JUL=7, AUG=8, SEP=9, OCT=10, NOV=11, DEC=12)
def norm(s): return re.sub(r'\s+', ' ', re.sub(r'[^a-z ]', '', re.sub(r"\b(jr|sr|ii|iii|iv|v)\b\.?", '', unicodedata.normalize('NFD', s).encode('ascii', 'ignore').decode().lower().replace('-', ' ')))).strip()
def day(t): return pd.Timestamp(t).tz_convert('America/New_York').strftime('%Y-%m-%d')
def cost(p, rate): return p + rate * p * (1 - p)               # what a $1 payout really costs after the site's fee
def two_sided(book, bid, ask, bsize, asize, rate, line):
    """A yes/no market becomes an over at the asking price and an under at 1 minus the bid."""
    out, sp = [], round(ask - bid, 3) if ask and bid else None
    if ask and 0 < ask < 1: out.append(dict(b=book, side='Over', line=line, dec=1 / cost(ask, rate), raw=ask, size=asize, spread=sp, mid=(ask + bid) / 2 if bid else None))
    if bid and 0 < bid < 1: out.append(dict(b=book, side='Under', line=line, dec=1 / cost(1 - bid, rate), raw=1 - bid, size=bsize, spread=sp, mid=1 - (ask + bid) / 2 if ask else None))
    return out
def parse_kalshi(ms, ty):
    out = []
    for m in ms:
        g = re.match(r'[A-Z0-9]+-(\d\d)([A-Z]{3})(\d\d)', m['event_ticker']); f = lambda k: float(m.get(k) or 0)
        if not g or m.get('strike_type') != 'greater' or m.get('floor_strike') is None or m.get('status') != 'active': continue
        d = f'20{g[1]}-{MON[g[2]]:02d}-{g[3]}'; who = norm(m['yes_sub_title'].rsplit(':', 1)[0])
        out += [((who, d, ty), q) for q in two_sided('Kalshi', f('yes_bid_dollars'), f('yes_ask_dollars'), f('yes_bid_size_fp'), f('yes_ask_size_fp'), .07, float(m['floor_strike']))]
    return out
def parse_poly(evs, types):
    out = []
    for e in evs:
        d = e['slug'][-10:]
        for m in e.get('markets') or []:
            ty = types.get(m.get('sportsMarketType'))
            if ty is None or m.get('line') is None or m.get('closed') or not m.get('acceptingOrders', True) or 'yes' not in str(m.get('outcomes')).lower(): continue
            out += [((norm(m['question'].rsplit(':', 1)[0]), d, ty), q) for q in two_sided('Polymarket', m.get('bestBid') or 0, m.get('bestAsk') or 0, None, None, float((m.get('feeSchedule') or {}).get('rate') or .05), float(m['line']))]
    return out
def parse_odds(e, sp):
    back = {v: k for k, v in ODDS[sp][1].items()}; d = day(e['commence_time']); out = []
    for b in e.get('bookmakers', []):
        nm = NAMES.get(b['key'])
        for m in b.get('markets', []):
            ty = back.get(m['key'].replace('_alternate', ''))
            if nm is None or ty is None: continue
            for o in m['outcomes']:
                if o.get('point') is None or o['name'] not in ('Over', 'Under'): continue
                out.append(((norm(o.get('description') or ''), d, ty), dict(b=nm, side=o['name'], line=float(o['point']), dec=None if nm in APPS else float(o['price']), alt=m['key'].endswith('_alternate'))))
    return out
def kalshi(sp, series=None):
    def one(x):
        ty, s = x; out, cur = [], ''
        for _ in range(6):
            j = S.js(f'https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={s}&status=open&limit=1000' + (f'&cursor={urllib.parse.quote(cur)}' if cur else ''))
            if not j: break
            out += j['markets']; cur = j.get('cursor')
            if not cur: break
        return parse_kalshi(out, ty)
    with cf.ThreadPoolExecutor(3) as ex: return [q for r in ex.map(one, (series or KALSHI[sp]).items()) for q in r]
def touchdowns():
    """Kalshi's "1+ touchdowns" market for every listed player: (name, day) -> the price of yes."""
    return {(w, d): q for (w, d, _), q in kalshi('nfl', {31: 'KXNFLTD'}) if q['side'] == 'Over' and q['line'] == .5}
def poly(sp, now):
    sid, types = POLY[sp]
    if not types: return []
    t = lambda h: (now + pd.Timedelta(hours=h)).strftime('%Y-%m-%dT%H:%M:%SZ'); out = []
    for k in range(6):                                          # a few games at a time: each one carries hundreds of markets
        e = S.js(f'https://gamma-api.polymarket.com/events?series_id={sid}&closed=false&active=true&limit=4&offset={k*4}&order=startTime&ascending=true&start_time_min={t(-1)}&start_time_max={t(60)}') or []; out += parse_poly(e, types)
        if len(e) < 4: break
    return out
def key():
    if os.environ.get('ODDS_API_KEY'): return os.environ['ODDS_API_KEY'].strip()
    try: return json.loads(KEYS.read_text()).get('odds')
    except Exception: return None
def odds(res, want, now):
    """want: {gid: (priority, [stats])}. Each game is read once a day, and the free 500 credits are spread over the days left in the month."""
    k = key(); st = S.CACHE / 'odds_api.json'; c = json.loads(st.read_text()) if st.exists() else dict(games={}, left=None)
    today = day(now); c['games'] = {g: v for g, v in c['games'].items() if v['day'] >= (now - pd.Timedelta(days=1)).strftime('%Y-%m-%d')}; msg = None
    if k:
        import urllib.request, urllib.error
        def get(path, **q):
            r = urllib.request.urlopen(f'https://api.the-odds-api.com/v4/sports/{path}?' + urllib.parse.urlencode(dict(apiKey=k, **q)), timeout=40); c['left'] = float(r.headers.get('x-requests-remaining') or 0); return json.loads(r.read())
        try:
            G = {g['id']: (sp, g) for sp, r in res.items() for g in r['games']}; ev = {}
            days = pd.Timestamp(now).days_in_month - now.day + 1; budget = max(6, (c['left'] if c['left'] is not None else 500) / days); budget -= c.get('spent', 0) if c.get('spentDay') == today else 0
            if c.get('spentDay') != today: c['spentDay'], c['spent'] = today, 0
            for gid, (_, tys) in sorted(want.items(), key=lambda x: x[1][0]):
                sp, g = G[gid]; tys = [t for t in dict.fromkeys(tys) if t in ODDS[sp][1]][:4]
                if gid in c['games'] or not tys or len(tys) * 2 > budget or day(g['start']) != today: continue
                if sp not in ev: ev[sp] = get(f'{ODDS[sp][0]}/events')
                e = next((e for e in ev[sp] if day(e['commence_time']) == day(g['start']) and norm(e['home_team']).endswith(norm(g['home']['name']))), None)
                if not e: continue
                b4 = c['left']; j = get(f"{ODDS[sp][0]}/events/{e['id']}/odds", bookmakers=','.join(ASK), markets=','.join(x for t in tys for x in (ODDS[sp][1][t], ODDS[sp][1][t] + '_alternate')), oddsFormat='decimal')
                used = max(0, (b4 or c['left']) - c['left']); c['spent'] += used; budget -= used; c['games'][gid] = dict(day=today, at=now.isoformat(timespec='seconds'), sp=sp, e=j)
        except urllib.error.HTTPError as x: msg = 'That key was not accepted.' if x.code == 401 else 'The free credits for this month are used up.' if x.code == 429 else f'The Odds API answered with error {x.code}.'
        except Exception: msg = "The Odds API couldn't be reached."          # never echo the address: it holds the key
        st.write_text(json.dumps(c))
    return [(a, dict(q, at=v['at'])) for v in c['games'].values() for a, q in parse_odds(v['e'], v['sp'])] if k else [], dict(on=bool(k), left=c['left'] if k else None, error=msg, games=len(c['games']) if k else 0)
SURE = dict(ev=.05, spread=.08, gap=.12, lo=.55, hi=.93, stake=5)
def rate(p, yards, quotes):
    """Our chance at every quoted line, using the same math that was tested on lower lines (safe.py)."""
    if p.get('proj') is None or not quotes: return []
    c = SF.center(p['p'], p['disp'], yards, p['line'], p['proj']); out = []
    for q in quotes:
        o, push = M.chances(c, p['disp'], yards, q['line']); pr = (o if q['side'] == 'Over' else 1 - o - push) / max(1e-9, 1 - push)
        if not .08 < pr < .985: continue
        r = {k: v for k, v in q.items() if v is not None and k != 'raw'}; r['prob'] = pr; r['ev'] = pr * q['dec'] - 1 if q['dec'] else None
        ok = q['dec'] and r['ev'] >= SURE['ev'] and SURE['lo'] <= pr <= SURE['hi'] and not p['blocked'] and p.get('steady')
        if ok and q['b'] in ('Kalshi', 'Polymarket'): ok = q.get('mid') is not None and q['spread'] <= SURE['spread'] and abs(pr - q['mid']) <= SURE['gap'] and (q.get('size') is None or q['size'] / q['dec'] >= SURE['stake'])
        elif ok: ok = r['ev'] <= .25
        r['good'] = bool(ok); out.append(r)
    return out
def attach(res, daily, now):
    """Adds p['books'] to every prop. A site that is down is reported and skipped; nothing is filled in."""
    want = {}; pr = lambda l, n: want.setdefault(l['key'].split('|')[0], [n, []]) and want[l['key'].split('|')[0]][1].append(int(l['key'].split('|')[2]))
    for n, l in enumerate([daily['play']] * bool(daily['play']) + daily['singles'] + [l for s in daily['two'] + daily['three'] for l in s['legs']]): pr(l, n)
    known = {g['id'] for r in res.values() for g in r['games']}; info, Q = {}, {}
    jobs = {(b, sp): f for sp in res for b, f in (('Kalshi', lambda sp=sp: kalshi(sp)), ('Polymarket', lambda sp=sp: poly(sp, now)))}
    with cf.ThreadPoolExecutor(4) as ex:
        F = {k: ex.submit(f) for k, f in jobs.items()}
        for (b, sp), f in F.items():
            try: got = f.result(); info.setdefault(b, dict(n=0, error=None))['n'] += len(got)
            except Exception as e: info.setdefault(b, dict(n=0, error=None))['error'] = str(e).split(': ', 1)[-1][-160:]; got = []
            for k, q in got: Q.setdefault((sp, *k), []).append(q)
    got, info['odds'] = odds(res, {k: v for k, v in want.items() if k in known}, now)
    for k, q in got:
        for sp in res: Q.setdefault((sp, *k), []).append(q) if k[2] in ODDS[sp][1] else None
    n = 0
    for sp, r in res.items():
        G = {g['id']: day(g['start']) for g in r['games']}; seen = {}
        for pid, w in r['players'].items(): seen.setdefault(norm(w['name']), set()).add(pid)
        for p in r['props']:
            w = r['players'].get(p['pid'])
            if not w or len(seen[norm(w['name'])]) > 1: continue       # two players share this name: skip rather than guess
            p['books'] = rate(p, FT.MARKETS[sp][p['ty']][3], Q.get((sp, norm(w['name']), G.get(p['gid']), p['ty']), [])); n += bool(p['books'])
    info['matched'] = n; return info
def enrich(res, daily):
    """Puts the best outside price on each pick, and prices a slip when every leg has one."""
    P = {p['key']: p for r in res.values() for p in r['props']}
    def top(l):
        q = [x for x in P.get(l['key'], {}).get('books', []) if x['side'] == l['side'] and x['line'] == l['line']]; v = [x for x in q if x['dec'] and (x.get('size') is None or x['size'] / x['dec'] >= SURE['stake'])]; v = max(v, key=lambda x: x['dec'], default=None); dk = M.to_dec(l.get('price'))
        l['at'] = dict(b=v['b'], dec=v['dec']) if v and (dk is None or v['dec'] > dk) else None; l['apps'] = sorted({x['b'] for x in q if x['b'] in APPS})
    for l in daily['singles'] + [daily['play']] * bool(daily['play']): top(l)
    for s in daily['two'] + daily['three']:
        for l in s['legs']: top(l)
        if all(l['at'] for l in s['legs']): s['pays'] = 1.0; [s.__setitem__('pays', s['pays'] * l['at']['dec']) for l in s['legs']]
def log(res, now):
    """Saves each good price the first time it is seen, so results can be checked later."""
    have = {x['key'] for x in L.read('prices.jsonl')}; L.append('prices.jsonl', [dict(ts=now.isoformat(timespec='seconds'), key=p['key'], sport=p['sport'], name=res[p['sport']]['players'][p['pid']]['name'], label=FT.MARKETS[p['sport']][p['ty']][0], side=q['side'], line=q['line'], b=q['b'], dec=round(q['dec'], 4), prob=round(q['prob'], 4), ev=round(q['ev'], 4)) for p, q in best(res) if p['key'] not in have])
def best(res):
    """One best-paying pick per player, strongest edge first."""
    out = {}
    for sp, r in res.items():
        for p in r['props']:
            for q in p.get('books', []):
                if q['good'] and q['ev'] > out.get((sp, p['pid']), (None, dict(ev=0)))[1]['ev']: out[(sp, p['pid'])] = (p, q)
    return sorted(out.values(), key=lambda x: -x[1]['ev'])[:25]
