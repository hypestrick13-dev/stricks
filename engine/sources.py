"""Data access. Free, public, no keys. Every download records when it was fetched. A failure raises: nothing is ever filled in."""
import json, os, pathlib, time, urllib.request, urllib.error, concurrent.futures as cf, pandas as pd
from . import features as FT, ledger as L, matchup as MU
CACHE = pathlib.Path(os.environ.get('STRICKS_CACHE', pathlib.Path(__file__).parent.parent / 'cache')); CACHE.mkdir(exist_ok=True)
GH = 'https://github.com/'; SDV = GH + 'sportsdataverse/sportsdataverse-data/releases/download/espn_nba_player_boxscores/player_box_%d.csv'; NV = GH + 'nflverse/nflverse-data/releases/download/'
NIDS = pathlib.Path(__file__).parent / 'nhl_ids.json'
FILES = {'nhl': {f'nhl_{s}.csv': GH + f'sportsdataverse/sportsdataverse-data/releases/download/nhl_player_boxscores/player_box_{s}.csv' for s in (2026, 2027)},
         'nba': {f'player_box_{s}.csv': SDV % s for s in (2026, 2027)},
         'nfl': {**{f'stats_player_week_{s}.csv': NV + f'stats_player/stats_player_week_{s}.csv' for s in (2025, 2026)}, **{f'snap_counts_{s}.csv': NV + f'snap_counts/snap_counts_{s}.csv' for s in (2025, 2026)}, 'games.csv': NV + 'schedules/games.csv', 'players.csv': NV + 'players/players.csv', 'injuries_2026.csv': NV + 'injuries/injuries_2026.csv'}}
fetched = {}
OLD = {'nba': {f'player_box_{s}.csv': SDV % s for s in (2024, 2025)}, 'nhl': {f'nhl_{s}.csv': GH + f'sportsdataverse/sportsdataverse-data/releases/download/nhl_player_boxscores/player_box_{s}.csv' for s in (2024, 2025)}, 'nfl': {f'stats_player_week_{s}.csv': NV + f'stats_player/stats_player_week_{s}.csv' for s in (2023, 2024)}}
def old_games(sp):
    """Finished seasons never change, so they are read once and kept as one small file. Only used for player-vs-team history."""
    p = CACHE / f'old_{sp}.csv.gz'
    if not p.exists():
        for n, u in OLD[sp].items():
            if not (CACHE / n).exists():
                q = _open(u, 180)
                if q is None: raise RuntimeError(f'{n} is not published')
                (CACHE / n).write_bytes(q.read())
        fr = [pd.read_csv(CACHE / n, low_memory=False) for n in OLD[sp]]
        if sp == 'nba': d = FT.nba(fr)[0]
        elif sp == 'nhl': d = FT.nhl(fr, dict(players={}, games={}))[0].assign(pid=lambda x: x.nid.astype(int).astype(str))
        else:
            g = table('nfl', 'games.csv').set_index('game_id'); w = pd.concat(fr); m = dict(py='passing_yards', cmp='completions', att='attempts', ptd='passing_tds', int='passing_interceptions', ry='rushing_yards', car='carries', cy='receiving_yards', rec='receptions'); d = pd.DataFrame({k: w[v].fillna(0) for k, v in m.items()}).assign(pid=w.player_id, opp=w.opponent_team, t=pd.to_datetime(w.game_id.map(g.gameday) + 'T18:00:00Z', utc=True)).dropna(subset=['t'])
        d[['pid','opp','t'] + sorted({c for v in FT.MARKETS[sp].values() for c in v[2]})].to_csv(p, index=False)
    d = pd.read_csv(p, dtype={'pid': str}); d['t'] = pd.to_datetime(d.t, utc=True)
    if sp == 'nhl': back = {str(v): k for k, v in nhl_ids()['players'].items()}; d['pid'] = d.pid.map(back).fillna('n' + d.pid)
    if sp == 'nfl': pl = table('nfl', 'players.csv').dropna(subset=['espn_id','gsis_id']); d['pid'] = d.pid.map(dict(zip(pl.gsis_id, pl.espn_id.astype(int).astype(str)))); d = d.dropna(subset=['pid'])
    return d
