"""Build ../how-indian-markets-move.html from daily.csv (TradingView prices only).

    python tv_india_fetch.py     # refresh index and asset prices
    python tv_stock_fetch.py     # refresh monthly stock prices
    python tv_sample.py > sample_output.txt   # the raw sample shown on the page
    python build_blog.py         # recompute every number and rebuild the page

Calendar-year return = last close of the year / last close of the previous year - 1.
Dollar assets are converted to rupees with TradingView's USDINR on the same day.
"""
import base64, json, os, re
from datetime import date

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "..", "how-indian-markets-move.html")
MIN_YEARS = 10  # a histogram of fewer full years than this says nothing

SIZE = [("nifty100", "Large cap", "Nifty 100"), ("midcap150", "Mid cap", "Nifty Midcap 150"),
        ("smallcap250", "Small cap", "Nifty Smallcap 250")]
SECTORS = ["bank", "pvtbank", "psubank", "finserv", "it", "auto", "fmcg", "pharma", "metal", "realty", "energy",
           "infra", "media", "consumption", "commodities", "services", "mnc", "pse", "cpse"]
ASSETS = [("nifty50", "Nifty 50", False), ("gold_usd", "Gold", True), ("silver_usd", "Silver", True),
          ("sp500", "S&P 500", True), ("nasdaq100", "Nasdaq 100", True), ("brent_usd", "Brent crude", True),
          ("usdinr", "US dollar", False), ("btc_usd", "Bitcoin", True)]

df = pd.read_csv(os.path.join(HERE, "daily.csv"), parse_dates=["date"])
PX = {k: g.set_index("date").close.sort_index() for k, g in df.groupby("key")}
META = df.groupby("key")[["name", "symbol"]].first()
ASOF = PX["nifty50"].index[-1]
THIS = ASOF.year
LAST = THIS - 1  # last complete calendar year


def rupees(key):
    s = PX[key]
    return (s * PX["usdinr"].reindex(s.index, method="ffill")).dropna()


def annual(s):
    c = s[:ASOF].groupby(s[:ASOF].index.year).last()
    r = (c / c.shift(1) - 1) * 100
    return r[r.index.to_series().diff() == 1].dropna()


def maxdd(s):
    return float((s / s.cummax() - 1).min() * 100)


def between(s, y0, y1):
    """Closes from the last bar of y0-1 to the last bar of y1."""
    return pd.concat([s[:str(y0 - 1)].iloc[-1:], s[str(y0):str(y1)]])


def cagr(s, y0, y1):
    w = between(s, y0, y1)
    return ((w.iloc[-1] / w.iloc[0]) ** (1 / (y1 - y0 + 1)) - 1) * 100


def entry(s, name, symbol, start=None):
    r = annual(s)
    if start:
        r = r[r.index >= start]
    full = r[r.index <= LAST]
    y0 = int(full.index[0])
    return {"name": name, "symbol": symbol, "y": {int(k): round(float(v), 2) for k, v in full.items()},
            "ytd": round(float(r[THIS]), 2) if THIS in r.index else None, "from": y0,
            "n": len(full), "up": int((full >= 0).sum()), "cagr": round(cagr(s, y0, LAST), 1),
            "dd": round(maxdd(between(s, y0, LAST)), 1)}


# ---------------------------------------------------------------- Nifty
n = PX["nifty50"]
nifty = entry(n, "Nifty 50", "NSE:NIFTY")
r = pd.Series(nifty["y"])
N0 = nifty["from"]
dd = {y: round(maxdd(n[str(y)]), 1) for y in range(N0, THIS + 1)}  # peak-to-trough inside the year
ddf = pd.Series(dd)[:LAST]

rolling = []
for Y in (1, 3, 5, 10, 15):
    past = n.reindex(n.index - pd.DateOffset(years=Y), method="ffill")
    q = pd.Series(((n.values / past.values) ** (1 / Y) - 1) * 100, index=n.index).dropna()
    rolling.append({"yrs": Y, "n": len(q), "pos": round(float((q > 0).mean() * 100), 1),
                    **{k: round(float(q.quantile(p)), 1) for k, p in
                       (("min", 0), ("p10", .1), ("med", .5), ("p90", .9), ("max", 1))}})

day = n.pct_change().dropna()
span = (n.index[-1] - n.index[0]).days / 365.25
missed = []
for m in (0, 10, 20, 30):
    x = day.copy()
    x[day.nlargest(m).index] = 0
    g = float((1 + x).prod())
    missed.append({"m": m, "cagr": round((g ** (1 / span) - 1) * 100, 1), "end": round(100 * g)})
best20, worst20 = day.nlargest(20).index, day.nsmallest(20).index
near = sum(min(abs((b - w).days) for w in worst20) <= 30 for b in best20)

