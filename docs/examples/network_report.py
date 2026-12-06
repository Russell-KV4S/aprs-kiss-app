#!/usr/bin/env python3
"""How the stations reach this station: by radio alone or with the internet on the way – and which of them would be
left with the internet down. An example of a script of one's own for the APRS & Packet API (docs/API.md).

    APRS_API_KEY=… python3 network_report.py [hours] [--ask]

--ask also sends ?APRSP (position query) by radio to each station heard by radio alone, over the path back – one
every 30 seconds, at most 10 (the API's limit): needs Settings › API › Also send messages and queries, and TX on.
Only the standard library.
"""

import json
import os
import sys
import time
import urllib.request

API = os.environ.get("APRS_API", "http://127.0.0.1:8765/api/v1")
KEY = os.environ.get("APRS_API_KEY", "")
NAMES = {"direct": "directly by radio", "digi": "by radio via digipeaters", "rf_igate": "by radio from an iGate",
         "gated": "internet only, on the air elsewhere", "internet": "internet only, never on the air"}


def call(method, path, body=None):
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    seconds = int(float(args[0]) * 3600) if args else 3600
    net = call("GET", f"/network?seconds={seconds}")
    print(f"{net['total']} stations in {seconds / 3600:g} h, {net['rf_only']} of them by radio alone\n")
    for cat, n in net["counts"].items():
        print(f"  {NAMES[cat]:<40} {n:>4}")
    if net["digipeaters"]:
        print("\nDigipeaters bringing stations:")
        for d in net["digipeaters"]:
            print(f"  {d['call']:<10} {d['stations']:>4}")
    rf = [s for s in call("GET", f"/stations?seconds={seconds}") if s["category"] in ("direct", "digi")]
    print("\nStill heard with the internet down:")
    for s in rf:
        print(f"  {s['call']:<10} {('via ' + ','.join(s['digis'])) if s['digis'] else 'direct':<30} "
              f"path back: {s['reply_path'] or '(none)'}")
    if "--ask" in sys.argv:
        for s in rf[:10]:
            sent = call("POST", "/send", {"to": s["call"], "text": "?APRSP", "via": "radio",
                                          "path": s["reply_path"], "ack": False})
            print(f"  asked {sent['to']} over {sent['path'] or 'no digipeater'}")
            time.sleep(30)  # the frequency is shared: slowly


if __name__ == "__main__":
    main()
