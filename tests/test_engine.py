import json, math, pathlib, sys, tempfile, unittest, warnings; warnings.filterwarnings('ignore'); sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
import numpy as np, pandas as pd
from scipy import stats
from engine import model as M, features as FT, ledger as L, sources as S, update as U, backtest as B
class Touchdowns(unittest.TestCase):
    def test_no_peeking(self):
        """Changing later games must not change any earlier number, and a game must not see its own touchdowns."""
        from engine import tds as T; J = json.loads(T.FILE.read_text())["base"]; wk, sn, g, pl = T.tables(); d = T.features(wk, sn, g, pl, J); cut = d.t.quantile(.8); late = set(d[d.t >= cut].game_id); w2 = [w.copy() for w in wk]
        for w in w2:
            k = w.game_id.isin(late)
            for c in ("rushing_tds", "receiving_tds", "carries"): w[c] = w[c].astype(float); w.loc[k, c] = w.loc[k, c].fillna(0) + 3
        e = T.features(w2, sn, g, pl, J); a, b = d[d.t <= cut][T.F].to_numpy(float), e[e.t <= cut][T.F].to_numpy(float); self.assertTrue(np.allclose(a, b, equal_nan=True)); self.assertFalse(np.allclose(d[d.t > cut][T.F].to_numpy(float), e[e.t > cut][T.F].to_numpy(float), equal_nan=True))
    def test_list_and_record(self):
        from engine import tds as T; b = json.load(open(B.OUT/"board.json"))["sports"]["nfl"]; r = b["tds"]; self.assertNotIn("tdError", b); self.assertGreater(len(r), 50); self.assertEqual([x["prob"] for x in r], sorted((x["prob"] for x in r), reverse=True)); self.assertTrue(all(0 < x["prob"] < 1 and x["dec"] > 1 and x["l10"]["h"] <= x["l10"]["n"] for x in r)); self.assertFalse([p for p in b["props"] if p["key"].endswith("td")])
        old = L.ROOT; L.ROOT = pathlib.Path(tempfile.mkdtemp())
        try:
            wk, _, g, pl = T.tables(); h = wk[-1][wk[-1].rushing_tds.fillna(0) > 0].iloc[-1]; m = g[g.game_id == h.game_id].iloc[0]; tb = U.nfl_tables(); pid = next(k for k, v in tb["ids"].items() if v == h.player_id); gid = str(int(m.espn)); at = pd.Timestamp(f"{m.gameday} {m.gametime}", tz="America/New_York"); x = dict(r[0], key=f"{gid}|{pid}|td", start=at.isoformat()); y = dict(x, key=f"{gid}|999|td")
            T.record([x, y], at - pd.Timedelta(days=1)); self.assertFalse(L.files("tds/")); T.record([x, y], at - pd.Timedelta(hours=1)); T.record([x], at - pd.Timedelta(minutes=30)); T.settle(at + pd.Timedelta(days=3), tb); got = {z["key"]: z["td"] for z in L.read("td_results.jsonl")}; self.assertGreaterEqual(got[x["key"]], 1); self.assertIsNone(got[y["key"]]); self.assertEqual(T.performance()["n"], 1)
        finally: L.ROOT = old
class Maths(unittest.TestCase):
    def test_odds(self):
        self.assertAlmostEqual(M.to_dec('-110'), 1.90909, 4); self.assertEqual(M.to_dec('+150'), 2.5); self.assertEqual(M.to_dec('EVEN'), 2); self.assertIsNone(M.to_dec(None)); self.assertAlmostEqual(M.no_vig('-110', '-110'), .5); self.assertIsNone(M.no_vig('+200', '+200'))
    def test_counts_match_scipy(self):
        for mu, d, line in ((6.2, 1.4, 5.5), (24, 3, 25.5), (1.1, 1.05, 0.5), (8, 2, 8)):
            v = mu*d; r, q = mu*mu/(v-mu), mu/v; o, p = M.chances(mu, (d, 0), 0, line); self.assertAlmostEqual(o, 1-stats.nbinom.cdf(math.floor(line), r, q), 8); self.assertAlmostEqual(p, stats.nbinom.pmf(line, r, q) if line == int(line) else 0, 8)
    def test_yards_match_scipy(self): self.assertAlmostEqual(M.chances(64, (.4, 15), 1, 55.5)[0], 1-stats.norm.cdf(55.5, 64, math.hypot(25.6, 15)), 8)
    def test_blend_neutral(self): self.assertAlmostEqual(float(M.blend([0, 1, 0], np.array([.57]), np.array([.9]))[0]), .57, 6)