# ---------------------------------------------------------------- events
# (event date, first session that could react, name, what happened). Dates are public record; prices are TradingView's.
# Evening-in-India news (9/11, demonetisation, US announcements) is measured from that day's close.
EVENTS = [
    ("1991-07-24", "1991-07-25", "Reform budget", "India opens up its economy after a balance of payments crisis."),
    ("1992-04-23", "1992-04-23", "Harshad Mehta scam", "A newspaper reveals that bank money was used to push up share prices."),
    ("1997-07-02", "1997-07-02", "Asian financial crisis", "Thailand floats the baht and currencies fall across Asia."),
    ("1998-05-11", "1998-05-12", "Pokhran nuclear tests", "India tests nuclear weapons and faces sanctions."),
    ("1999-05-26", "1999-05-26", "Kargil air strikes", "The Indian Air Force joins the fighting in Kargil."),
    ("2000-03-10", "2000-03-13", "Dot-com peak", "The Nasdaq peaks and technology shares begin a long fall."),
    ("2001-03-01", "2001-03-01", "Ketan Parekh scam", "Heavily borrowed bets on a handful of technology shares unravel."),
    ("2001-09-11", "2001-09-12", "9/11 attacks", "Terror attacks in the United States shut markets there for days."),
    ("2004-05-13", "2004-05-13", "2004 election shock", "The ruling NDA unexpectedly loses. Trading is halted twice on 17 May."),
    ("2008-01-21", "2008-01-21", "Credit crisis reaches India", "Global recession fears set off a two-day crash."),
    ("2008-09-15", "2008-09-15", "Lehman collapse", "Lehman Brothers files for bankruptcy."),
    ("2011-08-05", "2011-08-08", "US rating downgrade", "The US loses its AAA rating while Europe's debt crisis deepens."),
    ("2013-05-22", "2013-05-23", "Taper tantrum", "The US hints at ending its stimulus and the rupee slides."),
    ("2015-08-24", "2015-08-24", "China's Black Monday", "A crash in Chinese shares spreads around the world."),
    ("2016-11-08", "2016-11-09", "Demonetisation", "₹500 and ₹1,000 notes are withdrawn overnight."),
    ("2018-09-21", "2018-09-21", "IL&FS credit scare", "Defaults at IL&FS spark panic about India's non-bank lenders."),
    ("2020-03-11", "2020-03-12", "Covid pandemic", "The WHO declares a pandemic. Lockdown follows two weeks later."),
    ("2022-02-24", "2022-02-24", "Russia invades Ukraine", "War in Europe drives up oil and food prices."),
    ("2023-01-24", "2023-01-25", "Hindenburg on Adani", "A short seller's report accuses the Adani group of fraud, which it denies."),
    ("2024-06-04", "2024-06-04", "2024 election surprise", "The BJP falls short of a majority on its own."),
    ("2025-04-02", "2025-04-03", "US tariffs", "The US announces sweeping import tariffs."),
    ("2026-02-28", "2026-03-02", "US and Israel strike Iran", "Shipping through Hormuz is disrupted and oil passes $100."),
]
YEAR = pd.DateOffset(years=1)
events = []
for on, react, name, what in EVENTS:
    t0 = pd.Timestamp(react)
    before = n[:t0 - pd.Timedelta(days=1)]
    base, w = before.iloc[-1], n[t0:t0 + YEAR]
    low = w.idxmin()
    fell = bool(w.min() < base)
    back = n[low:][n[low:] >= base] if fell else None
    ahead = lambda y: round(float(n.asof(t0 + y * YEAR) / base - 1) * 100, 1) if t0 + y * YEAR <= ASOF else None
    events.append({"d": on, "r": str(before.index[-1].date()), "name": name, "what": what, "base": round(float(base)),
                   "off": round(float(base / before.max() - 1) * 100, 1),
                   "fall": round(float(w.min() / base - 1) * 100, 1) if fell else 0,
                   "low": str(low.date()) if fell else None, "lowv": round(float(w.min())) if fell else None,
                   "back": str(back.index[0].date()) if fell and len(back) else None,
                   "days": int((back.index[0] - t0).days) if fell and len(back) else (0 if not fell else None),
                   "y1": ahead(1), "y3": ahead(3)})
wk = n.groupby(n.index.to_period("W")).agg(lambda x: x.iloc[-1])
wkd = n.index.to_series().groupby(n.index.to_period("W")).last()
line = [[int((d - n.index[0]).days), round(float(v), 1)] for d, v in zip(wkd, wk)]

# ---------------------------------------------------------------- outlook: distance from the long-run trend
SHARE = 0.5  # share of the gap assumed to close over the holding period
m_ = n.groupby(n.index.to_period("M")).last()
L, tt = np.log(m_), np.arange(len(m_))
gap, slope = pd.Series(np.nan, m_.index), pd.Series(np.nan, m_.index)
for i in range(84, len(m_)):  # first reading after 7 years; each month sees only its own past
    c = np.polyfit(tt[:i + 1], L.values[:i + 1], 1)
    gap.iloc[i], slope.iloc[i] = L.iloc[i] - np.polyval(c, i), c[0] * 12
ann = lambda x: (np.exp(x) - 1) * 100
test = []
for H in (1, 3, 5):
    f = (L.shift(-12 * H) - L) / H
    rows = []
    for i in range(84, len(m_) - 12 * H):
        past = f.iloc[:i - 12 * H + 1].dropna()  # only outcomes already known in month i
        rows.append((f.iloc[i], past.mean(), slope.iloc[i] - SHARE * gap.iloc[i] / H))
    a, avg, mine = np.array(rows).T
    err = a - mine
    test.append({"H": H, "n": len(rows), "avg": round(float(np.abs(ann(a) - ann(avg)).mean()), 1),
                 "mine": round(float(np.abs(ann(a) - ann(mine)).mean()), 1),
                 "lo": round(float(np.quantile(err, .1)), 4), "hi": round(float(np.quantile(err, .9)), 4)})