def _open(u, timeout=60):
    for i in range(4):
        try: return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'stricks-research/2.0'}), timeout=timeout)
        except urllib.error.HTTPError as e:
            if e.code in (400, 404): return None
            err = e
        except Exception as e: err = e
        time.sleep(1.5*(i+1))
    raise RuntimeError(f'{u}: {err}')
def file(sp, name, max_age_h=3):
    p = CACHE / name
    if not p.exists() or time.time() - p.stat().st_mtime > max_age_h*3600:
        r = _open(FILES[sp][name], 180)
        if r is None: raise RuntimeError(f'{name} is not published')
        tmp = p.with_suffix('.tmp'); tmp.write_bytes(r.read()); tmp.replace(p)
    fetched[name] = pd.Timestamp(p.stat().st_mtime, unit='s', tz='UTC').isoformat(timespec='seconds'); return p
def table(sp, name): return pd.read_csv(file(sp, name), low_memory=False)
def load_features(sp, upcoming=None):
    if sp == 'nba': return FT.nba([table('nba', f'player_box_{s}.csv') for s in (2026, 2027)], upcoming)
    if sp == 'nhl': d, F = FT.nhl([table('nhl', f'nhl_{s}.csv') for s in (2026, 2027)], nhl_ids(), upcoming); d, G = MU.add(d, 'nhl'); return d, F + G
    return FT.nfl([table('nfl', f'stats_player_week_{s}.csv') for s in (2025, 2026)], [table('nfl', f'snap_counts_{s}.csv') for s in (2025, 2026)], table('nfl', 'games.csv'), table('nfl', 'players.csv'), upcoming)
def nhl_ids():
    a = json.loads(NIDS.read_text()); p = L.ROOT / 'nhl_ids.json'
    if p.exists(): b = json.loads(p.read_text()); a = {k: {**a[k], **b[k]} for k in a}
    return a
ESPN = {'nhl': ('hockey/nhl', 'hockey/leagues/nhl'), 'nba': ('basketball/nba', 'basketball/leagues/nba'), 'nfl': ('football/nfl', 'football/leagues/nfl')}
def js(u):
    r = _open(u); return None if r is None else json.loads(r.read())
def pool(f, xs, n=6):
    with cf.ThreadPoolExecutor(n) as ex: return list(ex.map(f, xs))
def games(sp, now):
    site = ESPN[sp][0]; q = [''] + ['?dates=' + (now.tz_convert('America/New_York') + pd.Timedelta(days=i)).strftime('%Y%m%d') for i in range(0, 8 if sp == 'nfl' else 2)]; out = {}
    for j in pool(lambda x: js(f'https://site.api.espn.com/apis/site/v2/sports/{site}/scoreboard{x}'), q):
        for e in (j or {}).get('events', []):
            if e['season']['type'] == 1: continue
            c = e['competitions'][0]; o = next((x for x in c.get('odds') or [] if x), None) or {}; T = {}
            for x in c['competitors']: T[x['homeAway']] = dict(id=x['team']['id'], ab=x['team']['abbreviation'], name=x['team'].get('shortDisplayName') or x['team']['displayName'], logo=x['team'].get('logo'), color=x['team'].get('color'))
            ml = o.get('moneyline') or {}; L = lambda s: ((ml.get(s) or {}).get('close') or {}).get('odds')
            out[e['id']] = dict(id=e['id'], sport=sp, start=e['date'], state=e['status']['type']['state'], home=T['home'], away=T['away'], spread=o.get('details'), spreadHome=o.get('spread'), total=o.get('overUnder'), mlHome=L('home'), mlAway=L('away'), venue=(c.get('venue') or {}).get('fullName'), indoor=(c.get('venue') or {}).get('indoor'))
    return sorted(out.values(), key=lambda g: g['start'])
