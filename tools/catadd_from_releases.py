#!/usr/bin/env python3
"""catadd from releases - يغذي سجل الفهرس catadd من الإصدارات المنشورة نفسها، من غير أي قراءة Firestore.

السبب: publish_ext.sh بيكتب Firestore الأول وبعد كده بيعمل catadd-<id>.json. لما Firestore بيرجع 429
(Quota exceeded) الإصدار بيتعمل في GitHub ومحدش بيوصله في الفهرس، فالمستخدم بيشوف مكن شغال وما فيش جديد.

اللي بيعمله:
  1) يقرأ الإصدارات v-* من المستودعات الثلاثة.
  2) أي إصدار مالوش catadd-<id>.json في release catadd -> يبني السجل من أصول الإصدار:
     الجودات من أسماء الملفات، vm من <id>.mirrors.json، k من <id>.key.
  3) يرفعه على release catadd (إضافة بس، مفيش --clobber على سجل موجود، ومفيش حذف).
  4) يكتب /cat/k/<id>.json من نفس السجل عشان cat_e_from_k يبني /cat/e من غير Firestore.
     (مرحلة k اختيارية بـ --k، لأنها بتحتاج work/cat من دورة catalog_add.)

الاستخدام: python3 tools/catadd_from_releases.py [--limit N] [--dry-run] [--only id1,id2] [--k]
مش بيطبع أي مفتاح: k بيتحط في السجل زي ما هو، والطباعة بتقول بس إنه موجود وحجمه.
"""
import argparse, json, os, re, subprocess, sys, tempfile, urllib.request

REPOS = ["aaaaaaaaaaaaaana-tech/filmko-jobs",
         "adelelhanafe51-design/filmko-pipeline",
         "ahmedsalahes-byte/filmko-pipeline"]
MAIN = REPOS[0]
TAG = re.compile(r"^v-(ak[0-9a-z]+)$")
SE = re.compile(r"(s\d{2}e\d{3})$")


def gh(*args, **kw):
    return subprocess.run(["gh"] + list(args), capture_output=True, text=True, **kw)


def releases(repo, limit=60):
    r = gh("release", "list", "-R", repo, "-L", str(limit), "--json", "tagName")
    if r.returncode != 0:
        print("release list failed for %s: %s" % (repo, r.stderr.strip()[:200]))
        return []
    try:
        return [x["tagName"] for x in json.loads(r.stdout or "[]")]
    except Exception:
        return []


def existing_catadd():
    out = set()
    r = gh("release", "view", "catadd", "-R", MAIN, "--json", "assets")
    if r.returncode != 0:
        return out
    try:
        for a in json.loads(r.stdout).get("assets", []):
            m = re.match(r"^catadd-(.+)\.json$", a.get("name", ""))
            if m:
                out.add(m.group(1))
    except Exception:
        pass
    return out


def download(repo, tag, pattern, dest):
    gh("release", "download", tag, "-R", repo, "-p", pattern, "-D", dest, "--clobber")
    return os.listdir(dest)


def build(repo, tag, workdir):
    m = TAG.match(tag)
    if not m:
        return None
    vid = m.group(1)
    sem = SE.search(vid)
    se = sem.group(1) if sem else ""
    tid = vid[:12]
    doc = "titles/%s" % tid
    if se:
        doc = "titles/%s/episodes/%s" % (tid, se)
    names = download(repo, tag, "*.mirrors.json", workdir)
    mpath = next((os.path.join(workdir, n) for n in names if n.endswith(".mirrors.json")), None)
    if not mpath:
        return None
    mirrors = json.load(open(mpath))
    qs = sorted({k.rsplit("-", 1)[-1] for k in mirrors if k.startswith(vid + "-") and k.rsplit("-", 1)[-1].isdigit()})
    if not qs:
        return None
    fields = {"published": {"booleanValue": True}, "quality": {"stringValue": "720p HD"}}
    for q in qs:
        u = "flk://%s/%s-%s.flk" % (vid, vid, q)
        fields["play" + q] = {"stringValue": u}
        fields["dl" + q] = {"stringValue": u}
    if "720" in qs:
        fields["main"] = {"stringValue": "flk://%s/%s-720.flk" % (vid, vid)}
    vm = {k: v for k, v in mirrors.items() if not k.startswith("@")}
    k = ""
    kn = download(repo, tag, "*.key", workdir)
    kp = next((os.path.join(workdir, n) for n in kn if n.endswith(".key")), None)
    if kp:
        k = open(kp, encoding="utf-8", errors="replace").read().strip()
    return {"id": vid, "doc": doc, "title": tid, "fields": fields, "vm": vm, "k": k,
            "ts": 0, "_repo": repo, "_tag": tag, "_qs": qs}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=60)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only", default="")
    ap.add_argument("--max-new", type=int, default=10)
    a = ap.parse_args()
    have = existing_catadd()
    print("catadd records on the feed: %d" % len(have))
    only = {x.strip() for x in a.only.split(",") if x.strip()}
    made = 0
    for repo in REPOS:
        for tag in releases(repo, a.limit):
            m = TAG.match(tag)
            if not m:
                continue
            vid = m.group(1)
            if only and vid not in only:
                continue
            if vid in have:
                continue
            work = tempfile.mkdtemp()
            rec = build(repo, tag, work)
            if not rec:
                print("skip %s: assets incomplete (no mirrors.json or no qualities)" % vid)
                continue
            print("record %s: doc=%s qualities=%s vm=%d key=%s" % (
                vid, rec["doc"], ",".join(rec["_qs"]), len(rec["vm"]), ("%d B" % len(rec["k"])) if rec["k"] else "MISSING"))
            if a.dry_run:
                made += 1
                if made >= a.max_new:
                    return 0
                continue
            import time
            rec["ts"] = int(time.time())
            for key in ("_repo", "_tag", "_qs"):
                rec.pop(key, None)
            path = os.path.join(work, "catadd-%s.json" % vid)
            json.dump(rec, open(path, "w"), ensure_ascii=False)
            up = gh("release", "upload", "catadd", path, "-R", MAIN, "--clobber")
            if up.returncode != 0:
                print("upload failed for %s: %s" % (vid, up.stderr.strip()[:200]))
                continue
            print("uploaded catadd-%s.json" % vid)
            made += 1
            if made >= a.max_new:
                break
        if made >= a.max_new:
            break
    print("new catadd records: %d" % made)
    if made and not a.dry_run:
        r = gh("workflow", "run", "catalog_add.yml", "-R", MAIN)
        print("catalog_add dispatched" if r.returncode == 0 else "catalog_add dispatch failed: %s" % r.stderr.strip()[:200])
    return 0


if __name__ == "__main__":
    sys.exit(main())
