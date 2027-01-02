import os, sys, json, subprocess
from http.server import HTTPServer, BaseHTTPRequestHandler
sys.path.insert(0, os.path.expanduser("~/.local/bin"))
import linux_ai_chat as ai

HTML = '<!DOCTYPE html>\n<html>\n<head>\n<meta charset="UTF-8">\n<title>linuxTools Web Helper</title>\n<style>\n  body { font-family: system-ui, sans-serif; background: #111; color: #eee; margin: 0; display: flex; flex-direction: column; height: 100vh; }\n  header { background: #1c1c1c; padding: 12px 20px; border-bottom: 1px solid #333; display: flex; justify-content: space-between; align-items: center; }\n  #chat { flex: 1; overflow-y: auto; padding: 20px; display: flex; flex-direction: column; gap: 14px; }\n  .msg { max-width: 80%; padding: 12px 16px; border-radius: 10px; white-space: pre-wrap; line-height: 1.45; }\n  .user { background: #2563eb; align-self: flex-end; }\n  .ai { background: #222; border: 1px solid #333; align-self: flex-start; }\n  .cmd-box { margin-top: 10px; padding: 10px; background: #000; border: 1px solid #444; border-radius: 6px; display: flex; justify-content: space-between; align-items: center; gap: 10px; }\n  button { background: #10b981; color: #000; font-weight: bold; border: none; padding: 8px 14px; border-radius: 6px; cursor: pointer; }\n  button:hover { opacity: 0.9; }\n  #preview-bar { display: none; padding: 8px 20px; background: #1a1a1a; border-top: 1px solid #333; align-items: center; gap: 12px; }\n  #preview-bar img { height: 54px; border-radius: 6px; border: 1px solid #555; }\n  footer { padding: 14px 20px; background: #1c1c1c; border-top: 1px solid #333; display: flex; gap: 10px; }\n  textarea { flex: 1; background: #111; color: #fff; border: 1px solid #444; border-radius: 8px; padding: 10px; font-size: 15px; resize: none; height: 48px; }\n</style>\n</head>\n<body>\n<header>\n  <div><strong>linuxTools Helper</strong> <span id="cwd" style="color:#888;font-size:13px;margin-left:10px;"></span></div>\n  <button style="background:#444;color:#fff;" onclick="clearChat()">Clear Chat</button>\n</header>\n<div id="chat"></div>\n<div id="preview-bar">\n  <img id="thumb" />\n  <span style="font-size:13px;color:#aaa;">Screenshot attached</span>\n  <button style="background:#ef4444;color:#fff;padding:4px 10px;" onclick="removeImg()">Remove</button>\n</div>\n<footer>\n  <input type="file" id="fileInput" accept="image/*" style="display:none" onchange="loadFile(this.files[0])" />\n  <button style="background:#333;color:#fff;" onclick="document.getElementById(\'fileInput\').click()">+ Image</button>\n  <textarea id="prompt" placeholder="Ask anything, drag an image here, or press Ctrl+V to paste a screenshot..."></textarea>\n  <button onclick="sendMsg()">Send</button>\n</footer>\n<script>\nlet imgData = null, imgMime = null;\n\nfetch(\'/info\').then(r => r.json()).then(d => {\n  document.getElementById(\'cwd\').textContent = d.cwd;\n});\n\nfunction loadFile(file) {\n  if (!file || !file.type.startsWith(\'image/\')) return;\n  const reader = new FileReader();\n  reader.onload = e => {\n    imgMime = file.type;\n    imgData = e.target.result.split(\',\')[1];\n    document.getElementById(\'thumb\').src = e.target.result;\n    document.getElementById(\'preview-bar\').style.display = \'flex\';\n  };\n  reader.readAsDataURL(file);\n}\n\nfunction removeImg() {\n  imgData = null; imgMime = null;\n  document.getElementById(\'preview-bar\').style.display = \'none\';\n  document.getElementById(\'fileInput\').value = \'\';\n}\n\nwindow.addEventListener(\'paste\', e => {\n  const items = (e.clipboardData || e.originalEvent.clipboardData).items;\n  for (let item of items) {\n    if (item.type.indexOf(\'image\') === 0) loadFile(item.getAsFile());\n  }\n});\n\ndocument.body.addEventListener(\'dragover\', e => e.preventDefault());\ndocument.body.addEventListener(\'drop\', e => {\n  e.preventDefault();\n  if (e.dataTransfer.files.length) loadFile(e.dataTransfer.files[0]);\n});\n\ndocument.getElementById(\'prompt\').addEventListener(\'keydown\', e => {\n  if (e.key === \'Enter\' && !e.shiftKey) { e.preventDefault(); sendMsg(); }\n});\n\nfunction addBubble(text, cls, imgSrc) {\n  const chat = document.getElementById(\'chat\');\n  const div = document.createElement(\'div\');\n  div.className = \'msg \' + cls;\n  if (imgSrc) {\n    const im = document.createElement(\'img\');\n    im.src = imgSrc;\n    im.style.maxWidth = \'260px\'; im.style.display = \'block\'; im.style.marginBottom = \'8px\'; im.style.borderRadius = \'6px\';\n    div.appendChild(im);\n  }\n  const span = document.createElement(\'div\');\n  span.textContent = text;\n  div.appendChild(span);\n\n  if (cls === \'ai\') {\n    for (let line of text.split(\'\\n\')) {\n      if (line.startsWith(\'RUN_CMD:\')) {\n        const cmd = line.replace(\'RUN_CMD:\', \'\').trim();\n        const box = document.createElement(\'div\');\n        box.className = \'cmd-box\';\n        box.innerHTML = \'<code>\' + cmd + \'</code>\';\n        const btn = document.createElement(\'button\');\n        btn.textContent = \'Run in Linux\';\n        btn.onclick = () => runCmd(cmd, btn);\n        box.appendChild(btn);\n        div.appendChild(box);\n      }\n    }\n  }\n  chat.appendChild(div);\n  chat.scrollTop = chat.scrollHeight;\n}\n\nasync function sendMsg() {\n  const box = document.getElementById(\'prompt\');\n  const text = box.value.trim();\n  if (!text && !imgData) return;\n  const thumbSrc = imgData ? document.getElementById(\'thumb\').src : null;\n  addBubble(text || \'[Screenshot]\', \'user\', thumbSrc);\n  const payload = { prompt: text || \'Look at this screenshot and help me.\', image: imgData, mime: imgMime };\n  box.value = \'\';\n  removeImg();\n\n  const res = await fetch(\'/chat\', {\n    method: \'POST\',\n    headers: { \'Content-Type\': \'application/json\' },\n    body: JSON.stringify(payload)\n  }).then(r => r.json());\n  addBubble(res.reply || res.error, \'ai\');\n}\n\nasync function runCmd(cmd, btn) {\n  btn.disabled = true; btn.textContent = \'Running...\';\n  const res = await fetch(\'/run\', {\n    method: \'POST\',\n    headers: { \'Content-Type\': \'application/json\' },\n    body: JSON.stringify({ cmd })\n  }).then(r => r.json());\n  btn.textContent = res.code === 0 ? \'Done!\' : \'Failed\';\n  addBubble(\'Command Output:\\n\' + (res.output || \'(no output)\'), \'ai\');\n}\n\nasync function clearChat() {\n  await fetch(\'/clear\', { method: \'POST\' });\n  document.getElementById(\'chat\').innerHTML = \'\';\n}\n</script>\n</body>\n</html>'

class Handler(BaseHTTPRequestHandler):
    def _send(self, data, ctype="application/json", code=200):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(data if isinstance(data, bytes) else data.encode("utf-8"))

    def do_GET(self):
        if self.path == "/info":
            return self._send(json.dumps({"cwd": os.getcwd()}))
        self._send(HTML, "text/html")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
        if self.path == "/clear":
            ai.history.clear()
            ai.save_history()
            return self._send(json.dumps({"ok": True}))
        if self.path == "/chat":
            q = body.get("prompt", "")
            imgs = [{"mime": body["mime"], "b64": body["image"]}] if body.get("image") else []
            ai.history.append({"role": "user", "content": q})
            try:
                reply = ai.ask_ai(ai.history, images=imgs)
                ai.history.append({"role": "assistant", "content": reply})
                ai.save_history()
                return self._send(json.dumps({"reply": reply}))
            except SystemExit:
                return self._send(json.dumps({"error": "AI request failed. Check API keys."}), code=500)
        if self.path == "/run":
            cmd = body.get("cmd", "")
            p = subprocess.run(["bash", "-ic", cmd], capture_output=True, text=True)
            return self._send(json.dumps({"code": p.returncode, "output": (p.stdout + p.stderr)[-4000:]}))

if __name__ == "__main__":
    port = 8765
    print(f"linuxTools Web UI running at http://localhost:{port} (Press Ctrl+C to stop)")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
