"""Fetch the last few daily Nifty bars from TradingView and print the raw reply, to check the data by eye.

    pip install websocket-client
    python tv_sample.py
"""
import json, random, re, string
from datetime import datetime, timedelta, timezone
from websocket import create_connection

SYMBOL, BARS = "NSE:NIFTY", 5
IST = timezone(timedelta(hours=5, minutes=30))

ws = create_connection("wss://data.tradingview.com/socket.io/websocket",
                       header={"Origin": "https://data.tradingview.com"}, timeout=30)

def send(func, args):
    s = json.dumps({"m": func, "p": args}, separators=(",", ":"))
    ws.send(f"~m~{len(s)}~m~{s}")

chart = "cs_" + "".join(random.choices(string.ascii_lowercase, k=12))
send("set_auth_token", ["unauthorized_user_token"])
send("chart_create_session", [chart, ""])
send("resolve_symbol", [chart, "sym", "=" + json.dumps({"symbol": SYMBOL, "adjustment": "splits", "session": "regular"})])
send("create_series", [chart, "sds_1", "s1", "sym", "1D", BARS, ""])

bars, done = [], False
while not done:
    for frame in re.split(r"~m~\d+~m~", ws.recv())[1:]:
        if frame.startswith("~h~"):                      # heartbeat: echo it back
            ws.send(f"~m~{len(frame)}~m~{frame}")
            continue
        msg = json.loads(frame)
        if msg.get("m") in ("symbol_error", "series_error", "critical_error"):
            raise SystemExit(frame)
        if msg.get("m") == "timescale_update":
            bars = msg["p"][1]["sds_1"]["s"]
        done = done or msg.get("m") == "series_completed"
ws.close()

print("RAW")
for b in bars:
    print(json.dumps(b))
print("\nPARSED\ndate          open      high       low     close")
for b in bars:
    t, o, h, l, c = b["v"][:5]
    print(f"{datetime.fromtimestamp(t, IST):%Y-%m-%d}" + "".join(f"{x:10.2f}" for x in (o, h, l, c)))
