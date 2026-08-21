import sys
import json
import asyncio
import threading

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
import uvicorn

import engine

app = FastAPI()


@app.get("/")
def index():
    return HTMLResponse(PAGE)


@app.websocket("/ws")
async def ws(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            with engine.state_lock:
                payload = json.dumps({
                    "rows": engine.latest["rows"],
                    "rootcause": engine.latest["rootcause"],
                    "heal": engine.latest["heal"],
                    "hist": engine.latest["hist"],
                    "meta": engine.latest["meta"],
                })
            await websocket.send_text(payload)
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        pass


PAGE = """<!doctype html>
<html><head><meta charset="utf-8"><title>DualCore Watchdog</title>
<style>
  body{font-family:ui-monospace,Menlo,Consolas,monospace;background:#0d1117;color:#c9d1d9;margin:0;padding:20px}
  h1{font-size:18px;margin:0 0 4px}
  .meta{color:#8b949e;font-size:13px;margin-bottom:14px}
  table{border-collapse:collapse;width:100%;font-size:13px}
  th,td{text-align:right;padding:4px 10px;border-bottom:1px solid #21262d}
  th:last-child,td:last-child{text-align:left}
  tr.anom td{color:#ff7b72;font-weight:bold}
  .rc{margin:14px 0;padding:10px;background:#161b22;border-left:3px solid #d29922;color:#e3b341;font-size:13px;border-radius:4px;min-height:18px}
  .heal{margin:6px 0;padding:8px 10px;background:#161b22;border-left:3px solid #2ea043;color:#3fb950;font-size:13px;border-radius:4px;min-height:16px}
  canvas{background:#161b22;border-radius:6px;margin-top:14px}
  .dot{display:inline-block;width:8px;height:8px;border-radius:50%;background:#3fb950;margin-right:6px}
  .off{background:#f85149}
</style></head>
<body>
  <h1><span class="dot" id="live"></span>DualCore Watchdog</h1>
  <div class="meta" id="meta">connecting…</div>
  <div class="rc" id="rc">no contention detected</div>
  <div class="heal" id="heal"></div>
  <canvas id="chart" width="900" height="160"></canvas>
  <table><thead><tr><th>PID</th><th>CPU%</th><th>MEM(MB)</th><th>COMM</th></tr></thead>
  <tbody id="rows"></tbody></table>
<script>
const ws = new WebSocket(`ws://${location.host}/ws`);
const $ = id => document.getElementById(id);
ws.onopen = () => $('live').classList.remove('off');
ws.onclose = () => { $('live').classList.add('off'); $('meta').textContent='disconnected — Pi may be rebooting…'; };
ws.onmessage = ev => {
  const d = JSON.parse(ev.data);
  $('meta').textContent = `cores: ${d.meta.cores}  |  hw-reboot: ${d.meta.hw}  |  self-heal: ${d.meta.heal}`;
  $('rc').textContent = d.rootcause || 'no contention detected';
  $('heal').textContent = d.heal || '';
  $('rows').innerHTML = d.rows.map(r =>
    `<tr class="${r.anomaly?'anom':''}"><td>${r.pid}</td><td>${r.cpu_pct}</td><td>${r.rss_mb}</td><td>${r.comm}</td></tr>`
  ).join('');
  drawChart(d.hist);
};
function drawChart(hist){
  const c = $('chart'), ctx = c.getContext('2d');
  ctx.clearRect(0,0,c.width,c.height);
  const cpu = hist.cpu, cores = 4;
  const maxCpu = Math.max(cores*100, ...cpu, 1);
  ctx.strokeStyle = '#3fb950'; ctx.lineWidth = 2; ctx.beginPath();
  cpu.forEach((v,i)=>{
    const x = i/(59)*c.width, y = c.height - (v/maxCpu)*c.height;
    i? ctx.lineTo(x,y) : ctx.moveTo(x,y);
  });
  ctx.stroke();
  ctx.fillStyle = '#8b949e'; ctx.font = '11px monospace';
  ctx.fillText('total CPU%  (green)', 8, 14);
}
</script></body></html>
"""


if __name__ == "__main__":
    armed = "--arm-hardware-reboot" in sys.argv
    heal_live = "--heal" in sys.argv

    # run the monitor loop in a background thread
    t = threading.Thread(target=engine.run_loop, kwargs={"armed": armed, "heal_live": heal_live}, daemon=True)
    t.start()

    # serve the dashboard on all interfaces so your PC/phone can reach it over WiFi
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")
