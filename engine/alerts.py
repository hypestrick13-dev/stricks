"""What changed since the last check: injuries, first lines, line moves, lines taken down, good prices, and trouble with our own picks."""
import json, re, pandas as pd
from . import books as B, features as FT, ledger as L, model as M, sources as S
KEEP = 48; SITE = {'nba': 'basketball/nba', 'nfl': 'football/nfl', 'nhl': 'hockey/nhl'}
def news(sp):
    """ESPN's injury list: status, body part and expected return, by player id."""
    out = {}
    for t in (S.js(f'https://site.api.espn.com/apis/site/v2/sports/{SITE[sp]}/injuries') or {}).get('injuries', []):
        for i in t.get('injuries', []):
            u = ' '.join(l.get('href', '') for l in (i.get('athlete') or {}).get('links', [])); g = re.search(r'/id/(\d+)', u); d = i.get('details') or {}
            if not g: continue
            part = ' '.join(x for x in ((d.get('side') or '').lower() if d.get('side') not in (None, 'Not Specified') else '', (d.get('type') or '').lower(), (d.get('detail') or '').lower() if d.get('detail') not in (None, 'Not Specified') else '') if x)
            out[g[1]] = dict(name=i['athlete'].get('displayName'), team=t.get('displayName'), status=i.get('status') or 'Active', part=part, back=d.get('returnDate') if (i.get('status') or 'Active') != 'Active' else None, date=i.get('date'))
    return out
def big(sp, ty, a, b): return abs(a - b) >= (5 if sp == 'nfl' and FT.MARKETS[sp][ty][3] else 1.5 if sp == 'nba' and ty in (1, 87, 88, 90) else 1)
def helped(r, pid):
    """Teammates who have done more without him this season (NBA, 3+ games each way)."""
    out = []
    for q, w in r['players'].items():
        for m in w.get('mates') or []:
            if m['pid'] == pid and m.get('avg'):
                d = {k: m['avg']['wo'][k] - m['avg']['w'][k] for k in ('pts', 'reb', 'ast')}; k = max(d, key=d.get)
                if d[k] >= (2.5 if k == 'pts' else 1.2): out.append((d[k], f"{w['name']} +{d[k]:.1f} {dict(pts='points', reb='rebounds', ast='assists')[k]}", m['withoutN']))
    return [t for _, t, _ in sorted(out, reverse=True)[:3]]
