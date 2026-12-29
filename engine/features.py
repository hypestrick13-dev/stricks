"""Turns raw box scores into features. Every feature uses only games played BEFORE the one being rated (shift())."""
import numpy as np, pandas as pd
MIN_GAMES = {'nba': 10, 'nfl': 5, 'nhl': 10}
# market id (ESPN) -> label, short, box-score columns, 'y' = yards (normal curve) else count (negative binomial)
MARKETS = {
 'nba': {1:('Points','PTS',['pts'],0),3:('Rebounds','REB',['reb'],0),2:('Assists','AST',['ast'],0),4:('3-Pointers','3PM',['tpm'],0),90:('Pts+Reb+Ast','PRA',['pts','reb','ast'],0),
         88:('Pts+Reb','P+R',['pts','reb'],0),87:('Pts+Ast','P+A',['pts','ast'],0),89:('Reb+Ast','R+A',['ast','reb'],0),5:('Steals','STL',['stl'],0),6:('Blocks','BLK',['blk'],0)},
 'nfl': {8:('Pass Yards','PASS YD',['py'],1),9:('Completions','CMP',['cmp'],0),16:('Pass Attempts','ATT',['att'],0),10:('Pass TDs','PASS TD',['ptd'],0),15:('Interceptions','INT',['int'],0),
         12:('Rush Yards','RUSH YD',['ry'],1),11:('Carries','CAR',['car'],0),13:('Rec Yards','REC YD',['cy'],1),14:('Receptions','REC',['rec'],0),20:('Rush+Rec Yards','R+R YD',['ry','cy'],1),18:('Pass+Rush Yards','P+R YD',['py','ry'],1)},
 'nhl': {42:('Shots on Goal','SOG',['sog'],0),1:('Points','PTS',['pts'],0),2:('Assists','AST',['ast'],0)}}
NEED = {8:'att_8',9:'att_8',10:'att_8',15:'att_8',16:'att_8',18:'att_8',11:'car_8',12:'car_8',13:'tgt_8',14:'tgt_8',20:'car_8'}  # NFL role each market trains on
SEASON = {'nba': pd.Timestamp('2026-10-01', tz='UTC'), 'nfl': pd.Timestamp('2026-08-15', tz='UTC'), 'nhl': pd.Timestamp('2026-09-15', tz='UTC')}
def prior(g, hl): return g.transform(lambda s: s.shift().ewm(halflife=hl, min_periods=1).mean())

def nba(frames, upcoming=None):
    d = pd.concat(frames, ignore_index=True)
    d = d[(d.minutes > 0) & d.season_type.isin([2, 3])].copy()
    d['t'] = pd.to_datetime(d.game_date_time, utc=True)
    d = d.rename(columns=dict(points='pts', rebounds='reb', assists='ast', three_point_field_goals_made='tpm', steals='stl', blocks='blk', minutes='min', field_goals_attempted='fga', free_throws_attempted='fta', turnovers='tov', three_point_field_goals_attempted='tpa', offensive_rebounds='orb', athlete_display_name='name', athlete_position_abbreviation='pos', team_abbreviation='team', opponent_team_abbreviation='opp'))
    d['pid'], d['gid'] = d.athlete_id.astype(int).astype(str), d.game_id.astype(int).astype(str)
    d['home'], d['st'] = (d.home_away == 'home') * 1.0, d.starter.fillna(False).astype(float)
    box = ['pts','reb','ast','tpm','stl','blk']; keep = ['gid','pid','name','pos','team','opp','t','home','st','min','fga','fta','tov','tpa','orb'] + box
    d = d[keep]; d['live'] = False
    if upcoming is not None and len(upcoming): u = upcoming.copy(); u['live'] = True; d = pd.concat([d, u], ignore_index=True)
    d = d.sort_values(['t', 'gid', 'pid'], kind='stable').reset_index(drop=True)
    tm = d.groupby(['gid','team','opp','t'], sort=False).agg({**{c: 'sum' for c in box + ['fga','fta','tov','orb']}, 'live': 'max'}).reset_index()
    tm['poss'] = tm.fga + .44*tm.fta + tm.tov - tm.orb; cols = box + ['poss']; tm.loc[tm.live, cols] = np.nan
    ref = tm[tm.t < SEASON['nba']]; lg = ref[cols].mean()  # league averages come from last season only
    for s in cols: tm['al_'+s] = prior(tm.groupby('opp')[s], 15) / lg[s]
    tm['pace'] = prior(tm.groupby('team').poss, 15) / lg.poss
    d = d.merge(tm[['gid','team','pace'] + ['al_'+s for s in cols]], on=['gid','team'], how='left')
    d['use'] = d.fga + .44*d.fta + d.tov; g = d.groupby('pid', sort=False)
    d['n'] = g.cumcount(); d['rest'] = g.t.diff().dt.total_seconds().div(86400).clip(0, 10).fillna(5); d['b2b'] = (d.rest < 1.6) * 1.0
    d['min5'], d['min15'], d['min2'], d['st5'] = prior(g['min'], 3), prior(g['min'], 12), prior(g['min'], 1), prior(g['st'], 3)
    d['minsd'] = g['min'].transform(lambda s: s.shift().rolling(12, min_periods=3).std())
    F = ['min5','min15','min2','minsd','st5','rest','b2b','home','pace','al_poss'] + ['al_'+s for s in box]; den = prior(g['min'], 20).clip(lower=3); played = d[d.t < SEASON['nba']]
    for s in box + ['use','fga','tpa']:
        w = d.n / (d.n + 8); d['r_'+s] = w * prior(g[s], 20) / den + (1 - w) * played[s].sum() / played['min'].sum(); d['f_'+s] = prior(g[s], 5); F += ['r_'+s, 'f_'+s]
    return d, F

