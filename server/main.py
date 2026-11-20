import asyncio
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import json
import ipaddress
from urllib.parse import urlsplit

from anyio import from_thread
from fastapi import Depends, FastAPI, Header, HTTPException, WebSocket
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from auth import (
    PairingError,
    delete_device,
    device_exists,
    init_auth_tables,
    redeem_pairing_code,
    verify_token,
)

MAX_CHARS = 100_000      # largest accepted text
MAX_HISTORY = 50         # items kept
PREVIEW_CHARS = 100      # preview length in the history list
MAX_WS_CLIENTS = 20      # simultaneous WebSocket connections
DB_PATH = Path(__file__).parent / "clipbridge.db"

app = FastAPI(title="ClipBridge")
write_lock = threading.Lock()
clients = {}             # connected WebSockets: socket -> device_id
pending = 0              # WebSockets that connected but have not authenticated yet

# Extra host names the server may be reached by (comma-separated), e.g. "arch.local".
EXTRA_ALLOWED_HOSTS = {
    h.strip().lower()
    for h in os.environ.get("CLIPBRIDGE_ALLOWED_HOSTS", "").split(",")
    if h.strip()
}


def host_allowed(host_header) -> bool:
    """Accept localhost, IP addresses and explicitly allowed names (blocks DNS rebinding)."""
    if not host_header:
        return False
    host = urlsplit("//" + host_header).hostname   # strips the port, handles [::1]
    if host is None:
        return False
    host = host.lower()
    if host == "localhost" or host in EXTRA_ALLOWED_HOSTS:
        return True
    try:
        ipaddress.ip_address(host)
        return True
    except ValueError:
        return False


def origin_allowed(origin, host_header) -> bool:
    """Browsers always send Origin; it must match the host the page was loaded from."""
    if origin is None:
        return True        # not a browser (for example receive.py)
    return urlsplit(origin).netloc.lower() == (host_header or "").lower()

def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with closing(connect()) as conn, conn:
        conn.execute(
            """CREATE TABLE IF NOT EXISTS items (
                   seq INTEGER PRIMARY KEY AUTOINCREMENT,
                   text TEXT NOT NULL,
                   created_at TEXT NOT NULL
               )"""
        )
    try:
        os.chmod(DB_PATH, 0o600)   # owner read/write only
    except OSError:
        pass


def get_latest(conn):
    row = conn.execute(
        "SELECT seq, text FROM items ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    return {"seq": row["seq"], "text": row["text"]} if row else {"seq": 0, "text": ""}


init_db()
init_auth_tables()


async def broadcast(seq: int):
    """Tell every connected client that a new item with this seq exists."""
    for ws, device_id in list(clients.items()):
        try:
            if not await asyncio.to_thread(device_exists, device_id):
                clients.pop(ws, None)            # device was removed: cut it off
                await ws.close(code=1008)
                continue
            await asyncio.wait_for(ws.send_json({"seq": seq}), timeout=2)
        except Exception:
            clients.pop(ws, None)                # slow or dead connection: drop it

def require_device(authorization: str | None = Header(default=None)):
    if authorization and authorization.startswith("Bearer "):
        device_id = verify_token(authorization[7:].strip())
        if device_id:
            return device_id
    raise HTTPException(
        status_code=401,
        detail="Authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )

class TextIn(BaseModel):
    text: str

class PairIn(BaseModel):
    code: str = Field(pattern=r"^\d{6}$")
    device_name: str = Field(default="unnamed device", min_length=1, max_length=50)


@app.post("/api/v1/devices/pair")
def pair_device(item: PairIn):
    try:
        return redeem_pairing_code(item.code, item.device_name)
    except PairingError:
        raise HTTPException(status_code=401, detail="Invalid or expired pairing code")

@app.post("/api/v1/text", dependencies=[Depends(require_device)])
def post_text(item: TextIn):
    if len(item.text) > MAX_CHARS:
        raise HTTPException(status_code=413, detail="Text too large")
    with write_lock, closing(connect()) as conn, conn:
        latest = get_latest(conn)
        changed = item.text != latest["text"]
        if changed:
            conn.execute(
                "INSERT INTO items (text, created_at) VALUES (?, ?)",
                (item.text, datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            conn.execute(
                "DELETE FROM items WHERE seq NOT IN "
                "(SELECT seq FROM items ORDER BY seq DESC LIMIT ?)",
                (MAX_HISTORY,),
            )
        result = get_latest(conn)
    # The with-block above has committed by now, so clients that react to the
    # notification are guaranteed to find the new item.
    if changed:
        try:
            from_thread.run(broadcast, result["seq"])
        except Exception:
            pass                      # a failed notification must not fail the upload
    return result


@app.get("/api/v1/text/latest", dependencies=[Depends(require_device)])
def latest_text():
    with closing(connect()) as conn:
        return get_latest(conn)


@app.get("/api/v1/history", dependencies=[Depends(require_device)])
def history(limit: int = MAX_HISTORY):
    limit = max(1, min(limit, MAX_HISTORY))
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT seq, substr(text, 1, ?) AS preview, length(text) AS length, "
            "created_at FROM items ORDER BY seq DESC LIMIT ?",
            (PREVIEW_CHARS, limit),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/v1/history/{seq}", dependencies=[Depends(require_device)])
def history_item(seq: int):
    with closing(connect()) as conn:
        row = conn.execute(
            "SELECT seq, text, created_at FROM items WHERE seq = ?", (seq,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Item not found")
    return dict(row)

@app.websocket("/api/v1/sync")
async def sync(ws: WebSocket):
    global pending
    host = ws.headers.get("host")
    if not host_allowed(host) or not origin_allowed(ws.headers.get("origin"), host):
        await ws.close(code=1008)      # refused during the handshake (HTTP 403)
        return
    if len(clients) + pending >= MAX_WS_CLIENTS:
        await ws.close(code=1013)     # "try again later"
        return
    await ws.accept()
    pending += 1
    device_id = None
    try:
        # The first message must be {"token": "..."} and must arrive within 5 seconds.
        raw = await asyncio.wait_for(ws.receive_text(), timeout=5)
        if len(raw) < 500:
            token = json.loads(raw).get("token")
            device_id = await asyncio.to_thread(verify_token, token)
    except Exception:
        device_id = None
    finally:
        pending -= 1
    if device_id is None:
        try:
            await ws.close(code=1008)     # "policy violation": not authenticated
        except Exception:
            pass
        return
    clients[ws] = device_id
    try:
        with closing(connect()) as conn:
            latest = get_latest(conn)
        await ws.send_json({"seq": latest["seq"]})   # lets a (re)connecting client catch up
        async for _ in ws.iter_text():
            pass                      # we only push; ignore anything the client sends
    except Exception:
        pass
    finally:
        clients.pop(ws, None)

@app.delete("/api/v1/devices/me")
def forget_me(device_id: str = Depends(require_device)):
    delete_device(device_id)
    return {"removed": True}

PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ClipBridge</title></head>
<body style="font-family:sans-serif;margin:1rem">
<h2>ClipBridge</h2>

<div id="pair" style="display:none">
  <p>This device is not paired. On the laptop run <code>server/pair.py</code>
     and type the 6-digit code here.</p>
  <p>
    <input id="code" inputmode="numeric" maxlength="6" placeholder="123456"
           style="font-size:1.4rem;width:8rem">
    <input id="name" value="Tablet" style="font-size:1.1rem;width:8rem">
    <button onclick="pairIt()" style="font-size:1.2rem;padding:.5rem 1rem">Pair</button>
  </p>
  <p id="pairmsg" style="color:#b00"></p>
</div>

<div id="main" style="display:none">
  <p id="s" style="margin:0 0 .5rem 0;color:#666">connecting…</p>
  <textarea id="t" rows="10" style="width:100%;font-size:1.1rem"></textarea>
  <p>
    <button onclick="sendIt()" style="font-size:1.2rem;padding:.5rem 1rem">Send to laptop</button>
    <button onclick="copyIt()" style="font-size:1.2rem;padding:.5rem 1rem">Copy</button>
  </p>
  <h3>History</h3>
  <div id="h"></div>
  <p><a href="#" onclick="forget(); return false">Forget this device</a></p>
</div>

<script>
const KEY = 'clipbridge_token';
let token = null;
try { token = localStorage.getItem(KEY); } catch (e) {}
let last = -1;
let histSeq = -1;
let retry = 1000;
let ws = null;

function show(paired) {
  document.getElementById('pair').style.display = paired ? 'none' : 'block';
  document.getElementById('main').style.display = paired ? 'block' : 'none';
}

function setStatus(ok) {
  document.getElementById('s').textContent = ok ? '● connected' : '○ reconnecting…';
}

// fetch() that adds the device token; a 401 means the token is no longer valid
async function api(path, opts) {
  opts = opts || {};
  opts.headers = Object.assign({}, opts.headers);
  if (token) opts.headers['Authorization'] = 'Bearer ' + token;
  const r = await fetch(path, opts);
  if (r.status === 401 && token) unpair();
  return r;
}

function unpair() {
  token = null;
  try { localStorage.removeItem(KEY); } catch (e) {}
  const w = ws; ws = null;
  if (w) w.close();
  last = -1; histSeq = -1;
  document.getElementById('t').value = '';
  document.getElementById('h').textContent = '';
  show(false);
}

async function forget() {
  try { await api('/api/v1/devices/me', {method: 'DELETE'}); } catch (e) {}
  unpair();
}

async function pairIt() {
  const code = document.getElementById('code').value.trim();
  const name = document.getElementById('name').value.trim() || 'tablet';
  const msg = document.getElementById('pairmsg');
  msg.textContent = '';
  try {
    const r = await fetch('/api/v1/devices/pair', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({code: code, device_name: name})
    });
    if (!r.ok) { msg.textContent = 'Pairing failed: wrong or expired code.'; return; }
    const d = await r.json();
    token = d.token;
    try { localStorage.setItem(KEY, token); } catch (e) {}
    document.getElementById('code').value = '';
    start();
  } catch (e) {
    msg.textContent = 'Could not reach the server.';
  }
}

async function refresh() {
  if (!token) return;
  try {
    const r = await api('/api/v1/text/latest');
    if (!r.ok) return;
    const d = await r.json();
    const box = document.getElementById('t');
    if (d.seq !== last && document.activeElement !== box) {
      last = d.seq;
      box.value = d.text;
    }
    if (d.seq !== histSeq) {
      histSeq = d.seq;
      loadHistory();
    }
  } catch (e) {}
}

function connect() {
  if (!token) return;
  const proto = location.protocol === 'https:' ? 'wss://' : 'ws://';
  const mine = new WebSocket(proto + location.host + '/api/v1/sync');
  ws = mine;
  mine.onopen = () => {
    retry = 1000;
    setStatus(true);
    // Browsers cannot set headers on a WebSocket, so the token goes in the
    // first message (not in the URL, where it could end up in logs).
    mine.send(JSON.stringify({token: token}));
  };
  mine.onmessage = () => refresh();
  mine.onerror = () => mine.close();
  mine.onclose = () => {
    setStatus(false);
    if (token && ws === mine) {
      setTimeout(connect, retry);
      retry = Math.min(retry * 2, 15000);
    }
  };
}

async function loadHistory() {
  try {
    const r = await api('/api/v1/history');
    if (!r.ok) return;
    const items = await r.json();
    const list = document.getElementById('h');
    list.textContent = '';
    for (const it of items) {
      const b = document.createElement('button');
      const when = new Date(it.created_at).toLocaleString();
      const preview = it.preview.replace(/\s+/g, ' ');
      b.textContent = when + ' — ' + preview + (it.length > it.preview.length ? '…' : '');
      b.style.cssText = 'display:block;width:100%;text-align:left;font-size:1rem;padding:.6rem;margin:.3rem 0';
      b.onclick = () => pick(it.seq);
      list.appendChild(b);
    }
  } catch (e) {}
}

async function pick(seq) {
  const r = await api('/api/v1/history/' + seq);
  if (!r.ok) return;
  const d = await r.json();
  document.getElementById('t').value = d.text;
}

async function sendIt() {
  const box = document.getElementById('t');
  if (!box.value.trim()) return;
  await api('/api/v1/text', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text: box.value})
  });
}

function copyIt() {
  const t = document.getElementById('t');
  t.select(); t.setSelectionRange(0, t.value.length);
  if (navigator.clipboard && window.isSecureContext) {
    navigator.clipboard.writeText(t.value);
  } else {
    document.execCommand('copy');
  }
}

function start() {
  show(true);
  connect();
  refresh();
}

document.getElementById('t').addEventListener('blur', refresh);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });

if (token) start(); else show(false);
</script></body></html>"""

@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE
