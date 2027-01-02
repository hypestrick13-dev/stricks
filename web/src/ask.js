import { findLoose, findStat, norm } from './read.js'; import { price, hits, mean } from './math.js';
const pc = x => Math.round(x * 100) + '%', f = x => x == null ? 'n/a' : (Math.round(x * 10) / 10).toString();
export const STARTERS = ['What are the strongest props today?', 'Why did the line move for ', 'Is the over or under better for ', 'How does he do without his teammate: ', 'What is the matchup history for ', 'Which app has the better line for '];
export function answer(q, { board, all, vals, label }) {
  const roster = Object.entries(board.sports).flatMap(([sport, r]) => Object.entries(r.players).map(([pid, p]) => ({ pid, sport, name: p.name }))), who = findLoose(q, roster), src = ['Lines: DraftKings, through ESPN', 'Stats: sportsdataverse and nflverse box scores'], out = [];
  if (!who.length) {
    if (/strong|best|today|top|opportun|value|edge/i.test(q)) {
      const g = all.filter(p => p.strong).sort((a, b) => b.prob - a.prob).slice(0, 5), d = board.daily.play;
      return { lines: [d ? `Play of the Day: ${d.name} ${d.side} ${d.line} ${d.label}, ${pc(d.prob)} estimated.` : 'No Play of the Day yet.', g.length ? 'Strongest props that pass the injury, playing time and hit rate checks:' : 'No props pass every check right now.', ...g.map(p => `${p.player.name} ${p.side} ${p.line} ${label(p)}: ${pc(p.prob)}`)], props: g.map(p => p.key), src };
    }
    return { lines: ["I couldn't match a player on today's board in that question. I only answer from today's verified data, so I won't guess.", 'Try a full name, like the ones on the Today page.'], src: [] };
  }
  if (who.length > 1 && who[0].score === who[1].score) return { lines: ['Which one do you mean? ' + who.slice(0, 4).map(w => w.name).join(', ')], src: [] };
  const w = who[0], pl = board.sports[w.sport].players[w.pid], mine = all.filter(p => p.pid === w.pid), ty = findStat(q, w.sport), p = mine.find(x => +x.ty === ty) || mine.find(x => +x.ty === (w.sport === 'nba' ? 1 : 13)) || mine[0];
  if (!p) return { lines: [`${w.name} has no lines on the board right now.`], src }; if (ty && +p.ty !== ty) out.push(`There's no line for that stat right now, so this is his ${label(p)}.`);
  q = norm(q).replace(norm(w.name), ' ').replace(new RegExp('\\b' + norm(w.name).split(' ').pop() + '\\b'), ' '); const v = vals(p), L = `${p.line} ${label(p)}`;
  if (pl.injury && !/active/i.test(pl.injury)) out.push(`First: he's listed as ${pl.injury}. That outweighs everything below.`);
  if (/without|teammate|when .* (out|sits)/i.test(q)) {
    const m = (pl.mates || []).filter(x => x.avg); if (!m.length) out.push(`${w.name} hasn't played enough games without his regular teammates this season, so there's nothing reliable to compare.`);
    const S = { nba: { pts: 'points', reb: 'rebounds', ast: 'assists', min: 'minutes' }, nhl: { sog: 'shots', pts: 'points', ast: 'assists', toi: 'minutes' }, nfl: { py: 'passing yards', ry: 'rushing yards', cy: 'receiving yards', rec: 'catches' } }[w.sport], say = a => Object.entries(S).filter(([k]) => a[k] >= .05).map(([k, t]) => `${f(a[k])} ${t}`).join(', ') || 'nothing';
    m.forEach(x => out.push(`Without ${x.name} (${x.withoutN} game${x.withoutN === 1 ? '' : 's'}): ${say(x.avg.wo)}. With him (${x.withN}): ${say(x.avg.w)}.${x.withoutN < 10 ? ' That is a small sample.' : ''}`));
  } else if (/move|increase|went up|change|drop|bump|why.*line/i.test(q) && !/role/i.test(q)) {
    out.push(p.open == null ? `I don't have an opening line for ${L}.` : p.open === p.line ? `His ${label(p)} line hasn't moved from ${p.open}.${p.priced && p.openOver !== p.over ? ` The over price went from ${p.openOver} to ${p.over}.` : ''}` : `His ${label(p)} line opened at ${p.open} and is now ${p.line}.`);
    out.push("The feed shows that a line moved, not why, so I can't confirm a cause."); const n = (pl.mates || []).filter(x => x.status && !/active/i.test(x.status)); if (n.length) out.push(`Possibly related: ${n.map(x => `${x.name} is listed as ${x.status}`).join('; ')}.`);
  } else if (/defen|matchup|guard|against|history| vs /i.test(q)) {
    const d = p.def, h = p.vs; if (d) out.push(`${h.opp} ranks ${d.rank} of ${d.of} at stopping ${d.who} on ${label(p)} (1 is toughest). They put up ${pc(Math.abs(d.pct))} ${d.pct > 0 ? 'more' : 'less'} against ${h.opp} than against an average team.`); if (h) out.push(h.games.length ? `Against ${h.opp} he's gone ${h.games.map(g => f(g[1])).reverse().join(', ')} (newest first). That's over ${p.line} in ${h.games.filter(g => g[1] > p.line).length} of ${h.games.length}.${h.games.length < 5 ? ' Small sample.' : ''}` : `He hasn't faced ${h.opp} in the last four seasons.`);
  } else if (/role|minutes|snaps|playing time/i.test(q)) { const r = p.role; out.push(w.sport === 'nba' ? `Recent minutes: about ${f(r?.recent)}. His longer average: ${f(r?.usual)}, swinging by ${f(r?.sd)} a game.` : `Recent snap share: ${r?.recent == null ? 'n/a' : pc(r.recent)}. His longer average: ${r?.usual == null ? 'n/a' : pc(r.usual)}.`); const d = w.sport === 'nba' ? r?.recent - r?.usual : (r?.recent - r?.usual) * 40; out.push(Math.abs(d) >= 5 ? `That's a real change in role, so older games say less.` : 'No big change in role.'); }
  else if (/app|platform|book|which.*line/i.test(q)) out.push(`The free feed only has DraftKings: ${L}${p.priced ? ` (${p.over} over, ${p.under} under)` : ', with no price'}. PrizePicks and Underdog don't offer a free feed. Open his page and set the line to what your app shows to see the chance there.`);
  else {
    if (/risk|danger|wrong|worr/i.test(q)) out.push(p.reasons.length ? `Reasons to pass on ${L}:` : `${L} passes every check, but it can still lose.`, ...p.reasons.map(r => '• ' + r + '.')); if (p.proj != null) out.push(`A normal range for him is ${f(p.lo)} to ${f(p.hi)}. That's wide, and ${p.line} sits inside it.`.replace(' and ' + p.line + ' sits inside it', p.line >= p.lo && p.line <= p.hi ? ` and ${p.line} sits inside it` : ''));
    if (p.proj != null) { const h = hits(v.slice(-10), p.line, p.side); out.push(`${p.side} ${L} has the slightly better case: ${pc(p.prob)} estimated${p.need ? `, and the price needs ${pc(p.need)}` : ''}. Projection: ${f(p.proj)}.`, `He's landed on that side in ${h.h} of his last ${h.n}. That's history, not a probability.`, p.qualifies ? 'It passes every check.' : `I'd pass on it: ${p.reasons[0].toLowerCase()}.`); } else out.push(`There isn't enough history to rate ${L}.`);
  }
  if (/love|lock|sure|guarante|easy|free money|can t lose|smash/i.test(q)) out.push(`No prop is a lock. ${p.proj != null ? `Even this side misses about ${pc(1 - p.prob)} of the time.` : ''}`);
  return { lines: out, props: [p.key], src };
}