def props(sp, gid):
    base = f'https://sports.core.api.espn.com/v2/sports/{ESPN[sp][1]}/events/{gid}/competitions/{gid}/odds/100/propBets?limit=1000&page='; items, pg, pages = [], 1, 1
    while pg <= pages:
        j = js(base + str(pg))
        if not j: break
        items += j.get('items', []); pages = j.get('pageCount') or 1; pg += 1
    by = {}
    for i in items:
        t = int((i.get('type') or {}).get('id') or 0); a = (i.get('athlete') or {}).get('$ref', '')
        if t in FT.MARKETS[sp] and '/athletes/' in a: by.setdefault((a.split('/athletes/')[1].split('?')[0], t), []).append(i)
    val = lambda i, k: ((i.get(k) or {}).get('target') or {}).get('value'); am = lambda i, k='value': ((i.get('odds') or {}).get('american') or {}).get(k); out = []
    for (a, t), v in by.items():
        if len(v) != 2 or val(v[0], 'current') is None or val(v[0], 'current') != val(v[1], 'current'): continue   # feed lists Over, then Under
        o, u = v; out.append(dict(gid=gid, pid=a, ty=t, line=val(o, 'current'), over=am(o), under=am(u), open=val(o, 'open'), openOver=am(o, 'open'), openUnder=am(u, 'open'), changed=o.get('lastUpdated')))
    return out
def roster(sp, tid):
    j = js(f'https://site.api.espn.com/apis/site/v2/sports/{ESPN[sp][0]}/teams/{tid}/roster') or {}; out = {}
    for a in j.get('athletes', []):
        for x in a.get('items', [a]):
            i = (x.get('injuries') or [{}])[0]; out[x['id']] = dict(name=x['displayName'], pos=(x.get('position') or {}).get('abbreviation', ''), photo=(x.get('headshot') or {}).get('href'), injury=i.get('status'), injuryDate=i.get('date'))
    return out

import unicodedata, re
def short(n):
    n = re.sub(r"[^a-z ]", '', unicodedata.normalize('NFD', n).encode('ascii', 'ignore').decode().lower().replace('-', ' ')).split(); return n[0][0] + ' ' + ' '.join(n[1:]) if len(n) > 1 else ' '.join(n)
def resolve_nhl(games, people):
    """Links the line feed's hockey games and players to box-score ids, by date + teams and by name + team. Unsure matches are left out."""
    d = pd.concat([table('nhl', f'nhl_{s}.csv') for s in (2026, 2027)]); d['team'] = d.team_abbrev.replace(FT.NHL_AB); ids = nhl_ids(); reg = L.ROOT / 'nhl_games.json'; G = json.loads(reg.read_text()) if reg.exists() else {}
    for g in games: G[g['id']] = [pd.Timestamp(g['start']).tz_convert('America/New_York').strftime('%Y-%m-%d'), g['home']['ab'], g['away']['ab']]
    k = d[['game_id','game_date','team','home_away']].drop_duplicates(); H = {(a, b): int(c) for a, b, c in k[k.home_away == 'home'][['game_date','team','game_id']].itertuples(index=False)}; add = {i: H[(v[0], v[1])] for i, v in G.items() if i not in ids['games'] and (v[0], v[1]) in H}
    last = d.sort_values('game_date').groupby('player_id').tail(1); taken = set(ids['players'].values()); by, any_ = {}, {}
    for r in last.itertuples():
        if r.player_id not in taken: by.setdefault((short(r.player_name), r.team), []).append(int(r.player_id)); any_.setdefault(short(r.player_name), []).append(int(r.player_id))
    ab = {t['id']: t['ab'] for g in games for t in (g['home'], g['away'])}; P = {}
    for pid, w in people.items():
        if pid in ids['players'] or w['pos'] == 'G': continue
        m = by.get((short(w['name']), ab.get(w['team']))) or any_.get(short(w['name'])) or []
        if len(m) == 1: P[pid] = m[0]
    L.ROOT.mkdir(parents=True, exist_ok=True); reg.write_text(json.dumps(G)); f = L.ROOT / 'nhl_ids.json'; old = json.loads(f.read_text()) if f.exists() else dict(players={}, games={}); f.write_text(json.dumps(dict(players={**old['players'], **P}, games={**old['games'], **add})))
