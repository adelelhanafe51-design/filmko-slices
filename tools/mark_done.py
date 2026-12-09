#!/usr/bin/env python3
"""tools/mark_done.py <id> <rc> — علامة تقدم بعد كل عنصر في الدفعة.

بيكتب tools/batch_progress/<id>.json في الريبو (contents API). الدفعة اللي بعدها بتقرا العلامات
دي وتتخطى العنصر اللي خلص بنجاح، فلو تشغيلة اتقتلت بعد سقف الـ240 دقيقة اللي بعدها تبدأ من العنصر
اللي بعده مش من الأول. أي فشل هنا مش بيوقف الدفعة.
"""
import base64
import json
import os
import sys
import time
import urllib.error
import urllib.request

GH = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN") or ""
REPO = os.environ.get("REPO") or os.environ.get("GITHUB_REPOSITORY") or ""
if len(sys.argv) < 2 or not GH or not REPO:
    sys.exit(0)
item = sys.argv[1]
rc = sys.argv[2] if len(sys.argv) > 2 else "0"
URL = "https://api.github.com/repos/%s/contents/tools/batch_progress/%s.json" % (REPO, item)
BODY = json.dumps({"at": int(time.time()), "rc": rc}).encode()


def put(sha=None):
    payload = {"message": "done " + item, "content": base64.b64encode(BODY).decode()}
    if sha:
        payload["sha"] = sha
    req = urllib.request.Request(URL, data=json.dumps(payload).encode(), method="PUT",
                                 headers={"Authorization": "Bearer " + GH,
                                          "Accept": "application/vnd.github+json",
                                          "Content-Type": "application/json"})
    urllib.request.urlopen(req, timeout=30).read()


try:
    put()
    print("marked", item, "rc=" + rc)
except urllib.error.HTTPError as e:
    if e.code in (409, 422):
        try:
            g = urllib.request.Request(URL, headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
            d = json.loads(urllib.request.urlopen(g, timeout=20).read())
            put(d.get("sha"))
            print("marked", item, "rc=" + rc, "(updated)")
        except Exception as e2:
            print("mark failed", item, e2)
    else:
        print("mark failed", item, e.code)
except Exception as e:
    print("mark failed", item, e)
