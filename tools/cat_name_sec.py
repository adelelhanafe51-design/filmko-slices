#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""قسم العمل من أكوام نفسه: بحث بالاسم جوه كل قسم من الأربعة، والقسم اللي لقى الاسم هو القسم.

مفيش تخمين من الاسم ولا من اللغة. لو الاسم لقى في أكتر من قسم، أو مالقاش خالص، الحالة
بتبقى "محتاج مراجعة" ومفيش قسم بيتكتب.
"""
import html as _html
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
import difflib

SITE = (os.environ.get("SITE_URL") or "https://filmko-main.web.app").rstrip("/")
SRC = (os.environ.get("SRC_URL") or "https://akwam.ss").rstrip("/")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept-Language": "ar,en;q=0.8"}
SECS = [("ar_movie", "/movies?section=29"), ("fo_movie", "/movies?section=30"),
        ("ar_series", "/series?section=29"), ("fo_series", "/series?section=30")]
ITEM = r'href="(https://[^/"]+/(?:movie|series)/(\d+)/[^"]*)"'
MAX_PAGES = int(os.environ.get("MAX_PAGES") or 2)
SLEEP = float(os.environ.get("SLEEP") or 0.25)
ONLY = os.environ.get("ONLY_IDS") or ""
LIMIT = int(os.environ.get("LIMIT") or 0)


def log(*a):
    print(*a, flush=True)


def get(url, tries=3):
    for i in range(tries):
        try:
            r = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(r, timeout=30) as f:
                return f.read().decode("utf-8", "replace")
        except Exception as e:
            if i == tries - 1:
                log("  ! %s %s" % (type(e).__name__, str(e)[:80]))
                return ""
            time.sleep(1.5 * (i + 1))
    return ""


def norm(s):
    s = _html.unescape(_html.unescape(str(s or "")))
    s = unicodedata.normalize("NFKC", s).lower()
    s = re.sub(r"[\u064B-\u0652\u0640]", "", s)
    s = re.sub(r"[^\w\u0600-\u06FF ]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def snorm(s):
    t = norm(s)
    t = t.replace("\u0627 ", "\u0627")
    for a, b in (("\u0623", "\u0627"), ("\u0625", "\u0627"), ("\u0622", "\u0627"), ("\u0671", "\u0627"),
                 ("\u0629", "\u0647"), ("\u0649", "\u064A")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


def score(req, title):
    """نفس منطق الحارس: الاسم جوه الاسم، أو تشابه ≥ 90% بشرط تقارب الطول."""
    a, b = snorm(req), snorm(title)
    if not a or not b:
        return 0
    if a == b:
        return 100
    if min(len(a), len(b)) / float(max(len(a), len(b))) < 0.75:
        return 0
    if a in b or b in a:
        return 95
    r = int(round(difflib.SequenceMatcher(None, a, b).ratio() * 100))
    return r if r >= 90 else 0


def rows(h):
    out, seen = [], set()
    for m in re.finditer(ITEM, h):
        url = m.group(1)
        if url in seen:
            continue
        seen.add(url)
        slug = urllib.parse.unquote(url.rstrip("/").rsplit("/", 1)[-1])
        title = re.sub(r"[-_]+", " ", slug).strip()
        out.append({"url": url, "ident": m.group(2), "title": title})
    return out


def search_sec(sec, path, name):
    """كل نتائج البحث بالاسم جوه قسم واحد (بحد أقصى MAX_PAGES)."""
    found, seen = [], set()
    for page in range(1, MAX_PAGES + 1):
        u = SRC + path + "&q=" + urllib.parse.quote(name) + (("&page=%d" % page) if page > 1 else "")
        h = get(u)
        if not h:
            break
        fresh = 0
        for r in rows(h):
            if r["url"] in seen:
                continue
            seen.add(r["url"])
            r["sec"] = sec
            r["score"] = score(name, r["title"])
            found.append(r)
            fresh += 1
        if fresh == 0 or len(found) < 12:
            break
        time.sleep(SLEEP)
    return found


def resolve(name):
    hits = []
    for sec, path in SECS:
        for r in search_sec(sec, path, name):
            if r["score"] >= 90:
                hits.append(r)
    secs = sorted({h["sec"] for h in hits})
    if len(secs) == 1:
        best = max(hits, key=lambda x: x["score"])
        return secs[0], "ok", best["url"], best["score"], len(hits)
    if len(secs) > 1:
        return "", "review", ",".join(sorted({h["url"] for h in hits}))[:300], 0, len(hits)
    return "", "review", "", 0, 0


def names_from_site():
    """id → الاسم من الموقع الحيّ (/cat/qn.json + /cat/qn/<n>.json) — من غير أي توكن."""
    raw = get(SITE + "/cat/qn.json")
    if not raw:
        return {}
    q = (json.loads(raw).get("qn") or {})
    out = {}
    for n in q.keys():
        d = get(SITE + "/cat/qn/%s.json" % n)
        if not d:
            continue
        try:
            j = json.loads(d)
        except Exception:
            continue
        if j.get("id"):
            out[j["id"]] = _html.unescape(_html.unescape(str(j.get("name") or "")))
    return out


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    fix = json.load(open(os.path.join(here, "cat_sections_fix.json"), encoding="utf-8"))
    ids = list(fix.keys())
    if ONLY:
        ids = [i for i in ids if i in set(ONLY.split(","))]
    if LIMIT:
        ids = ids[:LIMIT]
    names = names_from_site()
    log("ids: %d | أسماء من الموقع: %d" % (len(ids), len(names)))
    res, missing = {}, 0
    for n, i in enumerate(ids, 1):
        name = names.get(i) or ""
        if not name:
            missing += 1
            res[i] = {"name": "", "sec": "", "state": "review", "why": "من غير اسم"}
            continue
        sec, state, ev, sc, nh = resolve(name)
        res[i] = {"name": name, "sec": sec, "state": state, "score": sc, "hits": nh, "ev": ev}
        log("%3d/%d %-14s %-10s %s" % (n, len(ids), (sec or "-"), state, name[:52]))
        time.sleep(SLEEP)
    counts = {}
    for v in res.values():
        counts[v["sec"] or "review"] = counts.get(v["sec"] or "review", 0) + 1
    out = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "total": len(ids),
           "counts": counts, "no_name": missing, "rows": res}
    json.dump(out, open("/tmp/name_sec.json", "w"), ensure_ascii=False, indent=1)
    log("== counts: %s" % json.dumps(counts, ensure_ascii=False))
    log("== no name: %d | review: %d" % (missing, counts.get("review", 0)))
    log("== /tmp/name_sec.json")


if __name__ == "__main__":
    main()