def build(res, daily, hist, now, out):
    st = S.CACHE / 'alerts_state.json'; old = json.loads(st.read_text()) if st.exists() else None; o = old or dict(inj={}, good=[], games=[], strong=[], play=None); ts = now.isoformat(timespec='seconds'); new = []; f = out / 'alerts.json'
    add = lambda kind, sp, title, text, key=None, id=None: new.append(dict(id=id or f'{kind}|{title}|{ts}', ts=ts, kind=kind, sport=sp, title=title, text=text, key=key))
    inj = dict(o['inj']); games, strong, good, errs = set(o['games']), set(o['strong']), set(o['good']), []; known = {k.split('|')[1] for k in hist}
    for sp, r in res.items():
        by = {}; G = {g['id']: g for g in r['games']}; gm = lambda g: f"{G[g]['away']['ab']} @ {G[g]['home']['ab']}"
        for p in r['props']: by.setdefault(p['pid'], []).append(p)
        try: N = news(sp)
        except Exception as e: N = {}; errs.append(sp)
        care = set(by) | known | {m['pid'] for w in r['players'].values() for m in w.get('mates') or []}
        for pid, i in N.items():
            was = inj.get(pid); inj[pid] = i['status']
            fresh = i['date'] and pd.Timestamp(i['date']) > now - pd.Timedelta(hours=12)
            if pid not in care or was == i['status'] or (was is None and (i['status'] == 'Active' or not fresh)): continue
            if i['status'] == 'Active': add('injury', sp, f"{i['name']} is off the injury report", f"He was listed as {was}.", by[pid][0]['key'] if pid in by else None); continue
            t = ', '.join(x for x in (i['part'], f"expected back around {pd.Timestamp(i['back']):%b} {pd.Timestamp(i['back']).day}" if i['back'] and pd.Timestamp(i['back'], tz='UTC') > now else '') if x); up = helped(r, pid) if sp == 'nba' and i['status'] in ('Out', 'Doubtful') else []
            add('injury', sp, f"{i['name']}: {i['status']}", ' '.join(x for x in ((t[:1].upper() + t[1:] + '.') if t else '', f"Was {was}." if was and was != 'Active' else '', f"Without him this season: {', '.join(up)}." if up else '') if x) or i['team'], by[pid][0]['key'] if pid in by else None)
        cnt = {}
        for p in r['props']:
            h = hist.get(p['key'], []); p['first'] = h[0]['ts'] if h else ts; cnt[p['gid']] = cnt.get(p['gid'], 0) + 1
            if h and h[-1]['line'] is not None and big(sp, p['ty'], h[-1]['line'], p['line']):
                add('move', sp, f"{r['players'][p['pid']]['name'] if p['pid'] in r['players'] else 'A line'} {FT.MARKETS[sp][p['ty']][0]}: {h[-1]['line']} to {p['line']}", 'DraftKings moved it since the last check. ' + ('He is on the injury report.' if any('Listed as' in w for w in p['blocked']) else 'A fast move often means news.'), p['key'])
            if p.get('strong') and p['key'] not in strong and p['pid'] in r['players']: strong.add(p['key']); add('early', sp, f"{r['players'][p['pid']]['name']} {p['side']} {p['line']} {FT.MARKETS[sp][p['ty']][0]}", f"Just passed every check at {p['prob']:.0%}. {gm(p['gid'])}.", p['key'])
        for g, n in cnt.items():
            if g not in games and n >= 5: games.add(g); add('early', sp, f'First lines are up: {gm(g)}', f"{n} props posted on DraftKings.")
        gone = {}
        for k, h in hist.items():
            g, pid, _ = k.split('|')
            if g in G and G[g]['state'] == 'pre' and pd.Timestamp(G[g]['start']) > now and pid not in by and h[-1]['line'] is not None: gone.setdefault((g, pid), []).append(k)
        for (g, pid), ks in gone.items():
            w = N.get(pid, {}); nm = w.get('name')
            if len(ks) >= 2 and nm: add('injury', sp, f'{nm}: lines taken down', f"DraftKings pulled all {len(ks)} of his props for {gm(g)}. That usually means he may not play.")
    for p, q in B.best(res)[:8]:
        k = f"{p['key']}|{q['b']}|{q['side']}|{q['line']}"
        if k not in good: good.add(k); add('price', p['sport'], f"{res[p['sport']]['players'][p['pid']]['name']} {q['side']} {q['line']} {FT.MARKETS[p['sport']][p['ty']][0]}", f"{q['b']} pays {q['dec']:.2f}x. Stricks gives it {q['prob']:.0%}, and it only needs {1/q['dec']:.0%}.", p['key'])
    a = (daily.get('play') or {}).get('alert')
    if a and a != o['play']: add('pick', daily['play']['sport'], 'Check the Play of the Day', a, daily['play']['key'])
    if old is None: new = [x for x in new if x['kind'] == 'injury' or x['title'].startswith('First')]      # first run: don't call everything new
    moves = [x for x in new if x['kind'] == 'move']; early = [x for x in new if x['kind'] == 'early' and not x['title'].startswith('First')]; new = [x for x in new if x not in moves[12:] and x not in early[12:]]
    prev = json.loads(f.read_text(encoding='utf-8'))['items'] if f.exists() else []; cut = (now - pd.Timedelta(hours=KEEP)).isoformat()
    f.write_text(json.dumps(dict(checked=ts, missing=errs, items=(new + [x for x in prev if x['ts'] > cut])[:200]), ensure_ascii=False), encoding='utf-8')
    st.write_text(json.dumps(dict(inj=inj, good=sorted(good)[-3000:], games=sorted(games)[-400:], strong=sorted(strong)[-3000:], play=a))); return new
