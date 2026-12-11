#!/usr/bin/env python3
"""حجز بند واحد ذرّيًا: tools/claims/<id>.lock عبر contents API.
201 = خدناه (exit 0)، موجود وحديث = محجوز (exit 1)، أي فشل = مانمنعش (exit 0 مع تحذير)."""
import sys, os, json, time, base64, urllib.request, urllib.error
GH = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN") or ""
REPO = os.environ.get("REPO") or os.environ.get("GITHUB_REPOSITORY") or ""
TTL = int(float(os.environ.get("CLAIM_TTL_H", "2")) * 3600)
item = sys.argv[1]
if not (GH and REPO and item):
    sys.exit("claim_one: missing env/item")
url = "https://api.github.com/repos/%s/contents/tools/claims/%s.lock" % (REPO, item)
payload = json.dumps({"message": "claim " + item,
                      "content": base64.b64encode(json.dumps({"by": "batch", "at": int(time.time())}).encode()).decode()}).encode()
req = urllib.request.Request(url, data=payload, method="PUT",
                             headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json",
                                      "Content-Type": "application/json"})
try:
    urllib.request.urlopen(req, timeout=30).read()
    print("claimed", item); sys.exit(0)
except urllib.error.HTTPError as e:
    if e.code in (409, 422):
        try:
            g = urllib.request.Request(url, headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
            d = json.loads(urllib.request.urlopen(g, timeout=20).read())
            at = int(json.loads(base64.b64decode(d.get("content") or "").decode()).get("at") or 0)
            if at and time.time() - at < TTL:
                print("taken", item); sys.exit(1)
            p2 = json.dumps({"message": "reclaim " + item, "sha": d.get("sha"),
                             "content": base64.b64encode(json.dumps({"by": "batch", "at": int(time.time())}).encode()).decode()}).encode()
            r2 = urllib.request.Request(url, data=p2, method="PUT",
                                        headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json",
                                                 "Content-Type": "application/json"})
            urllib.request.urlopen(r2, timeout=30).read()
            print("reclaimed", item); sys.exit(0)
        except Exception as e2:
            print("taken?", item, str(e2)[:60]); sys.exit(1)
    print("claim-error", item, e.code); sys.exit(0)
except Exception as e:
    print("claim-error", item, str(e)[:60]); sys.exit(0)
