#!/usr/bin/env python3
"""tools/pilot.py - the prep pipeline on GitHub, so the phone can stay closed.

What the app used to do on the device (AutoPilot.runOnce), done here instead:
 1. read the pending jobs the panel wrote to Firestore (hub/pjobs)
 2. for a new item: dispatch fetch.yml on the VidLink repo (same inputs the app sends)
 3. for a sent item: read the release v-<id> and the fetch run, work out the qualities
 4. for a ready item: build the same flat link map the app builds and write it to titles/{id}
    (episodes/{s..e..} for a series), then confirm main is really saved before marking it
 5. write the updated job states back to hub/pjobs

Env: FIREBASE_SA (service account json), GH_PAT (repo + workflow), VIDLINK_REPO, TMDB_KEY.
      PILOT_DRY=1 prints what it would do and writes nothing.

Nothing here deletes a job. A job whose item errors is marked error with the reason, the same
way the app marks it.
"""
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.parse
import urllib.request

API = "https://api.github.com"
FS = "https://firestore.googleapis.com/v1/projects/%s/databases/(default)/documents"
GH = os.environ.get("GH_PAT", "")
VL = os.environ.get("VIDLINK_REPO", "aaaaaaaaaaaaaana-tech/filmko-mirror")
TMDB = os.environ.get("TMDB_KEY", "")
DRY = os.environ.get("PILOT_DRY", "") in ("1", "true", "yes")

QUALITIES = [("144", "144p"), ("240", "240p"), ("360", "360p"), ("480", "480p"),
             ("720", "720p HD"), ("1080", "1080p Full HD"), ("1440", "1440p 2K"), ("4k", "4K Ultra HD")]


def base36_id():
    import random
    n = int(time.time() * 1000)
    digits = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = digits[r] + out
    return out + "".join(random.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(3))


def b64url(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def fs_token():
    sa = os.environ.get("FIREBASE_SA") or ""
    if not sa:
        raise SystemExit("no FIREBASE_SA in env")
    sa = json.loads(sa)
    now = int(time.time())
    hdr = b64url(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    pay = b64url(json.dumps({"iss": sa["client_email"], "scope": "https://www.googleapis.com/auth/datastore",
                             "aud": "https://oauth2.googleapis.com/token", "iat": now, "exp": now + 3600}).encode())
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
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=body.encode(),
                                 headers={"content-type": "application/x-www-form-urlencoded"})
    tok = json.loads(urllib.request.urlopen(req, timeout=30).read())["access_token"]
    return sa.get("project_id", "filmko-main"), tok


def fs_get(proj, tok, path):
    req = urllib.request.Request((FS % proj) + "/" + path, headers={"Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.loads(r.read())
    except Exception as e:
        print("  fs get %s: %s" % (path, e))
        return None


def fs_patch(proj, tok, path, fields, mask):
    url = (FS % proj) + "/" + path + "?updateMask.fieldPaths=" + "&updateMask.fieldPaths=".join(mask)
    body = json.dumps({"fields": fields}).encode()
    req = urllib.request.Request(url, data=body, method="PATCH",
                                 headers={"Authorization": "Bearer " + tok, "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status in (200, 201)
    except Exception as e:
        print("  fs write %s: %s" % (path, e))
        return False


def gh(path, method="GET", body=None):
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body else None)
    req.add_header("Authorization", "Bearer " + GH)
    req.add_header("Accept", "application/vnd.github+json")
    if body:
        req.add_header("content-type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            raw = r.read().decode("utf-8", "replace")
            return r.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception as e:
        return -1, {"err": str(e)}


def qkey(q):
    if q <= 180:
        tag = "144"
    elif q <= 300:
        tag = "240"
    elif q <= 400:
        tag = "360"
    elif q <= 600:
        tag = "480"
    elif q <= 800:
        tag = "720"
    elif q <= 1200:
        tag = "1080"
    elif q <= 1800:
        tag = "1440"
    else:
        tag = "4k"
    return tag


def qlabel(q):
    k = qkey(q)
    for key, label in QUALITIES:
        if key == k:
            return label
    return "4K" if q >= 2160 else "%dp" % q


def link_set(repo, item, direct=True):
    owner, name = repo.split("/", 1)
    base = "https://github.com/%s/releases/download/v-%s" % (repo, item["id"])
    page = "https://%s.github.io/%s/w.html?v=%s" % (owner.lower(), name, item["id"])
    ext = "flk" if item.get("enc") else "mp4"
    dirq = direct or bool(item.get("enc"))
    qs = item.get("qs") or []
    if item.get("legacy") or not qs:
        u = "%s/%s.%s" % (base, item["id"], ext)
        return (u if dirq else page), {}, {}
    play, dl = {}, {}
    for q in qs:
        k = qkey(q)
        dl[k] = "%s/%s-%d.%s" % (base, item["id"], q, ext)
        play[k] = ("%s/%s-%d.%s" % (base, item["id"], q, ext)) if dirq else ("%s&q=%d" % (page, q))
    best = max([q for q in qs if q <= 1080], default=None)
    if best is None:
        best = min(qs) if qs else 0
    main = play.get(qkey(best)) or next(iter(play.values()), "")
    return main, play, dl


def send(item, label):
    code, d = gh("/repos/%s/actions/workflows/fetch.yml/runs?per_page=40" % VL)
    if code == 200:
        for r in d.get("workflow_runs", []):
            if r.get("display_title") == "fetch %s" % item["id"]:
                return "exists"
    code, _ = gh("/repos/%s/actions/workflows/fetch.yml/dispatches" % VL, "POST",
                 {"ref": "main", "inputs": {"url": item.get("src", ""), "id": item["id"]}})
    if code == 204:
        return "ok"
    if code in (-1,):
        return "offline"
    if code in (401, 403, 404):
        return "auth"
    return "err:GitHub %s" % code


def check(item):
    code, rel = gh("/repos/%s/releases/tags/v-%s" % (VL, item["id"]))
    if code in (401, 403):
        return {"state": "auth"}
    rc, runs = gh("/repos/%s/actions/workflows/fetch.yml/runs?per_page=40" % VL)
    run = None
    if rc == 200:
        for r in runs.get("workflow_runs", []):
            if r.get("display_title") == "fetch %s" % item["id"]:
                run = r
                break
    if code == 200:
        fin = True if run is None else (run.get("status") == "completed" and run.get("conclusion") == "success")
        if fin:
            qs, legacy, fqs, flegacy, haskey = [], False, [], False, False
            for a in rel.get("assets", []):
                if a.get("state") != "uploaded":
                    continue
                n = a.get("name", "")
                m = re.fullmatch(re.escape(item["id"]) + r"-(\d+)\.mp4", n)
                mf = re.fullmatch(re.escape(item["id"]) + r"-(\d+)\.flk", n)
                if m:
                    qs.append(int(m.group(1)))
                elif n == item["id"] + ".mp4":
                    legacy = True
                elif mf:
                    fqs.append(int(mf.group(1)))
                elif n == item["id"] + ".flk":
                    flegacy = True
                elif n == item["id"] + ".key":
                    haskey = True
            if qs:
                return {"state": "ready", "qs": sorted(qs), "legacy": legacy, "enc": False}
            if legacy:
                return {"state": "ready", "qs": [], "legacy": True, "enc": False}
            if haskey and (fqs or flegacy):
                return {"state": "ready", "qs": sorted(fqs), "legacy": flegacy and not fqs, "enc": True}
    if run is not None and run.get("status") == "completed" and run.get("conclusion") not in (None, "success"):
        return {"state": "error", "err": "fetch failed (%s)" % run.get("conclusion")}
    return {"state": "running"}


def tmdb_meta(job):
    if not TMDB:
        return None
    kind = "tv" if job.get("type") == "series" else "movie"
    q = urllib.parse.quote(job.get("query", ""))
    req = urllib.request.Request("https://api.themoviedb.org/3/search/%s?api_key=%s&language=ar&query=%s" % (kind, TMDB, q))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            res = json.loads(r.read()).get("results") or []
    except Exception as e:
        print("  tmdb search failed: %s" % e)
        return None
    if not res:
        return None
    tid = res[0]["id"]
    req = urllib.request.Request("https://api.themoviedb.org/3/%s/%s?api_key=%s&language=ar&append_to_response=credits,external_ids" % (kind, tid, TMDB))
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            d = json.loads(r.read())
    except Exception as e:
        print("  tmdb details failed: %s" % e)
        return None
    poster = ("https://image.tmdb.org/t/p/w500" + d["poster_path"]) if d.get("poster_path") else ""
    cast = ", ".join([c.get("name", "") for c in ((d.get("credits") or {}).get("cast") or [])[:8]])
    return {
        "name": d.get("title") or d.get("name") or job.get("query", ""),
        "poster": poster,
        "story": d.get("overview") or "",
        "genre": ", ".join([g.get("name", "") for g in (d.get("genres") or [])]),
        "year": int(((d.get("release_date") or d.get("first_air_date") or "0")[:4]) or 0),
        "country": ", ".join([c.get("name", "") for c in (d.get("production_countries") or [])]),
        "language": d.get("original_language") or "",
        "rating": float(d.get("vote_average") or 0),
        "cast": cast,
        "rd": (d.get("external_ids") or {}).get("imdb_id") or "",
        "seasons": int(d.get("number_of_seasons") or 0),
        "complete": bool(poster and (d.get("overview") or "")),
    }


def sv(v):
    return {"stringValue": v}


def single(item, wait_min=8):
    """وضع اللوحة: عنصر واحد جاي من الـworkflow inputs — مفيش فايرستور في الطريق خالص.
    بيبعت الطلب لـfetch.yml، يستنى الإصدار، ويسلّم النتيجة للفهرس الثابت (catadd_from_releases)."""
    print("single item: id=%s type=%s name=%s" % (item.get("id"), item.get("type"), item.get("name")))
    r = send(item, item.get("name") or "")
    print("send -> %s" % r)
    if r in ("auth", "offline") or r.startswith("err"):
        return 2
    deadline = time.time() + max(60, int(wait_min) * 60)
    state = "running"
    while time.time() < deadline:
        s = check(item)
        state = s.get("state")
        print("check -> %s %s" % (state, s.get("qs") or s.get("err") or ""))
        if state in ("ready", "error", "auth"):
            break
        time.sleep(30)
    if state != "ready":
        print("not ready in time: %s" % state)
        return 1
    main_link, play, dl = link_set(VL, {"id": item["id"], "qs": item.get("qs") or [], "legacy": item.get("legacy", False), "enc": item.get("enc", False)})
    print("main=%s" % main_link)
    print("qualities=%s" % ",".join(sorted(play.keys())))
    # الفهرس الثابت: نفس السكربت اللي بيغذي /cat/ من الإصدارات، من غير فايرستور
    try:
        rc = subprocess.run([sys.executable, "tools/catadd_from_releases.py", "--only", item["id"]],
                            capture_output=True, text=True, timeout=600)
        print("catadd exit=%s" % rc.returncode)
        for line in (rc.stdout or "").splitlines()[-8:]:
            print("  " + line)
        if rc.returncode != 0:
            for line in (rc.stderr or "").splitlines()[-5:]:
                print("  err " + line)
    except Exception as e:
        print("catadd failed: %s" % e)
    return 0


def main():
    raw_item = os.environ.get("PILOT_ITEM") or ""
    if raw_item.strip():
        try:
            item = json.loads(raw_item)
        except Exception as e:
            print("PILOT_ITEM unreadable: %s" % e)
            return 1
        if not item.get("id"):
            item["id"] = base36_id()
        if not item.get("src"):
            print("PILOT_ITEM has no src url")
            return 1
        return single(item, int(os.environ.get("PILOT_WAIT_MIN") or 8))
    proj, tok = fs_token()
    doc = fs_get(proj, tok, "hub/pjobs")
    if not doc:
        print("no hub/pjobs doc - nothing to do")
        return 0
    raw = (((doc.get("fields") or {}).get("json") or {}).get("stringValue")) or ""
    try:
        jobs = json.loads(raw) if raw else []
    except Exception as e:
        print("hub/pjobs json unreadable: %s" % e)
        return 1
    pending = [j for j in jobs if j.get("metaState") == "new" or any(
        i.get("state") in ("new", "sent", "running", "encrypting", "ready") for i in j.get("items", []))]
    print("jobs=%d pending=%d dry=%s vidlink=%s" % (len(jobs), len(pending), DRY, VL))
    changed = False
    for job in pending:
        jid = job.get("id", "?")
        print("job %s type=%s query=%s meta=%s" % (jid, job.get("type"), job.get("query"), job.get("metaState")))
        for it in job.get("items", []):
            st = it.get("state")
            if st == "new":
                r = "dry" if DRY else send(it, it.get("name") or job.get("query", ""))
                print("  item %s send -> %s" % (it.get("id"), r))
                if r in ("ok", "exists"):
                    it["state"] = "sent"
                    it["err"] = ""
                    changed = True
                elif r not in ("dry",):
                    it["state"] = "error"
                    it["err"] = r
                    changed = True
            elif st in ("sent", "running", "encrypting"):
                s = check(it)
                print("  item %s check -> %s" % (it.get("id"), s))
                if s["state"] == "ready":
                    it["state"] = "ready"
                    it["qs"] = s.get("qs") or []
                    it["legacy"] = bool(s.get("legacy"))
                    it["enc"] = bool(s.get("enc"))
                    it["err"] = ""
                    changed = True
                elif s["state"] == "error":
                    it["state"] = "error"
                    it["err"] = s.get("err", "")
                    changed = True
                elif s["state"] == "running" and st != "running":
                    it["state"] = "running"
                    changed = True
        if job.get("metaState") == "new" and not DRY:
            meta = tmdb_meta(job)
            if not meta:
                job["note"] = "تعذر جلب بيانات TMDb"
                print("  meta: no TMDb result")
            else:
                tid = job.get("titleId") or ""
                fields = {
                    "name": sv(meta["name"]), "poster": sv(meta["poster"]), "story": sv(meta["story"]),
                    "genre": sv(meta["genre"]), "country": sv(meta["country"]), "language": sv(meta["language"]),
                    "cast": sv(meta["cast"]), "type": sv(job.get("type") or "movie"),
                    "section": sv(job.get("section") or ""), "quality": sv(""), "rd": sv(meta["rd"]),
                    "year": {"integerValue": str(meta["year"])},
                    "rating": {"doubleValue": meta["rating"]},
                    "seasons": {"integerValue": str(meta["seasons"])},
                    "published": {"booleanValue": False},
                    "createdAt": {"integerValue": str(int(time.time() * 1000))},
                }
                if tid:
                    ok = fs_patch(proj, tok, "titles/" + tid, fields, list(fields))
                else:
                    url = (FS % proj) + "/titles"
                    req = urllib.request.Request(url, data=json.dumps({"fields": fields}).encode(), method="POST",
                                                 headers={"Authorization": "Bearer " + tok, "content-type": "application/json"})
                    try:
                        with urllib.request.urlopen(req, timeout=30) as r:
                            name = json.loads(r.read()).get("name", "")
                        tid = name.split("/")[-1]
                        ok = bool(tid)
                    except Exception as e:
                        print("  title create failed: %s" % e)
                        ok = False
                if ok:
                    job["titleId"] = tid
                    job["metaState"] = "done"
                    job["complete"] = meta["complete"]
                    job["title"] = meta["name"]
                    job["note"] = ""
                    changed = True
                    print("  meta: wrote titles/%s (%s)" % (tid, meta["name"]))
        for it in job.get("items", []):
            if it.get("state") != "ready":
                continue
            tid = job.get("titleId") or ""
            if not tid:
                continue
            main_link, play, dl = link_set(VL, it)
            auto = bool(job.get("auto"))
            flat = {"main": sv(main_link)}
            for key, _label in QUALITIES:
                flat["play" + key] = sv(play.get(key, ""))
                flat["dl" + key] = sv(dl.get(key, ""))
            tm = {"quality": sv(qlabel(max(it.get("qs") or [0]) or 0))}
            if auto:
                tm["published"] = {"booleanValue": True}
                tm["createdAt"] = {"integerValue": str(int(time.time() * 1000))}
            if DRY:
                print("  item %s would write main=%s qs=%s" % (it.get("id"), main_link, it.get("qs")))
                continue
            if job.get("type") == "series":
                ep = "s%02de%03d" % (int(it.get("season") or 0), int(it.get("number") or 0))
                epf = dict(flat)
                epf["season"] = {"integerValue": str(int(it.get("season") or 0))}
                epf["number"] = {"integerValue": str(int(it.get("number") or 0))}
                if it.get("name"):
                    epf["name"] = sv(it["name"])
                ok = fs_patch(proj, tok, "titles/%s/episodes/%s" % (tid, ep), epf, list(epf) + ["links"]) \
                    and fs_patch(proj, tok, "titles/" + tid, tm, list(tm))
                target = "titles/%s/episodes/%s" % (tid, ep)
            else:
                allf = dict(tm)
                allf.update(flat)
                ok = fs_patch(proj, tok, "titles/" + tid, allf, list(allf) + ["links"])
                target = "titles/" + tid
            back = fs_get(proj, tok, target) if ok else None
            got = ((((back or {}).get("fields") or {}).get("main") or {}).get("stringValue")) or ""
            if ok and got.strip():
                it["state"] = "published" if auto else "linked"
                it["err"] = ""
                changed = True
                print("  item %s linked -> %s" % (it.get("id"), target))
            else:
                it["state"] = "error"
                it["err"] = "الروابط لم تُحفظ"
                changed = True
                print("  item %s write not confirmed on %s" % (it.get("id"), target))
    if changed and not DRY:
        ok = fs_patch(proj, tok, "hub/pjobs", {"json": sv(json.dumps(jobs, ensure_ascii=False))}, ["json"])
        print("hub/pjobs written: %s" % ok)
    return 0


if __name__ == "__main__":
    sys.exit(main())
