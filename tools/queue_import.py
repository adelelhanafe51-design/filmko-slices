#!/usr/bin/env python3
"""tools/queue_import.py - take source links somebody actually supplied and put them in the queue.

Input (env LINKS, newline separated), one per line, either:
    https://akwam.ss/...
    <id><TAB>https://akwam.ss/...
Each link is checked before it is accepted (a page that answers, or a direct file that answers 200/206).
An id is used as given; a bare link gets a stable id derived from the link so the same link never lands twice.
Nothing is guessed and nothing is scraped: only the links handed in.
"""
import hashlib
import os
import re
import subprocess
import sys
import urllib.request

QFILE = "tools/redo_queue.tsv"
UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"


def check(url):
    for method in ("HEAD", "GET"):
        try:
            req = urllib.request.Request(url, method=method)
            req.add_header("User-Agent", UA)
            req.add_header("Referer", "https://akwam.ss/")
            with urllib.request.urlopen(req, timeout=25) as r:
                code = r.getcode()
                size = r.headers.get("Content-Length")
                if code in (200, 206, 302):
                    return True, "http %d%s" % (code, " size=" + size if size else "")
        except Exception as e:
            last = str(e)
    return False, last if "last" in dir() else "unreachable"


def main():
    raw = os.environ.get("LINKS", "")
    rows = []
    if os.path.exists(QFILE):
        for line in open(QFILE, encoding="utf-8"):
            if line.strip():
                f = line.rstrip("\n").split("\t")
                while len(f) < 4:
                    f.append("")
                rows.append(f[:4])
    have = {r[0] for r in rows}
    urls = {r[1] for r in rows}
    ok = bad = dup = 0
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        parts = line.split()
        if len(parts) >= 2 and not parts[0].startswith("http"):
            iid, url = parts[0], parts[1]
        else:
            url = parts[0]
            iid = "ak" + hashlib.sha1(url.encode()).hexdigest()[:10]
        if not re.match(r"^https?://", url):
            print("reject %s: not a link" % url[:60])
            bad += 1
            continue
        if iid in have or url in urls:
            print("skip %s: already in the queue" % iid)
            dup += 1
            continue
        good, why = check(url)
        if not good:
            print("reject %s: %s" % (url[:70], why))
            bad += 1
            continue
        rows.append([iid, url, "", ""])
        have.add(iid)
        urls.add(url)
        ok += 1
        print("added %s (%s)" % (iid, why))
    if ok:
        with open(QFILE, "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write("\t".join(r) + "\n")
    print("import: %d added, %d rejected, %d duplicate; queue now %d rows" % (ok, bad, dup, len(rows)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
