"""Play of the Day and best singles. One rule set, used by both the live app and the test on past games. Slips are in safe.py."""
FLOOR = .60; WORST_PRICE = 1.40          # every pick 60%+ estimated, and no price worse than -250
CLEARED = {'nba', 'nhl'}                 # sports whose strong props really hit 60%+ in testing. NFL reached about 59%, so it is shown but not picked
def playable(c):
    """Props people really play: no 'under 0.5 assists', steals or blocks."""
    t, l = c['ty'], c['line']
    if c['sport'] == 'nba': return (t in (1, 3, 87, 88, 89, 90) and l >= 4.5) or (t == 2 and l >= 2.5) or (t == 4 and l >= 1.5)
    if c['sport'] == 'nhl': return (t == 42 and l >= 1.5) or (t == 1 and c['side'] == 'Over')
    return t not in (10, 15)
def bad_history(c):
    """He has hit this side 40% of the time or less against this team, over 3+ games. In testing those legs hit about 2 points less often, so they are left out."""
    return c.get('vsn', 0) >= 3 and c['vs'] <= .4
def strong(c):
    """c: sport, ty, line, side, prob, l10, l20, steady, model, market, dec (decimal price or None). Returns True when every check passes."""
    if bad_history(c) or not playable(c) or not c['steady'] or c['prob'] < FLOOR or c['l10'] < FLOOR or c['l20'] < FLOOR: return False
    return c['sport'] in CLEARED and c['model'] >= .55 and c['market'] >= .55 and c['dec'] is not None and c['dec'] >= WORST_PRICE
def order(cs): return sorted(cs, key=lambda c: (-c['prob'], -c['l20'], c['key']))
def best(cs):
    s = order([c for c in cs if strong(c)]); return s[0] if s else None
def singles(cs, count=3):
    out, seen = [], set()
    for c in order([c for c in cs if strong(c)]):
        if c['pid'] not in seen: seen.add(c['pid']); out.append(c)
    return out[:count]
def nfl_look(cs):
    q = [c for c in cs if c['sport'] == 'nfl' and not bad_history(c) and playable(c) and c['steady'] and c['prob'] >= .53 and c['l10'] >= .7 and c['l20'] >= .6]; s = order(q); return s[0] if s else None
