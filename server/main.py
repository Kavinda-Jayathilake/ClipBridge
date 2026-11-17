from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

MAX_CHARS = 100000

app = FastAPI(title="ClipBridge")
state = {"seq": 0, "text": ""}


class TextIn(BaseModel):
    text: str


@app.post("/api/v1/text")
def post_text(item: TextIn):
    if len(item.text) > MAX_CHARS:
        raise HTTPException(status_code=413, detail="Text too large")
    if item.text != state["text"]:
        state["seq"] += 1
        state["text"] = item.text
    return dict(state)


@app.get("/api/v1/text/latest")
def latest_text():
    return dict(state)

PAGE = """<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>ClipBridge</title></head>
<body style="font-family:sans-serif;margin:1rem">
<h2>ClipBridge</h2>
<textarea id="t" rows="12" style="width:100%;font-size:1.1rem"></textarea>
<p>
<button onclick="sendIt()" style="font-size:1.2rem;padding:.5rem 1rem">Send to laptop</button>
<button onclick="copyIt()" style="font-size:1.2rem;padding:.5rem 1rem">Copy</button>
</p>
<script>
let last = -1;
async function poll() {
  try {
    const r = await fetch('/api/v1/text/latest');
    const d = await r.json();
    const box = document.getElementById('t');
    if (d.seq !== last && document.activeElement !== box) {
      last = d.seq;
      box.value = d.text;
    }
  } catch (e) {}
  setTimeout(poll, 1500);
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