class Leakage(unittest.TestCase):
    """Changing the future must not change any feature of the past, and a game's own result must not leak into its own features."""
    def check(self, sp, col):
        d, F = S.load_features(sp); cut = d.t.quantile(.8); before = d[d.t <= cut][F].to_numpy(float); real = S.table
        def poisoned(s, n):
            x = real(s, n)
            if n in ('player_box_2027.csv', 'nhl_2027.csv', 'stats_player_week_2026.csv'):
                if sp == 'nba': k = pd.to_datetime(x.game_date_time, utc=True) >= cut
                elif sp == 'nhl': k = pd.to_datetime(x.game_date + 'T23:00:00Z', utc=True) >= cut
                else: g = real('nfl', 'games.csv').set_index('game_id'); t = pd.to_datetime(g.gameday + ' ' + g.gametime.fillna('13:00')).dt.tz_localize('America/New_York').dt.tz_convert('UTC'); k = x.game_id.map(t) >= cut
                x[col] = x[col].astype(float); x.loc[k, col] = x.loc[k, col].fillna(0) * 7 + 50
            return x
        S.table = poisoned
        try: d2, _ = S.load_features(sp)
        finally: S.table = real
        self.assertEqual(len(d), len(d2)); self.assertTrue(np.allclose(before, d2[d2.t <= cut][F].to_numpy(float), equal_nan=True)); self.assertFalse(np.allclose(d[d.t > cut][F].to_numpy(float), d2[d2.t > cut][F].to_numpy(float), equal_nan=True))
    def test_nba(self): self.check('nba', 'points')
    def test_nfl(self): self.check('nfl', 'receiving_yards')
    def test_nhl(self): self.check('nhl', 'shots_on_goal')
class Record(unittest.TestCase):
    def setUp(self): self.old = L.ROOT; L.ROOT = pathlib.Path(tempfile.mkdtemp())
    def tearDown(self): L.ROOT = self.old
    def test_tampering_is_caught(self):
        L.append('picks.jsonl', [dict(a=1), dict(a=2)]); L.append('picks.jsonl', [dict(a=3)]); self.assertIsNone(L.verify('picks.jsonl')); p = L.ROOT/'picks.jsonl'; x = p.read_text().splitlines()
        p.write_text('\n'.join([x[0], x[2]]) + '\n'); self.assertIn('removed', L.verify('picks.jsonl')); p.write_text('\n'.join([x[0], x[1].replace('"a":2', '"a":9'), x[2]]) + '\n'); self.assertIn('changed', L.verify('picks.jsonl'))
    def test_settles_real_games(self):
        d, _ = S.load_features('nba'); r = d[(d['min'] > 25)].iloc[-1]; now = r.t + pd.Timedelta(days=1); q = d[d.gid == r.gid]; base = dict(ts='x', sport='nba', over='-110', under='-110', market=.5, proj=1, modelOver=.6, p=.6, model='t', start=r.t.isoformat(), name=r['name'], expMin=30)
        rows = [dict(base, key=f'{r.gid}|{r.pid}|1', line=r.pts-.5, side='Over'), dict(base, key=f'{r.gid}|{r.pid}|3', line=r.reb-.5, side='Under'), dict(base, key=f'{r.gid}|{r.pid}|2', line=float(r.ast), side='Over'), dict(base, key=f'{r.gid}|999|1', line=9.5, side='Over')]
        none = {'nfl': dict(games=set(), box={})}; L.append('evaluations/2026-01-01.jsonl', rows); L.append('picks.jsonl', [dict(x, ev=.05, units=1) for x in rows]); U.settle({'nba': dict(games={r.gid}, box={(a, b): dict(pts=c, reb=e, ast=f, min=m) for a, b, c, e, f, m in q[['gid','pid','pts','reb','ast','min']].itertuples(index=False)}), **none}, now, {})
        P = U.performance(); self.assertEqual([x['result'] for x in P['picks']], ['win','loss','push','void']); self.assertAlmostEqual(P['picks'][0]['pl'], .909, 3); self.assertEqual([x['pl'] for x in P['picks'][1:]], [-1, 0, 0]); self.assertEqual(P['graded'], 2); self.assertEqual(P['record'], 'intact')
        U.settle({'nba': dict(games={r.gid}, box={}), **none}, now, {}); self.assertEqual(len([1 for f in L.files('results/') for _ in L.read(f)]), 4)
