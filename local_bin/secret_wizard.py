import os, json, subprocess

repo = os.environ["REPO_NAME"]
secrets = json.load(open(os.environ["SECRETS_FILE"]))
cache_file = os.path.expanduser("~/.ai_secrets.json")
saved = json.load(open(cache_file)) if os.path.exists(cache_file) else {}

cf_url = "https://" + "dash.cloudflare" + ".com/profile/api-tokens"
gem_url = "https://" + "aistudio.google" + ".com/apikey"

for s in secrets:
    name = s["name"]
    is_req = s.get("required", True)
    used_for = s.get("used_for", "Required by backend code")
    desc = s.get("description", "")
    badge = "[REQUIRED]" if is_req else "[OPTIONAL - Safe to press ENTER to skip]"

    print(f"\n==========================================================")
    print(f"  {badge} {name}")
    print(f"==========================================================")
    print(f"  What needs this: {used_for}")
    if not is_req:
        print("  If you skip it:  The main app still works fine; only this extra feature is disabled.")
    if desc:
        print(f"  Details:         {desc}")

    if "CF_" in name or "CLOUDFLARE" in name:
        print("\n  HOW TO CREATE YOUR CLOUDFLARE API TOKEN:")
        print(f"    1. Open this link in Chrome: {cf_url}")
        print("    2. Click the blue 'Create Token' button")
        print("    3. Token name (top box): Type anything you want (e.g. 'kobogen')")
        print("    4. Under 'Policies', click '</> Edit Cloudflare Workers'")
        print("    5. Under 'Account Resources', leave 'Include' -> pick your Account")
        print("    6. Under 'Zone Resources' (if shown), pick 'All zones'")
        print("    7. Scroll to the bottom -> click 'Continue to summary' -> click 'Create Token'")
        print("    8. Click 'Copy' on the token string (Cloudflare only shows it once!)")
    elif "KV" in name:
        print("\n  HOW TO CREATE THIS KV STORAGE ID (ONLY IF YOU WANT IT):")
        print(f"    1. Run in terminal: wrangler kv namespace create {name.replace('_ID', '')}")
        print("    2. Copy the 'id' value it prints and paste it here (or just press ENTER to skip)")
    elif "GEMINI" in name or "GOOGLE" in name:
        print("\n  HOW TO CREATE YOUR GEMINI API KEY:")
        print(f"    1. Open this link in Chrome: {gem_url}")
        print("    2. Click 'Create API key' -> select a project -> click 'Copy'")
    else:
        print(f"\n  HOW TO GET '{name}':")
        print(f"    1. Search Google for '{name} get api key', sign in, generate a new key, and copy it")

    if name in saved:
        ans = input(f"\n  Found saved {name} in your vault. Press ENTER to reuse it, or paste a new value (type 'skip' to skip): ").strip()
        val = saved[name] if ans == "" else ("" if ans.lower() == "skip" else ans)
    else:
        val = input(f"\n  Paste your {name} here (or press ENTER to skip): ").strip()

    if val:
        saved[name] = val
        open(cache_file, "w").write(json.dumps(saved, indent=2))
        os.chmod(cache_file, 0o600)
        print(f"  Uploading {name} securely to Cloudflare Worker '{repo}'...")
        res = subprocess.run(["wrangler", "secret", "put", name, "--name", repo], input=val, text=True)
        if res.returncode == 0:
            print(f"  [OK] {name} configured on Cloudflare!")
    else:
        print(f"  Skipped {name}.")
