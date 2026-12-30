// Same formulas as engine/model.py, so any line or payout can be re-priced on the page.
const erf = x => { const t = 1 / (1 + .3275911 * Math.abs(x)), y = 1 - (((((1.061405429 * t - 1.453152027) * t) + 1.421413741) * t - .284496736) * t + .254829592) * t * Math.exp(-x * x); return x >= 0 ? y : -y; };
export const Phi = z => .5 * (1 + erf(z / Math.SQRT2));
export const dec = a => { if (a == null || a === '') return null; if (/even/i.test(a)) return 2; const v = parseFloat(a); return !v ? null : v > 0 ? 1 + v / 100 : 1 - 100 / v; };
// Decimal payout to the -110 / +150 style.
export const am = d => { if (!(d > 1)) return null; const v = d >= 2 ? (d - 1) * 100 : -100 / (d - 1); return (v < 0 ? '-' : '+') + Math.max(100, Math.round(Math.abs(v))); };
// Odds for one pick: the DraftKings price, else the best price another site has on the same line, else what our own chance works out to (est).
export function odds({ price, books, side, line, prob }) {
  if (dec(price)) return { t: am(dec(price)), src: 'DraftKings' }; const q = (books || []).filter(b => b.dec > 1 && b.side === side && b.line === line).sort((x, y) => y.dec - x.dec)[0];
  return q ? { t: am(q.dec), src: q.b } : prob > 0 && prob < 1 ? { t: am(1 / prob), src: 'est.', est: true } : null;
}
export function chances(mu, disp, yards, line) {
  const whole = Number.isInteger(+line); mu = Math.max(mu, .05);
  if (yards) { const sd = Math.hypot(disp[0] * mu, disp[1]); return whole ? { over: Phi((mu - line - .5) / sd), push: Phi((mu - line + .5) / sd) - Phi((mu - line - .5) / sd) } : { over: Phi((mu - line) / sd), push: 0 }; }
  const v = Math.max(disp[0], 1.001) * mu, r = mu * mu / (v - mu), q = mu / v; let p = Math.exp(r * Math.log(q)), c = p;
  for (let i = 1; i <= Math.floor(line); i++) { p *= (i - 1 + r) / i * (1 - q); c += p; }
  return { over: Math.max(0, 1 - c), push: whole ? p : 0 };
}
const clip = p => Math.min(.98, Math.max(.02, p)), logit = p => Math.log(clip(p) / (1 - clip(p)));
export const blend = (b, mk, mp) => 1 / (1 + Math.exp(-(b[0] + b[1] * logit(mk) + b[2] * (logit(mp) - logit(mk)))));
// Market's view of a different line: find the average its own line implies, then price the new line from it.
export function marketAt(p, yards, line) {
  if (line === p.line) return p.market; let lo = .02, hi = Math.max(5, p.line * 4 + 5);
  for (let i = 0; i < 45; i++) { const m = (lo + hi) / 2, c = chances(m, p.disp, yards, p.line); c.over / (1 - c.push) < p.market ? lo = m : hi = m; }
  const c = chances((lo + hi) / 2, p.disp, yards, line); return c.over / (1 - c.push);
}
// A different line on the same player: find the average that fits our estimate at the posted line, then price the new line from it (engine/safe.py does the same).
function moved(p, yards, line) {
  let lo = .05, hi = Math.max(4 * p.proj, 4 * p.line, 2);
  for (let i = 0; i < 40; i++) { const m = (lo + hi) / 2; chances(m, p.disp, yards, p.line).over < p.p ? lo = m : hi = m; }
  const c = chances((lo + hi) / 2, p.disp, yards, line); return c.over / (1 - c.push);
}
export function price(p, yards, b, line = p.line) {
  if (p.proj == null) return null; const c = chances(p.proj, p.disp, yards, line), model = c.over / (1 - c.push), market = marketAt(p, yards, line);
  return { over: line === p.line || Number.isInteger(+p.line) ? blend(b, market, model) : moved(p, yards, line), push: c.push, model, market };
}
export const median = a => { const s = [...a].sort((x, y) => x - y), n = s.length; return n ? n % 2 ? s[n >> 1] : (s[n / 2 - 1] + s[n / 2]) / 2 : null; };
export const mean = a => a.length ? a.reduce((x, y) => x + y, 0) / a.length : null;
export const sd = a => { const m = mean(a); return a.length > 1 ? Math.sqrt(a.reduce((x, y) => x + (y - m) ** 2, 0) / (a.length - 1)) : null; };
export const hits = (v, line, side = 'Over') => { const d = v.filter(x => x !== line); return { h: d.filter(x => (x > line) === (side === 'Over')).length, n: d.length, push: v.length - d.length }; };
// Correlated legs: draw linked results 40,000 times and count how often every leg lands.
export function pairCorr(a, b, tables) {
  if (a.sport !== b.sport || a.gid !== b.gid) return 0; const t = tables[a.sport]?.corr; if (!t) return 0; const k = +a.ty <= +b.ty ? `${a.ty}|${b.ty}` : `${b.ty}|${a.ty}`;
  const r = a.pid === b.pid ? (+a.ty === +b.ty ? 1 : t.same[k] ?? 0) : a.team === b.team ? t.team[k] ?? 0 : t.opp[k] ?? 0; return r * (a.side === b.side ? 1 : -1);
}
function chol(M) { const n = M.length, L = M.map(() => Array(n).fill(0)); for (let i = 0; i < n; i++) for (let j = 0; j <= i; j++) { let s = M[i][j]; for (let k = 0; k < j; k++) s -= L[i][k] * L[j][k]; if (i === j) { if (s <= 1e-9) return null; L[i][i] = Math.sqrt(s); } else L[i][j] = s / L[j][j]; } return L; }
export function inv(p) { let lo = -6, hi = 6; for (let i = 0; i < 50; i++) { const m = (lo + hi) / 2; Phi(m) < p ? lo = m : hi = m; } return (lo + hi) / 2; }
export function together(ps, R, n = 40000) {
  let L = null, k = 1; while (!(L = chol(R.map((r, i) => r.map((x, j) => i === j ? 1 : x * k)))) && k > 0) k -= .1;
  let s = 7; const u = () => { s |= 0; s = s + 0x6D2B79F5 | 0; let t = Math.imul(s ^ s >>> 15, 1 | s); t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296; };
  const cut = ps.map(inv); let hit = 0;
  for (let i = 0; i < n; i++) { const z = ps.map(() => Math.sqrt(-2 * Math.log(u() || 1e-12)) * Math.cos(2 * Math.PI * u())); let ok = true; for (let a = 0; a < ps.length && ok; a++) { let x = 0; for (let b = 0; b <= a; b++) x += L[a][b] * z[b]; ok = x < cut[a]; } hit += ok; }
  return hit / n;
}
