"""Monthly closes of large Indian stocks from TradingView, for the stock model in build_blog.py.

    python tv_stock_fetch.py            # writes stocks.csv (key,set,symbol,date,close,volume)

OLD is the Nifty 50 on 31 December 2007 (finmanac.blogspot.com/2008/01/what-is-s-cnx-nifty-what-constitutes.html, from
NSE), including names that later collapsed, merged or were delisted, so the test is not run on today's survivors only.
BAJAJHLDNG was then Bajaj Auto and TATACOMM was VSNL. STER is Sterlite; today's VEDL ticker carries Sesa Goa's history. NOW is today's large-company pool.
Prices are adjusted for splits and bonuses, not for dividends.
"""
import csv, os, time
from concurrent.futures import ThreadPoolExecutor

from tv_india_fetch import HERE, WORKERS, SymbolError, bar_date, fetch_retry

OLD = """ABB ACC AMBUJACEM BAJAJHLDNG BHARTIARTL BHEL BPCL CAIRN CIPLA DRREDDY GAIL GLAXO GRASIM HCLTECH HDFC HDFCBANK
HEROMOTOCO HINDALCO HINDUNILVR ICICIBANK IDEA INFY ITC LT M&M MARUTI NATIONALUM NTPC ONGC PNB RANBAXY RELIANCE RELINFRA
RCOM RPL SBIN SATYAMCOMP SAIL SIEMENS STER SUNPHARMA SUZLON TATAMOTORS TATAPOWER TATASTEEL TCS UNITECH TATACOMM WIPRO
ZEEL""".split()
NOW = """ADANIENT ADANIPORTS APOLLOHOSP ASIANPAINT AXISBANK BAJAJ-AUTO BAJFINANCE BAJAJFINSV BEL BHARTIARTL BOSCHLTD BRITANNIA
CIPLA COALINDIA COLPAL DABUR DIVISLAB DRREDDY EICHERMOT GRASIM HCLTECH HDFCBANK HDFCLIFE HEROMOTOCO HINDALCO HINDUNILVR
ICICIBANK INDIGO INFY ITC JSWSTEEL KOTAKBANK LT M&M MARICO MARUTI NESTLEIND NTPC ONGC PIDILITIND POWERGRID RELIANCE SBILIFE
SBIN SHREECEM SHRIRAMFIN SIEMENS SUNPHARMA TATACONSUM TATAPOWER TATASTEEL TCS TECHM TITAN TORNTPHARM TRENT ULTRACEMCO
WIPRO GODREJCP HAVELLS LUPIN AMBUJACEM BPCL GAIL""".split()


def get(tick):
    t = tick.replace("&", "_").replace("-", "_")  # TradingView spells M&M as M_M
    for sym in (f"NSE:{t}", f"BSE:{t}"):
        try:
            rows = fetch_retry(sym, "1M")
            time.sleep(1)
            print(f"OK   {tick:<12} {sym:<18} {len(rows):>4} from {bar_date(rows[0][0])} to {bar_date(rows[-1][0])}", flush=True)
            return tick, sym, rows
        except SymbolError as e:
            print(f"miss {tick:<12} {sym:<18} {str(e)[:80]}", flush=True)
            time.sleep(1)
    return tick, None, []


if __name__ == "__main__":
    ticks = list(dict.fromkeys(OLD + NOW))
    with ThreadPoolExecutor(WORKERS) as pool:
        res = list(pool.map(get, ticks))
    with open(os.path.join(HERE, "stocks.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["key", "set", "symbol", "date", "close", "volume"])
        for t, sym, rows in res:
            s = "+".join(n for n, l in (("old", OLD), ("now", NOW)) if t in l)
            w.writerows((t, s, sym, bar_date(b[0]), b[4], b[5]) for b in rows)
    print("missing:", [t for t, s, _ in res if not s])
