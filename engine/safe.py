"""Safer lines: 'player to get at least X', set low enough that the whole slip is 60%+, not just each leg."""
import itertools, math, numpy as np
from . import features as FT, model as M
SIZE = {2: .76, 3: .84}                   # lowest estimated chance a leg may have in a slip this big (the whole slip must still reach SLIP)
SLIP = .60; BAND = .05                    # legs safer than this pay next to nothing, so they are skipped
_yd = [15, 25, 40, 50, 60, 70, 80, 90, 100, 110, 125, 150]
RUNGS = {'nba': {1: [5, 10, 15, 20, 25, 30, 35], 2: [2, 4, 6, 8, 10], 3: [2, 4, 6, 8, 10, 12], 4: [1, 2, 3, 4], 87: list(range(10, 60, 5)), 88: list(range(10, 60, 5)), 89: [5, 7, 10, 12, 15], 90: list(range(10, 65, 5))},
         'nhl': {42: [1, 2, 3, 4, 5]},
         'nfl': {8: list(range(125, 351, 25)), 12: _yd, 13: _yd, 14: [2, 3, 4, 5, 6, 7, 8], 20: _yd}}
def center(p, disp, yards, line, mu):
    """The average that makes his chance at the posted line equal our estimate, which already includes the market."""
    a, b = .05, max(4 * mu, 4 * line, 2.0)
    for _ in range(40):
        m = (a + b) / 2
        if M.chances(m, disp, yards, line)[0] < p: a = m
        else: b = m
    return (a + b) / 2
def ladder(sp, ty, p, disp, line, mu):
    """[(X, chance of at least X)] for the round numbers books and pick'em apps offer below the posted line."""
    if ty not in RUNGS[sp]: return []
    yd = FT.MARKETS[sp][ty][3]; c = center(p, disp, yd, line, mu); return [(x, M.chances(c, disp, yd, x - .5)[0]) for x in RUNGS[sp][ty] if x - .5 <= line]
def pick(rungs, size):
    """Highest number that still clears the bar, so the payout stays as good as it can. rungs: [dict(x, prob, l10, l20, vs, vsn)]"""
    ok = [r for r in rungs if SIZE[size] <= r['prob'] < SIZE[size] + BAND and r['l10'] >= .7 and r['l20'] >= .75 and not (r['vsn'] >= 3 and r['vs'] <= .5)]; return max(ok, key=lambda r: r['x']) if ok else None
def slips(cs, size, count=4, use=1):
    """cs: [dict(key, gid, pid, steady, rungs)]. Legs always come from different games. Best recent record goes first."""
    pool, seen = [], set()
    for c in cs:
        r = pick(c['rungs'], size) if c['steady'] else None
        if r: pool.append(dict(c, **r))
    pool.sort(key=lambda c: (-(c['l10'] + 2 * c['l20']), c['key'])); top = []
    for c in pool:
        if c['pid'] not in seen: seen.add(c['pid']); top.append(c)
    top = top[:18]; score = lambda x: sum(c['l10'] + 2 * c['l20'] for c in x); out, used = [], {}
    for x in sorted((x for x in itertools.combinations(top, size) if len({c['gid'] for c in x}) == size), key=lambda x: -score(x)):
        p = math.prod(c['prob'] for c in x)
        if p < SLIP or any(used.get(c['pid'], 0) >= use for c in x): continue
        for c in x: used[c['pid']] = used.get(c['pid'], 0) + 1
        out.append((p, x))
        if len(out) == count: break
    return out