gp = ann(gap)
edges, zones = [-100, -25, -10, 10, 30, 1000], []
f1, f3 = ann(L.shift(-12) - L), ann((L.shift(-36) - L) / 3)
for a, b_ in zip(edges, edges[1:]):
    k = (gp > a) & (gp <= b_)
    x, z = f1[k].dropna(), f3[k].dropna()
    zones.append({"a": a, "b": b_, "n": int(k.sum()), "y1": round(float(x.median())), "y1p": round(float((x > 0).mean() * 100)),
                  "y3": round(float(z.median())), "lo": round(float(z.quantile(.1))), "hi": round(float(z.quantile(.9))),
                  "y3p": round(float((z > 0).mean() * 100))})
c = np.polyfit(tt, L.values, 1)
outlook = {"level": round(float(n.iloc[-1]), 1), "trend": round(float(np.exp(np.polyval(c, tt[-1]))), 1), "g": round(float(c[0] * 12), 5),
           "t0": round(float(np.exp(c[1])), 1), "share": SHARE, "test": test, "zones": zones}

# ---------------------------------------------------------------- size
size = {k: entry(PX[k], lbl, META.symbol[k]) | {"index": idx} for k, lbl, idx in SIZE}
S0 = max(e["from"] for e in size.values())
size = {k: entry(PX[k], lbl, META.symbol[k], S0) | {"index": idx} for k, lbl, idx in SIZE}
growth = {}
for k in size:
    s = PX[k][str(S0 - 1):]
    m_ = s.groupby(s.index.to_period("M")).last()[f"{S0 - 1}-12":]
    growth[k] = [[str(p), round(float(v / m_.iloc[0] * 100), 1)] for p, v in m_.items()]
sz = pd.DataFrame({k: e["y"] for k, e in size.items()})
wins = sz.idxmax(axis=1).value_counts()

# ---------------------------------------------------------------- sectors, assets
sectors = {k: entry(PX[k], META["name"][k], META.symbol[k]) for k in SECTORS}
sectors = {k: e for k, e in sectors.items() if e["n"] >= MIN_YEARS}
C0 = max(e["from"] for e in sectors.values())  # first year every sector has
for k, e in sectors.items():
    e["common"] = round(cagr(PX[k], C0, LAST), 1)
st = pd.DataFrame({k: e["y"] for k, e in sectors.items()}).sort_index()
common = st.loc[C0:LAST]
top = common.idxmax(axis=1)
repeat = sum(top[y] == top[y - 1] for y in common.index[1:])
prev_rank = [int(common.loc[y].rank(ascending=False)[top[y - 1]]) for y in common.index[1:]]

APX = {k: rupees(k) if conv else PX[k] for k, _, conv in ASSETS}
assets = {k: entry(APX[k], lbl, META.symbol[k] + (" × USDINR" if conv else ""), N0) for k, lbl, conv in ASSETS}
for k, e in assets.items():
    e["common"] = round(cagr(APX[k], S0, LAST), 1) if e["from"] <= S0 else None
down = [int(y) for y, v in r.items() if v < 0]
gold = pd.Series(assets["gold_usd"]["y"])
corr = float(pd.concat([r, gold], axis=1).corr().iloc[0, 1])

# ---------------------------------------------------------------- sectors after a crash
# A crash is a fall of 20% or more from a record close, up to the next record close.
CR = []
for _, g in n["2000":].groupby((n >= n.cummax()).cumsum()["2000":]):
    if g.iloc[0] < n[:g.index[0]].max() or g.min() / g.iloc[0] > .8:
        continue
    pk, lo = g.index[0], g.idxmin()
    CR.append({"y": lo.year, "peak": pk, "sig": g[g <= g.iloc[0] * .8].index[0], "low": lo, "fall": g.min() / g.iloc[0] - 1})
HZ = (3, 6, 12, 24, 36)
CK = [k for k in SECTORS + ["midcap150", "smallcap250", "gold_usd"]]
crash = {}
mret = lambda s, t, m: float(s.asof(t + pd.DateOffset(months=m)) / s.asof(t) - 1) * 100
for k in CK:
    s = rupees(k) if k == "gold_usd" else PX[k]
    use = [c for c in CR if s.index[0] <= c["peak"]]
    rec = []
    for cr in use:
        q = s[cr["low"]:][s[cr["low"]:] >= s.asof(cr["peak"])]
        rec.append((q.index[0] - cr["peak"]).days / 30.4 if len(q) else np.inf)
    crash[k] = {"name": {"midcap150": "Mid caps", "smallcap250": "Small caps", "gold_usd": "Gold"}.get(k, META["name"][k]),
                "n": len(use), "fall": {c["y"]: round(float(s.asof(c["low"]) / s.asof(c["peak"]) - 1) * 100) for c in use},
                "rec": round(float(np.median(rec))) if np.isfinite(np.median(rec)) else None,
                **{a: {m: {c["y"]: round(mret(s, c[a], m) - mret(n, c[a], m), 1) for c in use} for m in HZ} for a in ("low", "sig")},
                "path": [round(float(np.median([mret(s, c["low"], m) - mret(n, c["low"], m) for c in use])), 1) for m in range(37)]}
crash = {k: e for k, e in crash.items() if e["n"] >= 4}
cbeat = lambda k, a, m: sum(v > 0 for v in crash[k][a][m].values())

