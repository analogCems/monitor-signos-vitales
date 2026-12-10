#!/usr/bin/env python3
"""Simulador de monitor multiparamétrico de signos vitales.

Solo usa la librería estándar de Python 3.8+ (Windows, Linux o macOS).

  python monitor_vital.py                  -> puerto 8080, abierto a la red local
  python monitor_vital.py --token CLAVE    -> exige token para cambiar valores
  python monitor_vital.py --port 9000

Pantallas:  /          monitor (ponerlo a pantalla completa con F11)
            /control   panel de control (desde cualquier PC, tablet o móvil)
API REST:   GET  /api/state            estado actual
            POST /api/state            {"hr":140,"spo2":88,"rhythm":"afib"}
            POST /api/preset/<nombre>  aplica un escenario
            GET  /api/events           flujo SSE con cambios en tiempo real
"""
import argparse, json, socket, threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote

RHYTHMS = {"sinus": "Ritmo sinusal", "afib": "Fibrilación auricular",
           "vtach": "Taquicardia ventricular", "vfib": "Fibrilación ventricular",
           "asystole": "Asistolia"}
NUM = {"hr": (0, 250), "spo2": (0, 100), "rr": (0, 60),
       "sys": (0, 260), "dia": (0, 160), "temp": (30, 43), "volume": (0, 100)}

def P(hr, spo2, rr, sys_, dia, temp, rhythm="sinus"):
    return dict(hr=hr, spo2=spo2, rr=rr, sys=sys_, dia=dia, temp=temp, rhythm=rhythm)

PRESETS = {
    "Normal": P(75, 98, 16, 120, 80, 36.8),
    "Taquicardia": P(140, 96, 24, 105, 65, 37.5),
    "Bradicardia": P(38, 95, 12, 95, 60, 36.5),
    "Hipoxia": P(110, 82, 30, 130, 85, 37.0),
    "Shock": P(130, 92, 28, 70, 40, 36.0),
    "Fiebre": P(105, 97, 22, 118, 74, 39.4),
    "Fibrilación auricular": P(120, 95, 20, 130, 85, 36.9, "afib"),
    "Taquicardia ventricular": P(190, 85, 26, 70, 40, 36.5, "vtach"),
    "Fibrilación ventricular": P(0, 0, 0, 0, 0, 36.5, "vfib"),
    "Asistolia": P(0, 0, 0, 0, 0, 36.5, "asystole"),
}

state = dict(PRESETS["Normal"], patient="Paciente de simulación", alarms=True, jitter=True, volume=50)
cond = threading.Condition()
version = 0
TOKEN = ""

