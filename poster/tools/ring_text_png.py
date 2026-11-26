"""Renders only the curved text on the gateway ring (from poster.html) to a transparent PNG.

Google Slides cannot show curved (WordArt) text, so the PowerPoint/Slides version places this
picture over the native ring shape. Writes tools/ring_text.png and tools/ring_text.json (where
to place it, in poster pixels).

    python tools/ring_text_png.py <scratch dir for a temporary Chrome profile>
"""
import asyncio
import base64
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import websockets

HERE = Path(__file__).resolve().parent.parent
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PORT = 9338
SCALE = 4


def page_html(svg_markup, width):
    svg = re.sub(r"<text([^>]*)><textPath", r'<text class="ringtext"\1><textPath', svg_markup, count=1)
    return f"""<!doctype html><html><head><meta charset="utf-8">
<link href="https://fonts.googleapis.com/css2?family=Archivo+Black&family=Mulish:wght@400;600;700;800;900&display=swap" rel="stylesheet">
<style>html,body{{margin:0;background:transparent}} svg{{display:block;width:{width}px;height:auto;font-family:"Mulish",sans-serif}}
svg > *:not(defs):not(.ringtext){{display:none}}</style></head><body>{svg}</body></html>"""


async def capture(url, clip, out_png):
    tgt = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{PORT}/json/new?about:blank", method="PUT")))
    async with websockets.connect(tgt["webSocketDebuggerUrl"], max_size=None) as ws:
        n = 0

        async def call(m, **p):
            nonlocal n
            n += 1
            i = n
            await ws.send(json.dumps({"id": i, "method": m, "params": p}))
            while True:
                r = json.loads(await ws.recv())
                if r.get("id") == i:
                    return r.get("result", {})

        await call("Emulation.setDeviceMetricsOverride", width=1400, height=1100, deviceScaleFactor=SCALE, mobile=False)
        await call("Emulation.setDefaultBackgroundColorOverride", color={"r": 0, "g": 0, "b": 0, "a": 0})
        await call("Page.navigate", url=url)
        await asyncio.sleep(2.5)
        await call("Runtime.evaluate", expression="document.fonts.ready.then(()=>1)", awaitPromise=True)
        await asyncio.sleep(0.5)
        shot = await call("Page.captureScreenshot", format="png", clip={**clip, "scale": 1}, captureBeyondViewport=True)
        out_png.write_bytes(base64.b64decode(shot["data"]))


def main(scratch):
    layout = json.loads((HERE / "tools" / "layout.json").read_text())
    svg_entry = next(s for s in layout["svgs"] if any(p["tag"] == "ringtext" for p in s["prims"]))
    ring = next(p for p in svg_entry["prims"] if p["tag"] == "ringtext")
    sx, sy, sw, _ = svg_entry["rect"]
    markup = re.search(r'<svg viewBox="0 0 1060 \d+".*?</svg>', (HERE / "poster.html").read_text(), flags=re.S).group(0)
    html = Path(scratch) / "ring_text_page.html"
    html.write_text(page_html(markup, sw))
    half = ring["r"] + 42
    cx, cy = ring["cx"] - sx, ring["cy"] - sy
    clip = {"x": cx - half, "y": cy - half, "width": 2 * half, "height": 2 * half}
    prof = Path(scratch) / "ring_chrome_profile"
    proc = subprocess.Popen([CHROME, "--headless=new", "--disable-gpu", f"--remote-debugging-port={PORT}",
                             f"--user-data-dir={prof}", "about:blank"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        time.sleep(2)
        asyncio.run(capture(html.as_uri(), clip, HERE / "tools" / "ring_text.png"))
    finally:
        proc.terminate()
    rect = [ring["cx"] - half, ring["cy"] - half, 2 * half, 2 * half]
    (HERE / "tools" / "ring_text.json").write_text(json.dumps({"rect": rect}))
    print("ring text picture:", HERE / "tools" / "ring_text.png", "placed at", [round(v, 1) for v in rect])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp")
