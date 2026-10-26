"""Verify what the real kiosk window shows: opens it (if not already up), waits, prints the slideshow state and any
JavaScript errors, then closes it again if it opened it. Uses Chrome's debugging port (127.0.0.1:9223, set by idle_kiosk.py).

    .venv/bin/python check_kiosk.py            # 12 s run
    .venv/bin/python check_kiosk.py 60         # watch a full slide change
"""
import json
import sys
import time
import urllib.request

import websocket

import idle_kiosk as k

secs = float(sys.argv[1]) if len(sys.argv) > 1 else 12
opened = None
try:
    urllib.request.urlopen("http://127.0.0.1:9223/json", timeout=2)
except Exception:
    opened = k.show()
    time.sleep(2)
try:
    pages = [t for t in json.load(urllib.request.urlopen("http://127.0.0.1:9223/json")) if t.get("type") == "page"]
    ws = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], timeout=30)
    ws.send(json.dumps({"id": 1, "method": "Runtime.enable"}))
    errs, t0 = [], time.time()
    ws.settimeout(1)
    while time.time() - t0 < secs:
        try:
            m = json.loads(ws.recv())
        except Exception:
            continue
        if m.get("method") == "Runtime.exceptionThrown":
            errs.append(m["params"]["exceptionDetails"]["exception"].get("description", "")[:200])
    ws.send(json.dumps({"id": 9, "method": "Runtime.evaluate", "params": {"returnByValue": True, "expression":
        "JSON.stringify({layers: document.querySelectorAll('#stage .layer').length,"
        " pips: document.getElementById('pips')?.innerText.replace(/\\n/g,' | '),"
        " slide: document.querySelector('#stage .layer.on')?.innerText.slice(0,90).replace(/\\n/g,' / ')})"}}))
    ws.settimeout(10)
    while True:
        r = json.loads(ws.recv())
        if r.get("id") == 9:
            print("state:", r["result"]["result"].get("value"))
            break
    print("errors:", errs or "none")
    ws.close()
finally:
    if opened:
        k.hide(opened)
