#!/usr/bin/env python3
"""tools/filter_done.py — بيقرا سطور "id<TAB>url" من stdin ويطبع اللي لسه محتاج شغل.

بيتخطى العناصر اللي ليها علامة نجاح حديثة (tools/batch_progress/<id>.json، rc=0، أقل من 12 ساعة).
العنصر اللي فشل (rc!=0) بيرجع يتنفذ. أي مشكلة في قراءة العلامات = بنطبع كل حاجة (مش بنمنع شغل).
"""
import base64
import glob
import json
import os
import sys
import time
import urllib.request

GH = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN") or ""
REPO = os.environ.get("REPO") or os.environ.get("GITHUB_REPOSITORY") or ""
TTL = 12 * 3600
rows = [ln for ln in sys.stdin.read().splitlines() if ln.strip()]

done = set()
if GH and REPO:
    try:
        url = "https://api.github.com/repos/%s/contents/tools/batch_progress" % REPO
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
        items = json.loads(urllib.request.urlopen(req, timeout=30).read())
        now = time.time()
        for it in items:
            name = it.get("name") or ""
            if not name.endswith(".json"):
                continue
            try:
                g = urllib.request.Request(it["url"], headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
                d = json.loads(urllib.request.urlopen(g, timeout=20).read())
                rec = json.loads(base64.b64decode(d.get("content") or "").decode())
            except Exception:
                continue
            if str(rec.get("rc")) == "0" and now - int(rec.get("at") or 0) < TTL:
                done.add(name[:-5])
    except Exception as e:
        print("filter_done: progress list unreadable (%s) - keeping every item" % e, file=sys.stderr)

kept = 0
for ln in rows:
    iid = ln.split("\t")[0].strip()
    if iid in done:
        continue
    print(ln)
    kept += 1
print("filter_done: %d in, %d kept, %d already done" % (len(rows), kept, len(rows) - kept), file=sys.stderr)
