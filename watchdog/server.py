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


@app.post("/config/pressure/{value}")
def set_pressure(value: float):
    # value comes as percent (e.g. 60) -> ratio 0.60
    with engine.state_lock:
        engine.config["pressure_ratio"] = max(0.05, min(1.5, value / 100.0))
    return {"pressure_ratio": engine.config["pressure_ratio"]}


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
                    "percore": engine.latest["percore"],
                    "mem": engine.latest["mem"],
                    "temp": engine.latest["temp"],
                    "watchdog": engine.latest["watchdog"],
                    "incidents": engine.latest["incidents"],
                    "alert": engine.latest["alert"],
                    "meta": engine.latest["meta"],
                    "pressure_ratio": engine.config["pressure_ratio"],
                })
                # clear one-shot alert after sending
                engine.latest["alert"] = None
            await websocket.send_text(payload)
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        pass


PAGE = r"""<!doctype html>
<html lang="en"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>DualCore Watchdog</title>
<style>
  :root{
    --bg:#0a0e14; --panel:#111722; --panel2:#0d131d; --line:#1e2733;
    --ink:#e6edf3; --dim:#8b98a9; --faint:#5a6675;
    --cpu:#39a0ed; --cpu-fill:rgba(57,160,237,.18);
    --mem:#b57edc; --mem-fill:rgba(181,126,220,.16);
    --ok:#3fb950; --warn:#d29922; --bad:#f85149;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
    font-family:ui-sans-serif,-apple-system,Segoe UI,Roboto,sans-serif;font-size:13px}
  .wrap{max-width:1120px;margin:0 auto;padding:16px}
  header{display:flex;align-items:center;justify-content:space-between;
    padding:6px 2px 14px;border-bottom:1px solid var(--line);margin-bottom:16px}
  .brand{position:absolute;left:50%;transform:translateX(-50%);text-align:center}
  .brand .name{font-weight:700;letter-spacing:.5px;font-size:16px}
  .brand .sub{color:var(--faint);font-size:11px;letter-spacing:2px;text-transform:uppercase}
  header{position:relative}
  .status{display:flex;align-items:center;gap:8px;font-size:12px;color:var(--dim)}
  .dot{width:9px;height:9px;border-radius:50%;background:var(--ok);box-shadow:0 0 8px var(--ok)}
  .dot.off{background:var(--bad);box-shadow:0 0 8px var(--bad)}
  .rightmeta{font-size:11px;color:var(--faint);text-align:right;line-height:1.5}
  .tempbadge{display:inline-block;font-size:13px;font-weight:700;padding:3px 10px;border-radius:20px;
    margin-bottom:4px;font-variant-numeric:tabular-nums;border:1px solid var(--line)}
  .tempbadge.normal{color:var(--ok);border-color:rgba(63,185,80,.4);background:rgba(63,185,80,.08)}
  .tempbadge.warm{color:var(--warn);border-color:rgba(210,153,34,.4);background:rgba(210,153,34,.08)}
  .tempbadge.hot{color:var(--bad);border-color:rgba(248,81,73,.5);background:rgba(248,81,73,.12);animation:pulse 1.2s infinite}
  .tempbadge.unknown{color:var(--faint)}
  .grid{display:grid;grid-template-columns:1fr 1fr;gap:14px}
  .panel{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px}
  .panel h2{margin:0 0 4px;font-size:12px;font-weight:600;color:var(--dim);
    text-transform:uppercase;letter-spacing:.8px;display:flex;justify-content:space-between}
  .panel h2 .val{color:var(--ink);font-variant-numeric:tabular-nums}
  canvas{width:100%;height:150px;display:block;background:var(--panel2);border-radius:6px;margin-top:6px}
  .cores{display:flex;gap:6px;margin-top:10px}
  .core{flex:1;text-align:center}
  .corebar{height:44px;background:var(--panel2);border-radius:4px;position:relative;overflow:hidden}
  .corefill{position:absolute;bottom:0;left:0;right:0;background:linear-gradient(var(--cpu),#1c6fb0);transition:height .3s}
  .core span{font-size:10px;color:var(--faint)}
  .wd{display:flex;align-items:center;gap:14px;margin-top:4px}
  .wd .ring{--pct:100}
  .wd .big{font-size:26px;font-weight:700;font-variant-numeric:tabular-nums}
  .wd .lbl{font-size:11px;color:var(--faint)}
  .full{grid-column:1 / -1}
  table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums}
  th,td{padding:6px 10px;border-bottom:1px solid var(--line);text-align:left}
  th{color:var(--dim);font-size:11px;text-transform:uppercase;letter-spacing:.5px;cursor:pointer;user-select:none}
  th.num,td.num{text-align:right}
  th.sorted{color:var(--cpu)}
  tr.anom td{color:var(--bad);font-weight:600}
  .rc{padding:10px 12px;background:#1a1206;border-left:3px solid var(--warn);
    color:#e3b341;border-radius:6px;font-size:12px;min-height:16px;margin-bottom:8px}
  .heal{padding:8px 12px;background:#08160c;border-left:3px solid var(--ok);
    color:#3fb950;border-radius:6px;font-size:12px;min-height:14px}
  .log{max-height:200px;overflow:auto;font-size:12px}
  .log .row{display:flex;gap:10px;padding:5px 2px;border-bottom:1px solid var(--line)}
  .log .t{color:var(--faint);font-variant-numeric:tabular-nums}
  .log .c{color:var(--bad);font-weight:600}
  .log .a{color:var(--dim);margin-left:auto}
  .slider{display:flex;align-items:center;gap:10px;margin-top:6px}
  input[type=range]{flex:1;accent-color:var(--cpu)}
  .toast-wrap{position:fixed;top:16px;right:16px;display:flex;flex-direction:column;gap:8px;z-index:50}
  .toast{background:var(--panel);border:1px solid var(--warn);border-left:4px solid var(--warn);
    padding:10px 14px;border-radius:8px;font-size:13px;color:var(--ink);
    box-shadow:0 6px 24px rgba(0,0,0,.4);animation:slidein .25s ease;max-width:320px}
  .toast .tt{color:var(--warn);font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.5px}
  @keyframes slidein{from{opacity:0;transform:translateX(20px)}to{opacity:1;transform:none}}
  .wdwarn{display:none;margin-top:10px;padding:8px 12px;border-radius:6px;font-size:12px;
    font-weight:600;color:#fff;background:rgba(248,81,73,.15);border:1px solid var(--bad);
    color:var(--bad);text-align:center}
  .wdwarn.show{display:block;animation:pulse 1s ease-in-out infinite}
  @keyframes pulse{0%,100%{opacity:1}50%{opacity:.45}}
  @media(max-width:760px){.grid{grid-template-columns:1fr}}
</style></head>
<body>
<div class="toast-wrap" id="toasts"></div>
<div class="wrap">
  <header>
    <div class="status"><span class="dot off" id="dot"></span><span id="statustext">connecting…</span></div>
    <div class="brand"><div class="name">DUALCORE</div><div class="sub">watchdog</div></div>
    <div class="rightmeta"><div id="tempbadge" class="tempbadge">—</div><div id="rightmeta"></div></div>
  </header>

  <div class="grid">
    <div class="panel">
      <h2>CPU <span class="val" id="cpuval">—</span></h2>
      <canvas id="cpuChart"></canvas>
      <div class="cores" id="cores"></div>
    </div>
    <div class="panel">
      <h2>Memory <span class="val" id="memval">—</span></h2>
      <canvas id="memChart"></canvas>
      <div style="margin-top:10px;font-size:12px;color:var(--dim)" id="memdetail"></div>
    </div>

    <div class="panel">
      <h2>Hardware watchdog <span class="val" id="wdmode">—</span></h2>
      <div class="wd">
        <div><div class="big" id="wdremain">—</div><div class="lbl">seconds to reset</div></div>
        <div style="flex:1">
          <div class="lbl">timeout: <span id="wdtimeout">—</span>s &nbsp;·&nbsp; since last pet: <span id="wdsince">—</span>s</div>
          <div style="height:8px;background:var(--panel2);border-radius:4px;margin-top:8px;overflow:hidden">
            <div id="wdbar" style="height:100%;background:var(--ok);width:100%;transition:width .15s linear"></div>
          </div>
        </div>
      </div>
      <div id="wdwarn" class="wdwarn">⚠ Watchdog not being petted — reboot imminent</div>
    </div>
    <div class="panel">
      <h2>Sensitivity <span class="val" id="pval">—</span></h2>
      <div class="lbl" style="color:var(--faint);font-size:11px">Heal when total CPU pressure exceeds this share of all cores.</div>
      <div class="slider">
        <span style="color:var(--faint)">5%</span>
        <input type="range" id="pressure" min="5" max="120" value="60">
        <span style="color:var(--faint)">120%</span>
      </div>
    </div>

    <div class="panel full">
      <div class="rc" id="rc">System healthy — no contention detected.</div>
      <div class="heal" id="heal"></div>
    </div>

    <div class="panel full">
      <h2>Processes</h2>
      <table>
        <thead><tr>
          <th data-k="pid" class="num">PID</th>
          <th data-k="comm">Name</th>
          <th data-k="cpu_pct" class="num sorted">CPU %</th>
          <th data-k="rss_mb" class="num">Memory (MB)</th>
        </tr></thead>
        <tbody id="rows"></tbody>
      </table>
    </div>

    <div class="panel full">
      <h2>Incident log <span class="val" id="inccount"></span></h2>
      <div class="log" id="log"><div style="color:var(--faint);padding:8px 2px">No incidents yet.</div></div>
    </div>
  </div>
</div>

<script>
const $=id=>document.getElementById(id);
let sortKey="cpu_pct", sortDir=-1, lastData=null, seenAlertKey=null;

// watchdog local-countdown state
let wdLocal=15, wdTimeout=15, wdLastMsg=0, wdArmed=false, wsConnected=false;

// Ticks 10x/sec. Between server messages we decrement locally so the number
// falls smoothly. When the daemon dies (no messages), it keeps falling to 0 —
// visually showing the failsafe firing. On each server message render() re-snaps.
setInterval(()=>{
  const dt=(performance.now()-wdLastMsg)/1000;
  const shown=Math.max(0, wdLocal - dt);
  const el=$("wdremain"); if(!el)return;
  el.textContent=shown.toFixed(1);
  const pct=Math.max(0,Math.min(100,100*shown/(wdTimeout||15)));
  const bar=$("wdbar");
  if(bar){bar.style.width=pct+"%";
    bar.style.background = pct>50?getVar("--ok"):pct>20?getVar("--warn"):getVar("--bad");}
  // reboot-imminent warning: only meaningful when connection is lost or petting stopped
  const warn=$("wdwarn");
  const danger = shown<=6 && (!wsConnected || dt>2.5);
  if(warn)warn.classList.toggle("show", danger);
},100);

// ---- sortable headers ----
document.querySelectorAll("th").forEach(th=>{
  th.onclick=()=>{
    const k=th.dataset.k;
    if(sortKey===k){sortDir*=-1}else{sortKey=k;sortDir=(k==="comm")?1:-1}
    document.querySelectorAll("th").forEach(x=>x.classList.remove("sorted"));
    th.classList.add("sorted");
    if(lastData)renderRows(lastData.rows);
  };
});

// ---- pressure slider ----
$("pressure").addEventListener("change", e=>{
  fetch(`/config/pressure/${e.target.value}`,{method:"POST"});
});

// ---- charts (filled area, Task-Manager style) ----
function drawArea(canvas, data, maxVal, stroke, fill){
  const dpr=window.devicePixelRatio||1;
  const w=canvas.clientWidth,h=canvas.clientHeight;
  canvas.width=w*dpr;canvas.height=h*dpr;
  const ctx=canvas.getContext("2d");ctx.scale(dpr,dpr);
  ctx.clearRect(0,0,w,h);
  // grid
  ctx.strokeStyle="rgba(255,255,255,.05)";ctx.lineWidth=1;
  for(let i=1;i<6;i++){const y=h*i/6;ctx.beginPath();ctx.moveTo(0,y);ctx.lineTo(w,y);ctx.stroke();}
  for(let i=1;i<12;i++){const x=w*i/12;ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,h);ctx.stroke();}
  if(!data||data.length<2)return;
  const n=60, step=w/(n-1);
  const pts=data.slice(-n);
  const pad=n-pts.length;
  ctx.beginPath();
  pts.forEach((v,i)=>{const x=(i+pad)*step, y=h-(Math.min(v,maxVal)/maxVal)*h;i?ctx.lineTo(x,y):ctx.moveTo(x,y);});
  // fill under
  const lastX=(pts.length-1+pad)*step, firstX=pad*step;
  ctx.lineTo(lastX,h);ctx.lineTo(firstX,h);ctx.closePath();
  ctx.fillStyle=fill;ctx.fill();
  // stroke line
  ctx.beginPath();
  pts.forEach((v,i)=>{const x=(i+pad)*step, y=h-(Math.min(v,maxVal)/maxVal)*h;i?ctx.lineTo(x,y):ctx.moveTo(x,y);});
  ctx.strokeStyle=stroke;ctx.lineWidth=1.5;ctx.stroke();
}

function renderRows(rows){
  const sorted=[...rows].sort((a,b)=>{
    let A=a[sortKey],B=b[sortKey];
    if(typeof A==="string")return A.localeCompare(B)*sortDir;
    return (A-B)*sortDir;
  });
  $("rows").innerHTML=sorted.map(r=>
    `<tr class="${r.anomaly?'anom':''}">
      <td class="num">${r.pid}</td><td>${r.comm}</td>
      <td class="num">${r.cpu_pct}</td><td class="num">${r.rss_mb}</td></tr>`).join("");
}

function toast(alert){
  const key=alert.time+alert.text;
  if(key===seenAlertKey)return; seenAlertKey=key;
  const el=document.createElement("div");
  el.className="toast";
  el.innerHTML=`<div class="tt">Alert · ${alert.time}</div>${alert.text}`;
  $("toasts").appendChild(el);
  setTimeout(()=>{el.style.opacity=0;el.style.transition="opacity .4s";setTimeout(()=>el.remove(),400);},5000);
}

function render(d){
  lastData=d;
  const cores=d.meta.cores;
  // CPU
  $("cpuval").textContent=(d.hist.cpu.at(-1)??0).toFixed(0)+"% of "+(cores*100)+"%";
  drawArea($("cpuChart"), d.hist.cpu, cores*100, getVar("--cpu"), getVar("--cpu-fill"));
  // per-core bars
  $("cores").innerHTML=(d.percore||[]).map((v,i)=>
    `<div class="core"><div class="corebar"><div class="corefill" style="height:${Math.min(v,100)}%"></div></div><span>C${i}</span></div>`).join("");
  // Memory
  $("memval").textContent=d.mem.used_pct+"%";
  drawArea($("memChart"), d.hist.mem, 100, getVar("--mem"), getVar("--mem-fill"));
  $("memdetail").textContent=`${d.mem.used_mb} MB / ${d.mem.total_mb} MB in use`;
  // watchdog — store server truth; a local loop ticks it smoothly between messages
  const wd=d.watchdog;
  $("wdmode").textContent=wd.mode;
  $("wdtimeout").textContent=wd.timeout_s;
  wdTimeout=wd.timeout_s;
  wdLocal=wd.remaining_s;              // snap to server's real value on each message
  wdLastMsg=performance.now();
  wdArmed=(wd.mode==="ARMED");
  // sensitivity
  $("pval").textContent=Math.round(d.pressure_ratio*100)+"%";
  // rootcause + heal
  $("rc").textContent=d.rootcause||"System healthy — no contention detected.";
  $("heal").textContent=d.heal||"";
  // table
  renderRows(d.rows);
  // incident log
  $("inccount").textContent=d.incidents.length?`${d.incidents.length} total`:"";
  if(d.incidents.length){
    $("log").innerHTML=d.incidents.map(e=>
      `<div class="row"><span class="t">${e.time}</span><span class="c">${e.comm} (${e.pid})</span><span>${e.detail}</span><span class="a">${e.action}</span></div>`).join("");
  }
  // temperature badge
  const tb=$("tempbadge");
  if(d.temp && d.temp.celsius!=null){
    tb.textContent=`${d.temp.celsius.toFixed(1)}°C`;
    tb.className="tempbadge "+(d.temp.state||"normal");
  }else{
    tb.textContent="temp n/a";
    tb.className="tempbadge unknown";
  }
  // right meta
  $("rightmeta").innerHTML=`cores ${cores} · hw-reboot ${d.meta.hw} · self-heal ${d.meta.heal}`;
  // alert toast
  if(d.alert)toast(d.alert);
}

function getVar(n){return getComputedStyle(document.documentElement).getPropertyValue(n).trim();}

// ---- websocket with AUTO-RECONNECT ----
let ws=null, reconnectTimer=null;
function connect(){
  ws=new WebSocket(`ws://${location.host}/ws`);
  ws.onopen=()=>{
    wsConnected=true;
    clearInterval(reconnectTimer);reconnectTimer=null;
    $("dot").classList.remove("off");$("statustext").textContent="online";
  };
  ws.onmessage=ev=>render(JSON.parse(ev.data));
  ws.onclose=()=>{
    wsConnected=false;
    $("dot").classList.add("off");$("statustext").textContent="offline — reconnecting…";
    if(!reconnectTimer)reconnectTimer=setInterval(()=>{
      if(!ws||ws.readyState===WebSocket.CLOSED){try{connect();}catch(e){}}
    },1500);
  };
}
connect();
</script>
</body></html>
"""


if __name__ == "__main__":
    armed = "--arm-hardware-reboot" in sys.argv
    heal_live = "--heal" in sys.argv
    t = threading.Thread(target=engine.run_loop,
                         kwargs={"armed": armed, "heal_live": heal_live}, daemon=True)
    t.start()
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning")
