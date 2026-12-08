#!/usr/bin/env python3
"""Publish a local directory to one URL prefix on Firebase Hosting without touching anything else.

env: FIREBASE_SA (service account json), DIR (local dir), PREFIX (url prefix, default "/p")
The current live release is cloned, the files are added/replaced under PREFIX, the new version is
finalized and released. Nothing else in the site changes, and the previous release stays available
for rollback. No Firestore reads, no catalog archive unpacking.
usage: FIREBASE_SA=... DIR=work/cat/p PREFIX=/p python3 tools/hosting_put.py
"""
import json, os, sys, time, gzip, hashlib, urllib.request

exec(open("tools/hosting_redirect.py").read().split("v=api(")[0].replace('dest=os.environ["DEST"]', ''))

DIR = os.environ.get("DIR", "work/cat/p")
PREFIX = os.environ.get("PREFIX", "/p").rstrip("/")
if not os.path.isdir(DIR):
    print("no such dir:", DIR); sys.exit(1)

files = {}; blobs = {}
for root, _, fs_ in os.walk(DIR):
    for f in fs_:
        p = os.path.join(root, f)
        rel = PREFIX + "/" + os.path.relpath(p, DIR)
        gz = gzip.compress(open(p, "rb").read(), 9)
        h = hashlib.sha256(gz).hexdigest(); files[rel] = h; blobs[h] = gz
if not files:
    print("nothing to deploy"); sys.exit(0)

v = api("GET", f"sites/{site}/releases?pageSize=1")["releases"][0]["version"]
op = api("POST", f"projects/-/sites/{site}/versions:clone", {"sourceVersion": v["name"], "finalize": False})
for _ in range(30):
    if op.get("done"): break
    time.sleep(3); op = api("GET", op["name"])
nv = op["response"]["name"]
pf = api("POST", nv + ":populateFiles", {"files": files})
url = pf.get("uploadUrl")
for h in pf.get("uploadRequiredHashes") or []:
    rq = urllib.request.Request(f"{url}/{h}", data=blobs[h], method="POST",
                                headers={"Authorization": "Bearer " + tok, "Content-Type": "application/octet-stream"})
    urllib.request.urlopen(rq, timeout=120)
api("PATCH", f"{nv}?updateMask=status", {"status": "FINALIZED"})
print("released", api("POST", f"sites/{site}/releases?versionName={nv}", {}).get("name"),
      "files", len(files), "paths", sorted(files)[:3])