# ---------------------------------------------------------------- the calm model: weights and stocks
# Each December: the 10 least volatile stocks of the past 60 months (max 2 per industry), weighted by 1/volatility,
# plus fixed shares of gold and the S&P 500 in rupees. Tested on the Nifty 50 as it stood at the end of 2007.
GOLD, US, NS, LOOK, PER = .25, .25, 10, 60, 2
IND = {"Consumer goods": "BRITANNIA COLPAL DABUR GODREJCP HINDUNILVR ITC MARICO NESTLEIND TATACONSUM",
       "Banks": "AXISBANK HDFCBANK ICICIBANK KOTAKBANK SBIN PNB",
       "Finance": "BAJFINANCE BAJAJFINSV HDFCLIFE SBILIFE SHRIRAMFIN BAJAJHLDNG", "IT": "HCLTECH INFY TCS TECHM WIPRO",
       "Healthcare": "APOLLOHOSP CIPLA DIVISLAB DRREDDY LUPIN SUNPHARMA TORNTPHARM GLAXO",
       "Auto": "BAJAJ-AUTO BOSCHLTD EICHERMOT HEROMOTOCO M&M MARUTI TATAMOTORS",
       "Cement": "ACC AMBUJACEM GRASIM SHREECEM ULTRACEMCO", "Power": "NTPC POWERGRID TATAPOWER RELINFRA",
       "Oil, gas and coal": "BPCL CAIRN GAIL ONGC RELIANCE COALINDIA", "Metals": "HINDALCO JSWSTEEL NATIONALUM SAIL TATASTEEL",
       "Engineering": "ABB BEL BHEL HAVELLS LT SIEMENS SUZLON", "Telecom": "BHARTIARTL IDEA RCOM TATACOMM",
       "Paints, adhesives, retail": "ASIANPAINT PIDILITIND TITAN TRENT", "Other": "ADANIENT ADANIPORTS INDIGO UNITECH ZEEL"}
IND = {t: k for k, v in IND.items() for t in v.split()}
NAMES = {"MARICO": "Marico", "CIPLA": "Cipla", "ICICIBANK": "ICICI Bank", "BHARTIARTL": "Bharti Airtel", "KOTAKBANK": "Kotak Mahindra Bank",
         "DABUR": "Dabur", "TORNTPHARM": "Torrent Pharma", "PIDILITIND": "Pidilite", "RELIANCE": "Reliance Industries",
         "POWERGRID": "Power Grid", "HDFCBANK": "HDFC Bank", "HINDUNILVR": "Hindustan Unilever", "LT": "Larsen & Toubro",
         "DRREDDY": "Dr. Reddy's", "ITC": "ITC", "TCS": "TCS", "INFY": "Infosys", "SUNPHARMA": "Sun Pharma", "SHREECEM": "Shree Cement"}
sd = pd.read_csv(os.path.join(HERE, "stocks.csv"), keep_default_na=False)
SM = sd.assign(m=pd.to_datetime(sd.date).dt.to_period("M")).pivot_table(index="m", columns="key", values="close", aggfunc="last")
END = ASOF.to_period("M") - 1  # last complete month
SM = SM[:END]
SR = SM.pct_change(fill_method=None)
OLD = sorted(sd[sd["set"].str.contains("old")].key.unique())
NOW = sorted(sd[sd["set"].str.contains("now")].key.unique())
mon = lambda s: s.groupby(s.index.to_period("M")).last()[:END].pct_change(fill_method=None)
AR = pd.DataFrame({"gold": mon(rupees("gold_usd")), "us": mon(rupees("sp500")), "nifty": mon(n)})


def pick(end, pool, N=NS, look=LOOK, per=PER, mode="low", least=24):
    h = SR.loc[:end, pool].iloc[-look:]
    v = h.loc[:, (h.count() >= least) & h.iloc[-3:].notna().all()].std().sort_values(ascending=mode != "high")
    if mode == "all":
        return pd.Series(1 / len(v), v.index)
    out = []
    for k in v.index:
        if sum(IND[j] == IND[k] for j in out) < per:
            out.append(k)
        if len(out) == N:
            break
    return (1 / v[out]) / (1 / v[out]).sum()


def run(choose=None, core=None, y0=2008, cost=0.0):
    """Monthly returns of a portfolio rebalanced at each year end. Returns (series, yearly one-way turnover)."""
    core, out, turn, prev = core or {}, [], [], pd.Series(dtype=float)
    for y in range(y0, THIS + 1):
        w = pd.Series(core, dtype=float)
        if choose:
            w = pd.concat([choose(f"{y - 1}-12") * (1 - sum(core.values())), w])
        r = SR.join(AR).loc[str(y), w.index].fillna(0)  # a share that stops trading is held as cash until year end
        paths = (1 + r).cumprod() * w
        v = paths.sum(axis=1)
        t = w.sub(prev, fill_value=0).abs().sum() / 2 if len(prev) else 0
        turn.append(t)
        x = v / v.shift(1).fillna(1) - 1
        x.iloc[0] -= 2 * t * cost
        out.append(x)
        prev = paths.iloc[-1] / v.iloc[-1]
    return pd.concat(out), float(np.mean(turn[1:]))


def score(z, a=None, b_=None):
    z = z[a:b_]
    p = pd.Series(np.r_[1, (1 + z).cumprod()])
    r3 = (p / p.shift(36) - 1).dropna()
    full = (1 + z[:str(LAST)]).groupby(z[:str(LAST)].index.year).prod() - 1
    return {"cagr": round((p.iloc[-1] ** (12 / len(z)) - 1) * 100, 1), "vol": round(z.std() * 12 ** .5 * 100, 1),
            "dd": round(float((p / p.cummax() - 1).min() * 100), 1), "worst": round(float(full.min() * 100), 1), "downs": int((full < 0).sum()),
            "p3": round(float((r3 > 0).mean() * 100))}


