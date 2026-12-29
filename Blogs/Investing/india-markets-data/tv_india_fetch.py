"""Download Indian market history from TradingView's websocket price feed.

Same protocol as tvdata.py / tv_download.py, no Streamlit, no pandas.

    pip install websocket-client
    python tv_india_fetch.py

Writes next to this script:
    monthly.csv   key,group,name,symbol,date,open,high,low,close,volume   (full history)
    daily.csv     same columns, daily bars (as far back as TradingView serves)
    symbols.json  which TradingView symbol each series resolved to, bar counts, failures
"""
import csv, json, os, random, re, string, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from websocket import create_connection

WS_URL = "wss://data.tradingview.com/socket.io/websocket"
IST = timezone(timedelta(hours=5, minutes=30))
BARS = 20000
WORKERS = 4  # parallel downloads; keep low, TradingView throttles
HERE = os.path.dirname(os.path.abspath(__file__))

# key, group, display name, candidate TradingView symbols (first that resolves wins)
SERIES = [
    # ---- broad market / size ----
    ("nifty50",      "broad", "Nifty 50",              ["NSE:NIFTY"]),
    ("sensex",       "broad", "BSE Sensex",            ["BSE:SENSEX"]),
    ("nifty500",     "broad", "Nifty 500",             ["NSE:CNX500"]),
    ("nifty100",     "size",  "Nifty 100 (large cap)", ["NSE:CNX100"]),
    ("niftynext50",  "size",  "Nifty Next 50",         ["NSE:NIFTYJR"]),
    ("midcap100",    "size",  "Nifty Midcap 100",      ["NSE:CNXMIDCAP"]),
    ("midcap150",    "size",  "Nifty Midcap 150",      ["NSE:NIFTYMIDCAP150", "NSE:NIFTY_MIDCAP_150"]),
    ("smallcap100",  "size",  "Nifty Smallcap 100",    ["NSE:CNXSMALLCAP"]),
    ("smallcap250",  "size",  "Nifty Smallcap 250",    ["NSE:NIFTYSMLCAP250", "NSE:NIFTY_SMLCAP_250"]),
    ("microcap250",  "size",  "Nifty Microcap 250",    ["NSE:NIFTY_MICROCAP250", "NSE:NIFTYMICROCAP250"]),
    # ---- sectors ----
    ("bank",         "sector", "Bank",                ["NSE:BANKNIFTY"]),
    ("pvtbank",      "sector", "Private Bank",        ["NSE:NIFTYPVTBANK", "NSE:NIFTY_PVT_BANK"]),
    ("psubank",      "sector", "PSU Bank",            ["NSE:CNXPSUBANK"]),
    ("finserv",      "sector", "Financial Services",  ["NSE:CNXFINANCE"]),
    ("it",           "sector", "IT",                  ["NSE:CNXIT"]),
    ("auto",         "sector", "Auto",                ["NSE:CNXAUTO"]),
    ("fmcg",         "sector", "FMCG",                ["NSE:CNXFMCG"]),
    ("pharma",       "sector", "Pharma",              ["NSE:CNXPHARMA"]),
    ("healthcare",   "sector", "Healthcare",          ["NSE:NIFTY_HEALTHCARE"]),
    ("metal",        "sector", "Metal",               ["NSE:CNXMETAL"]),
    ("realty",       "sector", "Realty",              ["NSE:CNXREALTY"]),
    ("energy",       "sector", "Energy",              ["NSE:CNXENERGY"]),
    ("oilgas",       "sector", "Oil & Gas",           ["NSE:NIFTY_OIL_AND_GAS"]),
    ("infra",        "sector", "Infrastructure",      ["NSE:CNXINFRA"]),
    ("media",        "sector", "Media",               ["NSE:CNXMEDIA"]),
    ("pse",          "sector", "PSE (public sector)", ["NSE:CNXPSE"]),
    ("cpse",         "sector", "CPSE",                ["NSE:CPSE"]),
    ("mnc",          "sector", "MNC",                 ["NSE:CNXMNC"]),
    ("consumption",  "sector", "Consumption",         ["NSE:CNXCONSUMPTION"]),
    ("durables",     "sector", "Consumer Durables",   ["NSE:NIFTY_CONSR_DURBL"]),
    ("commodities",  "sector", "Commodities",         ["NSE:CNXCOMMODITIES"]),
    ("services",     "sector", "Services",            ["NSE:CNXSERVICE"]),
    ("defence",      "sector", "Defence",             ["NSE:NIFTY_IND_DEFENCE"]),
    ("vix",          "risk",   "India VIX",           ["NSE:INDIAVIX"]),
    # ---- other assets (INR where possible) ----
    ("gold_inr",     "asset", "Gold (INR)",           ["FX_IDC:XAUINR", "MCX:GOLD1!"]),
    ("silver_inr",   "asset", "Silver (INR)",         ["FX_IDC:XAGINR", "MCX:SILVER1!"]),
    ("gold_usd",     "asset", "Gold (USD)",           ["TVC:GOLD", "OANDA:XAUUSD"]),
    ("silver_usd",   "asset", "Silver (USD)",         ["TVC:SILVER", "OANDA:XAGUSD"]),
    ("brent_usd",    "asset", "Brent crude (USD)",    ["TVC:UKOIL"]),
    ("usdinr",       "asset", "USD/INR",              ["FX_IDC:USDINR"]),
    ("in10y",        "asset", "India 10Y G-Sec yield",["TVC:IN10Y"]),
    ("goldbees",     "asset", "Gold ETF (GOLDBEES)",  ["NSE:GOLDBEES"]),
    ("liquidbees",   "asset", "Liquid ETF (LIQUIDBEES)", ["NSE:LIQUIDBEES"]),
    ("gsec_etf",     "asset", "G-Sec ETF (long gilt)",["NSE:LTGILTBEES", "NSE:GILT5YBEES"]),
    ("sp500",        "asset", "S&P 500 (USD)",        ["TVC:SPX", "SP:SPX"]),
    ("nasdaq100",    "asset", "Nasdaq 100 (USD)",     ["NASDAQ:NDX", "TVC:NDX"]),
    ("btc_usd",      "asset", "Bitcoin (USD)",        ["BITSTAMP:BTCUSD", "COINBASE:BTCUSD"]),
]


