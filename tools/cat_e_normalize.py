#!/usr/bin/env python3
"""cat_e normalize - يصلّح ملفات /cat/e/<titleId>.json الحيّة: كل حلقة لازم يكون فيها season و number
و name، ولينكات play/dl لو ملف المفاتيح /cat/k/<id>.json موجود. من غير أي قراءة Firestore.

السبب: cat_episodes.py بيكتب {"id","_c"} بس. لما الـ _c يبقى ناقص أو ما يتفكش، التطبيق بيعرض
"الموسم 0 • الحلقة 0" والحلقة "لسه متنزلة". السكربت بيضيف الحقول العادية جانب _c (مش بيمسح حاجة).

الاستخدام: python3 tools/cat_e_normalize.py [--limit N] [--no-deploy]
"""
import json, os, re, sys, urllib.request

BASE = os.environ.get("SITE_URL", "https://filmko-main.web.app")
CAT = "work/cat"
EP = re.compile(r"^s(\d{2})e(\d{3})$")


def get(u):
    try:
        with urllib.request.urlopen(u, timeout=20) as r:
            return r.read() if r.status == 200 else None
    except Exception:
        return None


def jget(u):
    b = get(u)
    try:
        return json.loads(b) if b else None
    except Exception:
        return None


def fix_row(tid, row, kcache):
    eid = row.get("id") or ""
    m = EP.match(eid)
    if not m:
        return False
    s, n = int(m.group(1)), int(m.group(2))
    changed = False
    if row.get("season") != s:
        row["season"] = s; changed = True
    if row.get("number") != n:
        row["number"] = n; changed = True
    if not row.get("name"):
        row["name"] = ("الموسم %d - الحلقة %d" % (s, n)) if s > 1 else ("الحلقة %d" % n)
        changed = True
    if not row.get("quality"):
        row["quality"] = "720p HD"; changed = True
    if not any(k.startswith("play") for k in row):
        wid = tid + eid
        if wid not in kcache:
            kcache[wid] = jget("%s/cat/k/%s.json" % (BASE, wid))
        k = kcache[wid] or {}
        qs = sorted({kk.rsplit("_", 1)[-1] for kk in (k.get("vm") or {})
                     if "_" in kk and kk.rsplit("_", 1)[-1].isdigit()}, key=int)
        if qs:
            for q in qs:
                u = "flk://%s/%s-%s.flk" % (wid, wid, q)
                row["play" + q] = u; row["dl" + q] = u
            row["main"] = "flk://%s/%s-720.flk" % (wid, wid)
            changed = True
    return changed


def main():
    limit = 0
    for a in sys.argv[1:]:
        if a.startswith("--limit"):
            limit = int(a.split("=")[1]) if "=" in a else 0
    os.makedirs(CAT + "/e", exist_ok=True)
    idx = jget(BASE + "/cat/index.json?x=1") or {}
    ids = [t.get("id") for t in (idx.get("titles") or []) if t.get("id")]
    if limit:
        ids = ids[:limit]
    kcache = {}
    files = touched = eps = fixed = 0
    for tid in ids:
        d = jget("%s/cat/e/%s.json?x=1" % (BASE, tid))
        if not d:
            continue
        rows = d.get("eps") or []
        ch = 0
        for r in rows:
            eps += 1
            if fix_row(tid, r, kcache):
                ch += 1
        if ch:
            rows.sort(key=lambda e: (e.get("season") or 0, e.get("number") or 0))
            json.dump({"v": 1, "eps": rows}, open("%s/e/%s.json" % (CAT, tid), "w"), ensure_ascii=False)
            files += 1; fixed += ch
        touched += 1
    print("titles read %d, files written %d, eps %d, eps fixed %d" % (touched, files, eps, fixed))
    if files and "--no-deploy" not in sys.argv:
        os.environ.setdefault("DEST", "work")
        exec(open("tools/catalog_deploy.py").read(), {"__name__": "__main__"})
    return 0


if __name__ == "__main__":
    sys.exit(main())
