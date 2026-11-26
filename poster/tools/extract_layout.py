"""Measures the rendered poster for build_pptx.py and writes tools/layout.json.

Opens poster.html in headless Chrome at A0 landscape (4494 x 3179 CSS px), waits for the web
fonts, runs tools/extract_layout.js in the page and saves the JSON it returns.

    python tools/extract_layout.py
"""
import asyncio
import json
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import websockets

HERE = Path(__file__).resolve().parent.parent          # poster/
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = 9336
PAGE = (4494, 3179)


async def measure(url, script):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")
    target = json.load(urllib.request.urlopen(req))
    async with websockets.connect(target["webSocketDebuggerUrl"], max_size=None) as ws:
        n = 0

        async def call(method, **params):
            nonlocal n
            n += 1
            i = n
            await ws.send(json.dumps({"id": i, "method": method, "params": params}))
            while True:
                r = json.loads(await ws.recv())
                if r.get("id") == i:
                    return r.get("result", {})

        await call("Emulation.setDeviceMetricsOverride", width=PAGE[0], height=PAGE[1], deviceScaleFactor=1, mobile=False)
        await call("Page.navigate", url=url)
        await asyncio.sleep(3)
        await call("Runtime.evaluate", expression="document.fonts.ready.then(()=>1)", awaitPromise=True)
        await asyncio.sleep(1)
        r = await call("Runtime.evaluate", expression=script, returnByValue=True)
        return (r.get("result") or {}).get("value"), r


def main():
    script = (HERE / "tools" / "extract_layout.js").read_text()
    with tempfile.TemporaryDirectory() as profile:
        chrome = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--remote-debugging-port={PORT}",
                                   f"--user-data-dir={profile}", "about:blank"],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            time.sleep(2)
            value, raw = asyncio.run(measure((HERE / "poster.html").as_uri(), script))
        finally:
            chrome.terminate()
            chrome.wait()
    if not value:
        sys.exit("measurement failed: " + json.dumps(raw)[:1500])
    out = HERE / "tools" / "layout.json"
    out.write_text(value)
    d = json.loads(value)
    print("wrote", out, "| page", d["page"], "fonts ready", d["fontsReady"], "| boxes", len(d["boxes"]),
          "texts", len(d["texts"]), "images", len(d["images"]), "svgs", len(d["svgs"]))


if __name__ == "__main__":
    main()
