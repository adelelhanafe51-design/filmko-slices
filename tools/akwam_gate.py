#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""بوابة akwam: متسيبش الاكتشاف يغرق الطابور، ومتشغّلش تشغيلتين اكتشاف في نفس الوقت.

الطابور المستني = تشغيلات fetch الحية × عناصر الدفعة + التشغيلات الفردية الحية.
لو الطابور ≥ QUEUE_CAP (افتراضي 200) أو فيه akwam شغال → verdict=skip.
المخرَج سطر واحد: akwam_gate: live_batch=.. singles=.. waiting=.. cap=.. akwam_live=.. verdict=go|skip
"""
import json
import os
import re
import urllib.request

API = "https://api.github.com"
GH = os.environ.get("GH_TOKEN") or os.environ.get("GH_PAT") or ""
REPO = os.environ.get("REPO") or os.environ.get("GITHUB_REPOSITORY") or ""
CAP = int(float(os.environ.get("QUEUE_CAP") or 200))
BATCH_N = int(float(os.environ.get("BATCH_N") or 20))
SINGLE_RE = re.compile(r"^fetch [0-9A-Za-z_-]+$")


def accts():
    rows = []
    try:
        for l in open("/tmp/accts.txt"):
            if "|" in l:
                r, t = l.strip().split("|", 1)
                if r and t:
                    rows.append((r, t))
    except Exception:
        pass
    if not rows and GH and REPO:
        rows = [(REPO, GH)]
    return rows


def runs(repo, tok, status):
    u = "%s/repos/%s/actions/runs?status=%s&per_page=100" % (API, repo, status)
    try:
        r = urllib.request.Request(u, headers={"Authorization": "Bearer " + tok,
                                               "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(r, timeout=30) as f:
            return json.loads(f.read().decode()).get("workflow_runs", [])
    except Exception as e:
        print("  ! %s %s %s" % (repo, status, str(e)[:60]))
        return []


def main():
    live_batch = live_single = akwam_live = 0
    for repo, tok in accts():
        for st in ("in_progress", "queued"):
            for x in runs(repo, tok, st):
                nm = x.get("name") or ""
                if nm.startswith("fetch batch"):
                    live_batch += 1
                elif SINGLE_RE.match(nm):
                    live_single += 1
                elif repo == REPO and nm.startswith("akwam"):
                    akwam_live += 1
    waiting = live_batch * BATCH_N + live_single
    skip = akwam_live >= 1 or waiting >= CAP
    print("akwam_gate: live_batch=%d singles=%d waiting=%d cap=%d akwam_live=%d verdict=%s"
          % (live_batch, live_single, waiting, CAP, akwam_live, "skip" if skip else "go"))
    return 0


if __name__ == "__main__":
    main()
