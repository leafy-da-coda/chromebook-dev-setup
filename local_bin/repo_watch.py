import os, sys, time, subprocess

target_repo = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] != "all" else None
custom_cf = sys.argv[2] if len(sys.argv) > 2 else None

home = os.path.expanduser("~")
ignore_dirs = {".git", ".wrangler", "node_modules"}

def find_repos():
    if target_repo:
        p = os.path.join(home, target_repo)
        return [target_repo] if os.path.isdir(p) else []
    repos = []
    for name in sorted(os.listdir(home)):
        if name.startswith("."):
            continue
        p = os.path.join(home, name)
        if os.path.isdir(p) and os.path.isdir(os.path.join(p, ".git")):
            repos.append(name)
    return repos

def get_snapshot(repos):
    snap = {}
    for repo in repos:
        repo_dir = os.path.join(home, repo)
        for root, dirs, files in os.walk(repo_dir):
            dirs[:] = [d for d in dirs if d not in ignore_dirs]
            for fn in files:
                p = os.path.join(root, fn)
                try:
                    st = os.stat(p)
                    snap[(repo, os.path.relpath(p, repo_dir))] = (st.st_mtime, st.st_size)
                except Exception:
                    pass
    return snap

repos = find_repos()
if not repos:
    print("No synced Git repositories found in ~/." if not target_repo else f"Folder ~/{target_repo} not found.")
    sys.exit(1)

last_snap = get_snapshot(repos)
print(f"=== AUTO-WATCHING {len(repos)} REPO(S): {', '.join(repos)} ===", flush=True)
print("Save any file in Chrome Files or Linux to auto-deploy! (Press Ctrl+C to stop)", flush=True)

try:
    while True:
        time.sleep(2)
        if not target_repo:
            repos = find_repos()
        cur_snap = get_snapshot(repos)
        if cur_snap != last_snap:
            time.sleep(1.5)
            cur_snap = get_snapshot(repos)
            changed_repos = {}
            for key, val in cur_snap.items():
                if last_snap.get(key) != val:
                    changed_repos.setdefault(key[0], []).append(key[1])
            for key in last_snap:
                if key not in cur_snap:
                    changed_repos.setdefault(key[0], []).append(f"deleted:{key[1]}")

            for repo, files in changed_repos.items():
                summary = ", ".join(files[:3])
                cf_name = custom_cf if (target_repo and custom_cf) else repo
                print(f"\n[{repo}: {summary}] Auto-updating...", flush=True)
                subprocess.run(["bash", "-ic", f'update "{repo}" "Auto-update: {summary}" "{cf_name}"'])

            last_snap = get_snapshot(repos)
            print(f"\n=== Watching {', '.join(repos)} for next save... ===", flush=True)
except KeyboardInterrupt:
    print("\nStopped auto-watching.")
