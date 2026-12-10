#!/usr/bin/env python3
"""Delete leftover transient releases that hold no bytes at all.

A release is purged only when BOTH are true:
  * it has zero assets (nothing served, nothing to lose), and
  * its tag is a transient slice container: part-* or det-*.
NEVER touched: pg-* (the TMDb gate marker that publish checks before deciding it may skip a Firestore
read - deleting it would make publishing depend on the exhausted reads again), m-* (merge marker),
v-*, w-*, app-latest, moved, status, catadd, published_verified.
Drafts are left alone. Everything else is left alone.

env: GH_MAIN_TOKEN (token for MAIN_REPO), MAIN_REPO, DRY ("1" = only list).
stdin: one line per repo: owner/repo|token
Writes state/purge_empty.json and prints a per-repo count.
"""
import json, os, sys, urllib.request, urllib.error, datetime, concurrent.futures as cf

DRY = os.environ.get("DRY", "") == "1"
MAIN = os.environ.get("MAIN_REPO", "")
MAIN_TOK = os.environ.get("GH_MAIN_TOKEN", "")
TRANSIENT = ("part-", "det-")
KEEP = ("v-", "w-", "pg-", "m-", "app-latest", "moved", "status", "catadd", "published_verified")


def gh(tok, method, path, body=None):
    r = urllib.request.Request(
        "https://api.github.com/" + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json"},
    )
    try:
        with urllib.request.urlopen(r, timeout=40) as f:
            b = f.read()
            return f.status, (json.loads(b) if b else {})
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except Exception:
            return e.code, {}
    except Exception as e:
        return 0, {"error": str(e)[:60]}


def releases(tok, repo):
    out, page, err = [], 1, None
    while page <= 10:
        code, d = gh(tok, "GET", f"repos/{repo}/releases?per_page=100&page={page}")
        if code != 200 or not isinstance(d, list) or not d:
            if page == 1 and code != 200:
                err = f"http {code} {str(d.get('message') or d.get('error') or '')[:60]}"
            break
        out += d
        if len(d) < 100:
            break
        page += 1
    return out, err


def purge(item):
    repo, toks = item
    rels, err = [], None
    for tok in toks:
        rels, err = releases(tok, repo)
        if rels:
            err = None
            break
    if not rels:
        return repo, {"releases": 0, "purged": 0, "kept_empty": 0, "error": err or "no releases"}
    purge_list, kept_empty, kept_other = [], 0, 0
    for r in rels:
        tag = r.get("tag_name") or ""
        n = len(r.get("assets") or [])
        if r.get("draft"):
            kept_other += 1
            continue
        if n > 0:
            kept_other += 1
            continue
        if tag.startswith(TRANSIENT):
            purge_list.append((r["id"], tag))
        else:
            kept_empty += 1
    deleted = []
    for rid, tag in purge_list:
        if DRY:
            deleted.append(tag)
            continue
        code, _ = gh(tok, "DELETE", f"repos/{repo}/releases/{rid}")
        if code in (204, 200, 404):
            deleted.append(tag)
    return repo, {"releases": len(rels), "purged": len(deleted), "kept_empty": kept_empty,
                  "kept_other": kept_other, "tags": deleted[:400]}


def main():
    rows = {}
    for line in sys.stdin.read().splitlines():
        line = line.strip()
        if not line or "|" not in line:
            continue
        repo, tok = line.split("|", 1)
        repo, tok = repo.strip(), tok.strip()
        if not repo or not tok:
            continue
        lst = rows.setdefault(repo, [])
        if tok not in lst:
            lst.append(tok)
    if MAIN and MAIN_TOK:
        rows.setdefault(MAIN, []).insert(0, MAIN_TOK)
    rows = [(repo, toks) for repo, toks in rows.items()]
    print(f"purge_empty: {len(rows)} repos, {sum(len(t) for _, t in rows)} token candidates, dry={DRY}", flush=True)
    log = {"at": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
           "dry": DRY, "repos": {}}
    total = 0
    with cf.ThreadPoolExecutor(6) as ex:
        for repo, res in ex.map(purge, rows):
            log["repos"][repo] = res
            total += res.get("purged", 0)
            print(f"  {repo}: releases={res['releases']} purged={res.get('purged')} "
                  f"kept_empty={res.get('kept_empty')} other={res.get('kept_other')} {res.get('error','')}", flush=True)
    log["total_purged"] = total
    os.makedirs("state", exist_ok=True)
    prev = {}
    try:
        prev = json.load(open("state/purge_empty.json"))
    except Exception:
        prev = {}
    hist = prev.get("history") or []
    hist.append(log)
    json.dump({"history": hist[-20:]}, open("state/purge_empty.json", "w"), ensure_ascii=False, indent=1)
    print(f"purge_empty: total purged {total}")


if __name__ == "__main__":
    main()