class Published(unittest.TestCase):
    def setUp(self): self.b = json.load(open(B.OUT/'board.json')); self.P = [p for r in self.b['sports'].values() for p in r['props']]
    def test_every_rejection_has_a_reason(self): self.assertTrue(self.P); self.assertTrue(all(p['qualifies'] != bool(p['reasons']) for p in self.P))
    def test_qualifiers_meet_every_rule(self):
        for p in self.P:
            if p['qualifies']: self.assertTrue(p['priced'] and p['ev'] >= B.RULE)
            if p.get('ev') is not None: o = M.to_dec(p['over'] if p['side'] == 'Over' else p['under']); self.assertAlmostEqual(p['ev'], (p['prob']*o-1)*(1-p['push']), 2)
    def test_injured_never_qualify(self): self.assertFalse([p for p in self.P if p['qualifies'] and (self.b['sports'][p['sport']]['players'][p['pid']]['injury'] or 'Active') != 'Active'])
class Daily(unittest.TestCase):
    def setUp(self): self.b = json.load(open(B.OUT/'board.json')); self.P = {p['key']: p for r in self.b['sports'].values() for p in r['props']}
    def test_play_and_singles_follow_the_rules(self):
        d = self.b['daily']; self.assertTrue(d['play'] and d['singles'])
        for l in d['singles'] + [d['play']]:
            p = self.P[l['key']]; w = self.b['sports'][p['sport']]['players'][p['pid']]; self.assertTrue(p['strong'] and p['prob'] >= .6 and p['l10'] >= .6 and p['l20'] >= .6 and p['steady'] and not p['blocked']); self.assertIn(w['injury'] or 'Active', ('Active',)); self.assertNotEqual(p['sport'], 'nfl'); self.assertGreaterEqual(M.to_dec(l['price']), 1.4)
        self.assertEqual(d['play']['prob'], max(p['prob'] for p in self.P.values() if p.get('strong')))
    def test_whole_slip_is_60_percent(self):
        d = self.b['daily']; self.assertTrue(d['two'] and d['three'])
        for s in d['two'] + d['three']:
            self.assertGreaterEqual(s['prob'], .6); self.assertAlmostEqual(s['prob'], math.prod(l['prob'] for l in s['legs']), 2); self.assertEqual(len({l['key'].split('|')[0] for l in s['legs']}), len(s['legs']))
            for l in s['legs']:
                p = self.P[l['key']]; r = self.b['sports'][p['sport']]; self.assertTrue(p['steady'] and not p['blocked'] and l['line'] == l['x'] - .5 <= p['line']); cols = [self.b['logCols'][p['sport']].index(c) + 3 for c in FT.MARKETS[p['sport']][p['ty']][2]]; v = [sum(g[c] or 0 for c in cols) for g in r['players'][p['pid']]['log']][-20:]; self.assertAlmostEqual(l['l20'], sum(x >= l['x'] for x in v) / 20, 3)
    def test_every_sport_updated(self):
        for sp in ('nba','nfl','nhl'): self.assertTrue(self.b['sports'][sp]['props'], sp); self.assertFalse(self.b['sports'][sp].get('error'), sp)
    def test_prices_are_matched_and_graded(self):
        n = 0
        for p in self.P.values():
            for q in p.get('books', []):
                n += 1; self.assertAlmostEqual(q['ev'], q['prob'] * q['dec'] - 1, 2)
                if q['good']: self.assertTrue(q['ev'] >= .0499 and p['steady'] and not p['blocked'] and q['spread'] <= .08 and abs(q['prob'] - q['mid']) <= .1205)
        self.assertGreater(n, 300)
    def test_matchups(self):
        from engine import matchup as MU; D, W = {}, 0
        for p in self.P.values():
            if 'vs' not in p: continue
            for d_, _ in p['vs']['games']: self.assertLess(d_, self.b['generated'][:10])
            if p['vs']['n']: W += 1; self.assertAlmostEqual(p['vs']['rate'], MU.rate(p['vs']['games'], p['line'], p['side'])[0], 3)
            if p.get('strong'): self.assertFalse(p['vs']['n'] >= 3 and p['vs']['rate'] <= .4)
            if p.get('def'): self.assertTrue(1 <= p['def']['rank'] <= p['def']['of'] <= 32); D[(p['sport'], p['def']['who'])] = p['def']['of']
        self.assertGreater(W, 200); self.assertEqual(D[('nba', 'guards')], 30)
    def test_teammate_splits(self):
        seen = 0
        for sp, r in self.b['sports'].items():
            for w in r['players'].values():
                start = {'nba': '2026-10-01', 'nfl': '2026-08-15', 'nhl': '2026-09-15'}[sp]; c = {'nba': 'pts', 'nhl': 'sog', 'nfl': 'cy'}[sp]; i = 3 + self.b['logCols'][sp].index(c); log = [g[i] for g in w['log'] if g[0] >= start]
                for m in w['mates']:
                    self.assertIn(m['tonight'], ('out', 'maybe', None)); self.assertNotEqual(m['name'], w['name'])
                    if m['tonight'] is None or 'avg' not in m or len(log) != m['withN'] + m['withoutN'] or len(log) >= 40: continue
                    seen += 1; self.assertAlmostEqual(m['avg']['w'][c] * m['withN'] + m['avg']['wo'][c] * m['withoutN'], sum(log), 1)
        self.assertGreater(seen, 50)
    def test_hit_rates_match_the_game_log(self):
        n = 0
        for p in self.P.values():
            if 'l10' not in p: continue
            r = self.b['sports'][p['sport']]; cols = [self.b['logCols'][p['sport']].index(c) + 3 for c in FT.MARKETS[p['sport']][p['ty']][2]]; v = [sum(g[c] or 0 for c in cols) for g in r['players'][p['pid']]['log']][-10:]
            if len(v) == 10: self.assertAlmostEqual(p['l10'], sum((x > p['line']) == (p['side'] == 'Over') for x in v)/10, 3); n += 1
        self.assertGreater(n, 200)
