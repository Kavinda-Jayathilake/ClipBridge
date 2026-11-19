import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

MAX_CHARS = 100000      # largest accepted text
MAX_HISTORY = 50         # items kept
PREVIEW_CHARS = 100      # preview length in the history list
DB_PATH = Path(__file__).parent / "clipbridge.db"

app = FastAPI(title="ClipBridge")
write_lock = threading.Lock()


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


def get_latest(conn):
    row = conn.execute(
        "SELECT seq, text FROM items ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    return {"seq": row["seq"], "text": row["text"]} if row else {"seq": 0, "text": ""}


init_db()


class TextIn(BaseModel):
    text: str


@app.post("/api/v1/text")
def post_text(item: TextIn):
    if len(item.text) > MAX_CHARS:
        raise HTTPException(status_code=413, detail="Text too large")
    with write_lock, closing(connect()) as conn, conn:
        latest = get_latest(conn)
        if item.text != latest["text"]:
            conn.execute(
                "INSERT INTO items (text, created_at) VALUES (?, ?)",
                (item.text, datetime.now(timezone.utc).isoformat(timespec="seconds")),
            )
            conn.execute(
                "DELETE FROM items WHERE seq NOT IN "
                "(SELECT seq FROM items ORDER BY seq DESC LIMIT ?)",
                (MAX_HISTORY,),
            )
        return get_latest(conn)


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


PAGE = r"""<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ClipBridge</title></head>
<body style="font-family:sans-serif;margin:1rem">
<h2>ClipBridge</h2>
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

async function poll() {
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
  setTimeout(poll, 1500);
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

poll();
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE
