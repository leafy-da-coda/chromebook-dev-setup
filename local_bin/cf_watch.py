import os, sys, re, time, json, socket, subprocess, urllib.request, urllib.error

_orig = socket.getaddrinfo
socket.getaddrinfo = lambda *a, **k: [r for r in _orig(*a, **k) if r[0] == socket.AF_INET]

cf_name = sys.argv[1] if len(sys.argv) > 1 else ""
if not cf_name:
    sys.exit(0)

acc_id = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "c81487686cf32df37893397c5ef8cd07")
cfg_path = os.path.expanduser("~/.config/.wrangler/config/default.toml")

def get_pages_latest():
    res = subprocess.run(
        ["wrangler", "pages", "deployment", "list", "--project-name", cf_name, "--json"],
        capture_output=True, text=True
    )
    if res.returncode != 0:
        return None
    try:
        deps = json.loads(res.stdout)
        return deps[0] if deps else None
    except Exception:
        return None

def get_worker_latest():
    # Trigger a quick wrangler call if needed to keep OAuth token fresh
    token = ""
    if os.path.exists(cfg_path):
        m = re.search(r'oauth_token\s*=\s*"([^"]+)"', open(cfg_path).read())
        if m:
            token = m.group(1)
    if not token:
        return None

    host = "api" + "." + "cloudflare.com"
    # Check Workers Builds API first (for Git-connected Workers), fallback to script deployments
    builds_url = f"https://{host}/client/v4/accounts/{acc_id}/builds/workers/{cf_name}/builds"
    req = urllib.request.Request(builds_url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            builds = data.get("result", [])
            if builds:
                return {"type": "worker_build", "data": builds[0]}
    except Exception:
        pass

    deps_url = f"https://{host}/client/v4/accounts/{acc_id}/workers/scripts/{cf_name}/deployments"
    req2 = urllib.request.Request(deps_url, headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req2, timeout=15) as resp:
            data = json.loads(resp.read().decode())
            items = data.get("result", {}).get("deployments", [])
            if items:
                return {"type": "worker_dep", "data": items[0]}
    except Exception:
        pass
    return None

print(f"Checking Cloudflare (Pages & Workers) for '{cf_name}'...", flush=True)
time.sleep(2)

# 1. Try Cloudflare Pages
page_dep = get_pages_latest()
if page_dep is not None:
    prev_id = page_dep.get("Id") or page_dep.get("id")
    print(f"  [Cloudflare Pages] Found project '{cf_name}'. Watching build...", flush=True)

    for _ in range(12):
        cur = get_pages_latest()
        cur_id = (cur.get("Id") or cur.get("id")) if cur else None
        if cur_id and cur_id != prev_id:
            break
        time.sleep(2)

    last_state = ""
    while True:
        dep = get_pages_latest()
        if not dep:
            break
        status = dep.get("Status") or dep.get("latest_stage", {}).get("status") or "Building"
        stage = dep.get("Stage") or dep.get("latest_stage", {}).get("name") or "deploy"
        state_str = f"{stage} -> {status}"

        if state_str != last_state:
            print(f"  [Cloudflare Pages] {state_str}", flush=True)
            last_state = state_str

        low_status = status.lower()
        if "success" in low_status or ("active" in low_status and stage.lower() == "deploy"):
            live_url = dep.get("Deployment") or dep.get("url") or f"https://{cf_name}.pages.dev"
            print(f"=== CLOUDFLARE PAGES LIVE! {live_url} ===", flush=True)
            sys.exit(0)
        if any(x in low_status for x in ("fail", "cancel", "error")):
            print(f"=== CLOUDFLARE PAGES BUILD FAILED ({state_str}) ===", flush=True)
            sys.exit(1)
        time.sleep(2)

# 2. Try Cloudflare Workers
worker_info = get_worker_latest()
if worker_info is not None:
    print(f"  [Cloudflare Worker] Found '{cf_name}.leafcities.workers.dev'. Watching build...", flush=True)
    prev_id = worker_info["data"].get("build_uuid") or worker_info["data"].get("id")

    for _ in range(12):
        cur = get_worker_latest()
        cur_id = (cur["data"].get("build_uuid") or cur["data"].get("id")) if cur else None
        if cur_id and cur_id != prev_id:
            break
        time.sleep(2)

    last_state = ""
    while True:
        cur = get_worker_latest()
        if not cur:
            break
        d = cur["data"]
        if cur["type"] == "worker_build":
            status = d.get("status", "running")
            outcome = d.get("build_outcome") or ""
            state_str = f"build -> {status}" + (f" ({outcome})" if outcome else "")
            if state_str != last_state:
                print(f"  [Cloudflare Worker] {state_str}", flush=True)
                last_state = state_str
            if status in ("stopped", "completed", "success") or outcome == "success":
                if outcome in ("fail", "error", "cancelled"):
                    print(f"=== CLOUDFLARE WORKER BUILD FAILED ({outcome}) ===", flush=True)
                    sys.exit(1)
                print(f"=== CLOUDFLARE WORKER LIVE! https://{cf_name}.leafcities.workers.dev ===", flush=True)
                sys.exit(0)
        else:
            dep_id = d.get("id", "")
            print(f"  [Cloudflare Worker] Deployed version {dep_id[:8]}", flush=True)
            print(f"=== CLOUDFLARE WORKER LIVE! https://{cf_name}.leafcities.workers.dev ===", flush=True)
            sys.exit(0)
        time.sleep(2)

print(f"Could not find a Pages project or Worker named '{cf_name}'.")
print(f"Tip: If Cloudflare uses a different name, run: update <repo> \"msg\" <cloudflare-name>")
