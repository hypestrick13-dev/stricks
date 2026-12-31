"""Runs the live engine against a saved copy of the real feed, so tests don't depend on today's games."""
import io, json, pathlib, pandas as pd
from engine import sources as S
FEED = json.load(open(pathlib.Path(__file__).parent / 'feed.json')); NOW = pd.Timestamp(FEED['now'], unit='ms', tz='UTC')
INJ = {'injuries': []}
def made_up(u):
    """Invented Kalshi prices around each posted line, only so the tests have something to match. Never shipped to the app."""
    from engine import books as B, features as FT, safe as SF
    if 'series_ticker=KXNFLTD&' in u:
        J = json.load(open(pathlib.Path(__file__).parent / 'prices/seed.json')); who = sorted({(n, d) for k, v in J.items() if k.startswith('nfl|') for n, d, _ in v})
        return dict(cursor='', markets=[dict(event_ticker=f"KXNFLTD-{pd.Timestamp(d).strftime('%y%b%d').upper()}AAABBB", floor_strike=x - .5, strike_type='greater', status='active', yes_sub_title=f'{n}: {x}+', yes_bid_dollars=f'{.4 / x - .02:.2f}', yes_ask_dollars=f'{.4 / x + .02:.2f}', yes_bid_size_fp='200', yes_ask_size_fp='200') for n, d in who for x in (1, 2)])
    s = u.split('series_ticker=')[1].split('&')[0]; ty = next(((sp, t) for sp, m in B.KALSHI.items() for t, x in m.items() if x == s), None); b = json.load(open(pathlib.Path(__file__).parent / 'prices/seed.json')); out = []
    for name, day, line in b.get(f'{ty[0]}|{ty[1]}', []):
        d = pd.Timestamp(day).strftime('%y%b%d').upper()
        for k, x in enumerate(SF.RUNGS[ty[0]].get(ty[1], [])):
            mid = min(.95, max(.05, .5 + (line - x + .5) / max(line, 2) * .75)); out.append(dict(event_ticker=f'{s}-{d}AAABBB', floor_strike=x - .5, strike_type='greater', status='active', yes_sub_title=f'{name}: {x}+', yes_bid_dollars=f'{mid-.02:.2f}', yes_ask_dollars=f'{mid+.02:.2f}', yes_bid_size_fp='200', yes_ask_size_fp='200'))
    return dict(cursor='', markets=out)
def install():
    real = S._open
    def fake(u, timeout=60):
        if 'kalshi.com' in u: return io.BytesIO(json.dumps(made_up(u)).encode())
        if 'polymarket.com' in u: return io.BytesIO(b'[]')
        if u.endswith('/injuries'): return io.BytesIO(json.dumps(INJ).encode())
        if 'espn.com' not in u: return real(u, timeout)
        j = FEED['F'].get(u); return None if j is None or '__s' in j else io.BytesIO(json.dumps(j).encode())
    S._open = fake
class Clock(pd.Timestamp):
    pass
