import asyncio
import hashlib
import ipaddress
import json
import os
import sqlite3
import threading
import uuid
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
import discovery

from anyio import from_thread
from fastapi import Depends, FastAPI, Header, HTTPException, Request, WebSocket
from fastapi.responses import FileResponse, HTMLResponse, Response
from pydantic import BaseModel, Field
from cainfo import CAError, read_ca_pem

from auth import (
    PairingError,
    delete_device,
    device_exists,
    init_auth_tables,
    redeem_pairing_code,
    verify_token,
)
from images import (
    IMAGE_DIR,
    IMAGE_TMP,
    MAX_IMAGE_BYTES,
    MAX_PIXELS,
    MAX_TOTAL_IMAGE_BYTES,
    detect_image_type,
    image_dimensions,
    image_path,
    init_image_dirs,
)

MAX_CHARS = 100_000      # largest accepted text
MAX_HISTORY = 50         # items kept
PREVIEW_CHARS = 100      # preview length in the history list
MAX_WS_CLIENTS = 20      # simultaneous WebSocket connections
DB_PATH = Path(__file__).parent / "clipbridge.db"

app = FastAPI(title="ClipBridge")

@app.on_event("startup")
async def announce():
    app.state.zc = await discovery.start()


@app.on_event("shutdown")
async def unannounce():
    await discovery.stop(app.state.zc)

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
        # 0.7.0: images. Existing rows become kind='text' through the defaults.
        existing = {r["name"] for r in conn.execute("PRAGMA table_info(items)")}
        for name, ddl in [
            ("kind", "TEXT NOT NULL DEFAULT 'text'"),
            ("mime", "TEXT NOT NULL DEFAULT 'text/plain'"),
            ("size", "INTEGER NOT NULL DEFAULT 0"),
            ("sha256", "TEXT"),
        ]:
            if name not in existing:
                conn.execute(f"ALTER TABLE items ADD COLUMN {name} {ddl}")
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
init_image_dirs()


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


def remove_orphan_images(conn):
    """Delete image files that no retained item refers to."""
    keep = {
        r["sha256"]
        for r in conn.execute("SELECT DISTINCT sha256 FROM items WHERE kind = 'image'")
    }
    for path in IMAGE_DIR.iterdir():
        if path.is_file() and path.stem not in keep:
            path.unlink(missing_ok=True)


def store_image_item(tmp_path, sha, mime, ext, size):
    """Add an uploaded image to the history. Returns (result, changed)."""
    final = IMAGE_DIR / f"{sha}.{ext}"
    with write_lock, closing(connect()) as conn, conn:
        latest = conn.execute(
            "SELECT seq, kind, sha256 FROM items ORDER BY seq DESC LIMIT 1"
        ).fetchone()
        if latest and latest["kind"] == "image" and latest["sha256"] == sha:
            tmp_path.unlink(missing_ok=True)          # same picture again: nothing new
            return {"seq": latest["seq"], "kind": "image", "mime": mime, "size": size}, False
        if final.exists():
            tmp_path.unlink(missing_ok=True)          # identical file already stored
        else:
            os.replace(tmp_path, final)
        cur = conn.execute(
            "INSERT INTO items (text, created_at, kind, mime, size, sha256) "
            "VALUES ('', ?, 'image', ?, ?, ?)",
            (datetime.now(timezone.utc).isoformat(timespec="seconds"), mime, size, sha),
        )
        seq = cur.lastrowid
        conn.execute(
            "DELETE FROM items WHERE seq NOT IN "
            "(SELECT seq FROM items ORDER BY seq DESC LIMIT ?)",
            (MAX_HISTORY,),
        )
        while True:                                   # keep the total image size under the cap
            total = conn.execute(
                "SELECT COALESCE(SUM(size), 0) FROM items WHERE kind = 'image'"
            ).fetchone()[0]
            if total <= MAX_TOTAL_IMAGE_BYTES:
                break
            dropped = conn.execute(
                "DELETE FROM items WHERE seq = "
                "(SELECT MIN(seq) FROM items WHERE kind = 'image' AND seq != ?)",
                (seq,),
            )
            if dropped.rowcount == 0:
                break
        remove_orphan_images(conn)
    return {"seq": seq, "kind": "image", "mime": mime, "size": size}, True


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

@app.get("/api/v1/ca")
def ca_certificate():
    """The CA's public certificate. Public data, so no token is needed."""
    try:
        pem = read_ca_pem()
    except CAError:
        raise HTTPException(status_code=404, detail="CA certificate not available")
    return Response(
        content=pem,
        media_type="application/x-pem-file",
        headers={"Cache-Control": "no-store"},
    )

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
            remove_orphan_images(conn)    # images pushed out of the history lose their files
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


