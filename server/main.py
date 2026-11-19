import asyncio
import os
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from anyio import from_thread
from fastapi import FastAPI, HTTPException, WebSocket
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from auth import PairingError, init_auth_tables, redeem_pairing_code

MAX_CHARS = 100_000      # largest accepted text
MAX_HISTORY = 50         # items kept
PREVIEW_CHARS = 100      # preview length in the history list
MAX_WS_CLIENTS = 20      # simultaneous WebSocket connections
DB_PATH = Path(__file__).parent / "clipbridge.db"

app = FastAPI(title="ClipBridge")
write_lock = threading.Lock()
clients = set()          # connected WebSockets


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
    for ws in list(clients):
        try:
            await asyncio.wait_for(ws.send_json({"seq": seq}), timeout=2)
        except Exception:
            clients.discard(ws)      # slow or dead connection: drop it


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

@app.post("/api/v1/text")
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


@app.get("/api/v1/text/latest")
def latest_text():
    with closing(connect()) as conn:
        return get_latest(conn)


@app.get("/api/v1/history")
def history(limit: int = MAX_HISTORY):
    limit = max(1, min(limit, MAX_HISTORY))
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT seq, substr(text, 1, ?) AS preview, length(text) AS length, "
            "created_at FROM items ORDER BY seq DESC LIMIT ?",
            (PREVIEW_CHARS, limit),
        ).fetchall()
    return [dict(r) for r in rows]


@app.get("/api/v1/history/{seq}")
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
    if len(clients) >= MAX_WS_CLIENTS:
        await ws.close(code=1013)     # "try again later"
        return
    await ws.accept()
    clients.add(ws)
    try:
        with closing(connect()) as conn:
            latest = get_latest(conn)
        await ws.send_json({"seq": latest["seq"]})   # lets a (re)connecting client catch up
        async for _ in ws.iter_text():
            pass                      # we only push; ignore anything the client sends
    except Exception:
        pass
    finally:
        clients.discard(ws)


PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ClipBridge</title></head>
<body style="font-family:sans-serif;margin:1rem">
<h2>ClipBridge</h2>
<p id="s" style="margin:0 0 .5rem 0;color:#666">connecting…</p>
<textarea id="t" rows="10" style="width:100%;font-size:1.1rem"></textarea>
<p>
<button onclick="sendIt()" style="font-size:1.2rem;padding:.5rem 1rem">Send to laptop</button>
<button onclick="copyIt()" style="font-size:1.2rem;padding:.5rem 1rem">Copy</button>
</p>
<h3>History</h3>
<div id="h"></div>
<script>
let last = -1;
let histSeq = -1;
let retry = 1000;

function setStatus(ok) {
  document.getElementById('s').textContent = ok ? '● connected' : '○ reconnecting…';
}

async function refresh() {
  try {
    const r = await fetch('/api/v1/text/latest');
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
  const proto = location.protocol === 'https:' ? 'wss://' : 'ws://';
  const ws = new WebSocket(proto + location.host + '/api/v1/sync');
  ws.onopen = () => { retry = 1000; setStatus(true); };
  ws.onmessage = () => refresh();
  ws.onerror = () => ws.close();
  ws.onclose = () => {
    setStatus(false);
    setTimeout(connect, retry);
    retry = Math.min(retry * 2, 15000);
  };
}

async function loadHistory() {
  try {
    const r = await fetch('/api/v1/history');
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
  const r = await fetch('/api/v1/history/' + seq);
  if (!r.ok) return;
  const d = await r.json();
  document.getElementById('t').value = d.text;
}

async function sendIt() {
  const box = document.getElementById('t');
  if (!box.value.trim()) return;
  await fetch('/api/v1/text', {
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

document.getElementById('t').addEventListener('blur', refresh);
document.addEventListener('visibilitychange', () => { if (!document.hidden) refresh(); });
connect();
refresh();
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE
