import time
import os, sys, re, json, time, socket, base64, urllib.parse, urllib.request, urllib.error

_orig = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: [r for r in _orig(*a, **k) if r[0] == socket.AF_INET]

key = os.environ.get("GEMINI_API_KEY", "")
prompt = os.environ["SITE_PROMPT"]
req_model = os.environ["SITE_MODEL"]
slop_mode = os.environ.get("AI_SLOP_MODE", "off").lower() in ("1", "true", "on", "slop")

host = "generativelanguage" + "." + "googleapis.com"
l7_host = "api.llm7" + "." + "io"
p_img_host = "image" + "." + "pollinations.ai"

if req_model == "auto":
    if slop_mode:
        models = ["gemini-2.5-flash", "gemini-3-flash-preview", "gemma-4-31b-it", "gemini-2.5-flash-lite"]
    else:
        models = ["gemini-2.5-pro", "gemini-3-flash-preview", "gemini-2.5-flash", "gemma-4-31b-it", "llm7", "gemini-2.5-flash-lite"]
else:
    models = [req_model]

existing_files = {}
text_exts = (".html", ".css", ".js", ".json", ".toml", ".md", ".txt", ".svg")
for root, dirs, files in os.walk("."):
    dirs[:] = [d for d in dirs if d not in (".git", ".wrangler", "node_modules", "images")]
    for fn in files:
        if fn.lower().endswith(text_exts):
            rel = os.path.relpath(os.path.join(root, fn), ".")
            try:
                content = open(rel, "r", encoding="utf-8").read()
                if len(content) < 60000:
                    existing_files[rel] = content
            except Exception:
                pass

if existing_files:
    print(f"[0/7] Found {len(existing_files)} existing file(s). Running in UPDATE mode...", file=sys.stderr, flush=True)
    context_blob = "\n\n".join([f"--- FILE: {k} ---\n{v}" for k, v in existing_files.items()])
    user_task = f"EXISTING FILES:\n{context_blob}\n\nREQUESTED UPDATES:\n{prompt}\n\nReturn ONLY files to create or update."
else:
    user_task = f"Project request: {prompt}"

