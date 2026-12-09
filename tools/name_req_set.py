#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""tools/name_req_set.py — writes the by-name request into state/name_req.json (no Firestore needed).
env: REQ (name), ST (search|queued|failed|idle|pick), TMDB (chosen TMDb id)"""
import json, os, sys, time

P = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "state", "name_req.json")


def main():
    try:
        d = json.load(open(P, encoding="utf-8"))
    except Exception:
        d = {}
    if not isinstance(d, dict):
        d = {}
    req = (os.environ.get("REQ") or "").strip()
    st = (os.environ.get("ST") or "search").strip() or "search"
    try:
        tm = int(os.environ.get("TMDB") or 0)
    except Exception:
        tm = 0
    if req:
        d["req"] = req
    d["state"] = st
    if tm:
        d["tmdb"] = tm
    if st in ("search", "idle"):
        d.pop("tmdb", None)
        d.pop("cards", None)
        d.pop("note", None)
    d["at"] = int(time.time() * 1000)
    os.makedirs(os.path.dirname(P), exist_ok=True)
    with open(P, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=0, sort_keys=True)
    print("name_req:", json.dumps(d, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