class PlayRecord(unittest.TestCase):
    def test_play_of_the_day_is_graded(self):
        real = L.ROOT; L.ROOT = pathlib.Path(tempfile.mkdtemp())
        try:
            self.assertEqual(U.performance()['potd'], []); mk = lambda k, d, s: dict(key=k, day=d, side=s, line=1.5, name='A', label='3-Pointers', sport='nba', prob=.67, price='-200')
            L.append('potd.jsonl', [mk('1|a|4', '2026-12-29', 'Under'), mk('2|b|4', '2026-12-30', 'Under'), mk('3|c|4', '2026-12-31', 'Over'), mk('4|d|4', '2027-01-01', 'Over')])
            L.append('results/2026-12-29.jsonl', [dict(key='1|a|4', actual=1, minutes=30, closeLine=None, closeOver=None, closeUnder=None), dict(key='2|b|4', actual=3, minutes=30, closeLine=None, closeOver=None, closeUnder=None), dict(key='3|c|4', actual=None, minutes=None, closeLine=None, closeOver=None, closeUnder=None)])
            self.assertEqual([x['result'] for x in U.performance()['potd']], ['win', 'loss', 'void', 'pending'])
        finally: L.ROOT = real
class Games(unittest.TestCase):
    def test_todays_games_are_always_asked_for(self):
        """After midnight ESPN's default page still shows yesterday, so today must be requested by date."""
        real, seen = S.js, []; S.js = lambda u: seen.append(u) or {}
        try:
            for t in ('2026-12-29T07:36Z', '2026-12-29T17:00Z', '2026-12-30T03:00Z'):
                for sp in ('nba', 'nhl', 'nfl'): seen.clear(); S.games(sp, pd.Timestamp(t)); self.assertTrue(any('20261229' in u for u in seen), (sp, t)); self.assertTrue(any('20261230' in u for u in seen))
        finally: S.js = real