urls_in_prompt = re.findall(r"https?://[^\s\"'<>]+", prompt)
fetched_ctx = []
for u in urls_in_prompt[:2]:
    try:
        req_u = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req_u, timeout=15) as r_u:
            html_u = r_u.read().decode("utf-8", errors="ignore")[:30000]
            fetched_ctx.append(f"--- LIVE WEBPAGE SOURCE ({u}) ---\n{html_u}")
            print(f"[0/7] Fetched live webpage source from {u}...", file=sys.stderr, flush=True)
            for s_src in re.findall(r'<script[^>]+src=["\']([^"\']+)["\']', html_u, re.I)[:3]:
                js_url = urllib.parse.urljoin(u, s_src)
                try:
                    req_j = urllib.request.Request(js_url, headers={"User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req_j, timeout=10) as r_j:
                        js_txt = r_j.read().decode("utf-8", errors="ignore")[:25000]
                        fetched_ctx.append(f"--- LINKED SCRIPT ({js_url}) ---\n{js_txt}")
                        print(f"[0/7] Fetched linked script {js_url}...", file=sys.stderr, flush=True)
                except Exception:
                    pass
    except Exception as e:
        print(f"      Warning: Could not fetch {u} ({e})", file=sys.stderr, flush=True)

if fetched_ctx:
    found_eps = set()
    schema_snips = []
    for block in fetched_ctx:
        found_eps.update(re.findall(r'["\'](/api/[^"\']+|/chat/[^"\']+|wss?://[^"\']+)["\']', block))
        for m_s in re.finditer(r'(chatinfo|messages|chats|members|reply|users|rooms|firebaseio\.com)[^\n;]{0,160}', block, re.I):
            snip = m_s.group(0).strip()
            if snip not in schema_snips:
                schema_snips.append(snip)
            if len(schema_snips) >= 35:
                break
    if found_eps:
        fetched_ctx.append("--- EXTRACTED API ENDPOINTS ---\n" + "\n".join(sorted(found_eps)[:40]))
    if schema_snips:
        fetched_ctx.append("--- DEEP SCHEMA & PATH SNIPPETS ---\n" + "\n".join(schema_snips))
    user_task += "\n\n" + "\n\n".join(fetched_ctx)

sys_msg = (
    "You are an elite polyglot software engineer capable of building production-grade software in ANY programming language "
    "(Python, JavaScript/TypeScript, Node.js, C, C++, Rust, Go, Java, C#, Lua, Bash, PowerShell, HTML/CSS/Web, and Minecraft mods). "
    "Return ONLY raw JSON with: "
    "1. 'project_type': 'web' (ONLY if it is a website or Cloudflare Worker to host online) or 'software' (for Python apps, CLI tools, desktop GUI apps, Node.js tools, C/C++/Rust/Go/Java programs, scripts, or mods). "
    "2. 'language': primary language name (e.g. 'python', 'node', 'cpp', 'rust', 'go', 'java', 'bash', 'web'). "
    "3. 'setup_cmd': shell command to install dependencies or compile (e.g. 'pip install -r requirements.txt', 'npm install', 'g++ -O2 main.cpp -o app', or ''). "
    "4. 'run_cmd': shell command to run the finished program (e.g. 'python3 main.py', 'node index.js', './app', 'bash main.sh', or ''). "
    "5. 'files': list of {path, content} with complete, runnable, bug-free source code and dependency files (requirements.txt, package.json, Cargo.toml, etc.). "
    "6. 'secrets': list of {name, required, used_for, description}, or []. "
    "RULES: "
    "- Use the exact language the user asks for; if none is specified and it is a tool/script/automation, default to clean Python 3 or Node.js. "
    "- If it IS a website/web game, set project_type='web' and place 'index.html' at the root. "
    "- HYBRID WEB + CODE PROJECTS: If the user asks for BOTH a website AND a tool in another language (such as a Kobo-compatible web chat plus a downloadable Python CLI client), set project_type='web', put 'index.html' at the root with a download link to the script (e.g. href='/client.py'), and include the runnable script (e.g. 'client.py') in the root folder so Cloudflare serves both! NEVER invent placeholder API keys or env.API_KEY secrets unless the user explicitly asks to integrate a paid third-party API. NEVER use legacy [site] in wrangler.toml (use [assets] directory = '.' instead). - Never leave placeholder TODOs or incomplete functions."
)


sys_msg += (
    "\n\nCLOUDFLARE WORKERS UNIVERSAL RULE: ALWAYS make every web project, API, or Python web app immediately deployable to Cloudflare Workers without 404s. "
    "Always include a valid wrangler.toml in the files list with name and compatibility_date = \"2025-01-01\". "
    "NEVER generate Flask or local filesystem JSON storage (like open('data.json', 'w')) for websites—Cloudflare Workers is serverless edge! "
    "For websites/monitors, build index.html at root + a Cloudflare Worker (worker.js with export default { async fetch(request, env) }) + [assets] directory = '.' in wrangler.toml."
)

smart_hints = []
p_low = prompt.lower()
if any(w in p_low for w in ("kobo", "e-reader", "ereader", "eink", "e-ink")):
    smart_hints.append(
        "KOBO E-READER MODE (STRICT): Write 100% pure ES5 JavaScript ONLY (use 'var' and 'function', NEVER 'const', 'let', arrow functions '=>', template literals, or async/await). "
        "Use high-contrast black-and-white CSS, crisp borders, and large touch-friendly buttons."
    )
if urls_in_prompt and ("python" not in p_low and "cli" not in p_low):
    smart_hints.append(
        "EXTERNAL SITE CLIENT / MONITOR MODE: Most modern sites are JS single-page apps—NEVER scrape HTML <a> links! Use the EXTRACTED API ENDPOINTS and fetched JS source above to proxy and call the target site's real JSON/API endpoints via worker.js, and also include a manual Room/Chat ID input box as a fallback. "
        "Include a 'worker.js' CORS proxy (forwarding /proxy?url=... or API routes to the target site) so the frontend works cleanly in any browser without CORS blocks."
    )
if any(w in p_low for w in ("monitor", "watch", "scan", "active chat", "live chat", "rooms")):
    smart_hints.append(
        "LIVE ACTIVITY MONITOR & QUOTA-SAFE POLLING: Scan and list ALL existing rooms/chats on the target site (do not hide older rooms). "
        "Include a Start/Stop Scan button and configurable Scan Interval / Message Refresh inputs defaulting to 15 seconds (never rapid 1-second loops) so it stays well within Cloudflare's 100k/day free request limit. "
        "NEVER add [ai] bindings or call env.AI.run() so zero Cloudflare AI Neurons are consumed."
    )
if "python" in p_low and "website" not in p_low and "kobo" not in p_low:
    smart_hints.append(
        "PYTHON-ONLY MODE: Set project_type='software' and language='python'. Write a pure Python 3 CLI tool ('main.py') using standard library (urllib.request, json) or 'requests'. "
        "NEVER create index.html, worker.js, or placeholder API keys. Use the exact endpoints found in the fetched webpage/script source above."
    )

if smart_hints:
    sys_msg += "\n\nAUTO-DETECTED REQUIREMENTS:\n" + "\n".join(smart_hints)

if not slop_mode:
    sys_msg += "\n\nANTI-SLOP QUALITY: Build a polished, deeply functional app with cohesive custom styling and zero placeholder stubs."

custom_sys = os.environ.get("CUSTOM_SYSTEM_PROMPT", "").strip()
if custom_sys:
    sys_msg += f"\n\nADDITIONAL USER SYSTEM INSTRUCTIONS:\n{custom_sys}"
def gen_img(desc, out_path):
    if key:
        u2 = f"https://{host}/v1beta/models/gemini-2.5-flash-image:generateContent?key={key}"
        p2 = {"contents": [{"parts": [{"text": f"Generate an image: {desc}"}]}], "generationConfig": {"responseModalities": ["IMAGE"]}}
        r2 = urllib.request.Request(u2, data=json.dumps(p2).encode(), headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r2, timeout=45) as resp:
                for part in json.loads(resp.read().decode())["candidates"][0]["content"]["parts"]:
                    if "inlineData" in part:
                        os.makedirs(os.path.dirname(out_path), exist_ok=True)
                        open(out_path, "wb").write(base64.b64decode(part["inlineData"]["data"]))
                        return True
        except Exception:
            pass
    try:
        time.sleep(3)
        encoded = urllib.parse.quote(desc)
        u3 = f"https://{p_img_host}/{encoded}?width=1024&height=768&nologo=true"
        r3 = urllib.request.Request(u3, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(r3, timeout=45) as resp:
            img_bytes = resp.read()
            if len(img_bytes) > 1000:
                os.makedirs(os.path.dirname(out_path), exist_ok=True)
                open(out_path, "wb").write(img_bytes)
                return True
    except Exception as e:
        print(f"      Warning: Image skipped ({e})", file=sys.stderr, flush=True)
    return False

def write_project(full_txt):
    s_idx = full_txt.find("{")
    e_idx = full_txt.rfind("}")
    if s_idx != -1 and e_idx != -1:
        full_txt = full_txt[s_idx:e_idx+1]
    parsed = json.loads(full_txt)
    files = parsed.get("files", [])
    secrets = [s for s in parsed.get("secrets", []) if s.get("name") not in ("", "N/A", "NONE")]
    if not files:
        raise ValueError("0 files returned")
    existing_imgs = [fn for fn in os.listdir("images") if fn.startswith("img_")] if os.path.isdir("images") else []
    img_num = len(existing_imgs) + 1
    for f in files:
        c = f["content"]
        for desc in re.findall(r'\{\{IMAGE:\s*(.*?)\}\}', c):
            rel = f"images/img_{img_num}.png"
            print(f"[5/7] Generating image {img_num}: {desc[:45]}...", file=sys.stderr, flush=True)
            if gen_img(desc, rel):
                c = c.replace(f"{{{{IMAGE: {desc}}}}}", rel, 1).replace(f"{{{{IMAGE:{desc}}}}}", rel, 1)
                print(f"      -> Saved {rel}", file=sys.stderr, flush=True)
            img_num += 1
        f["content"] = c
    for f in files:
        path = f["path"].lstrip("/")
        if ".." in path:
            continue
        if os.path.dirname(path):
            os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "w", encoding="utf-8").write(f["content"])
        print(f"      -> Wrote {path}", file=sys.stderr, flush=True)

    existing_names = {s["name"] for s in secrets}
    for f in files:
        if f["path"].endswith(".js"):
            for env_var in set(re.findall(r'\benv\.([A-Z][A-Z0-9_]{2,})\b', f["content"])):
                if env_var != "ASSETS" and env_var not in existing_names:
                    is_req = not any(opt in env_var for opt in ("_KV", "_ID", "ANALYTICS", "OPTIONAL"))
                    reason = "Optional history/storage feature (safe to skip!)" if not is_req else f"Core feature in {f['path']}"
                    secrets.append({"name": env_var, "required": is_req, "used_for": reason, "description": f"Found env.{env_var} in {f['path']}."})
                    existing_names.add(env_var)

    if secrets:
        open(".needed_secrets.json", "w", encoding="utf-8").write(json.dumps(secrets))
    elif os.path.exists(".needed_secrets.json"):
        os.remove(".needed_secrets.json")

models = ["groq"] + list(models)
for m in models:
    print(f"[1/7] Trying {m}...", file=sys.stderr, flush=True)
    if m == "groq":
        groq_f = os.path.expanduser("~/.groq_key")
        groq_raw = open(groq_f).read().strip() if os.path.exists(groq_f) else os.environ.get("GROQ_API_KEY", "").strip()
        if not groq_raw:
            continue
        g_ep = "https://" + "api.groq." + "com/openai/v1/chat/completions"
        for gkey in [k.strip() for k in groq_raw.split(",") if k.strip()]:
            for gm in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
                try:
                    print(f"[1/7] Trying Groq ({gm})...", file=sys.stderr, flush=True)
                    payload = {"model": gm, "messages": [{"role": "system", "content": sys_msg[:8000]}, {"role": "user", "content": user_task[:16000]}], "temperature": 0.2, "max_tokens": 8192, "response_format": {"type": "json_object"}}
                    req = urllib.request.Request(g_ep, data=json.dumps(payload).encode("utf-8"), headers={"Content-Type": "application/json", "Authorization": f"Bearer {gkey}", "User-Agent": "Mozilla/5.0"})
                    with urllib.request.urlopen(req, timeout=90) as resp:
                        text_out = json.loads(resp.read().decode("utf-8"))["choices"][0]["message"]["content"]
                    print(f"[4/7] Finished ({len(text_out)/1024:.1f} KB) via groq/{gm}. Writing files...", file=sys.stderr, flush=True)
                    m_json = re.search(r"\{[\s\S]*\}", text_out)
                    if m_json:
                        text_out = m_json.group(0)
                    text_out = re.sub(r",\s*([}\]])", r"\1", text_out)
                    try:
                        parsed = json.loads(text_out, strict=False)
                    except json.JSONDecodeError:
                        repaired = text_out.rstrip()
                        if repaired.count('"') % 2 != 0:
                            repaired += '"'
                        repaired += '"}]}'
                        parsed = json.loads(repaired, strict=False)
                    for fobj in parsed.get("files", []):
                        fpath = fobj.get("path", "").lstrip("/")
                        if fpath:
                            if os.path.dirname(fpath):
                                os.makedirs(os.path.dirname(fpath), exist_ok=True)
                            open(fpath, "w", encoding="utf-8").write(fobj.get("content", ""))
                            print(f"      -> Wrote {fpath}", file=sys.stderr, flush=True)
                    
                    if not os.path.exists("wrangler.toml") and not os.path.exists("wrangler.jsonc"):
                        pname = os.path.basename(os.getcwd()).lower().replace("_", "-")
                        if os.path.exists("worker.js") and os.path.exists("index.html"):
                            open("wrangler.toml", "w").write(f'name = "{pname}"\nmain = "worker.js"\ncompatibility_date = "2025-01-01"\n\n[assets]\ndirectory = "."\n')
                        elif os.path.exists("index.html"):
                            open("wrangler.toml", "w").write(f'name = "{pname}"\ncompatibility_date = "2025-01-01"\n\n[assets]\ndirectory = "."\n')
                        elif os.path.exists("main.py") and "WorkerEntrypoint" in open("main.py", errors="ignore").read():
                            open("wrangler.toml", "w").write(f'name = "{pname}"\nmain = "main.py"\ncompatibility_date = "2025-01-01"\ncompatibility_flags = ["python_workers"]\n')

                    if parsed.get("project_type") == "web":
                        open(".assetsignore", "w").write(".git\n.wrangler\n")
                    else:
                        json.dump({"language": parsed.get("language", ""), "setup_cmd": parsed.get("setup_cmd", ""), "run_cmd": parsed.get("run_cmd", "")}, open(".run.json", "w"), indent=2)
                    secrets = [s for s in parsed.get("secrets", []) if str(s.get("name", "")).strip().upper() not in ("", "NONE", "NONE_REQUIRED", "N/A", "NA", "OPTIONAL")]
                    json.dump(secrets, open(".secrets_needed.json", "w"), indent=2)
                    print(f"groq/{gm}")
                    sys.exit(0)
                except Exception as e:
                    print(f"      Groq {gm} failed ({e}), trying next...", file=sys.stderr, flush=True)
        continue

    if m == "llm7":
        try:
            u_l7 = f"https://{l7_host}/v1/chat/completions"
            l7_key = os.environ.get("LLM7_API_KEY", "unused")
            p_l7 = {"model": "default", "messages": [{"role": "system", "content": sys_msg}, {"role": "user", "content": user_task}]}
            r_l7 = urllib.request.Request(u_l7, data=json.dumps(p_l7).encode(), headers={"Content-Type": "application/json", "Authorization": f"Bearer {l7_key}", "User-Agent": "Mozilla/5.0"})
            print("[2/7] Sending request to LLM7.io...", file=sys.stderr, flush=True)
            with urllib.request.urlopen(r_l7, timeout=90) as resp:
                content = json.loads(resp.read().decode())["choices"][0]["message"]["content"]
                print(f"[3/7] LLM7 returned {len(content) / 1024:.1f} KB...", file=sys.stderr, flush=True)
                write_project(content)
                print("llm7")
                sys.exit(0)
        except Exception as e:
            print(f"      LLM7 failed ({e}), trying next...", file=sys.stderr, flush=True)
            continue

    url = f"https://{host}/v1beta/models/{m}:streamGenerateContent?alt=sse&key={key}"
    payload = {"contents": [{"parts": [{"text": f"{sys_msg}\n\n{user_task}"}]}]}
    if not m.startswith("gemma"):
        payload["generationConfig"] = {
            "responseMimeType": "application/json",
            "responseSchema": {
                "type": "OBJECT",
                "properties": {
                    "files": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {"path": {"type": "STRING"}, "content": {"type": "STRING"}}, "required": ["path", "content"]}},
                    "secrets": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {"name": {"type": "STRING"}, "required": {"type": "BOOLEAN"}, "used_for": {"type": "STRING"}, "description": {"type": "STRING"}}, "required": ["name", "required", "used_for", "description"]}}
                },
                "required": ["files"]
            }
        }
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={"Content-Type": "application/json"})
    print(f"[2/7] Sending request to {m}...", file=sys.stderr, flush=True)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            chunks, total, started, last_t = [], 0, False, time.time()
            for raw in resp:
                line = raw.decode().strip()
                if not line.startswith("data: ") or line[6:] in ("", "[DONE]"):
                    continue
                try:
                    ev = json.loads(line[6:])
                    for p in ev.get("candidates", [{}])[0].get("content", {}).get("parts", []):
                        txt = p.get("text", "")
                        if txt:
                            if not started:
                                print(f"[3/7] {m} is streaming code...", file=sys.stderr, flush=True)
                                started = True
                            chunks.append(txt)
                            total += len(txt)
                            if time.time() - last_t >= 2.0:
                                print(f"      ...received {total / 1024:.1f} KB so far...", file=sys.stderr, flush=True)
                                last_t = time.time()
                except Exception:
                    continue
            print(f"[4/7] Finished ({total / 1024:.1f} KB). Checking for images...", file=sys.stderr, flush=True)
            write_project("".join(chunks))
            print(m)
            sys.exit(0)
    except urllib.error.HTTPError as e:
        if e.code in (429, 404, 503, 403):
            print(f"      {m} unavailable/quota hit (HTTP {e.code}), falling back...", file=sys.stderr, flush=True)
            continue
        print(f"API Error ({e.code}): {e.read().decode()}", file=sys.stderr, flush=True)
        sys.exit(1)
    except Exception as e:
        print(f"      {m} failed ({e}), trying next...", file=sys.stderr, flush=True)
        continue

print("All models failed.", file=sys.stderr, flush=True)
sys.exit(1)
