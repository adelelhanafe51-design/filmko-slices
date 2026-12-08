#!/usr/bin/env python3
"""tools/queue_fill.py - keep the re-fetch queue supplied without a human.

What it does, in order, and it never deletes a row:
 1. merges every worker account's tools/redo_queue.tsv into the home queue (the slices fleet_add split away)
 2. finds ids that failed and have no url anywhere: takes the last N fetch runs per account, reads the head of
    the run log and recovers the source url the run was dispatched with (the same recovery used for the 106)
 3. appends what it recovered and leaves everything else untouched

Env: GH_PAT (token), REPO (owner/repo), GH_EXTRA (newline tokens), GH_RD1, GH_RD2, LOOKBACK (runs per account).
Prints counts only, never a token.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

API = "https://api.github.com"
TOK = os.environ.get("GH_PAT", "")
REPO = os.environ.get("REPO", "")
LOOKBACK = int(os.environ.get("LOOKBACK", "60"))
QFILE = "tools/redo_queue.tsv"
LOG_BUDGET = 40
URL_RE = re.compile(r"https://[A-Za-z0-9.\-]*akwam[A-Za-z0-9.\-]*/[^\s\"'<>\\]+")


def gh(path, token=None, raw=False):
    req = urllib.request.Request(API + path)
    req.add_header("Authorization", "Bearer " + (token or TOK))
    req.add_header("Accept", "application/vnd.github.raw" if raw else "application/vnd.github+json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            body = r.read().decode("utf-8", "replace")
            return body if raw else json.loads(body)
    except Exception as e:
        print("  gh %s failed: %s" % (path.split("?")[0], e))
        return None


def read_queue():
    rows = []
    if not os.path.exists(QFILE):
        return rows
    for line in open(QFILE, encoding="utf-8"):
        line = line.rstrip("\n")
        if not line.strip():
            continue
        f = line.split("\t")
        while len(f) < 4:
            f.append("")
        rows.append(f[:4])
    return rows


def write_queue(rows):
    with open(QFILE, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write("\t".join(r) + "\n")


def accounts():
    out = [(REPO, TOK)]
    toks = []
    for k in ("GH_RD1", "GH_RD2"):
        if os.environ.get(k):
            toks.append(os.environ[k])
    toks += [t for t in (os.environ.get("GH_EXTRA") or "").splitlines() if t.strip()]
    for t in toks:
        u = gh("/user", t)
        if not u or not u.get("login"):
            continue
        login = u["login"]
        repo = "%s/filmko-pipeline" % login
        if repo.lower() == REPO.lower() or any(r.lower() == repo.lower() for r, _ in out):
            continue
        if gh("/repos/%s/contents/.github/workflows/fetch.yml" % repo, t) is None:
            continue
        out.append((repo, t))
    return out


def log_head(repo, token, run_id, lines=250):
    """first lines of a job log, as text (the url is written before the long work starts)"""
    req = urllib.request.Request("%s/repos/%s/actions/runs/%s/jobs" % (API, repo, run_id))
    req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            jobs = json.loads(r.read().decode())["jobs"]
    except Exception:
        return ""
    if not jobs:
        return ""
    jid = jobs[0]["id"]
    req = urllib.request.Request("%s/repos/%s/actions/jobs/%s/logs" % (API, repo, jid))
    req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            text = r.read().decode("utf-8", "replace")
    except Exception:
        return ""
    return "\n".join(text.splitlines()[:lines])



def firestore_urls():
    """every pjstatus doc that recorded the url the app dispatched with (field url, written by fetch.yml)"""
    sa = os.environ.get("FIREBASE_SA") or ""
    if not sa:
        print("pjstatus: no FIREBASE_SA in env - skipped")
        return []
    try:
        sa = json.loads(sa)
    except Exception as e:
        print("pjstatus: FIREBASE_SA unreadable (%s)" % e)
        return []
    now = int(__import__("time").time())
    hdr = b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    pay = b64url(json.dumps({"iss": sa["client_email"], "scope": "https://www.googleapis.com/auth/datastore",
                             "aud": "https://oauth2.googleapis.com/token", "iat": now, "exp": now + 3600}).encode())
    import subprocess
    import tempfile
    with tempfile.NamedTemporaryFile("w", suffix=".pem", delete=False) as fh:
        fh.write(sa["private_key"])
        kpath = fh.name
    try:
        sig = b64url(subprocess.run(["openssl", "dgst", "-sha256", "-sign", kpath],
                                    input=(hdr + "." + pay).encode(),
                                    capture_output=True, check=True).stdout)
    finally:
        os.unlink(kpath)
    body = "grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer&assertion=" + hdr + "." + pay + "." + sig
    try:
        req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body.encode(),
                                     headers={"content-type": "application/x-www-form-urlencoded"})
        tok = json.loads(urllib.request.urlopen(req, timeout=30).read())["access_token"]
    except Exception as e:
        print("pjstatus: auth failed (%s)" % e)
        return []
    url = ("https://firestore.googleapis.com/v1/projects/%s/databases/(default)/documents/pjstatus?pageSize=400"
           % sa.get("project_id", "filmko-main"))
    try:
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
        docs = json.loads(urllib.request.urlopen(req, timeout=45).read()).get("documents", [])
    except Exception as e:
        print("pjstatus: read failed (%s) - quota or outage, will retry next cycle" % e)
        return []
    out = []
    for d in docs:
        f = d.get("fields") or {}
        u = ((f.get("url") or {}).get("stringValue") or "").strip()
        if u.startswith("http"):
            out.append((d["name"].split("/")[-1], u))
    print("pjstatus: %d doc(s), %d with a recorded url" % (len(docs), len(out)))
    return out


def b64url(b):
    return __import__("base64").urlsafe_b64encode(b).rstrip(b"=").decode()


def main():
    rows = read_queue()
    have = {r[0] for r in rows}
    start = len(rows)
    added_merge = added_log = 0

    accts = accounts()
    print("accounts: %d (%s)" % (len(accts), ", ".join(r for r, _ in accts)))

    # 1) merge the slices the other accounts still hold
    for repo, tok in accts[1:]:
        body = gh("/repos/%s/contents/%s" % (repo, QFILE), tok, raw=True)
        if not body:
            continue
        n = 0
        for line in body.splitlines():
            f = line.split("\t")
            if len(f) < 2 or not f[0].strip():
                continue
            if f[0] in have:
                continue
            while len(f) < 4:
                f.append("")
            rows.append(f[:4])
            have.add(f[0])
            n += 1
        print("merge %s: +%d" % (repo, n))
        added_merge += n

    # 2) recover urls for failed runs that are in no queue and have no release
    tags = set()
    page = 1
    while page <= 3:
        rel = gh("/repos/%s/releases?per_page=100&page=%d" % (REPO, page))
        if not rel:
            break
        tags |= {r["tag_name"] for r in rel}
        if len(rel) < 100:
            break
        page += 1
    print("releases seen: %d" % len(tags))

    for repo, tok in accts:
        cand = []
        for page in range(1, 11):
            runs = gh("/repos/%s/actions/runs?per_page=100&page=%d" % (repo, page), tok)
            if not runs:
                break
            for run in runs.get("workflow_runs", []):
                m = re.match(r"^(?:enc\s+)?fetch\s+(\S+)$", run.get("display_title") or "")
                if not m:
                    continue
                iid = m.group(1)
                if iid in have or ("v-" + iid) in tags:
                    continue
                # failures and cancellations first: a success usually published already
                cand.append((0 if run.get("conclusion") in ("failure", "cancelled") else 1, run))
            if len(runs.get("workflow_runs", [])) < 100:
                break
        cand.sort(key=lambda c: c[0])
        global LOG_BUDGET
        for _, run in cand[:60]:
            if LOG_BUDGET <= 0:
                break
            LOG_BUDGET -= 1
            title = run.get("display_title") or ""
            m = re.match(r"^(?:enc\s+)?fetch\s+(\S+)$", title)
            if not m:
                continue
            iid = m.group(1)
            if iid in have or ("v-" + iid) in tags:
                continue
            head = log_head(repo, tok, run["id"])
            if not head:
                continue
            url = ""
            for line in head.splitlines():
                for cand in URL_RE.findall(line):
                    if "/download/" in cand or "/episode/" in cand or "/movie/" in cand or "/series/" in cand:
                        url = cand
                        break
                if url:
                    break
            if not url:
                continue
            rows.append([iid, url, "", ""])
            have.add(iid)
            added_log += 1
            print("recovered url for %s from %s run %s" % (iid, repo, run["id"]))

    # 3) the catalog is the supply: every title that is not published and not queued goes in
    added_cat = 0
    try:
        cat = subprocess.run(["node", "tools/cat_urls.mjs"], capture_output=True, text=True, timeout=120).stdout
    except Exception as e:
        print("catalog read failed: %s" % e)
        cat = ""
    for line in cat.splitlines():
        f = line.split("\t")
        if len(f) != 2 or not f[0] or not f[1].startswith("http"):
            continue
        iid, url = f[0].strip(), f[1].strip()
        if iid in have or ("v-" + iid) in tags:
            continue
        rows.append([iid, url, "", ""])
        have.add(iid)
        added_cat += 1
    print("catalog fill: +%d" % added_cat)

    # 4) the only real source of new links: the url the app dispatched with, recorded in pjstatus
    added_pj = 0
    for iid, url in firestore_urls():
        if iid in have or ("v-" + iid) in tags:
            continue
        rows.append([iid, url, "", ""])
        have.add(iid)
        added_pj += 1
    print("pjstatus fill: +%d" % added_pj)

    write_queue(rows)
    print("queue: %d -> %d rows (merged %d, recovered %d, catalog %d, pjstatus %d)" % (start, len(rows), added_merge, added_log, added_cat, added_pj))


if __name__ == "__main__":
    sys.exit(main())