class Prices(unittest.TestCase):
    """Real Kalshi and Polymarket pages, saved Dec 29."""
    def test_fee_makes_it_cost_more(self):
        from engine import books as K; o, u = K.two_sided('Kalshi', .60, .64, 10, 10, .07, 14.5); self.assertAlmostEqual(1 / o['dec'], .64 + .07 * .64 * .36); self.assertAlmostEqual(1 / u['dec'], .40 + .07 * .4 * .6); self.assertAlmostEqual(o['mid'] + u['mid'], 1)
    def test_real_kalshi_page_matches_real_board(self):
        from engine import books as K; D = pathlib.Path(__file__).parent / 'prices'; b = json.load(open(D / 'board_nfl.json'))['sports']['nfl']; G = {g['id']: K.day(g['start']) for g in b['games']}; have = {(K.norm(b['players'][p['pid']]['name']), G[p['gid']], p['ty']) for p in b['props']}; k = {a for a, _ in K.parse_kalshi(json.load(open(D / 'kalshi_KXNFLRECYDS.json'))['m'], 13)}
        self.assertGreater(len(k), 15); self.assertFalse(k - have)
    def test_real_polymarket_page(self):
        from engine import books as K; D = pathlib.Path(__file__).parent / 'prices'; q = K.parse_poly(json.load(open(D / 'poly_nba.json')), K.POLY['nba'][1]); self.assertGreater(len(q), 1000); self.assertTrue(all(1 < x['dec'] for _, x in q)); self.assertEqual({k[1] for k, _ in q}, {'2026-12-29'})
    def test_odds_api_answer(self):
        from engine import books as K; e = dict(commence_time='2026-12-30T00:00:00Z', bookmakers=[dict(key='prizepicks', markets=[dict(key='player_points', outcomes=[dict(name='Over', description='Luka Dončić', price=1.87, point=29.5)]), dict(key='player_points_alternate', outcomes=[dict(name='Over', description='Luka Dončić', price=1.7, point=24.5)])]), dict(key='fanduel', markets=[dict(key='player_points', outcomes=[dict(name='Under', description='Luka Doncic', price=1.95, point=30.5)])])])
        q = K.parse_odds(e, 'nba'); self.assertEqual({k for k, _ in q}, {('luka doncic', '2026-12-29', 1)}); self.assertIsNone(q[0][1]['dec']); self.assertTrue(q[1][1]['alt']); self.assertEqual(q[2][1]['dec'], 1.95)
    def test_alerts_catch_changes(self):
        import tempfile; from engine import alerts as A, sources as S; b = json.load(open(B.OUT/'board.json')); res = b['sports']; now = pd.Timestamp(b['generated']); r = res['nba']; p = next(p for p in r['props'] if p.get('strong')); nm = r['players'][p['pid']]['name']; news = {}; real, cache = A.news, S.CACHE; T = pathlib.Path(tempfile.mkdtemp()); A.news = lambda sp: news if sp == 'nba' else {}; S.CACHE = T
        try:
            H = {q['key']: [dict(ts=b['generated'], line=q['line'], over='', under='')] for v in res.values() for q in v['props']}; d = dict(play=None); A.build(res, d, H, now, T); self.assertFalse([x for x in A.build(res, d, H, now, T)])
            news[p['pid']] = dict(name=nm, team='x', status='Out', part='left ankle', back='2027-01-11', date=b['generated']); H[p['key']][0]['line'] = p['line'] + 3; got = A.build(res, d, H, now, T); self.assertEqual({x['kind'] for x in got}, {'injury', 'move'}); self.assertIn('Left ankle, expected back around Jan 11', next(x for x in got if x['kind'] == 'injury')['text']); H[p['key']][0]['line'] = p['line']; self.assertFalse(A.build(res, d, H, now, T))
        finally: A.news, S.CACHE = real, cache
if __name__ == '__main__': unittest.main()