CORE = {"gold": GOLD, "us": US}
low = lambda e: pick(e, OLD)
PF = {"model": run(low, CORE)[0], "calm": run(low)[0], "all": run(lambda e: pick(e, OLD, mode="all"))[0],
      "wild": run(lambda e: pick(e, OLD, mode="high"))[0], "nifty": AR.nifty["2008":], "gold": AR.gold["2008":], "us": AR.us["2008":],
      "index": run(None, {"nifty": .5, **CORE})[0]}
PS = {k: score(z) for k, z in PF.items()}
MT = run(low, CORE)[1]
MC = score(run(low, CORE, cost=.005)[0])["cagr"]
VAR = {f"N{N} per{p} look{lk} g{g} u{u}": score(run(lambda e: pick(e, OLD, N, lk, p), {"gold": g, "us": u})[0])
       for N, p, lk, g, u in [(5, 2, 60, .25, .25), (8, 2, 60, .25, .25), (15, 2, 60, .25, .25), (10, 99, 60, .25, .25), (10, 3, 60, .25, .25),
                              (10, 2, 36, .25, .25), (10, 2, 60, .2, .2), (10, 2, 60, .3, .2), (10, 2, 60, .25, 0), (10, 2, 60, .15, .15)]}
YR = pd.DataFrame({k: ((1 + z).groupby(z.index.year).prod() - 1) * 100 for k, z in PF.items()})
RG = [("Fell", -99, 0), ("Up 0% to 10%", 0, 10), ("Up 10% to 20%", 10, 20), ("Up more than 20%", 20, 999)]
regimes = []
for lbl, a, b_ in RG:
    q = YR.loc[:LAST][(YR.nifty.loc[:LAST] > a) & (YR.nifty.loc[:LAST] <= b_)]
    regimes.append({"name": lbl, "years": [int(y) for y in q.index], **{k: round(float(q[k].mean())) for k in ("nifty", "calm", "gold", "us", "model")}})
wnow = pick(str(END), NOW, least=60)
hold = []
for k, w in wnow.items():
    ten = (SM[k].iloc[-1] / SM[k].iloc[-121]) ** .1 - 1
    hold.append({"k": k, "name": NAMES.get(k, k), "ind": IND[k], "w": round(float(w * (1 - GOLD - US) * 100), 1),
                 "vol": round(float(SR[k].iloc[-60:].std() * 12 ** .5 * 100)), "c10": round(float(ten * 100)),
                 "y08": round(float(SM[k]["2009-02"] / SM[k]["2007-12"] - 1) * 100) if pd.notna(SM[k]["2007-12"]) else None,
                 "y20": round(float(SM[k]["2020-03"] / SM[k]["2019-12"] - 1) * 100)})
half = lambda a, b_: SR.loc[a:b_, OLD]
keepv = half("2008", "2016").std().corr(half("2017", None).std(), method="spearman")
keepr = half("2008", "2016").mean().corr(half("2017", None).mean(), method="spearman")
mg = {k: [["2007-12", 100.0]] + [[str(i), round(float(v), 1)] for i, v in (100 * (1 + PF[k]).cumprod()).items()] for k in ("model", "calm", "nifty")}
# share of rolling 12-month windows that rose while the Nifty's own window fell, month ends since December 2006
m12 = lambda s: (lambda m: (m / m.shift(12) - 1).dropna())(s.groupby(s.index.to_period("M")).last()["2006-12":END])
nd = m12(n)
nd = nd[nd < 0].index
held = []
for k, lbl in [("usdinr", "US dollar"), ("gold_usd", "Gold"), ("nasdaq100", "Nasdaq 100"), ("sp500", "S&P 500"), ("silver_usd", "Silver"),
               ("pharma", "Pharma"), ("fmcg", "FMCG"), ("mnc", "MNC"), ("consumption", "Consumption"), ("auto", "Auto"), ("bank", "Bank"),
               ("smallcap250", "Small caps"), ("it", "IT"), ("infra", "Infrastructure"), ("realty", "Realty")]:
    x = m12(rupees(k) if k in ("gold_usd", "silver_usd", "sp500", "nasdaq100") else PX[k]).reindex(nd).dropna()
    held.append({"name": lbl, "up": round(float((x > 0).mean() * 100)), "med": round(float(x.median() * 100))})
held.sort(key=lambda e: -e["up"])

# ---------------------------------------------------------------- one yardstick for everything: growth, falls, waits
def monthly(s, y0):
    """Rs 100 at the last close of year y0, then month by month."""
    x = s[str(y0):].groupby(s[str(y0):].index.to_period("M")).last()[f"{y0}-12":]
    return [[str(i), round(float(v / x.iloc[0] * 100), 1)] for i, v in x.items()]


def longest_wait(s):
    """Longest stretch between two record closes, in years. An unfinished wait counts, with no end date."""
    new = s.index[s >= s.cummax()]
    gaps = [((b_ - a).days / 365.25, a, b_) for a, b_ in zip(new, new[1:])] + [((s.index[-1] - new[-1]).days / 365.25, new[-1], None)]
    return max(gaps, key=lambda g_: g_[0])


