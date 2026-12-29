"""Plain, explainable model: ridge regression for the average, then a probability curve around it, then a blend with the market."""
import numpy as np, math
VERSION = '2.0.0-ridge-blend'
def to_dec(a):
    if a in (None, '', 'OFF'): return None
    if str(a).upper() == 'EVEN': return 2.0
    try: a = float(a)
    except ValueError: return None
    return None if a == 0 else 1 + a/100 if a > 0 else 1 - 100/a
def no_vig(o, u):
    a, b = to_dec(o), to_dec(u)
    if not a or not b or not 1 <= 1/a + 1/b <= 1.2: return None
    return (1/a) / (1/a + 1/b)
class Ridge:
    def fit(self, X, y, l2=30.0):
        self.med = np.nan_to_num(np.nanmedian(X, axis=0)); X = np.where(np.isfinite(X), X, self.med); self.m, self.s = X.mean(0), X.std(0) + 1e-9
        Z = (X - self.m) / self.s; self.b0 = y.mean(); self.b = np.linalg.solve(Z.T @ Z + l2*np.eye(Z.shape[1]), Z.T @ (y - self.b0)); return self
    def predict(self, X): return np.maximum(.05, self.b0 + (np.where(np.isfinite(X), X, self.med) - self.m) / self.s @ self.b)
    def why(self, x, names, k=4):
        z = (np.where(np.isfinite(x), x, self.med) - self.m) / self.s * self.b; o = np.argsort(-np.abs(z))[:k]; return [(names[i], float(z[i])) for i in o]
def spread_fit(mu, y, yards):
    r2 = (y - mu)**2
    if yards: c = np.linalg.lstsq(np.c_[mu**2, np.ones(len(mu))], r2, rcond=None)[0]; return (math.sqrt(max(c[0], .01)), math.sqrt(max(c[1], 25)))
    return (float(max(1.001, r2.sum() / mu.sum())), 0.0)
def sd_of(mu, disp, yards): return math.sqrt((disp[0]*mu)**2 + disp[1]**2) if yards else math.sqrt(max(disp[0], 1.001)*mu)
def chances(mu, disp, yards, line):
    """(over, push). Push only exists on whole-number lines."""
    whole = float(line) == int(line); mu = max(mu, .05)
    if yards:
        sd = sd_of(mu, disp, True); P = lambda x: .5*(1 + math.erf(x/math.sqrt(2)))
        return (P((mu-line-.5)/sd), P((mu-line+.5)/sd) - P((mu-line-.5)/sd)) if whole else (P((mu-line)/sd), 0.0)
    v = max(disp[0], 1.001)*mu; r, q = mu*mu/(v-mu), mu/v; k = math.floor(line); lp = r*math.log(q); p = math.exp(lp); c = p
    for i in range(1, k+1): p *= (i-1+r)/i*(1-q); c += p
    return max(0., 1-c), (p if whole else 0.0)
logit = lambda p: np.log(np.clip(p, .02, .98) / (1 - np.clip(p, .02, .98)))
def fit_blend(mk, mp, win, l2=4.0):
    X = np.c_[np.ones(len(mk)), logit(mk), logit(mp) - logit(mk)]; b = np.array([0., 1., 0.]); p0 = b.copy(); L = np.diag([1., l2, l2])
    for _ in range(30): q = 1/(1+np.exp(-X@b)); b = b + np.linalg.solve((X*(q*(1-q))[:, None]).T@X + L, X.T@(win-q) - L@(b-p0))
    return b
def blend(b, mk, mp): return 1/(1+np.exp(-(b[0] + b[1]*logit(mk) + b[2]*(logit(mp) - logit(mk)))))