def nfl(stats, snaps, games, players, upcoming=None):
    d = pd.concat(stats, ignore_index=True); d = d[d.position.isin(['QB','RB','WR','TE','FB'])]
    g = games[games.season >= d.season.min()].copy()
    g['t'] = pd.to_datetime(g.gameday + ' ' + g.gametime.fillna('13:00')).dt.tz_localize('America/New_York').dt.tz_convert('UTC')
    a = g.assign(team=g.home_team, opp=g.away_team, home=1., sp=g.spread_line, rest=g.home_rest); b = g.assign(team=g.away_team, opp=g.home_team, home=0., sp=-g.spread_line, rest=g.away_rest)
    gg = pd.concat([a, b])[['game_id','team','opp','home','sp','rest','total_line','t','wind','espn']]
    pl = players[['gsis_id','pfr_id','espn_id']]; st = dict(py='passing_yards', cmp='completions', att='attempts', ptd='passing_tds', int='passing_interceptions', ry='rushing_yards', car='carries', cy='receiving_yards', rec='receptions', tgt='targets', ay='receiving_air_yards')
    for k, v in st.items(): d[k] = d[v].fillna(0).astype(float)
    d['ts'], d['ays'] = d.target_share.fillna(0), d.air_yards_share.fillna(0)
    d = d.rename(columns=dict(player_id='gsis_id', player_display_name='name', position='pos'))[['game_id','gsis_id','name','pos','team','ts','ays'] + list(st)]
    sn = pd.concat(snaps).merge(pl.dropna(subset=['pfr_id']), left_on='pfr_player_id', right_on='pfr_id')[['game_id','gsis_id','offense_pct']].rename(columns={'offense_pct': 'snap'}).drop_duplicates(['game_id','gsis_id'])
    d = d.merge(sn, on=['game_id','gsis_id'], how='left'); d['live'] = False
    if upcoming is not None and len(upcoming): u = upcoming.copy(); u['live'] = True; d = pd.concat([d, u], ignore_index=True)
    d = d.merge(gg, on=['game_id','team'], how='inner').merge(pl[['gsis_id','espn_id']].dropna().drop_duplicates('gsis_id'), on='gsis_id', how='left')
    d['pid'], d['gid'] = d.espn_id.fillna(0).astype(int).astype(str), d.espn.fillna(0).astype(int).astype(str)
    d['wind'], d['itt'] = d.wind.fillna(0), d.total_line/2 + d.sp/2
    d = d.sort_values(['t','gid','gsis_id'], kind='stable').reset_index(drop=True)
    tm = d.groupby(['game_id','team','opp','t'], sort=False).agg({**{c: 'sum' for c in st}, 'live': 'max'}).reset_index(); tm['plays'] = tm.att + tm.car; cs = list(st) + ['plays']; tm[cs] = tm[cs].astype(float); tm.loc[tm.live, cs] = np.nan
    ref = tm[tm.t < SEASON['nfl']]
    for s in ('py','cmp','att','ptd','int','ry','car','cy','rec'): tm['al_'+s] = prior(tm.groupby('opp')[s], 6) / ref[s].mean()
    for s in ('att','car','plays'): tm['tm_'+s] = prior(tm.groupby('team')[s], 6)
    d = d.merge(tm[['game_id','team'] + [c for c in tm if c[:3] in ('al_','tm_')]], on=['game_id','team']); gp = d.groupby('gsis_id', sort=False); d['n'] = gp.cumcount()
    F = ['home','sp','itt','total_line','rest','wind','tm_att','tm_car','tm_plays'] + ['al_'+s for s in ('py','cmp','att','ptd','int','ry','car','cy','rec')]
    for s in list(st) + ['ts','ays','snap']:
        for hl in (2, 8): d[f'{s}_{hl}'] = prior(gp[s], hl); F.append(f'{s}_{hl}')
    d['yptgt'] = (prior(gp.cy, 10) + 14) / (prior(gp.tgt, 10) + 2); d['ypc'] = (prior(gp.ry, 10) + 12.6) / (prior(gp.car, 10) + 3); F += ['yptgt','ypc','n']
    for p in ('QB','RB','WR','TE'): d['p_'+p] = (d.pos == p) * 1.; F.append('p_'+p)
    return d, F