secgrow = {k: monthly(PX[k], C0 - 1) for k in ["nifty50", *sectors]}
assetgrow = {k: monthly(APX[k], S0 - 1) for k in ("nifty50", "gold_usd", "sp500")}
nifty14 = round(cagr(n, C0, LAST), 1)
R0 = 2007  # falls and waits start from the last close of this year, so everything faces the 2008 crash
risk = []
for g_, keys in (("size", ["nifty50", *size]), ("sector", list(sectors)), ("asset", ["gold_usd", "silver_usd", "sp500", "nasdaq100", "brent_usd", "usdinr"])):
    for k in keys:
        s = APX[k] if k in APX else PX[k]
        if s.index[0].year > R0:
            continue
        s = s[s[:str(R0)].index[-1]:]
        d_, (yrs, a, b_) = s / s.cummax() - 1, longest_wait(s)
        risk.append({"k": k, "g": g_, "name": {"nifty100": "Large caps", "midcap150": "Mid caps", "smallcap250": "Small caps"}.get(k) or (assets.get(k) or sectors.get(k))["name"],
                     "dd": round(float(d_.min() * 100), 1), "low": str(d_.idxmin().date()), "typ": round(float(np.median([maxdd(s[str(y)]) for y in range(R0 + 1, THIS)])), 1),
                     "wait": round(yrs, 1), "a": str(a.date()), "b": str(b_.date()) if b_ is not None else None})
RK = pd.DataFrame(risk).set_index("k")
RS = RK[RK.g == "sector"]
under = n / n.cummax() - 1
underw = [round(float(v) * 100, 1) for v in under.groupby(under.index.to_period("W")).min()]
swing = common.std()  # spread of yearly returns, shared years
nwait = longest_wait(n)
aw = pd.DataFrame({k: e["y"] for k, e in assets.items()}).loc[S0:LAST]

# the raw sample printed on the page must agree with the prices the page uses
raw = [json.loads(x)["v"] for x in open(os.path.join(HERE, "sample_output.txt"), encoding="utf-8") if x.startswith("{")]
check = [{"d": str(d.date()), "raw": v[4], "used": float(n[d]) if d in n.index else None}
         for v in raw for d in [(pd.Timestamp(v[0], unit="s") + pd.Timedelta(hours=5.5)).normalize()]]
assert sum(e["used"] is not None for e in check) >= 3 and all(e["used"] in (None, e["raw"]) for e in check), check
model = {"growth": mg, "m0": "2007-12", "stats": PS, "regimes": regimes, "hold": hold, "gold": GOLD * 100, "us": US * 100,
         "years": {int(y): round(float(v), 1) for y, v in YR.model.items()}, "nyears": {int(y): round(float(v), 1) for y, v in YR.nifty.items()},
         "end": str(END), "old": len(OLD), "held": held}

data = {"asof": str(ASOF.date()), "this": THIS, "last": LAST, "nifty": nifty, "dd": dd, "line": line, "d0": str(n.index[0].date()), "events": events, "outlook": outlook,
        "rolling": rolling, "missed": missed, "size": size, "growth": growth, "sectors": sectors,
        "assets": assets, "down": down, "S0": S0, "C0": C0, "crash": crash,
        "crashes": [{"y": c["y"], "peak": str(c["peak"].date()), "sig": str(c["sig"].date()), "low": str(c["low"].date()), "fall": round(c["fall"] * 100)} for c in CR],
        "model": model, "check": check, "secgrow": secgrow, "assetgrow": assetgrow, "nifty14": nifty14, "risk": risk, "under": underw, "n0v": float(n.iloc[0])}


# ---------------------------------------------------------------- numbers used in the prose
def pct(v, d=0):
    return f"{'−' if round(v, d) < 0 else ''}{abs(v):.{d}f}%"


def sgn(v, d=0):
    return ("+" if round(v, d) > 0 else "") + pct(v, d)