class SymbolError(Exception):
    pass


def session_id(prefix):
    return prefix + "".join(random.choice(string.ascii_lowercase) for _ in range(12))


def send(ws, func, args):
    s = json.dumps({"m": func, "p": args}, separators=(",", ":"))
    ws.send(f"~m~{len(s)}~m~{s}")


def frames(raw):
    return re.split(r"~m~\d+~m~", raw)[1:]


def fetch(symbol, resolution, bars=BARS, timeout=30):
    """Return list of (ts, o, h, l, c, v) for one symbol, or raise."""
    ws = create_connection(WS_URL, header={"Origin": "https://data.tradingview.com"}, timeout=timeout)
    try:
        cs = session_id("cs_")
        send(ws, "set_auth_token", ["unauthorized_user_token"])
        send(ws, "chart_create_session", [cs, ""])
        send(ws, "resolve_symbol", [cs, "sds_sym_1",
             "=" + json.dumps({"symbol": symbol, "adjustment": "splits", "session": "regular"})])
        send(ws, "create_series", [cs, "sds_1", "s1", "sds_sym_1", resolution, bars, ""])
        rows, deadline = {}, time.time() + 90
        while time.time() < deadline:
            raw = ws.recv()
            for fr in frames(raw):
                if fr.startswith("~h~"):
                    ws.send(f"~m~{len(fr)}~m~{fr}")
                    continue
                try:
                    msg = json.loads(fr)
                except ValueError:
                    continue
                m = msg.get("m")
                if m in ("symbol_error", "series_error", "critical_error", "protocol_error"):
                    raise SymbolError(f"{m}: {json.dumps(msg.get('p'))[:160]}")
                if m == "timescale_update":
                    for val in msg["p"][1].values():
                        if isinstance(val, dict) and isinstance(val.get("s"), list):
                            for bar in val["s"]:
                                v = bar["v"]
                                rows[v[0]] = tuple(v[:6]) + (0,) * (6 - len(v[:6]))
                if m == "series_completed":
                    return [rows[k] for k in sorted(rows)]
        raise TimeoutError("no series_completed in 90s")
    finally:
        try:
            ws.close()
        except Exception:
            pass