def update(changes):
    global version
    with cond:
        for k, v in changes.items():
            if k in NUM:
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    continue
                lo, hi = NUM[k]
                v = min(hi, max(lo, v))
                state[k] = round(v, 1) if k == "temp" else int(round(v))
            elif k == "rhythm" and v in RHYTHMS:
                state[k] = v
            elif k == "patient":
                state[k] = str(v)[:40]
            elif k in ("alarms", "jitter"):
                state[k] = bool(v)
        version += 1
        cond.notify_all()

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Token")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        path = urlparse(self.path).path
        if path in ("/", "/monitor"):
            self._send(200, MONITOR_HTML, "text/html; charset=utf-8")
        elif path == "/control":
            self._send(200, CONTROL_HTML, "text/html; charset=utf-8")
        elif path == "/api/state":
            with cond:
                self._send(200, json.dumps(state))
        elif path == "/api/presets":
            self._send(200, json.dumps(list(PRESETS)))
        elif path == "/api/events":
            self._events()
        else:
            self._send(404, '{"error":"no encontrado"}')

    def _events(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        seen = -1
        try:
            while True:
                with cond:
                    if version == seen:
                        cond.wait(15)
                    v, data = version, json.dumps(state)
                msg = f"data: {data}\n\n" if v != seen else ": ping\n\n"
                seen = v
                self.wfile.write(msg.encode("utf-8"))
                self.wfile.flush()
        except OSError:
            pass

    def do_POST(self):
        if TOKEN and self.headers.get("X-Token", "") != TOKEN:
            return self._send(401, '{"error":"token inválido"}')
        path = urlparse(self.path).path
        n = min(int(self.headers.get("Content-Length") or 0), 4096)
        raw = self.rfile.read(n) if n else b"{}"
        if path == "/api/state":
            try:
                body = json.loads(raw or b"{}")
                assert isinstance(body, dict)
            except (ValueError, AssertionError):
                return self._send(400, '{"error":"JSON inválido"}')
            update(body)
        elif path.startswith("/api/preset/"):
            name = unquote(path[len("/api/preset/"):])
            if name not in PRESETS:
                return self._send(404, '{"error":"escenario desconocido"}')
            update(PRESETS[name])
        else:
            return self._send(404, '{"error":"no encontrado"}')
        with cond:
            self._send(200, json.dumps(state))

MONITOR_HTML = r"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Monitor de signos vitales</title>
<style>
*{box-sizing:border-box;margin:0}
html,body{height:100%;background:#000;color:#cfd6da;font-family:Bahnschrift,"Segoe UI",Arial,sans-serif;overflow:hidden}
.app{display:grid;grid-template-rows:34px 1fr;height:100%}
header{display:flex;align-items:stretch;background:#1a1e22;border-bottom:1px solid #2c343a;font-size:14px}
header>*{display:flex;align-items:center;padding:0 14px}
#bed{background:#2c343a;font-weight:700;color:#fff}
#name{font-weight:600;color:#fff}#rh{color:#9aa7ae}
#banner{flex:1;justify-content:center;font-weight:700;letter-spacing:.04em}
#banner.hi{background:#d62d2d;color:#fff;animation:bl 1s steps(2) infinite}
#banner.med{background:#e8c500;color:#000}
#clock{font-variant-numeric:tabular-nums;color:#fff}
@keyframes bl{50%{opacity:.4}}
button{background:#2c343a;color:#e8eef0;border:0;padding:0 12px;font:inherit;cursor:pointer}
main{display:grid;grid-template-columns:1fr 300px;min-height:0}
.waves{display:grid;grid-template-rows:5fr 3fr 2fr;min-height:0}
.wave{position:relative;border-bottom:1px solid #20282d;min-height:0}
.wave canvas{position:absolute;inset:0;width:100%;height:100%}
.wave span{position:absolute;left:10px;top:6px;font-size:14px;font-weight:700}
.wave em{position:absolute;left:10px;bottom:6px;font-size:12px;font-style:normal;color:#7c8a92}
.nums{display:grid;grid-template-rows:repeat(5,1fr);border-left:1px solid #2c343a;min-height:0}
.tile{padding:6px 14px;border-bottom:1px solid #2c343a;display:flex;flex-direction:column;justify-content:center}
.lab{display:flex;gap:8px;align-items:baseline;font-weight:700;font-size:15px}
.lab u{text-decoration:none;font-weight:400;font-size:12px;color:#8a979e}
.lab em{margin-left:auto;font-style:normal;font-weight:400;font-size:12px;line-height:1.15;text-align:right;color:#8a979e}
.tile b{font-size:clamp(36px,8vh,84px);line-height:1;font-weight:600;font-variant-numeric:tabular-nums}
.sub{font-size:13px;color:#8a979e;min-height:16px}
#t-hr{color:#35e66b}#t-spo2{color:#35d0ff}#t-rr{color:#ffe14a}#t-nibp{color:#f2f2f2}#t-temp{color:#ff9a3d}
.tile.alarm{background:#d62d2d;animation:bl 1s steps(2) infinite}
.tile.warn{background:#e8c500}
.tile.alarm,.tile.alarm *{color:#fff!important}.tile.warn,.tile.warn *{color:#000!important}
@media(max-width:700px){main{grid-template-columns:1fr;grid-template-rows:1fr auto}.nums{grid-template-columns:repeat(2,1fr);grid-template-rows:none;border-left:0}}
</style></head><body><div class="app">
<header><span id="bed">CAMA 01</span><span id="name"></span><span id="rh"></span><span id="banner"></span><span id="conn"></span><span id="clock"></span><button id="snd">Activar sonido</button></header>
<main><div class="waves">
<div class="wave"><canvas id="c1"></canvas><span style="color:#35e66b">II</span><em>25 mm/s · 10 mm/mV</em></div>
<div class="wave"><canvas id="c2"></canvas><span style="color:#35d0ff">Pleth</span></div>
<div class="wave"><canvas id="c3"></canvas><span style="color:#ffe14a">Resp</span></div></div>
<div class="nums">
<div class="tile" id="t-hr"><div class="lab">FC<u>lpm</u><em>120<br>50</em></div><b>--</b><div class="sub">ECG II</div></div>
<div class="tile" id="t-spo2"><div class="lab">SpO₂<u>%</u><em>100<br>90</em></div><b>--</b><div class="sub" id="s-spo2"></div></div>
<div class="tile" id="t-rr"><div class="lab">FR<u>rpm</u><em>30<br>8</em></div><b>--</b><div class="sub">Resp</div></div>
<div class="tile" id="t-nibp"><div class="lab">PNI<u>mmHg</u><em>180<br>90</em></div><b>--</b><div class="sub" id="s-nibp"></div></div>
<div class="tile" id="t-temp"><div class="lab">T1<u>°C</u><em>38.5<br>35.0</em></div><b>--</b><div class="sub">Temp</div></div></div></main></div>
<script>
const $=id=>document.getElementById(id);
let S={volume:50,hr:75,spo2:98,rr:16,sys:120,dia:80,temp:36.8,rhythm:'sinus',jitter:true,alarms:true,patient:''};
let D={...S};
const RH={sinus:'Ritmo sinusal',afib:'Fibrilación auricular',vtach:'Taquicardia ventricular',vfib:'Fibrilación ventricular',asystole:'Asistolia'};
const SR=250,SPEED=90;
const g=(x,m,s)=>Math.exp(-((x-m)**2)/(2*s*s));
class Ch{constructor(id,col,fn){this.cv=$(id);this.c=this.cv.getContext('2d');this.col=col;this.fn=fn;this.reset()}
reset(){const r=this.cv.getBoundingClientRect(),d=devicePixelRatio||1;this.cv.width=r.width*d;this.cv.height=r.height*d;
this.w=r.width;this.h=r.height;this.c.setTransform(d,0,0,d,0,0);this.x=0;this.y=null}
add(v){const nx=this.x+SPEED/SR,ny=this.fn(v,this.h),c=this.c;c.clearRect(this.x,0,18,this.h);
if(this.y!==null){c.strokeStyle=this.col;c.lineWidth=2;c.lineJoin='round';c.beginPath();c.moveTo(this.x,this.y);c.lineTo(nx,ny);c.stroke()}
this.x=nx;this.y=ny;if(this.x>=this.w){this.x=0;this.y=null}}}
const chs=[new Ch('c1','#3dff7a',(v,h)=>h*(.72-v*.5)),new Ch('c2','#35d0ff',(v,h)=>h*(.85-v*.65)),new Ch('c3','#ffe14a',(v,h)=>h*(.5-v*.3))];
addEventListener('resize',()=>chs.forEach(c=>c.reset()));
let ac=null,mg=null;
function setVol(){if(mg)mg.gain.value=S.volume/100}
function beep(f,d,gain=.3,type='sine'){if(!ac)return;const o=ac.createOscillator(),a=ac.createGain();o.type=type;o.frequency.value=f;a.gain.value=gain;o.connect(a);a.connect(mg);o.start();o.stop(ac.currentTime+d)}
$('snd').onclick=()=>{ac=ac||new AudioContext();if(!mg){mg=ac.createGain();mg.connect(ac.destination)}setVol();$('snd').textContent='Sonido activo'};
let t=0,phase=0,rrInt=1;
const beating=()=>['sinus','afib','vtach'].includes(S.rhythm)&&S.hr>0;
function nextRR(){const b=60/Math.max(S.hr,1);return S.rhythm==='afib'?b*(.6+Math.random()*.8):b}
function onBeat(){if(ac&&D.spo2>0)beep(500+Math.max(0,D.spo2-80)*10,.06,.3,'triangle')}
function step(dt){t+=dt;let e=0,p=0;
if(beating()){phase+=dt/rrInt;if(phase>=1){phase-=1;rrInt=nextRR();onBeat()}
if(S.rhythm==='vtach')e=.45*Math.sin(2*Math.PI*phase);
else{e=-.12*g(phase,.255,.008)+1.0*g(phase,.28,.010)-.25*g(phase,.305,.010)+.3*g(phase,.52,.05)+(S.rhythm==='afib'?.04*Math.sin(t*60)*Math.random():.12*g(phase,.16,.025))}
const q=(phase-.3+1)%1;p=(g(q,.12,.07)+.35*g(q,.38,.08))*(S.spo2<=0?0:(S.rhythm==='vtach'?.5:1))}
else if(S.rhythm==='vfib'){e=.25*(Math.sin(t*27)+Math.sin(t*44+1))*(.6+.4*Math.sin(t*3))}
else e=.015*(Math.random()-.5);
const r=S.rr>0?Math.sin(2*Math.PI*t*S.rr/60):0;
chs[0].add(e);chs[1].add(p);chs[2].add(r)}
let acc=0,last=performance.now();
function frame(n){acc+=Math.min(n-last,100)/1000;last=n;while(acc>=1/SR){acc-=1/SR;step(1/SR)}requestAnimationFrame(frame)}
requestAnimationFrame(frame);
const f=v=>v>0?Math.round(v):'--';
let MSG=[];
function alarms(){const a={};MSG=[];
const m=(k,t,hi)=>{a[k]=Math.max(a[k]??0,hi);MSG.push([t,hi])};
if(S.rhythm==='vfib')m('hr','FIBRILACIÓN VENTRICULAR',1);
else if(S.rhythm==='asystole')m('hr','ASISTOLIA',1);
else if(S.rhythm==='vtach')m('hr','TAQUICARDIA VENTRICULAR',1);
else{if(D.hr>120)m('hr','FC ALTA',0);if(D.hr>0&&D.hr<50)m('hr','FC BAJA',0)}
if(S.spo2>0&&D.spo2<90)m('spo2',D.spo2<80?'SpO₂ MUY BAJA':'SpO₂ BAJA',D.spo2<80?1:0);
if(D.rr>30)m('rr','FR ALTA',0);if(D.rr>0&&D.rr<8)m('rr','FR BAJA',0);
if(D.sys>180)m('nibp','PNI ALTA',0);if(D.sys>0&&D.sys<90)m('nibp','PNI BAJA',0);
if(D.temp>38.5)m('temp','TEMP ALTA',0);if(D.temp<35)m('temp','TEMP BAJA',0);
return a}
function render(){
$('name').textContent=S.patient;$('rh').textContent=RH[S.rhythm];
const T=(k,v)=>$('t-'+k).querySelector('b').textContent=v;
T('hr',S.rhythm==='vfib'?'---':f(D.hr));T('spo2',f(D.spo2));T('rr',f(D.rr));
T('nibp',D.sys>0?f(D.sys)+'/'+f(D.dia):'--');T('temp',D.temp.toFixed(1));
$('s-spo2').textContent='FP '+f(D.hr)+' lpm';
$('s-nibp').textContent=D.sys>0?'PAM ('+Math.round((D.sys+2*D.dia)/3)+')':'';
const A=S.alarms?alarms():{},ks=Object.keys(A);
for(const k of ['hr','spo2','rr','nibp','temp']){const e=$('t-'+k);e.classList.toggle('alarm',A[k]===1);e.classList.toggle('warn',A[k]===0)}
MSG.sort((x,y)=>y[1]-x[1]);
const b=$('banner'),hi=MSG.some(x=>x[1]);
b.className=ks.length?(hi?'hi':'med'):'';
b.textContent=ks.length?MSG.map(x=>x[0]).join(' · '):(S.alarms?'':'ALARMAS SILENCIADAS');
return ks.length?(hi?2:1):0}
function jitter(){D={...S};if(S.jitter){if(S.hr>0)D.hr=S.hr+Math.round(Math.random()*2-1);
if(S.spo2>0)D.spo2=Math.min(100,S.spo2+Math.round(Math.random()*2-1));
if(S.rr>0)D.rr=S.rr+Math.round(Math.random()*2-1)}render()}
setInterval(jitter,1500);
setInterval(()=>{const p=render();if(p&&ac&&S.alarms){const hi=p===2;for(let i=0;i<(hi?3:2);i++)setTimeout(()=>beep(hi?988:660,.15,.25,'square'),i*200)}},2000);
const es=new EventSource('/api/events');
es.onmessage=e=>{S=JSON.parse(e.data);setVol();$('conn').textContent='';if(S.hr>0&&beating())rrInt=nextRR();jitter()};
es.onerror=()=>$('conn').textContent='Reconectando…';
setInterval(()=>$('clock').textContent=new Date().toLocaleTimeString('es'),1000);
</script></body></html>"""

CONTROL_HTML = r"""<!doctype html><html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Control del monitor</title>
<style>
*{box-sizing:border-box}
body{margin:0;padding:20px;background:#0c1317;color:#e8eef0;font-family:Bahnschrift,"Segoe UI",Arial,sans-serif;max-width:640px;margin-inline:auto}
h1{font-size:22px;margin:0 0 16px}h2{font-size:16px;margin:22px 0 8px;color:#8fa3ad;font-weight:600}
label{display:block;margin:10px 0}label span{display:flex;justify-content:space-between}
output{font-weight:600}input[type=range]{width:100%}
input[type=text],select{width:100%;padding:8px;background:#16222a;color:inherit;border:1px solid #2a3a44;border-radius:4px;font:inherit}
.presets{display:flex;flex-wrap:wrap;gap:8px}
button{background:#16222a;color:inherit;border:1px solid #2a3a44;border-radius:4px;padding:8px 12px;font:inherit;cursor:pointer}
button:hover{border-color:#35d0ff}
.chk{display:inline-flex;gap:8px;align-items:center;margin-right:20px}
#msg{color:#ff8a8a;min-height:20px}
pre{background:#05080a;padding:12px;border-radius:4px;overflow:auto;font-size:13px}
</style></head><body>
<h1>Control del monitor</h1><div id="msg"></div>
<h2>Escenarios</h2><div class="presets" id="presets"></div>
<h2>Parámetros</h2><div id="sliders"></div>
<label><span>Ritmo cardíaco</span><select id="rhythm">
<option value="sinus">Ritmo sinusal</option><option value="afib">Fibrilación auricular</option>
<option value="vtach">Taquicardia ventricular</option><option value="vfib">Fibrilación ventricular</option>
<option value="asystole">Asistolia</option></select></label>
<label><span>Paciente</span><input type="text" id="patient" maxlength="40"></label>
<label class="chk"><input type="checkbox" id="alarms">Alarmas activas</label>
<label class="chk"><input type="checkbox" id="jitter">Variación natural</label>
<h2>Control desde otro programa</h2>
<pre id="api"></pre>
<script>
const $=id=>document.getElementById(id);
const T=new URLSearchParams(location.search).get('token')||'';
const H={'Content-Type':'application/json','X-Token':T};
const post=(u,b)=>fetch(u,{method:'POST',headers:H,body:JSON.stringify(b||{})}).then(r=>{$('msg').textContent=r.ok?'':'Sin permiso: abre esta página con ?token=TU_CLAVE'});
const F=[['hr','Frecuencia cardíaca (lpm)',0,250,1],['spo2','SpO₂ (%)',0,100,1],['rr','Frecuencia respiratoria (rpm)',0,60,1],
['sys','Presión sistólica (mmHg)',0,260,1],['dia','Presión diastólica (mmHg)',0,160,1],['temp','Temperatura (°C)',30,43,.1],['volume','Volumen del monitor (%)',0,100,1]];
let timer;
for(const [k,l,mn,mx,st] of F){const d=document.createElement('label');
d.innerHTML=`<span>${l}<output id="o_${k}"></output></span><input type="range" id="r_${k}" min="${mn}" max="${mx}" step="${st}">`;
$('sliders').append(d);const r=d.querySelector('input');
r.oninput=()=>{$('o_'+k).textContent=r.value;clearTimeout(timer);timer=setTimeout(()=>post('/api/state',{[k]:+r.value}),60)}}
$('rhythm').onchange=e=>post('/api/state',{rhythm:e.target.value});
$('patient').onchange=e=>post('/api/state',{patient:e.target.value});
$('alarms').onchange=e=>post('/api/state',{alarms:e.target.checked});
$('jitter').onchange=e=>post('/api/state',{jitter:e.target.checked});
fetch('/api/presets').then(r=>r.json()).then(l=>l.forEach(n=>{const b=document.createElement('button');b.textContent=n;
b.onclick=()=>post('/api/preset/'+encodeURIComponent(n));$('presets').append(b)}));
new EventSource('/api/events').onmessage=e=>{const S=JSON.parse(e.data);
for(const [k] of F){const r=$('r_'+k);if(document.activeElement!==r)r.value=S[k];$('o_'+k).textContent=S[k]}
$('rhythm').value=S.rhythm;if(document.activeElement!==$('patient'))$('patient').value=S.patient;
$('alarms').checked=S.alarms;$('jitter').checked=S.jitter};
$('api').textContent=`curl -X POST ${location.origin}/api/state -H "Content-Type: application/json"${T?` -H "X-Token: ${T}"`:''} -d "{\\"hr\\":140,\\"spo2\\":88}"\n\ncurl -X POST ${location.origin}/api/preset/Shock`;
</script></body></html>"""

def local_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Simulador de monitor de signos vitales")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--token", default="", help="clave requerida para modificar valores")
    a = ap.parse_args()
    TOKEN = a.token
    srv = ThreadingHTTPServer((a.host, a.port), Handler)
    srv.daemon_threads = True
    ip = local_ip()
    q = f"?token={TOKEN}" if TOKEN else ""
    print(f"Monitor:  http://{ip}:{a.port}/")
    print(f"Control:  http://{ip}:{a.port}/control{q}")
    print("Ctrl+C para salir.")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
