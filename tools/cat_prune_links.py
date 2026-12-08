#!/usr/bin/env python3
"""يحذف من /cat/e كل حلقة ملهاش لينك تشغيل شغال فعليًا.
الفحص: لينك التشغيل شكله flk://<tid>/<file>.flk. بنحلّه من خريطة المرايا /cat/m/<tid12>.json،
ولو مش موجود، بندور على إصدار v-<prefix> في أي حساب ونفتح منه أول 1KB (مش HEAD بس).
الحلقة تفضل بس لو اتأكد إن فيه ملف بيرد بايتات. مفيش أي مسح على الموقع هنا: بيكتب work/cat/e والنشر بعده."""
import json, os, sys, urllib.request

BASE = "https://filmko-main.web.app/cat"
GH = os.environ.get("GH_PAT") or os.environ.get("GITHUB_TOKEN") or ""
REPOS = ["aaaaaaaaaaaaaana-tech/filmko-jobs", "adelelhanafe51-design/filmko-pipeline", "ahmedsalahes-byte/filmko-videos"]
OUT = os.environ.get("PRUNE_OUT", "work/cat/e")
QS = ("720", "480", "360", "240", "144", "1080")


def get(u, t=25):
    return urllib.request.urlopen(urllib.request.Request(u, headers={"User-Agent": "filmko-prune"}), timeout=t).read()


def gh(u):
    r = urllib.request.Request(u, headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json", "User-Agent": "x"})
    return json.loads(urllib.request.urlopen(r, timeout=30).read())


def tag_index():
    tags = {}
    for repo in REPOS:
        page = 1
        while page <= 8:
            try:
                d = gh("https://api.github.com/repos/%s/releases?per_page=100&page=%d" % (repo, page))
            except Exception:
                break
            if not d:
                break
            for r in d:
                tags.setdefault(r.get("tag_name", ""), repo)
            if len(d) < 100:
                break
            page += 1
    return tags


def vm_keys(key, q):
    """ملف التشغيل اسمه <id>-<q>.flk وخريطة المرايا مفتاحها <id>_<q> — الاتنين لازم يتجربوا."""
    out = [key]
    if key.endswith("-" + q):
        out.append(key[: -len(q) - 1] + "_" + q)
    return out


def bytes_ok(u):
    """True = البايتات بترد. False = الملف مش موجود بشكل قاطع (404/410). None = الفحص نفسه فشل.
    Adel 00:56: قبل كده أي خطأ (429/timeout/403) كان بيترجع False فالحلقة السليمة بتتمسح.
    دلوقتي الحذف بيحصل بس على False القاطع، وأي None معناه «مش عارف» = نسيبها."""
    if u.startswith("tg://"):
        # نسخة تيليجرام: التطبيق بيشغّلها بنفسه، مفيش بايتات نختبرها بيها هنا
        return True
    try:
        rq = urllib.request.Request(u, headers={"User-Agent": "x", "Range": "bytes=0-1023"})
        with urllib.request.urlopen(rq, timeout=25) as r:
            return r.status in (200, 206) and len(r.read(64)) > 0
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return False
        return None
    except Exception:
        return None


def alive(u):
    """نسيب الحلقة إلا لو الفحص أثبت إن الملف مش موجود."""
    return bytes_ok(u) is not False


_VMCACHE = {}


def load_vm(wid):
    """خريطة المرايا بتاعة العمل نفسه (الحلقة أو الفيلم). ملف m باسم الـwid، مش باسم العنوان:
    خريطة العنوان بتغطي أول حلقة بس، وده اللي كان بيخلي كل حلقة تانية تتحسب ميتة."""
    if not wid:
        return {}
    if wid in _VMCACHE:
        return _VMCACHE[wid]
    vm = {}
    local = os.path.join("work/cat/m", "%s.json" % wid)
    if os.path.exists(local):
        try:
            vm = json.loads(open(local, encoding="utf-8").read()).get("vm") or {}
        except Exception:
            vm = {}
    if not vm:
        try:
            vm = json.loads(get(BASE + "/m/%s.json" % wid)).get("vm") or {}
        except Exception:
            vm = {}
    _VMCACHE[wid] = vm
    return vm


def main():
    tags = tag_index()
    idx = json.loads(get(BASE + "/index.json"))
    tids = [t["id"] for t in idx.get("titles", [])]
    os.makedirs(OUT, exist_ok=True)
    tot = kept = 0
    why = {"no_link": 0, "no_release": 0, "dead": 0}
    per_title = {}
    for tid in tids:
        try:
            live = json.loads(get(BASE + "/e/%s.json" % tid))
        except Exception:
            live = None
        eps = list((live or {}).get("eps") or [])
        keep = []
        for e in eps:
            tot += 1
            ok = False
            for q in QS:
                v = e.get("play" + q)
                if not v:
                    continue
                fname = v.split("/")[-1]
                key = fname.replace(".flk", "")
                wid = v.split("flk://", 1)[1].split("/", 1)[0] if v.startswith("flk://") else ""
                vm = load_vm(wid)
                urls = []
                for k in vm_keys(key, q):
                    urls += vm.get(k) or []
                for u in urls[:1]:
                    if alive(u):
                        ok = True
                        break
                if not ok:
                    prefix = key.rsplit("-" + q, 1)[0]
                    tag = "v-" + prefix
                    if tag in tags:
                        if alive("https://github.com/%s/releases/download/%s/%s" % (tags[tag], tag, fname)):
                            ok = True
                if ok:
                    break
            if ok:
                keep.append(e); kept += 1
            else:
                has = any(e.get("play" + q) for q in QS)
                why["dead" if has else "no_link"] += 1
        per_title[tid] = len(keep)
        # دمج: اللي catadd كتبه للملف ده يفضل (كله بلينكات)، والباقي من الفحص
        path = os.path.join(OUT, "%s.json" % tid)
        existing = []
        if os.path.exists(path):
            try:
                existing = json.loads(open(path, encoding="utf-8").read()).get("eps") or []
            except Exception:
                existing = []
        # اللي catadd كتبه كمان بيتفحص: سجل catadd ممكن يكون فيه حقل play وملفه مش موجود
        def _ok(e):
            for q in QS:
                v = e.get("play" + q)
                if not v:
                    continue
                fname = v.split("/")[-1]
                key = fname.replace(".flk", "")
                wid = v.split("flk://", 1)[1].split("/", 1)[0] if v.startswith("flk://") else ""
                vm = load_vm(wid)
                urls = []
                for k in vm_keys(key, q):
                    urls += vm.get(k) or []
                for u in urls[:1]:
                    if alive(u):
                        return True
                prefix = key.rsplit("-" + q, 1)[0]
                tg = "v-" + prefix
                if tg in tags and alive("https://github.com/%s/releases/download/%s/%s" % (tags[tg], tg, fname)):
                    return True
            return False
        existing = [e for e in existing if _ok(e)]
        seen = {e.get("id") for e in existing}
        merged = existing + [e for e in keep if e.get("id") not in seen]
        if eps or existing:
            out = dict(live or {})
            out["eps"] = merged
            open(path, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False))
    print("prune: episodes in live files=%d kept=%d dropped=%d (%s)" % (tot, kept, tot - kept, why))
    print("prune: titles written=%d" % sum(1 for v in per_title.values() if v is not None))


if __name__ == "__main__":
    main()