def fetch_retry(symbol, resolution):
    last = None
    for attempt in range(4):
        try:
            return fetch(symbol, resolution)
        except SymbolError:
            raise
        except Exception as e:  # network / throttle: back off and retry
            last = e
            wait = 30 if "429" in str(e) or "too many" in str(e).lower() else 5 * (attempt + 1)
            print(f"      retry {attempt + 1} after {wait}s ({e})", flush=True)
            time.sleep(wait)
    raise last


def bar_date(ts):
    # timedelta arithmetic: datetime.fromtimestamp() fails on Windows for pre-1970 bars
    return (datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(seconds=ts)).astimezone(IST).strftime("%Y-%m-%d")


def download(series):
    """Fetch one SERIES entry. Returns (key, info, {"M": rows, "D": rows})."""
    key, group, name, candidates = series
    info = {"group": group, "name": name, "symbol": None, "tried": {}}
    for sym in candidates:
        try:
            monthly = fetch_retry(sym, "1M")
            if len(monthly) < 12:
                raise SymbolError(f"only {len(monthly)} monthly bars")
            time.sleep(1.0)
            try:
                daily = fetch_retry(sym, "1D")
            except Exception as e:
                daily, info["daily_error"] = [], str(e)
            rows = {res: [(key, group, name, sym, bar_date(b[0]), *b[1:]) for b in bars]
                    for res, bars in (("M", monthly), ("D", daily))}
            first = bar_date(monthly[0][0])[:7]
            dfirst = bar_date(daily[0][0]) if daily else "-"
            info.update(symbol=sym, monthly_bars=len(monthly), daily_bars=len(daily),
                        first_month=first, first_day=dfirst)
            print(f"OK   {key:<13} {sym:<24} monthly {len(monthly):>4} from {first}   daily {len(daily):>5} from {dfirst}", flush=True)
            return key, info, rows
        except Exception as e:
            info["tried"][sym] = str(e)
            print(f"miss {key:<13} {sym:<24} {e}", flush=True)
        time.sleep(1.0)
    return key, info, {"M": [], "D": []}


def main():
    """No arguments: refresh everything. With keys: refresh only those, keep the rest of the CSVs."""
    only = set(sys.argv[1:])
    todo = [s for s in SERIES if not only or s[0] in only]
    with ThreadPoolExecutor(WORKERS) as pool:
        results = {key: (info, rows) for key, info, rows in pool.map(download, todo)}

    order = [s[0] for s in SERIES]
    report = {}
    spath = os.path.join(HERE, "symbols.json")
    if only and os.path.exists(spath):
        with open(spath, encoding="utf-8") as f:
            report = {k: v for k, v in json.load(f)["series"].items() if k in order}
    report.update({k: info for k, (info, _) in results.items()})
    report = {k: report[k] for k in order if k in report}

    hdr = ["key", "group", "name", "symbol", "date", "open", "high", "low", "close", "volume"]
    for res, fname in (("M", "monthly.csv"), ("D", "daily.csv")):
        path, bykey = os.path.join(HERE, fname), {}
        if only and os.path.exists(path):
            with open(path, newline="", encoding="utf-8") as f:
                for row in list(csv.reader(f))[1:]:
                    bykey.setdefault(row[0], []).append(row)
        for k, (_, rows) in results.items():
            if rows[res]:  # a failed refresh keeps the previous rows
                bykey[k] = rows[res]
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(hdr)
            for k in order:
                w.writerows(bykey.get(k, []))
    with open(spath, "w", encoding="utf-8") as f:
        json.dump({"fetched_at": datetime.now(IST).isoformat(timespec="seconds"), "series": report}, f, indent=2)
    missing = [k for k, (info, _) in results.items() if not info["symbol"]]
    print(f"\n{len(results) - len(missing)}/{len(results)} series downloaded. Missing: {missing or 'none'}")


if __name__ == "__main__":
    main()