@app.get("/api/v1/latest", dependencies=[Depends(require_device)])
def latest_item():
    with closing(connect()) as conn:
        row = conn.execute(
            "SELECT seq, kind, mime, size, sha256, text FROM items ORDER BY seq DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return {"seq": 0, "kind": "text", "mime": "text/plain", "size": 0, "text": ""}
    data = dict(row)
    if data["kind"] != "text":
        data.pop("text")                              # images: fetch the bytes separately
    return data


@app.post("/api/v1/image", dependencies=[Depends(require_device)])
async def post_image(request: Request):
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_IMAGE_BYTES:
        raise HTTPException(status_code=413, detail="Image too large")
    tmp = IMAGE_TMP / f"{uuid.uuid4().hex}.part"
    sha = hashlib.sha256()
    size = 0
    head = b""
    try:
        f = await asyncio.to_thread(open, tmp, "wb")
        try:
            async for chunk in request.stream():
                size += len(chunk)
                if size > MAX_IMAGE_BYTES:            # also catches a lying Content-Length
                    raise HTTPException(status_code=413, detail="Image too large")
                if len(head) < 16:
                    head += chunk[: 16 - len(head)]
                sha.update(chunk)
                await asyncio.to_thread(f.write, chunk)
        finally:
            await asyncio.to_thread(f.close)
        detected = detect_image_type(head)
        if size == 0 or detected is None:
            raise HTTPException(
                status_code=415,
                detail="Unsupported or invalid image (PNG, JPEG, WebP or GIF only)",
            )
        mime, ext = detected
        dims = await asyncio.to_thread(image_dimensions, tmp, mime)
        if dims is None or dims[0] < 1 or dims[1] < 1:
            raise HTTPException(status_code=415, detail="Could not read the image header")
        if dims[0] * dims[1] > MAX_PIXELS:
            raise HTTPException(status_code=413, detail="Image dimensions too large")
        result, changed = await asyncio.to_thread(
            store_image_item, tmp, sha.hexdigest(), mime, ext, size
        )
    except BaseException:
        tmp.unlink(missing_ok=True)
        raise
    if changed:
        await broadcast(result["seq"])               # notify only after the commit
    return result


@app.get("/api/v1/history", dependencies=[Depends(require_device)])
def history(limit: int = MAX_HISTORY):
    limit = max(1, min(limit, MAX_HISTORY))
    with closing(connect()) as conn:
        rows = conn.execute(
            "SELECT seq, kind, mime, size, substr(text, 1, ?) AS preview, "
            "length(text) AS length, created_at FROM items ORDER BY seq DESC LIMIT ?",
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


@app.get("/api/v1/history/{seq}/content", dependencies=[Depends(require_device)])
def item_content(seq: int):
    with closing(connect()) as conn:
        row = conn.execute(
            "SELECT kind, mime, sha256 FROM items WHERE seq = ?", (seq,)
        ).fetchone()
    if row is None or row["kind"] != "image":
        raise HTTPException(status_code=404, detail="No image with that number")
    path = image_path(row["sha256"], row["mime"])
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Image file is missing")
    return FileResponse(
        path,
        media_type=row["mime"],
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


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

  <div id="imgview" style="display:none">
    <p><img id="img" alt="Image from the clipboard"
            style="max-width:100%;border:1px solid #ccc"></p>
    <p>
      <button onclick="copyImage()" style="font-size:1.2rem;padding:.5rem 1rem">Copy image</button>
      <a id="save" style="font-size:1.1rem;margin-left:.5rem">Save</a>
    </p>
  </div>

  <textarea id="t" rows="8" style="width:100%;font-size:1.1rem"></textarea>
  <p>
    <button onclick="sendIt()" style="font-size:1.2rem;padding:.5rem 1rem">Send to laptop</button>
    <button onclick="copyIt()" style="font-size:1.2rem;padding:.5rem 1rem">Copy</button>
    <button onclick="document.getElementById('file').click()"
            style="font-size:1.2rem;padding:.5rem 1rem">Send an image…</button>
    <input id="file" type="file" accept="image/*" hidden>
  </p>
  <p id="msg" style="min-height:1.2em;margin:.2rem 0"></p>

  <h3>History</h3>
  <div id="h"></div>
  <p><a href="#" onclick="forget(); return false">Forget this device</a></p>
</div>

<script>
const KEY = 'clipbridge_token';
const IMG_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif'];
const MAX_IMG = 10 * 1024 * 1024;
const EXT = {'image/png': 'png', 'image/jpeg': 'jpg', 'image/webp': 'webp', 'image/gif': 'gif'};
let token = null;
try { token = localStorage.getItem(KEY); } catch (e) {}
let last = -1;
let histSeq = -1;
let retry = 1000;
let ws = null;
let currentBlob = null;
let currentUrl = null;
let noteTimer = null;

function show(paired) {
  document.getElementById('pair').style.display = paired ? 'none' : 'block';
  document.getElementById('main').style.display = paired ? 'block' : 'none';
}

function setStatus(ok) {
  document.getElementById('s').textContent = ok ? '● connected' : '○ reconnecting…';
}

function note(text, bad) {
  const m = document.getElementById('msg');
  m.textContent = text;
  m.style.color = bad ? '#b00' : '#060';
  clearTimeout(noteTimer);
  noteTimer = setTimeout(() => { m.textContent = ''; }, 5000);
}

function fmtSize(n) {
  if (n >= 1048576) return (n / 1048576).toFixed(1) + ' MB';
  if (n >= 1024) return Math.round(n / 1024) + ' KB';
  return n + ' B';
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
  hideImage();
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

function hideImage() {
  if (currentUrl) URL.revokeObjectURL(currentUrl);
  currentUrl = null;
  currentBlob = null;
  document.getElementById('img').removeAttribute('src');
  document.getElementById('imgview').style.display = 'none';
}

// Images cannot be loaded with <img src> directly, because that request
// cannot carry the token. So fetch the bytes with the token and show a blob.
async function showImageItem(seq, mime) {
  try {
    const r = await api('/api/v1/history/' + seq + '/content');
    if (!r.ok) return false;
    const blob = await r.blob();
    if (currentUrl) URL.revokeObjectURL(currentUrl);
    currentBlob = blob;
    currentUrl = URL.createObjectURL(blob);
    document.getElementById('img').src = currentUrl;
    const save = document.getElementById('save');
    save.href = currentUrl;
    save.download = 'clipbridge-' + seq + '.' + (EXT[mime] || 'img');
    document.getElementById('imgview').style.display = 'block';
    return true;
  } catch (e) {
    return false;
  }
}

async function refresh() {
  if (!token) return;
  try {
    const r = await api('/api/v1/latest');
    if (!r.ok) return;
    const d = await r.json();
    const box = document.getElementById('t');
    if (d.seq !== last && document.activeElement !== box) {
      if (d.kind === 'image') {
        if (await showImageItem(d.seq, d.mime)) last = d.seq;
      } else {
        hideImage();
        box.value = d.text;
        last = d.seq;
      }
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
      let label;
      if (it.kind === 'image') {
        label = '🖼 image · ' + fmtSize(it.size);
      } else {
        const p = it.preview.replace(/\s+/g, ' ');
        label = p + (it.length > it.preview.length ? '…' : '');
      }
      b.textContent = when + ' — ' + label;
      b.style.cssText = 'display:block;width:100%;text-align:left;font-size:1rem;padding:.6rem;margin:.3rem 0';
      b.onclick = () => pick(it);
      list.appendChild(b);
    }
  } catch (e) {}
}

async function pick(it) {
  if (it.kind === 'image') {
    await showImageItem(it.seq, it.mime);
    return;
  }
  const r = await api('/api/v1/history/' + it.seq);
  if (!r.ok) return;
  const d = await r.json();
  hideImage();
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

async function uploadImage(file) {
  if (!file) return;
  if (!IMG_TYPES.includes(file.type)) {
    note('Unsupported image type (PNG, JPEG, WebP or GIF only).', true);
    return;
  }
  if (file.size > MAX_IMG) {
    note('That image is larger than 10 MB.', true);
    return;
  }
  note('Sending image…', false);
  try {
    const r = await api('/api/v1/image', {
      method: 'POST',
      headers: {'Content-Type': file.type},
      body: file
    });
    if (r.ok) note('Image sent to laptop.', false);
    else if (r.status === 413) note('Image too large.', true);
    else if (r.status === 415) note('The server did not accept that image.', true);
    else if (r.status !== 401) note('Could not send the image (' + r.status + ').', true);
  } catch (e) {
    note('Could not reach the server.', true);
  }
}

// The Clipboard API can only write PNG images, so convert other formats first.
async function toPng(blob) {
  if (blob.type === 'image/png') return blob;
  const bmp = await createImageBitmap(blob);
  const c = document.createElement('canvas');
  c.width = bmp.width;
  c.height = bmp.height;
  c.getContext('2d').drawImage(bmp, 0, 0);
  return await new Promise(resolve => c.toBlob(resolve, 'image/png'));
}

async function copyImage() {
  if (!currentBlob) return;
  try {
    const png = await toPng(currentBlob);
    await navigator.clipboard.write([new ClipboardItem({'image/png': png})]);
    note('Image copied.', false);
  } catch (e) {
    note('Could not copy automatically. Long-press the image and choose Copy image.', true);
  }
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

document.getElementById('file').addEventListener('change', async (e) => {
  const f = e.target.files[0];
  e.target.value = '';
  await uploadImage(f);
});

// Pasting an image into the page (long-press > Paste) sends it as well.
document.addEventListener('paste', async (e) => {
  if (!token) return;
  const items = (e.clipboardData && e.clipboardData.items) || [];
  for (const it of items) {
    if (it.kind === 'file' && it.type.startsWith('image/')) {
      e.preventDefault();
      await uploadImage(it.getAsFile());
      return;
    }
  }
});

if (token) start(); else show(false);
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
def index():
    return PAGE