nm = lambda k: sectors[k]["name"]
after = [r[y + 1] for y in down if y + 1 in r.index]
big = r[r > 40]
bad = r[r < -20]
rank = sorted(sectors, key=lambda k: -sectors[k]["common"])
T = {
    "asof": f"{ASOF.day} {ASOF:%B %Y}", "this": THIS, "last": LAST, "n0": N0, "n": nifty["n"], "up": nifty["up"],
    "downn": len(down), "cagr": pct(nifty["cagr"], 1), "mean": pct(r.mean()),
    "near": int(((r - nifty["cagr"]).abs() <= 3).sum()), "big": len(big), "bigLast": int(big.index[-1]),
    "b2040": int(((r > 20) & (r <= 40)).sum()), "badN": int((r < -10).sum()), "badLast": int(bad.index[-1]), "b010": int(((r >= 0) & (r <= 10)).sum()),
    "best": sgn(r.max()), "bestY": int(r.idxmax()), "worst": sgn(r.min()), "worstY": int(r.idxmin()),
    "ytd": sgn(nifty["ytd"], 1), "ddmed": pct(-ddf.median()), "ddup": int(((r > 0) & (ddf < -10)).sum()),
    "dd2020": pct(-dd[2020]), "r2020": sgn(r[2020]), "ddcalm": int((ddf > -10).sum()),
    "afterN": len(after), "afterUp": sum(v > 0 for v in after),
    "p1": f"{rolling[0]['pos']:.0f}%", "p5": f"{rolling[2]['pos']:.0f}%", "p10": f"{rolling[3]['pos']:.1f}%",
    "min15": pct(rolling[4]["min"]), "max1": sgn(rolling[0]["max"]), "min1": sgn(rolling[0]["min"]),
    "min10": sgn(rolling[3]["min"], 1), "max10": sgn(rolling[3]["max"], 1),
    "m0": pct(missed[0]["cagr"], 1), "m10": pct(missed[1]["cagr"], 1), "m30": pct(missed[3]["cagr"], 1),
    "e0": f"{missed[0]['end']:,}", "e10": f"{missed[1]['end']:,}", "nearDays": near,
    "s0": S0, "sn": len(sz), "wl": int(wins.get("nifty100", 0)), "wm": int(wins.get("midcap150", 0)),
    "ws": int(wins.get("smallcap250", 0)), "cl": pct(size["nifty100"]["cagr"], 1),
    "cm": pct(size["midcap150"]["cagr"], 1), "cs": pct(size["smallcap250"]["cagr"], 1),
    "ddl": pct(-size["nifty100"]["dd"]), "ddm": pct(-size["midcap150"]["dd"]), "dds": pct(-size["smallcap250"]["dd"]),
    "mbig": int((sz.midcap150 > 40).sum()), "sbig": int((sz.smallcap250 > 40).sum()), "sbad": int((sz.smallcap250 < -20).sum()), "lbig": int((sz.nifty100 > 40).sum()),
    "c0": C0, "cn": len(common), "secN": len(sectors), "topN": top.nunique(), "repeat": repeat,
    "prevMed": f"{pd.Series(prev_rank).median():.0f}", "secBest": nm(rank[0]), "secBestC": pct(sectors[rank[0]]["common"], 1),
    "secWorst": nm(rank[-1]), "secWorstC": pct(sectors[rank[-1]]["common"], 1),
    "fmcgWorst": sgn(st.fmcg.min(), 1), "realtyWorst": sgn(st.realty.min()), "realtyBest": sgn(st.realty.max()),
    "evN": len(events), "evYear": sum(e["days"] is not None and e["days"] <= 365 for e in events),
    "evMedFall": pct(-pd.Series([e["fall"] for e in events]).median()),
    "evMedDays": f'{pd.Series([e["days"] for e in events if e["days"] is not None]).median() / 30.4:.0f}',
    "evSlow": sum(e["days"] is None or e["days"] > 730 for e in events),
    "gapNow": pct(abs(ann(gap.iloc[-1]))), "gapSide": "below" if gap.iloc[-1] < 0 else "above", "g": pct(ann(c[0] * 12), 1),
    "gapN": sgn(ann(gap.iloc[-1]), 1), "trendNow": f"{outlook['trend']:,.0f}", "levelNow": f"{outlook['level']:,.0f}",
    "e3": pct(ann(c[0] * 12 - SHARE * gap.iloc[-1] / 3), 1), "e5": pct(ann(c[0] * 12 - SHARE * gap.iloc[-1] / 5), 1),
    **{f"a{t['H']}": f"{t['avg']:.1f}" for t in test}, **{f"h{t['H']}": f"{t['mine']:.1f}" for t in test},
    "g2002": pct(ann(slope["2002-12"]), 1),
    "gc": pct(assets["gold_usd"]["common"], 1), "nc": pct(assets["nifty50"]["common"], 1),
    "sc": pct(assets["sp500"]["common"], 1), "gUp": int((gold[down] > 0).sum()), "gfull": pct(assets["gold_usd"]["cagr"], 1),
    "corr": f"{corr:.2f}".replace("-", "−"), "g25": sgn(gold[LAST]), "gytd": sgn(assets["gold_usd"]["ytd"]),
    "crN": len(CR), "bank12": cbeat("bank", "low", 12), "bank12s": cbeat("bank", "sig", 12), "bankN": crash["bank"]["n"],
    "bankL12": int(crash["bank"]["path"][12] + .5), "bankL18": int(crash["bank"]["path"][18] + .5), "bankL24": int(crash["bank"]["path"][24] + .5), "bankL36": int(crash["bank"]["path"][36] + .5),
    "sm12": cbeat("smallcap250", "low", 12), "smN": crash["smallcap250"]["n"], "sm12s": cbeat("smallcap250", "sig", 12),
    "smL24": int(crash["smallcap250"]["path"][24] + .5), "smL36": int(crash["smallcap250"]["path"][36] + .5),
    "fm12": cbeat("fmcg", "low", 12), "ph12": cbeat("pharma", "low", 12), "phN": crash["pharma"]["n"],
    "phFall": round(-float(np.median(list(crash["pharma"]["fall"].values())))), "bankFall": round(-float(np.median(list(crash["bank"]["fall"].values())))),
    "nFall": round(-float(np.median([c_["fall"] for c_ in CR])) * 100), "rlRec": round(crash["realty"]["rec"] / 12, 1),
    "sigMax": max(cbeat(k_, "sig", 12) / crash[k_]["n"] for k_ in crash), "goldUp": next(e["up"] for e in held if e["name"] == "Gold"),
    "spUp": next(e["up"] for e in held if e["name"] == "S&P 500"), "usdUp": next(e["up"] for e in held if e["name"] == "US dollar"),
    "phUp": next(e["up"] for e in held if e["name"] == "Pharma"),
    "mC": pct(PS["model"]["cagr"], 1), "mD": pct(-PS["model"]["dd"]), "mW": sgn(PS["model"]["worst"]), "mN": pct(PS["nifty"]["cagr"], 1),
    "mND": pct(-PS["nifty"]["dd"]), "mCC": pct(PS["calm"]["cagr"], 1), "mCD": pct(-PS["calm"]["dd"]), "mWC": pct(PS["wild"]["cagr"], 1),
    "mIC": pct(PS["index"]["cagr"], 1), "mID": pct(-PS["index"]["dd"]), "mCost": pct(MC, 1), "mTurn": pct(MT * 100),
    "mP3": PS["model"]["p3"], "varLo": f'{min(v["cagr"] for v in VAR.values()):.1f}', "varHi": pct(max(v["cagr"] for v in VAR.values()), 1),
    "varDD": pct(-min(v["dd"] for v in VAR.values())), "varN": len(VAR), "calm2": pct(score(PF["calm"], "2017")["cagr"], 1),
    "nif2": pct(score(PF["nifty"], "2017")["cagr"], 1), "kv": f"{keepv:.2f}", "kr": f"{keepr:.2f}".replace("-", "−"), "oldN": len(OLD), "nowN": len(NOW),
    "mEnd": f"{END.to_timestamp():%B %Y}", "mYtd": sgn(YR.model[THIS], 1), "nYtdM": sgn(YR.nifty[THIS], 1),
    "y25": f"{n[str(LAST)].iloc[-1]:,.2f}", "y24": f"{n[str(LAST - 1)].iloc[-1]:,.2f}", "r25": sgn(r[LAST], 1), "r25r": sgn(r[LAST]),
    "c1": C0 - 1, "s00": S0 - 1, "dd10": nifty["n"] - int((ddf > -10).sum()),
    "swN": int((swing > r.loc[C0:LAST].std()).sum()), "nDn14": int((r.loc[C0:LAST] < 0).sum()), "swLo": nm(swing.idxmin()), "swHi": nm(swing.idxmax()),
    "swHiDn": int((common[swing.idxmax()] < 0).sum()), "nifty14": pct(nifty14, 1), "beatN": sum(e["common"] > nifty14 for e in sectors.values()),
    "gWorst": sgn(aw.gold_usd.min()), "spWorst": sgn(aw.sp500.min()), "nWorst": sgn(aw.nifty50.min()), "svWorst": sgn(aw.silver_usd.min()), "svBest": sgn(aw.silver_usd.max()), "oilDn": int((aw.brent_usd < 0).sum()),
    "u10": pct((under < -.1).mean() * 100), "u20": pct((under < -.2).mean() * 100), "uHigh": pct((under >= 0).mean() * 100), "uMax": pct(-under.min() * 100),
    "rkS": len(RS), "rkDeep": int((RS.dd < RK.dd["nifty50"]).sum()), "rkN": pct(-RK.dd["nifty50"]), "rkSm": pct(-RK.dd["smallcap250"]), "rkMd": pct(-RK.dd["midcap150"]), "rkLg": pct(-RK.dd["nifty100"]),
    "rkRl": pct(-RK.dd["realty"]), "rkFm": pct(-RK.dd["fmcg"]), "rkG": pct(-RK.dd["gold_usd"]), "rkGlow": f"{pd.Timestamp(RK.low['gold_usd']):%B %Y}", "rkSp": pct(-RK.dd["sp500"]), "rkSv": pct(-RK.dd["silver_usd"]),
    "need": f"{(100 / (100 + RK.dd['smallcap250']) - 1) * 100:.0f}%",
    "wN": f"{RK.wait['nifty50']:.0f}", "wAll": f"{nwait[0]:.0f}", "wAllA": nwait[1].year, "wAllB": nwait[2].year, "wLong": int((RS.wait > RK.wait["nifty50"]).sum()), "w15": int((RS.wait > 15).sum()),
    "wRl": f"{RK.wait['realty']:.0f}", "wG": f"{RK.wait['gold_usd']:.1f}", "wGa": RK.a["gold_usd"][:4], "wGb": str(RK.b["gold_usd"])[:4], "wSp": f"{RK.wait['sp500']:.1f}", "wSm": f"{RK.wait['smallcap250']:.1f}",
    "wIn": f"{RK.wait['infra']:.1f}", "wPs": f"{RK.wait['pse']:.1f}",
    "short": ", ".join(META["name"][k] for k in ("microcap250", "healthcare", "oilgas", "durables", "defence")
                       if annual(PX[k])[:LAST].size < MIN_YEARS),
}

if __name__ == "__main__":
    font = lambda f: base64.b64encode(open(os.path.join(HERE, "fonts", f), "rb").read()).decode()
    html = open(os.path.join(HERE, "template.html"), encoding="utf-8").read()
    read = lambda f: open(os.path.join(HERE, f), encoding="utf-8").read().strip().replace("&", "&amp;").replace("<", "&lt;")
    T |= {"SAMPLE_CODE": read("tv_sample.py"), "SAMPLE_OUT": read("sample_output.txt")}
    T |= {"FONT_HEAD": font("plus-jakarta-sans.woff2"), "FONT_BODY": font("google-sans-flex.woff2"),
          "DATA": json.dumps(data, separators=(",", ":"), ensure_ascii=False).replace("</", "<\\/")}
    html = re.sub(r"\{\{(\w+)\}\}", lambda m: str(T[m[1]]), html)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print(f"wrote {os.path.normpath(OUT)}  {len(html) / 1024:.0f} KB, prices to {ASOF.date()}")
