import os, sys, json, re, glob, base64, mimetypes, urllib.request, urllib.parse, urllib.error, subprocess

dev_env = os.path.expanduser("~/.dev_env.sh")
if os.path.exists(dev_env):
    for line in open(dev_env):
        m = re.match(r'^export\s+([A-Z0-9_]+)="(.*)"$', line.strip())
        if m and not os.environ.get(m.group(1)):
            os.environ[m.group(1)] = m.group(2)

groq_file = os.path.expanduser("~/.groq_key")
groq_key = open(groq_file).read().strip() if os.path.exists(groq_file) else os.environ.get("GROQ_API_KEY", "").strip()
gem_key = os.environ.get("GEMINI_API_KEY", "").strip()
hist_file = os.path.expanduser("~/.ai_chat_history.json")
UA = {"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}

if len(sys.argv) > 1 and sys.argv[1] == "clear":
    if os.path.exists(hist_file):
        os.remove(hist_file)
    print("Cleared AI conversation history.")
    sys.exit(0)

cwd = os.getcwd()
proj = os.path.basename(cwd) if cwd != os.path.expanduser("~") else ""

files_ctx = []
if proj and os.path.isdir(cwd):
    for fn in sorted(os.listdir(cwd))[:6]:
        fp = os.path.join(cwd, fn)
        if os.path.isfile(fp) and fn.endswith((".html", ".js", ".py", ".toml", ".json", ".css", ".sh")):
            try:
                files_ctx.append(f"=== {fn} ===\n" + open(fp, errors="ignore").read()[:1500])
            except Exception:
                pass

sys_prompt = (
    "You are a helpful, casual coding assistant running directly inside the user's Linux terminal. "
    "Always speak directly to the user in first person (use I and you, NEVER refer to 'the user' in third person). "
    f"Current directory: {cwd} (project: {proj or 'home'}). "
    'Available terminal commands: create <name> "<prompt>", edit <name> "<prompt>", deploy <name>, run <name>, delete <name>, myrepos, login. '
    "Be concise, direct, and helpful. If asked to modify or build a project, explain briefly and end with a SINGLE line starting with RUN_CMD: "
    'using the exact format RUN_CMD: create <short-project-name> "<plain-english description>" or RUN_CMD: edit <project-name> "<plain-english description>". '
    "NEVER put raw code, backticks, or newlines inside RUN_CMD. "
    f"CRITICAL: The first argument after create or edit MUST be a short repository/folder name (like {proj or 'my-app'}), NEVER a filename like app.py or index.html!"
)


rules_file = os.path.expanduser("~/.ai_rules.md")
if os.path.exists(rules_file):
    sys_prompt += "\n\n" + open(rules_file, encoding="utf-8").read()[:2000]

if files_ctx:
    sys_prompt += "\n\nCurrent project files:\n" + "\n".join(files_ctx)[:6000]

history = []
if os.path.exists(hist_file):
    try:
        history = json.load(open(hist_file))[-8:]
    except Exception:
        history = []

def save_history():
    try:
        open(hist_file, "w").write(json.dumps(history[-10:], indent=2))
    except Exception:
        pass


def find_latest_screenshot():
    dirs = ["/mnt/chromeos/MyFiles/Downloads", os.path.expanduser("~/Downloads"), os.path.expanduser("~"), os.getcwd()]
    files = []
    for d in dirs:
        if os.path.isdir(d):
            for ext in ("*.png", "*.jpg", "*.jpeg", "*.webp"):
                files.extend(glob.glob(os.path.join(d, ext)))
    return max(files, key=os.path.getmtime) if files else None

def extract_images(text):
    images = []
    cleaned = text
    if "/shot" in cleaned:
        latest = find_latest_screenshot()
        if latest:
            print(f"[Attached screenshot: {latest}]", file=sys.stderr)
            cleaned = cleaned.replace("/shot", f"'{latest}'")
        else:
            print("[Warning: No screenshots found in Downloads]", file=sys.stderr)
    for token in re.findall(r"""'[^']+\.(?:png|jpg|jpeg|webp|gif)'|"[^"]+\.(?:png|jpg|jpeg|webp|gif)"|(?:~|/)\S+\.(?:png|jpg|jpeg|webp|gif)""", cleaned, re.I):
        path = os.path.expanduser(token.strip("'\"").replace("\\ ", " "))
        if os.path.isfile(path):
            mime = mimetypes.guess_type(path)[0] or "image/png"
            b64 = base64.b64encode(open(path, "rb").read()).decode("utf-8")
            images.append({"mime": mime, "b64": b64})
            cleaned = cleaned.replace(token, f"[Image: {os.path.basename(path)}]")
            print(f"[Loaded image: {path}]", file=sys.stderr)
    return cleaned.strip(), images

def ask_ai(hist, images=None):
    errors = []
    if images and gem_key:
        for model in ("gemini-2.5-flash", "gemini-3-flash-preview", "gemma-4-31b-it"):
            host = "generativelanguage.googleapis." + "com"
            url = f"https://{host}/v1beta/models/{model}:generateContent?key={gem_key}"
            parts = [{"text": hist[-1]["content"]}] + [{"inlineData": {"mimeType": i["mime"], "data": i["b64"]}} for i in images]
            payload = {"systemInstruction": {"parts": [{"text": sys_prompt[:10000]}]}, "contents": [{"role": "user", "parts": parts}]}
            req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=UA)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    return json.loads(r.read().decode())["candidates"][0]["content"]["parts"][0]["text"]
            except Exception as e:
                errors.append(f"{model}: {e}")

    if groq_key:
        g_ep = "https://" + "api.groq." + "com/openai/v1/chat/completions"
        for gm in ("openai/gpt-oss-120b", "openai/gpt-oss-20b", "qwen/qwen3.8-27b"):
            req = urllib.request.Request(
                g_ep,
                data=json.dumps({"model": gm, "messages": [{"role": "system", "content": sys_prompt[:8000]}] + hist[-6:]}).encode(),
                headers={**UA, "Authorization": f"Bearer {groq_key}"}
            )
            try:
                with urllib.request.urlopen(req, timeout=45) as r:
                    return json.loads(r.read().decode())["choices"][0]["message"]["content"]
            except urllib.error.HTTPError as e:
                errors.append(f"groq/{gm}: HTTP {e.code} {e.read().decode()[:100]}")
            except Exception as e:
                errors.append(f"groq/{gm}: {e}")
    else:
        errors.append("groq: NO KEY FOUND in ~/.groq_key or GROQ_API_KEY")

    if gem_key:
        for model in ("gemini-3-flash-preview", "gemini-2.5-flash", "gemma-4-31b-it"):
            host = "generativelanguage.googleapis." + "com"
            url = f"https://{host}/v1beta/models/{model}:generateContent?key={gem_key}"
            contents = [{"role": ("user" if m["role"] == "user" else "model"), "parts": [{"text": m["content"]}]} for m in hist[-6:]]
            payload = {"systemInstruction": {"parts": [{"text": sys_prompt[:10000]}]}, "contents": contents}
            req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=UA)
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.loads(r.read().decode())
                    return data["candidates"][0]["content"]["parts"][0]["text"]
            except urllib.error.HTTPError as e:
                errors.append(f"{model}: HTTP {e.code}")
            except Exception as e:
                errors.append(f"{model}: {e}")

    print("AI Error -> " + " | ".join(errors), file=sys.stderr)
    sys.exit(1)

def handle_turn(q):
    q, images = extract_images(q)
    if not q and images:
        q = "Look at this screenshot and help me with what is shown."
    history.append({"role": "user", "content": q})
    reply = ask_ai(history, images=images)
    history.append({"role": "assistant", "content": reply})
    save_history()
    print("\nAI > " + reply)
    for line in reply.splitlines():
        if line.startswith("RUN_CMD:"):
            cmd = line.replace("RUN_CMD:", "", 1).strip().strip("`")
            if cmd.count('"') % 2 != 0:
                cmd += '"'
            ans = input(f"\nRun `{cmd}` now? [Y/n]: ").strip().lower()
            if ans in ("", "y", "yes"):
                subprocess.run(["bash", "-ic", cmd])

if __name__ == "__main__":
    initial = " ".join(sys.argv[1:]).strip()
    if initial:
        handle_turn(initial)
        sys.exit(0)
    
    print("=== linuxTools Terminal Assistant (type 'exit' to quit, 'ai clear' to reset memory) ===")
    while True:
        try:
            q = input("\nYou > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not q or q.lower() in ("exit", "quit"):
            break
        handle_turn(q)
