import re
import os, sys, json, urllib.request, urllib.error


def resolve_repo_url(repo_name, cf_sub):
    home = os.path.expanduser("~")
    cf_file = os.path.join(home, ".cf_worker_url")
    saved_url = open(cf_file).read().strip() if os.path.isfile(cf_file) else ""
    candidates = [os.path.join(home, repo_name)]
    if repo_name == "chaoshack" and saved_url:
        m = re.match(r"https?://([^.]+)\.", saved_url)
        if m:
            candidates.insert(0, os.path.join(home, m.group(1)))
    for d in candidates:
        wt = os.path.join(d, "wrangler.toml")
        if os.path.isfile(wt):
            wtxt = open(wt, errors="ignore").read()
            nm = re.search(r'^name\s*=\s*"([^"]+)"', wtxt, re.M)
            proj = nm.group(1) if nm else repo_name
            is_pages = ("pages_build_output_dir" in wtxt) or (not re.search(r'^main\s*=', wtxt, re.M)) or os.path.isfile(os.path.join(d, "_worker.js"))
            return f"https://{proj}.pages.dev" if is_pages else f"https://{proj}.{cf_sub}.workers.dev"
    if repo_name == "chaoshack" and saved_url:
        return saved_url
    if repo_name in ("k-fiction", "kfics"):
        return f"https://{repo_name}.pages.dev"
    return f"https://{repo_name}.{cf_sub}.workers.dev"

HOST = "bot-auth." + "linuxuserv2" + ".workers.dev"
AUTH_URL = "https://" + HOST
SESSION_FILE = os.path.expanduser("~/.linux_ai_session.json")

def post_json(path, payload):
    req = urllib.request.Request(
        AUTH_URL + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"}
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode())
        except Exception:
            return e.code, {"error": str(e)}
    except Exception as e:
        return 500, {"error": str(e)}

cmd = sys.argv[1] if len(sys.argv) > 1 else "status"

if cmd == "login":
    print("=== linuxTools Account Login / Register ===")
    owner_code = input("Do you own this system? Enter Owner Code (or press ENTER to skip): ").strip()
    username = input("linuxTools Username: ").strip().lower()
    password = input("linuxTools Password: ").strip()

    status, data = post_json("/auth", {
        "owner_code": owner_code,
        "username": username,
        "password": password
    })

    if status != 200:
        print(f"Login failed: {data.get('error', 'Unknown error')}")
        sys.exit(1)

    bot = data["bot"]
    ai_cfg = data.get("ai", {})
    session = {
        "username": data["username"],
        "password": password,
        "owner_code": owner_code,
        "isAdmin": data.get("isAdmin", False),
        "repos": data.get("repos", []),
        "bot": bot
    }
    open(SESSION_FILE, "w").write(json.dumps(session, indent=2))
    os.chmod(SESSION_FILE, 0o600)

    os.system(f'git config --global user.name "{bot["gh_user"]}"')
    os.system(f'git config --global user.email "{bot["gh_email"]}"')
    os.system('git config --global credential.helper store')
    cred_path = os.path.expanduser("~/.git-credentials")
    open(cred_path, "w").write(f"https://{bot['gh_user']}:{bot['gh_token']}@github.com\n")
    os.chmod(cred_path, 0o600)

    env_path = os.path.expanduser("~/.dev_env.sh")
    gem_key = ai_cfg.get("gemini_key", "")
    l7_key = ai_cfg.get("llm7_key", "unused")
    env_lines = [
        f'export LINUX_AI_USER="{data["username"]}"',
        f'export LINUX_AI_ADMIN="{"true" if session["isAdmin"] else "false"}"',
        f'export GH_USER="{bot["gh_user"]}"',
        f'export CF_SUB="{bot["cf_sub"]}"',
        f'export CLOUDFLARE_API_TOKEN="{bot["cf_token"]}"',
        f'export CLOUDFLARE_ACCOUNT_ID="{bot["cf_account_id"]}"',
        f'export GEMINI_API_KEY="{gem_key}"',
        f'export LLM7_API_KEY="{l7_key}"',
        'export PATH="$HOME/.local/bin:/usr/local/bin:$PATH"',
        '[ -f ~/.ai_sysprompt ] && export CUSTOM_SYSTEM_PROMPT="$(cat ~/.ai_sysprompt)"'
    ]
    open(env_path, "w").write("\n".join(env_lines) + "\n")

    role = "ADMIN (Full access to all repos)" if session["isAdmin"] else f"USER (Prefix: {data['username']}-*)"
    print(f"\n[OK] {data['message']}")
    print(f"Role: {role}")
    print("Your repositories:")
    if session["repos"]:
        for r in session["repos"]:
            print(f"  - {r}  ->  {resolve_repo_url(r, bot['cf_sub'])}")
    else:
        print("  (No repositories yet — run: create my-site \"Your idea\")")

elif cmd == "repos":
    if not os.path.exists(SESSION_FILE):
        print("Not logged in. Run: login")
        sys.exit(1)
    s = json.load(open(SESSION_FILE))
    action = sys.argv[2] if len(sys.argv) > 2 else "list"
    repo = sys.argv[3] if len(sys.argv) > 3 else ""
    status, data = post_json("/repos", {
        "username": s["username"],
        "password": s["password"],
        "owner_code": s.get("owner_code", ""),
        "action": action,
        "repo": repo
    })
    if status != 200:
        print(f"Error: {data.get('error', 'Permission denied')}", file=sys.stderr)
        sys.exit(1)
    s["repos"] = data.get("repos", [])
    open(SESSION_FILE, "w").write(json.dumps(s, indent=2))
    if action == "list":
        sub = s["bot"]["cf_sub"]
        print(f"Repositories for '{s['username']}' ({'ADMIN' if data.get('isAdmin') else 'USER'}):")
        for r in s["repos"]:
            print(f"  - {r}  ->  {resolve_repo_url(r, sub)}")
        if not s["repos"]:
            print("  (None yet)")