NHL_AB = {'LAK': 'LA', 'NJD': 'NJ', 'SJS': 'SJ', 'TBL': 'TB', 'UTA': 'UTAH'}   # box-score team codes -> the codes the line feed uses
def nhl(frames, ids, upcoming=None):
    """ids: {'players': espn -> nhl id, 'games': espn -> nhl id}. Ice time drives the shot and point rates."""
    d = pd.concat(frames, ignore_index=True); d = d[(d.position != 'G') & d.game_id.astype(str).str[4:6].isin(['02', '03'])].copy()
    mm = d.toi.fillna('0:00').str.split(':', expand=True).astype(float); d['toi'] = mm[0] + mm[1]/60; d = d[d.toi > 0]
    pl, gm = {v: k for k, v in ids['players'].items()}, {v: k for k, v in ids['games'].items()}
    d['pid'] = d.player_id.map(pl).fillna('n' + d.player_id.astype(str)); d['nid'] = d.player_id; d['gid'] = d.game_id.map(gm).fillna('n' + d.game_id.astype(str)); d['team'] = d.team_abbrev.replace(NHL_AB)
    d['t'] = pd.to_datetime(d.game_date + 'T23:00:00Z', utc=True); d['home'] = (d.home_away == 'home') * 1.0
    tt = d[['gid','team']].drop_duplicates(); o = tt.merge(tt, on='gid'); o = o[o.team_x != o.team_y].rename(columns=dict(team_x='team', team_y='opp')); d = d.merge(o, on=['gid','team'])
    d = d.rename(columns=dict(player_name='name', position='pos', goals='g', assists='ast', points='pts', shots_on_goal='sog', power_play_goals='ppg', blocked_shots='bs')); box = ['sog','pts','ast','g']; d = d[['gid','pid','nid','name','pos','team','opp','t','home','toi','shifts','ppg'] + box]; d['live'] = False
    if upcoming is not None and len(upcoming): u = upcoming.copy(); u['live'] = True; d = pd.concat([d, u], ignore_index=True)
    d = d.sort_values(['t','gid','pid'], kind='stable').reset_index(drop=True); d['D'] = d.pos.isin(['D']) * 1.0
    tm = d.groupby(['gid','team','opp','t'], sort=False).agg({**{c: 'sum' for c in box}, 'live': 'max'}).reset_index(); tm[box] = tm[box].astype(float); tm.loc[tm.live, box] = np.nan; ref = tm[tm.t < SEASON['nhl']]
    for s in box: tm['al_'+s] = prior(tm.groupby('opp')[s], 15) / ref[s].mean(); tm['tm_'+s] = prior(tm.groupby('team')[s], 15) / ref[s].mean()
    d = d.merge(tm[['gid','team'] + [c for c in tm if c[:3] in ('al_','tm_')]], on=['gid','team'], how='left'); g = d.groupby('pid', sort=False)
    d['n'] = g.cumcount(); d['rest'] = g.t.diff().dt.total_seconds().div(86400).clip(0, 10).fillna(5); d['b2b'] = (d.rest < 1.6) * 1.0
    d['toi3'], d['toi12'], d['toi1'] = prior(g.toi, 3), prior(g.toi, 12), prior(g.toi, 1); d['toisd'] = g.toi.transform(lambda s: s.shift().rolling(12, min_periods=3).std())
    F = ['toi3','toi12','toi1','toisd','rest','b2b','home','D'] + ['al_'+s for s in box] + ['tm_'+s for s in box]; den = prior(g.toi, 25).clip(lower=5); old = d[d.t < SEASON['nhl']]
    for s in box + ['ppg']:
        w = d.n / (d.n + 15); d['r_'+s] = w * prior(g[s], 25) / den + (1 - w) * old[s].sum() / old.toi.sum(); d['f_'+s] = prior(g[s], 6); d['l_'+s] = prior(g[s], 30); F += ['r_'+s, 'f_'+s, 'l_'+s]
    return d, F
