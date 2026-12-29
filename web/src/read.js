// Matches players and stats in plain questions. It never guesses: unknowns stay blank.
export const norm = s => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/\b(jr|sr|ii|iii|iv)\b\.?/g, '').replace(/[^a-z0-9 ]/g, ' ').replace(/\s+/g, ' ').trim();
const lev = (a, b) => { const d = Array.from({ length: b.length + 1 }, (_, i) => i); for (let i = 1; i <= a.length; i++) { let p = d[0]; d[0] = i; for (let j = 1; j <= b.length; j++) { const t = d[j]; d[j] = Math.min(d[j] + 1, d[j - 1] + 1, p + (a[i - 1] !== b[j - 1])); p = t; } } return d[b.length]; };
export const STAT = [[/pts?\s*\+\s*rebs?\s*\+\s*as(t|sis)|\bpra\b|points\s*\+\s*rebounds\s*\+\s*assists/i, { nba: 90 }], [/pts?\s*\+\s*reb|points\s*\+\s*reb/i, { nba: 88 }], [/pts?\s*\+\s*as|points\s*\+\s*as/i, { nba: 87 }], [/rebs?\s*\+\s*as|rebounds\s*\+\s*as/i, { nba: 89 }],
  [/pass\w*\s*\+\s*rush\w*/i, { nfl: 18 }], [/rush\w*\s*\+\s*rec\w*/i, { nfl: 20 }], [/3[- ]?p(t|oint)|threes|3pm|3s made/i, { nba: 4 }], [/pass\w*\s*(yards|yds)/i, { nfl: 8 }], [/pass\w*\s*(tds?|touchdowns)/i, { nfl: 10 }], [/pass\w*\s*att/i, { nfl: 16 }], [/completions/i, { nfl: 9 }], [/interceptions|ints thrown/i, { nfl: 15 }],
  [/rush\w*\s*(yards|yds)/i, { nfl: 12 }], [/rush\w*\s*att|carries/i, { nfl: 11 }], [/rec(eiving|v)?\w*\s*(yards|yds)/i, { nfl: 13 }], [/receptions|catches/i, { nfl: 14 }], [/rebounds?|\brebs?\b|boards/i, { nba: 3 }], [/assists?|\basts?\b|dimes/i, { nba: 2 }], [/steals?/i, { nba: 5 }], [/blocks?|blocked shots/i, { nba: 6 }], [/points?|\bpts\b/i, { nba: 1 }]];
export const findStat = (s, sport) => { for (const [re, m] of STAT) if (re.test(s)) { const k = sport ? m[sport] : Object.values(m)[0]; if (k) return k; } return null; };
export function findPlayers(text, roster) { // roster: [{pid,name,sport}]
  const t = ' ' + norm(text) + ' ', w = t.trim().split(' '), out = [];
  for (const p of roster) {
    const n = norm(p.name), [f, ...r] = n.split(' '), last = r.join(' ') || f; if (t.includes(` ${n} `)) { out.push({ ...p, score: 3 }); continue; }
    if (last.length > 3 && new RegExp(`\\b${f[0]}\\w{0,1} ${last}\\b`).test(t)) { out.push({ ...p, score: 2.5 }); continue; }
    for (let i = 0; i + 1 < w.length; i++) { const g = w.slice(i, i + n.split(' ').length).join(' '); if (g.length > 6 && lev(g, n) <= Math.floor(n.length / 7)) { out.push({ ...p, score: 2 }); break; } }
  }
  return out.sort((a, b) => b.score - a.score);
}
export const findLoose = (text, roster) => { const a = findPlayers(text, roster); if (a.length) return a; const w = new Set(norm(text).split(' ')); const m = roster.filter(p => { const l = norm(p.name).split(' ').pop(); return l.length > 3 && w.has(l); }); return m.map(p => ({ ...p, score: 1 })); };
