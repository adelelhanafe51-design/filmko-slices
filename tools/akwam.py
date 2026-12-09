#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""حارس أكوام — بيلف على الأقسام الأربعة، بيقفل كل عمل في كتالوج واحد قبل أي تنزيل،
بيجيب أعلى جودة، بيتأكد إن اللينك فيه ملف فعلاً، وبعد كده بيدّي المهمة لخط الأنابيب نفسه.

الأوضاع (env MODE):
  auto  — الجديد: أول صفحات كل قسم مفعّل (config/akwam.on)
  old   — القديم: بيكمّل من حيث وقف، صفحة صفحة لكل قسم (config/akwam.oldOn)
  name  — بالاسم: بياخد config/akwam.nameReq ويدور عليه في الأقسام
التكرار ممنوع: مفتاح الكتالوج = sha1(اسم مُطبَّع|سنة|نوع) وأول حاجة بتتكتب هي اللي بتكسب،
فالحارس الأول والتالت بيتشاركوا نفس المفتاح — اللي اتنزّل مرة مش هيتنزّل تاني.
"""
import base64, calendar, json, os, re, ssl, subprocess, sys, time, hashlib, urllib.request, urllib.error, urllib.parse, unicodedata

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36",
      "Accept-Language": "ar,en;q=0.8"}
SEC = {"am": "/movies?section=29", "fm": "/movies?section=30",
       "as": "/series?section=29", "fs": "/series?section=30"}

def _series_on():
    """أقسام المسلسلات بتتفتح وتتقفل من tools/sources.json من غير نشر كود.
    مقفولة لحد ما دعم الحلقات (مستند لكل حلقة + مهمة تنزيل لكل حلقة) يخلص وينجح اختباره —
    عشان مايتنشرش مسلسل ناقص."""
    try:
        cfg = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources.json"), encoding="utf-8"))
        return bool(cfg.get("series_enabled", False))
    except Exception:
        return False

SEC_AR = {"am": "أفلام عربي", "fm": "أفلام أجنبي", "as": "مسلسلات عربي", "fs": "مسلسلات أجنبي"}

if not _series_on():
    SEC = {k: v for k, v in SEC.items() if k in ("am", "fm")}
    SEC_AR = {k: v for k, v in SEC_AR.items() if k in ("am", "fm")}
# empty/weak sections first (library 16:14: ar_series 0, fo_series 1, fo_movie 3, ar_movie 22): series first, then foreign films
_ORDER = ["as", "fs", "fm", "am"]
SEC = {k: SEC[k] for k in _ORDER if k in SEC}
SEC_AR = {k: SEC_AR[k] for k in _ORDER if k in SEC_AR}

# شكل المصدر: بيتقرا من config/akwam.srcShape (نص JSON) — أي مفتاح مش موجود بيرجع لشكل أكوام،
# فمفيش انحدار. المفاتيح: item (regex لرابط العمل في صفحة القسم)، dlpage (regex لصفحة تحميل
# جوه صفحة العمل)، file (regex للّينك المباشر)، sections (مسار كل قسم لو المصدر مختلف)،
# mirrors (هوستات بديلة بنفس الشكل)، pages (أقصى صفحات للبحث بالاسم).
SHAPE = {
    "item": r'href="(https://[^/"]+/(?:movie|series)/(\d+)/[^"]*)"',
    "dlpage": r'<a[^>]+href="(https://[^/"]+/download/[^"]+)"[^>]*>(.*?)</a>',
    "file": r'https://[^"\'\s<>]+\.(?:mp4|mkv|m4v)',
    "sections": {},
    "mirrors": [],
    "pages": 0,
}


def _shape_from(cfg):
    """شكل المصدر من الإعدادات. أي مفتاح غلط أو ناقص بيتساب على الافتراضي (شكل أكوام)."""
    raw = cfg.get("srcShape") if isinstance(cfg, dict) else None
    if not raw:
        return SHAPE
    try:
        d = json.loads(raw) if isinstance(raw, str) else dict(raw)
    except Exception as e:
        log("  ! srcShape مش JSON صالح — بكمل بشكل أكوام:", str(e)[:60])
        return SHAPE
    for k in ("item", "dlpage", "file"):
        v = d.get(k)
        if isinstance(v, str) and v.strip():
            SHAPE[k] = v
    if isinstance(d.get("sections"), dict):
        SHAPE["sections"] = {str(k): str(v) for k, v in d["sections"].items() if str(v).strip()}
    if isinstance(d.get("mirrors"), list):
        SHAPE["mirrors"] = [str(x).strip().rstrip("/") for x in d["mirrors"] if str(x).strip()]
    try:
        SHAPE["pages"] = int(d.get("pages") or 0)
    except Exception:
        SHAPE["pages"] = 0
    return SHAPE


def sec_path(sec):
    return SHAPE["sections"].get(sec) or SEC.get(sec) or ""


def _page_url(base, sec, page):
    """رابط صفحة القسم رقم page. {page} في القالب بيتستبدل، وإلا بيتضاف ?page=."""
    p = sec_path(sec)
    if not p:
        return ""
    u = p if p.startswith("http") else base.rstrip("/") + p
    if "{page}" in u:
        return u.replace("{page}", str(page))
    return u + ("&" if "?" in u else "?") + "page=%d" % page


def _bases(base):
    """المصدر الأساسي + المرايا من srcShape.mirrors (الترتيب محفوظ، الأساسي الأول)."""
    out = [base]
    for m in SHAPE.get("mirrors") or []:
        m = str(m).rstrip("/")
        if not m:
            continue
        if not m.startswith("http"):
            m = "https://" + m
        if m not in out:
            out.append(m)
    return out


def _alt_url(url, bases):
    """نفس مسار العمل على مرآة تانية — مسار بديل لما صفحة العمل ما يبقاش فيها لينكات تحميل."""
    try:
        pu = urllib.parse.urlparse(url)
    except Exception:
        return ""
    for b in bases:
        try:
            bp = urllib.parse.urlparse(b)
        except Exception:
            continue
        if bp.netloc and bp.netloc != pu.netloc:
            return "%s://%s%s%s" % (bp.scheme or "https", bp.netloc, pu.path, ("?" + pu.query) if pu.query else "")
    return ""


def _item_ident(m):
    try:
        return m.group(2)
    except Exception:
        return ""
# تقسيم الحارس على تشغيلات متوازية: SEC_ONLY=am,as لتشغيلة قسم معيّن، وPAGES=7 لصفحة معيّنة.
# لما PAGES يتحدد بنقرا الصفحة دي بس ومش بنكتب مؤشر oldPages (كل shard ليه صفحته، فمفيش تعارض ولا تكرار).
SEC_ONLY = [x.strip() for x in (os.environ.get("SEC_ONLY") or "").split(",") if x.strip()]
if SEC_ONLY:
    SEC = {k: v for k, v in SEC.items() if k in SEC_ONLY}
    SEC_AR = {k: v for k, v in SEC_AR.items() if k in SEC_ONLY}
PAGES_FIXED = (os.environ.get("PAGES") or "").strip()
MAX_ITEMS = int(os.environ.get("MAX_ITEMS", "500"))     # أقصى عدد أعمال جديدة في التشغيلة
MAX_PAGES = int(os.environ.get("MAX_PAGES", "3"))      # صفحات لكل قسم في وضع الجديد
DRY = os.environ.get("DRY") == "1"
PROJ = os.environ.get("PJS_PROJECT") or ""
TOK = os.environ.get("PJS_TOK") or ""
GH = os.environ.get("GH_TOKEN") or ""
REPO = os.environ.get("REPO") or ""
MODE = os.environ.get("MODE") or "auto"
# طلب بالاسم = أولوية قصوى: التشغيلة بتاخد أكبر عدد شرائح (مكنات) متاح، والحارس التلقائي بيسيب المكان
PRIO = 1 if MODE == "name" else 0
NAME_TID = None   # TMDb id اللي الأدمن أكّده بالكارت (وضع الاسم بس)


def log(*a):
    print(*a, flush=True)


# ---------------------------------------------------------------- HTTP
def q(url):
    """روابط أكوام فيها عربي — لازم تتحول لـ %D8.. قبل الطلب"""
    return urllib.parse.quote(url, safe=":/?&=#%+~")


def get(url, referer=None, tries=3):
    url = q(url)
    h = dict(UA)
    if referer:
        h["Referer"] = q(referer)
    for i in range(tries):
        try:
            r = urllib.request.Request(url, headers=h)
            with urllib.request.urlopen(r, timeout=40) as f:
                d = f.read()
                if f.headers.get("Content-Encoding") == "gzip":
                    import gzip
                    d = gzip.decompress(d)
                return d.decode("utf-8", "replace")
        except Exception as e:
            if i == tries - 1:
                log("  ! get failed", url[:90], e)
                return ""
            time.sleep(2 + i * 3)
    return ""


def head_ok(url, referer=None):
    """اللينك فيه ملف فعلاً؟ بنطلب أول بايت وبنقرا الحجم الكلي — مش مجرد إن السيرفر ردّ.
    مرتين: مرة بـ Range ومرة من غيره، لأن بعض السيرفرات بترفض Range."""
    h = dict(UA)
    h["Referer"] = q(referer or "https://akwam.ss/")
    for rng in (True, False):
        hh = dict(h)
        if rng:
            hh["Range"] = "bytes=0-0"
        try:
            r = urllib.request.Request(q(url), headers=hh)
            ctx = ssl._create_unverified_context()
            with urllib.request.urlopen(r, timeout=40, context=ctx) as f:
                code = f.status
                cr = f.headers.get("Content-Range") or ""
                cl = f.headers.get("Content-Length") or "0"
                m = re.search(r"/(\d+)$", cr)
                total = int(m.group(1)) if m else int(cl or 0)
                ctype = (f.headers.get("Content-Type") or "").lower()
                if code in (200, 206) and total > 5 * 1024 * 1024:
                    return True, total, ctype
        except Exception as e:
            last = str(e)[:60]
            continue
    return False, 0, ""


# ---------------------------------------------------------------- Firestore (REST)
RO = [False]          # قراءات Firestore واقفة (429): نشتغل كتابة بس
LAST_FS_CODE = [0]    # كود آخر طلب فشل (404 = مش موجود فعلاً، غير كده = خطأ مؤقت)


STATIC = [False]   # فايربيز واقعة: مفيش لازمة لأي نداء — كل نداء بياخد وقت في 429 ومش بيرجّع حاجة


def fs(path, method="GET", body=None):
    LAST_FS_CODE[0] = 0
    if STATIC[0] or not (PROJ and TOK):
        return None
    url = "https://firestore.googleapis.com/v1/projects/%s/databases/(default)/documents/%s" % (PROJ, path)
    data = None
    h = {"Authorization": "Bearer " + TOK}
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            return json.loads(f.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        LAST_FS_CODE[0] = e.code
        if e.code == 429 and method == "GET":
            RO[0] = True
        if e.code == 404:
            return None
        log("  ! fs", method, path[:60], e.code)
        return None
    except Exception as e:
        LAST_FS_CODE[0] = -1
        log("  ! fs", method, path[:60], e)
        return None


def fsv(v):
    if isinstance(v, bool):
        return {"booleanValue": v}
    if isinstance(v, int):
        return {"integerValue": str(v)}
    if isinstance(v, float):
        return {"doubleValue": v}
    if isinstance(v, str):
        return {"stringValue": v}
    if v is None:
        return {"nullValue": None}
    return {"stringValue": str(v)}


def fs_set(path, m, merge=True):
    if DRY:
        return True
    fields = {k: fsv(v) for k, v in m.items()}
    q = "?currentDocument.exists=true" if merge else ""
    # PATCH + updateMask = merge بدون ما نمسح باقي الحقول
    if merge:
        mask = "&".join("updateMask.fieldPaths=" + k for k in m)
        path = path + "?" + mask
    return fs(path, "PATCH", {"fields": fields})


CLAIM_TTL_MS = 45 * 60 * 1000   # أقدم من كده = عملية اتقتلت: القفل بيتبدل، مش بيفضل يمنع للأبد


def fs_claim(key):
    """قفل ذرّي: إنشاء مستند claims/<key> — لو موجود (409) يبقى حارس تاني أخد العمل في نفس اللحظة."""
    if DRY or STATIC[0] or not (PROJ and TOK):
        return True
    url = "https://firestore.googleapis.com/v1/projects/%s/databases/(default)/documents/claims?documentId=%s" % (PROJ, key)
    body = json.dumps({"fields": {"at": fsv(int(time.time() * 1000)), "by": fsv(MODE)}}).encode()
    r = urllib.request.Request(url, data=body, method="POST", headers={"Authorization": "Bearer " + TOK, "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(r, timeout=30).read()
        return True
    except urllib.error.HTTPError as e:
        if e.code == 409:
            # القفل موجود: ممكن يكون لعملية حية، وممكن يكون سايب من عملية اتقتلت.
            return _claim_on_409(key)
        log("  ! claim", e.code)
        return True
    except Exception as e:
        log("  ! claim", e)
        return True


def _claim_on_409(key):
    """القفل موجود: بنقراه مرة واحدة. لو عمره أقل من المدة يبقى شغل حي ونسيبه.
    لو أقدم من المدة (عملية اتقتلت) بناخده بشرط إنه ما اتغيرش من وقت القراءة، وبنكتب سطر لوج بالتفاصيل."""
    try:
        d = fs("claims/" + key)
    except Exception as e:
        log("  ! مش قادر أقرا القفل — بكمل زي الأول:", str(e)[:60])
        return True
    if not d or "fields" not in d:
        log("  ! القفل مش مقروء — بكمل زي الأول")
        return True
    f = d.get("fields") or {}
    try:
        old_at = int((f.get("at") or {}).get("integerValue") or 0)
    except Exception:
        old_at = 0
    old_by = (f.get("by") or {}).get("stringValue") or ""
    age = int(time.time() * 1000) - old_at
    if old_at > 0 and age < CLAIM_TTL_MS:
        return False
    log("  = قفل قديم على", key, "— عمره", age // 60000, "دقيقة، صاحبه", old_by, "at", old_at, "— باخده")
    return _claim_take_stale(key, str(d.get("updateTime") or ""), old_at, old_by)


def _claim_take_stale(key, upd, old_at, old_by):
    """بياخد القفل القديم بشرط updateTime: لو حارس تاني سبقنا في نفس اللحظة الشرط بيفشل وما بناخدش العمل.
    مفيش حذف خالص — بنكتب at جديد وby جديد ونسجّل stolenFrom/staleAt."""
    from urllib.parse import quote
    now = int(time.time() * 1000)
    mask = "&".join("updateMask.fieldPaths=" + x for x in ("at", "by", "stolenFrom", "staleAt"))
    q = "?%s&currentDocument.exists=true&currentDocument.updateTime=%s" % (mask, quote(upd, safe=""))
    url = "https://firestore.googleapis.com/v1/projects/%s/databases/(default)/documents/claims/%s%s" % (PROJ, key, q)
    body = json.dumps({"fields": {"at": fsv(now), "by": fsv(MODE),
                                  "stolenFrom": fsv(old_by or ""), "staleAt": fsv(int(old_at or 0))}}).encode()
    r = urllib.request.Request(url, data=body, method="PATCH",
                               headers={"Authorization": "Bearer " + TOK, "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(r, timeout=30).read()
        log("  + خدت القفل القديم:", key, "— بقى باسم", MODE)
        return True
    except urllib.error.HTTPError as e:
        if e.code in (404, 409, 412):
            log("  ! القفل القديم اتغير قبل ما أخده (%s) — سيبت العمل" % e.code)
            return False
        log("  ! خد القفل القديم فشل:", e.code, "— بكمل زي الأول")
        return True
    except Exception as e:
        log("  ! خد القفل القديم فشل:", str(e)[:60], "— بكمل زي الأول")
        return True


def fs_create(coll, key, m):
    """إنشاء ذرّي لو مش موجود (409 = موجود). كتابة بس، من غير قراءة."""
    if DRY or not (PROJ and TOK):
        return True
    url = "https://firestore.googleapis.com/v1/projects/%s/databases/(default)/documents/%s?documentId=%s" % (PROJ, coll, key)
    r = urllib.request.Request(url, data=json.dumps({"fields": {k: fsv(v) for k, v in m.items()}}).encode(), method="POST",
                               headers={"Authorization": "Bearer " + TOK, "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(r, timeout=30).read()
        return True
    except urllib.error.HTTPError as e:
        if e.code == 409:
            return False
        log("  ! create", coll, e.code)
        return None
    except Exception as e:
        log("  ! create", coll, e)
        return None


def pregate(item_id):
    """علامة على GitHub: العمل ده عدّى بوابة TMDb كاملة وقت الإنشاء (النشر من غير قراءة بيعتمد عليها)."""
    try:
        subprocess.run(["gh", "release", "create", "pg-" + item_id, "-R", REPO, "-t", "pg-" + item_id, "-n", "tmdb gate passed at creation", "--prerelease"],
                       capture_output=True, text=True, timeout=60)
    except Exception as e:
        log("  ! pregate", str(e)[:50])


def fs_unclaim(key):
    try:
        fs("claims/" + key, "DELETE")
    except Exception:
        pass


def fs_get_fields(path):
    d = fs(path)
    if not d or "fields" not in d:
        return {}
    out = {}
    for k, v in d["fields"].items():
        for t in ("stringValue", "booleanValue", "integerValue", "doubleValue"):
            if t in v:
                out[k] = v[t]
                break
        else:
            out[k] = None
    return out


DEFAULTS = {"on": True, "oldOn": False, "nameOn": True,
            "url1": "https://akwam.ss", "url2": "https://akwam.ss", "url3": "https://akwam.ss",
            "s_am": True, "s_fm": True, "s_as": True, "s_fs": True, "oldPages": "{}"}


CFG_MIRROR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cfg_lastgood.json")
# الحقول اللي الحراس بتقراها من config/akwam كبوابة. بتتنسخ في المستودع مع كل قراءة ناجحة،
# فلو Firestore ردّت 429 الحراس بيكملوا بنفس الإعدادات بالظبط بدل ما يقفوا.
CFG_KEYS = ("on", "oldOn", "nameOn", "nameState", "nameReq",
            "s_am", "s_fm", "s_as", "s_fs", "url1", "url2", "url3")


def cfg_mirror(c):
    """نسخة المستودع من إعدادات الحراس. ممنوع تفشل أو توقف الحارس، وممنوع تمسح مفتاح مش في الرد."""
    try:
        old = json.load(open(CFG_MIRROR, encoding="utf-8"))
        if not isinstance(old, dict):
            old = {}
    except Exception:
        old = {}
    keep = dict(old)
    for k in CFG_KEYS:
        v = c.get(k)
        if isinstance(v, bool) or isinstance(v, (int, str)):
            keep[k] = v
    if keep != old:
        try:
            tmp = CFG_MIRROR + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(keep, f, ensure_ascii=False, sort_keys=True)
            os.replace(tmp, CFG_MIRROR)
            log("cfg mirror: كتبت %s (%d مفتاح)" % (os.path.basename(CFG_MIRROR), len(keep)))
        except Exception as e:
            log("  ! cfg mirror", str(e)[:60])


# ---------------------------------------------------------------- الطلب بالاسم (مستودع، مش فايربيز)
# التطبيق بيكتب config/akwam في فايربيز؛ لما فايربيز تقع (429) الطلب بيتخزن هنا في المستودع،
# والحارس بيقرا منه الأول. الاتنين بيتكتبوا مع بعض لما فايربيز شغالة.
NAME_REQ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "state", "name_req.json")
NAME_SEARCH_TTL = int(os.environ.get("NAME_SEARCH_TTL") or 1800)     # 30 دقيقة وبعدها الحالة النهائية فشل
NAME_PICK_TTL = int(os.environ.get("NAME_PICK_TTL") or 86400)        # 24 ساعة للاختيار


def name_req_get():
    try:
        d = json.load(open(NAME_REQ, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


_FRESH = {}


def _fresh_name_req(max_age=90):
    """حالة الطلب من آخر main، مش من النسخة اللي التشغيلة بدأت بيها.
    تشغيلة بدأت قبل ما الاختيار المؤكد يتحفظ كانت بترجّع "pick" وتمسح الاختيار —
    فالقراءة من origin/main، والملف المحلي بديل لو الشبكة وقعت."""
    if _FRESH and (time.time() - _FRESH.get("t", 0)) < max_age:
        return _FRESH["d"]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    d = None
    try:
        subprocess.run(["git", "fetch", "-q", "origin", "main"], cwd=root, timeout=40,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        o = subprocess.run(["git", "show", "origin/main:state/name_req.json"], cwd=root,
                           timeout=25, capture_output=True, text=True)
        if o.returncode == 0 and o.stdout.strip():
            j = json.loads(o.stdout)
            if isinstance(j, dict) and j.get("state"):
                d = j
    except Exception:
        d = None
    if d is None:
        d = name_req_get()
    _FRESH["t"] = time.time()
    _FRESH["d"] = d
    return d


def name_req_put(**kw):
    _FRESH.clear()
    d = name_req_get()
    d.update(kw)
    d["at"] = int(time.time() * 1000)
    try:
        tmp = NAME_REQ + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=0, sort_keys=True)
        os.replace(tmp, NAME_REQ)
        log("name_req: كتبت الحالة", d.get("state"), "لـ", (d.get("req") or "")[:40])
    except Exception as e:
        log("  ! name_req write", str(e)[:60])


def name_timeout():
    """الحارس بالاسم ما يعلّقش على "بيدور": أي طلب عدّى مهلته بيتقفل بحالة نهائية وسبب."""
    d = name_req_get()
    st = str(d.get("state") or "")
    at = int(d.get("at") or 0)
    if not st or not at:
        return d
    age = time.time() - at / 1000.0
    if st in ("search", "running") and age > NAME_SEARCH_TTL:
        name_req_put(state="failed", note="انتهت المهلة (%d دقيقة) قبل ما الكروت تجهز — ابعت الاسم تاني" % (age // 60))
        cfg_set(nameState="failed", lastNote="انتهت مهلة البحث بالاسم")
        return name_req_get()
    if st == "retry" and age > NAME_SEARCH_TTL * 3:
        name_req_put(state="failed", note="الطلب وقف على إعادة المحاولة من غير تشغيلة — ابعت الاسم تاني")
        cfg_set(nameState="failed", lastNote="الطلب وقف على إعادة المحاولة")
        return name_req_get()
    if st == "pick" and age > NAME_PICK_TTL:
        name_req_put(state="failed", note="مفيش اختيار من الكروت خلال 24 ساعة")
        cfg_set(nameState="failed", lastNote="مفيش اختيار من الكروت خلال 24 ساعة")
        return name_req_get()
    return d


def snorm(s):
    """تطبيع للبحث بالاسم بس (مش للكتالوج): بيوحّد أ/إ/آ/ٱ → ا، ة → ه، ى → ي.
    norm() بتفكك الهمزة لـ"ا " فبتفرّق "الأزرق" عن "الازرق" — ده كان بيخلّي البحث ما يلاقيش."""
    t = norm(s)
    t = t.replace("\u0627 ", "\u0627")
    for a, b in (("\u0623", "\u0627"), ("\u0625", "\u0627"), ("\u0622", "\u0627"), ("\u0671", "\u0627"),
                 ("\u0629", "\u0647"), ("\u0649", "\u064A")):
        t = t.replace(a, b)
    return re.sub(r"\s+", " ", t).strip()


def name_hit(req, title):
    """العنوان ده مطابق للاسم المطلوب؟ الاسم جوه الاسم، أو تشابه ≥ 90% بشرط إن الطولين قريبين.
    الشرط التاني مهم: difflib بيدي "الفيل" 90% ضد "الفيل الأزرق" وهو فيلم تاني خالص."""
    a, b = snorm(req), snorm(title)
    if not a or not b:
        return False
    if a in b:
        return True
    if min(len(a), len(b)) / float(max(len(a), len(b))) < 0.75:
        return False
    return name_match(req, title)[0] >= 90


def name_match(req, title):
    """نسبة التشابه + السبب اللي بيتعرض في الكارت قبل النشر."""
    import difflib
    a = norm(req)
    b = norm(title or "")
    if not b:
        return 0, "من غير اسم"
    if a and a == b:
        return 100, "الاسم مطابق"
    r = int(round(difflib.SequenceMatcher(None, a, b).ratio() * 100))
    if a and (a in b or b in a):
        r = max(r, 90)
        return r, "الاسم جوه الاسم"
    return r, "أقرب اسم"


def cfg():
    """إعدادات الحراس. لو المستند مش موجود بنعمله بقيم آمنة (الحارس واقف)، ولو الكتابة
    فشلت بنكمل بالقيم الافتراضية بدل ما الحراس يقفوا من غير سبب."""
    c = fs_get_fields("config/akwam")
    if c:
        cfg_mirror(c)
        _nr = name_req_get()
        if _nr.get("req"):
            c["nameReq"] = _nr.get("req")
            c["nameOn"] = True
            if _nr.get("state"):
                c["nameState"] = _nr.get("state")
            if _nr.get("tmdb"):
                c["nameTmdb"] = _nr.get("tmdb")
            if _nr.get("cards"):
                c["nameCards"] = json.dumps(_nr.get("cards"), ensure_ascii=False)
        return c
    if LAST_FS_CODE[0] != 404:
        # قراءة فشلت بخطأ مؤقت (مش "المستند مش موجود"): ممنوع نكتب القيم الافتراضية فوق إعدادات المستخدم
        for _t in range(3):
            time.sleep(3)
            c = fs_get_fields("config/akwam")
            if c:
                return c
        if LAST_FS_CODE[0] != 404:
            log("تحذير: قراءة config/akwam فشلت (خطأ مؤقت) — مش هكتب فوقه، شغال بآخر إعدادات معروفة (cfg_lastgood.json)")
            d = dict(DEFAULTS)
            try:
                d.update(json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cfg_lastgood.json"))))
            except Exception:
                pass
            return d
    local = os.environ.get("AKWAM_CFG_JSON") or ""
    if local:
        try:
            return json.loads(local)
        except Exception:
            pass
    fs_set("config/akwam", DEFAULTS, merge=False)
    c = fs_get_fields("config/akwam")
    if c:
        log("عملت config/akwam (الحارس واقف — شغّله من التطبيق)")
        return c
    log("تحذير: مقدرتش أكتب config/akwam — شغال بالقيم الافتراضية (أكوام، الأقسام الأربعة)")
    return dict(DEFAULTS)


def cfg_set(**kw):
    fs_set("config/akwam", kw)
    m = {}
    if "nameReq" in kw:
        m["req"] = kw["nameReq"]
    if "nameState" in kw:
        m["state"] = kw["nameState"]
    if "nameTmdb" in kw:
        m["tmdb"] = kw["nameTmdb"]
    if "nameCards" in kw:
        try:
            m["cards"] = json.loads(kw["nameCards"])
        except Exception:
            pass
    if "lastNote" in kw:
        m["note"] = kw["lastNote"]
    if m:
        name_req_put(**m)


# حالة الحارس اللي لازم تعيش من غير قراءة Firestore (قراءة 429): مؤشر الصفحات في المستودع نفسه
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "akwam_state.json")


def state_get():
    try:
        d = json.load(open(STATE, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def state_put(**kw):
    d = state_get()
    d.update(kw)
    try:
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, STATE)
    except Exception as e:
        log("  ! state write:", str(e)[:60])


# ---------------------------------------------------------------- الكتالوج الثابت
# التطبيق بيعرض من الكتالوج الثابت /cat (index.json + e/<id>.json). الحارس بيقرا منه
# منع التكرار وحالة الحلقات بدل Firestore، عشان مسار المسلسل يشتغل حتى وقراءة
# Firestore واقفة (429) — الكتابة بس هي اللي محتاجة القاعدة.
CAT_BASE = (os.environ.get("CAT_BASE") or "https://filmko-main.web.app/cat/").rstrip("/") + "/"
_CAT = {}


def _cat_json(name):
    u = CAT_BASE + name + "?x=%d" % int(time.time() * 1000)
    try:
        r = urllib.request.Request(u, headers={"Cache-Control": "no-cache", "User-Agent": "filmko-guard"})
        with urllib.request.urlopen(r, timeout=30) as f:
            return json.loads(f.read().decode() or "{}")
    except Exception as e:
        log("  ! كتالوج ثابت:", name, str(e)[:60])
        return None


def cat_seen_keys():
    """مفاتيح الكتالوج المنشورة من /cat الحي — منع التكرار بدون أي قراءة Firestore"""
    if "seen" not in _CAT:
        _CAT["seen"] = set(str(t.get("id") or "")[2:] for t in cat_index() if str(t.get("id") or "").startswith("ak"))
    return _CAT["seen"]


def cat_index():
    if "idx" not in _CAT:
        _CAT["idx"] = ((_cat_json("index.json") or {}).get("titles")) or []
    return _CAT["idx"]


def cat_eps(tid):
    k = ("e", tid)
    if k not in _CAT:
        _CAT[k] = ((_cat_json("e/%s.json" % tid) or {}).get("eps")) or []
    return _CAT[k]


def cat_have(tid):
    """حالة حلقات المسلسل من الكتالوج الثابت: {(موسم، رقم): فيها لينك تشغيل؟}"""
    out = {}
    for e in cat_eps(tid):
        m = re.match(r"s(\d+)e(\d+)$", str(e.get("id") or ""))
        if m:
            out[(int(m.group(1)), int(m.group(2)))] = any(re.match(r"^play\d+$", str(k)) for k in (e.get("d") or {}))
    return out


def cat_plain(tid, sealed):
    """فك بصمة مدخل الكتالوج بمفتاح التطبيق نفسه (node + SEAL_KEY)"""
    if not (os.environ.get("SEAL_KEY") and sealed):
        return {}
    try:
        r = subprocess.run(["node", "tools/sealdec.mjs", str(tid), str(sealed)],
                           capture_output=True, text=True, timeout=60)
        return json.loads(r.stdout) if r.returncode == 0 and (r.stdout or "").strip() else {}
    except Exception:
        return {}


def cat_find(title, year, kind, tmdb=0):
    """نفس المسلسل في الكتالوج الثابت: المعرّف المحسوب، وإلا TMDb id من البصمة. بدون أي قراءة Firestore."""
    titles = cat_index()
    if not titles:
        return ""
    tid = "ak" + cat_key(title, year, kind)[:10]
    if tid in [str(t.get("id")) for t in titles]:
        return tid
    if tmdb:
        for t in titles:
            i = str(t.get("id") or "")
            if not i.startswith("ak"):
                continue
            p = cat_plain(i, ((t.get("d") or {}).get("_c")))
            if p and str(p.get("tmdb") or "") == str(tmdb) and str(p.get("type") or "") == "series":
                return i
    return ""


def cat_series_pages():
    """صفحات المسلسلات المنشورة من الكتالوج الثابت: [(id, page)] — بديل قراءة Firestore"""
    out = []
    for t in cat_index():
        i = str(t.get("id") or "")
        if not i.startswith("ak"):
            continue
        p = cat_plain(i, ((t.get("d") or {}).get("_c")))
        if p and str(p.get("type") or "") == "series" and p.get("page"):
            out.append((i, str(p.get("page"))))
    return out


def _as_dict(v):
    """قيمة الإعداد قد ترجع نص JSON (إعداد قديم/نسخة lastgood) — نحوّلها قاموس دايماً"""
    if isinstance(v, dict):
        return v
    if isinstance(v, str):
        try:
            d = json.loads(v)
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}
    return {}


def sec_stats_put(sec, added):
    """آخر نجاح لكل قسم + عدد الأعمال المسحوبة — قياس مطلوب في التقرير"""
    try:
        st = _as_dict(CUR_CFG.get("secStats"))
        st[sec] = {"at": int(time.time() * 1000), "added": int(added)}
        cfg_set(secStats=json.dumps(st, ensure_ascii=False))
    except Exception as e:
        log("  ! إحصاء القسم:", str(e)[:60])


# ---------------------------------------------------------------- akwam
def base_url(c):
    return ((c.get("url") or "https://akwam.ss").rstrip("/")) or "https://akwam.ss"


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = re.sub(r"[\u064B-\u0652\u0640]", "", s)
    s = s.lower()
    s = re.sub(r"[^0-9a-z\u0621-\u064A]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


SEASON_SUFFIX = re.compile(r"\s*(?:[-\u2013\u2014:|]\s*)?(?:الموسم\s+(?:الاول|الأول|الثاني|الثالث|الرابع|الخامس|السادس|السابع|الثامن|التاسع|العاشر|\d+)|season\s*\d+)\s*$", re.I)


def base_title(t):
    """اسم العمل من غير لاحقة الموسم: عشان موسم 2 يتحسب نفس المسلسل مش مسلسل جديد."""
    return SEASON_SUFFIX.sub("", (t or "")).strip()


def cat_key(title, year, kind):
    t = base_title(title) if kind == "series" else title
    return hashlib.sha1(("%s|%s|%s" % (norm(t), year or "", kind)).encode()).hexdigest()[:20]


def src_key(url):
    """مفتاح المصدر الفريد للعمل: (اسم المصدر + معرّف العمل في المصدر).
    أكوام: الرقم في المسار (/movie/11421/... أو /series/5743/...). المفتاح ده مش بيتغيّر لو
    المصدر غيّر الاسم، فإعادة التشغيل بتحدّث نفس المستند وماتعملش نسخة تانية."""
    host = re.sub(r"^https?://([^/]+).*$", r"\1", url or "")
    src = "akwam" if "akwam" in host else (host.split(".")[0] or "src")
    ident = ""
    m = re.search(r"/(?:movie|movies|series|episode|watch|film|post)/(\d+)", url or "")
    if m:
        ident = m.group(1)
    else:
        m = re.search(r"/(\d{2,})(?:/|$)", url or "")
        if m:
            ident = m.group(1)
    if not ident:
        # مصدر جديد بلينك من غير رقم: مفتاح التكرار من مسار الرابط نفسه (من غير اسم الدومين أو الباراميترز)
        path = re.sub(r"^https?://[^/]+", "", url or "").split("?")[0].split("#")[0].rstrip("/")
        if len(path) > 1:
            ident = "p" + hashlib.sha1(path.encode()).hexdigest()[:14]
    return src, ident


def srckey_path(src, ident):
    return "srckey/" + hashlib.sha1(("%s:%s" % (src, ident)).encode()).hexdigest()[:20]


def listing(base, sec, page):
    """روابط الأعمال في صفحة قسم + آخر صفحة (شكل الروابط من SHAPE)"""
    u = _page_url(base, sec, page)
    if not u:
        return [], 1
    h = get(u)
    if not h:
        return [], 1
    ids = []
    for m in re.finditer(SHAPE["item"], h):
        if m.group(1) not in ids:
            ids.append(m.group(1))
    ps = [int(x) for x in re.findall(r"(?:[?&]|&amp;)page=(\d+)", h)]
    return ids, (max(ps) if ps else 1)


def listing_rows(base, sec, page):
    """نفس listing() لكن بترجّع مع كل رابط عنوانه وسنته من الصفحة نفسها (fail-open).
    لو مقدرناش نقرا عنوان عنصر، بيرجع عنوان فاضي - والعنصر ده بيتعامل معاه بالطريقة القديمة (item_info)."""
    u = _page_url(base, sec, page)
    if not u:
        return [], 1
    h = get(u)
    if not h:
        return [], 1
    return _rows_from_html(h), _last_page(h)


def _last_page(h):
    ps = [int(x) for x in re.findall(r"(?:[?&]|&amp;)page=(\d+)", h or "")]
    return max(ps) if ps else 1


def _rows_from_html(h):
    """صفوف (رابط/عنوان/سنة/نوع) من أي صفحة فيها روابط أعمال — صفحة قسم أو صفحة بحث.
    نفس الاستخراج اللي بيشتغل في اللف، عشان البحث ما يعتمدش على صفحة كل عمل."""
    rows, seen = [], set()
    for m in re.finditer(SHAPE["item"], h):
        url = m.group(1)
        if url in seen:
            continue
        seen.add(url)
        win = h[m.start():m.start() + 600]
        tm = re.search(r'title="([^"]{2,140})"', win)
        title = tm.group(1) if tm else ""
        if not title:
            tm2 = re.search(r'>([^<>]{2,140})<', win[m.end() - m.start():])
            title = tm2.group(1) if tm2 else ""
        title = re.sub(r"\s+", " ", re.sub(r"^فيلم\s+|^مسلسل\s+", "", title or "")).strip()
        if not title:
            # صفحات البحث مابتحطش title="..." جنب الرابط: العنوان من الـslug نفسه
            try:
                _slug = urllib.parse.unquote(url.rstrip("/").rsplit("/", 1)[-1])
                title = re.sub(r"[-_]+", " ", _slug).strip()
            except Exception:
                title = ""
        ym = re.search(r"\b(19|20)\d{2}\b", win)
        rows.append({"url": url, "ident": _item_ident(m), "title": title,
                     "year": ym.group(0) if ym else "",
                     "kind": "series" if "/series/" in url else "movie"})
    return rows


def item_info(url):
    h = get(url)
    if not h:
        return None
    t = re.search(r"<title>(.*?)</title>", h, re.S)
    title = re.sub(r"\s*\|\s*اكوام\s*$", "", (t.group(1) if t else "").strip())
    title = re.sub(r"^فيلم\s+|^مسلسل\s+", "", title).strip()
    ym = re.search(r"\b(19|20)\d{2}\b", title) or re.search(r"\b(19|20)\d{2}\b", h[:4000])
    year = ym.group(0) if ym else ""
    kind = "series" if "/series/" in url else "movie"
    # صفحات التحميل: كل واحدة فيها جودة وحجم
    dls = []
    for m in re.finditer(SHAPE["dlpage"], h, re.S):
        label = re.sub(r"<[^>]+>", " ", (m.group(2) if (m.lastindex or 0) >= 2 else ""))
        label = re.sub(r"\s+", " ", label).strip()
        sz = re.search(r"([\d.]+)\s*(GB|MB)", label, re.I)
        size = 0
        if sz:
            size = float(sz.group(1)) * (1024 if sz.group(2).upper() == "GB" else 1)
        dls.append({"page": m.group(1), "size_mb": size, "label": label[:60]})
    return {"title": title, "year": year, "kind": kind, "dls": dls, "url": url}


def direct_link(dl_page, referer):
    h = get(dl_page, referer=referer)
    if not h:
        return ""
    ls = re.findall(SHAPE["file"], h)
    if not ls:
        ls = re.findall(r"https://[^\"'\s<>]+\.(?:mp4|mkv|m4v)", h)
    return ls[0] if ls else ""


def qrank(link):
    l = link.lower()
    for q, r in (("2160", 5), ("4k", 5), ("1080", 4), ("720", 3), ("480", 2), ("360", 1)):
        if q in l:
            return r
    return 0


def episode_dead(item_id):
    """آخر تشغيلة fetch للحلقة دي خلصت بفشل/إلغاء ومفيش تشغيلة شغالة: يبقى لازم تتعاد (من غير تغيير لأي حلقة شغالة أو ناجحة)"""
    if not (GH and REPO):
        return False
    u = "https://api.github.com/repos/%s/actions/workflows/fetch.yml/runs?per_page=100" % REPO
    try:
        r = urllib.request.Request(u, headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(r, timeout=30) as f:
            d = json.loads(f.read().decode())
        mine = [x for x in d.get("workflow_runs", []) if (x.get("display_title") or "") == "fetch " + item_id]
        if not mine:
            return False
        if any(x.get("status") != "completed" for x in mine):
            return False
        if len(mine) >= 4:
            return False
        if all(x.get("conclusion") in ("failure", "cancelled", "timed_out") for x in mine):
            return True
        # آخر تشغيلة "نجحت" (فصلت الشرائح وخرجت) لكن مفيش إصدار det-/v- ليها ومفيش لينك تشغيل: اتيتّمت (الشرائح فشلت واتمسحت)، تتعاد
        return all(x.get("conclusion") == "success" for x in mine) and not (_rel_exists("det-" + item_id) or _rel_exists("v-" + item_id))
    except Exception:
        return False


def _rel_exists(tag):
    u = "https://api.github.com/repos/%s/releases/tags/%s" % (REPO, tag)
    try:
        r = urllib.request.Request(u, headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(r, timeout=30):
            return True
    except urllib.error.HTTPError as e:
        return e.code != 404       # أي خطأ غير "مش موجود" نعتبره موجود (أمان: ما نعيدش حلقة شغالة)
    except Exception:
        return True


def _rel_published(item_id):
    """إصدار v-<id> موجود فعلًا؟ (200 = موجود، 404 = مش موجود، أي حاجة تانية = مش متأكد فنكمّل عادي)"""
    u = "https://api.github.com/repos/%s/releases/tags/%s" % (REPO, "v-" + item_id)
    try:
        r = urllib.request.Request(u, headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(r, timeout=20):
            return True
    except urllib.error.HTTPError as e:
        return e.code != 404
    except Exception:
        return False


def _accts():
    """repo|token rows written by tools/accts.sh (main repo first, then every live replica with fetch.yml)"""
    rows = []
    try:
        for l in open("/tmp/accts.txt"):
            if "|" in l:
                r, t = l.strip().split("|", 1)
                rows.append((r, t))
    except Exception:
        pass
    if not rows and GH and REPO:
        rows = [(REPO, GH)]
    return rows


_LOAD = {}


_RUNS_CACHE = {}


def _runs(repo, tok, per=60):
    key = (repo, per)
    if key in _RUNS_CACHE:
        return _RUNS_CACHE[key]
    u = "https://api.github.com/repos/%s/actions/workflows/fetch.yml/runs?per_page=%d" % (repo, per)
    r = urllib.request.Request(u, headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(r, timeout=30) as f:
        out = json.loads(f.read().decode()).get("workflow_runs", [])
    _RUNS_CACHE[key] = out
    return out


_MOVED = None


def _moved_all():
    """ids already published and recorded in the moved release of ANY account"""
    global _MOVED
    if _MOVED is None:
        _MOVED = set()
        for repo, tok in _accts():
            try:
                u = "https://github.com/%s/releases/download/moved/moved.txt" % repo
                with urllib.request.urlopen(urllib.request.Request(u), timeout=30) as f:
                    _MOVED |= set(f.read().decode().split())
            except Exception:
                pass
    return _MOVED


RETAKE_SECS = 3600   # لينك مات في fetch: الحارس يرجّع العمل مرة واحدة بعد ساعة بلينك طازة


def _run_ts(v):
    try:
        return float(calendar.timegm(time.strptime(v, "%Y-%m-%dT%H:%M:%SZ")))
    except Exception:
        return 0.0


def dispatched_before(item_id):
    """fetch.yml بيسجّل عنوان التشغيلة fetch <id> — لو موجود في أي حساب يبقى اتبعت قبل كده؛ ولو اتنشر (moved في أي حساب) برضه.
    استثناء واحد: تشغيلة واحدة فشلت وعدّى عليها ساعة → بنرجّع العمل مرة واحدة بلينك طازة (مفيش استنى لـredo_drain).
    تشغيلتين (يعني اتعادت قبل كده) → مفيش إعادة تالتة، fallback على redo_drain زي ما هو."""
    if item_id in _moved_all():
        return True
    for repo, tok in _accts():
        try:
            runs = _runs(repo, tok)
        except Exception:
            continue
        if repo not in _LOAD:
            _LOAD[repo] = sum(1 for x in runs if x.get("status") != "completed")
        mine = [x for x in runs if (x.get("display_title") or "") == "fetch " + item_id]
        if not mine:
            continue
        if len(mine) == 1:
            x = mine[0]
            if (x.get("status") == "completed"
                    and (x.get("conclusion") or "") not in ("success", "skipped")
                    and time.time() - _run_ts(x.get("created_at") or "") >= RETAKE_SECS):
                log("   ~ إعادة محاولة بعد ساعة:", item_id, "- التشغيلة", x.get("id"), "فشلت:", x.get("conclusion"))
                return False
        return True
    return False


_TAGS = {"at": 0.0, "set": set()}


def _tag_set():
    """كل إصدارات الفليت مرة واحدة (صفحات قليلة) — الفحص لكل عنصر بقى lookup مش 5 طلبات.
    كده توكنات الحسابات ما تخلصش من كتر الفحص (كانت بتضرب 5000/ساعة وتوقف الفيد)."""
    if _TAGS["set"] and time.time() - _TAGS["at"] < 600:
        return _TAGS["set"]
    out = set()
    for repo, tok in _accts():
        for page in range(1, 41):
            u = "https://api.github.com/repos/%s/releases?per_page=100&page=%d" % (repo, page)
            try:
                r = urllib.request.Request(u, headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json"})
                with urllib.request.urlopen(r, timeout=30) as f:
                    arr = json.loads(f.read().decode())
            except Exception:
                break
            if not arr:
                break
            for x in arr:
                t = x.get("tag_name") or ""
                if t:
                    out.add(t)
            if len(arr) < 100:
                break
    if out:
        _TAGS["set"] = out
        _TAGS["at"] = time.time()
    return _TAGS["set"]


def _rel_tag_any(tag):
    """الإصدار موجود في أي حساب من الفليت؟"""
    ts = _tag_set()
    if ts:
        return tag in ts
    for repo, tok in _accts():
        u = "https://api.github.com/repos/%s/releases/tags/%s" % (repo, tag)
        try:
            r = urllib.request.Request(u, headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(r, timeout=20):
                return True
        except urllib.error.HTTPError as e:
            if e.code != 404:
                return True
        except Exception:
            return True
    return False


def gh_unclaim_stale(item_id, ttl_min=90):
    """قفل tools/claims/<id>.lock من تشغيلة فشلت مش المفروض يمنع العمل للأبد.
    لو القفل أقدم من ttl_min دقيقة بيتشال، فالحجز اللي بعده ياخده. True = مفيش قفل بيمنع دلوقتي."""
    if DRY or not (GH and REPO):
        return True
    path = "tools/claims/%s.lock" % item_id
    u = "https://api.github.com/repos/%s/contents/%s" % (REPO, path)
    hdr = {"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"}
    try:
        with urllib.request.urlopen(urllib.request.Request(u, headers=hdr), timeout=30) as f:
            j = json.loads(f.read().decode() or "{}")
    except urllib.error.HTTPError as e:
        return e.code == 404
    except Exception:
        return False
    sha = j.get("sha")
    at = 0
    try:
        raw = base64.b64decode(j.get("content") or "").decode("utf-8", "replace") or "{}"
        at = int(json.loads(raw).get("at") or 0) / 1000.0
    except Exception:
        at = 0
    if at and (time.time() - at) < ttl_min * 60:
        return False
    if not sha:
        return False
    try:
        d = urllib.request.Request(u, method="DELETE",
                                   data=json.dumps({"message": "release stale claim " + item_id, "sha": sha}).encode(),
                                   headers=dict(hdr, **{"Content-Type": "application/json"}))
        urllib.request.urlopen(d, timeout=30).read()
        log("   ~ قفل قديم اتشال:", item_id)
        return True
    except Exception:
        return False


def gh_claim(item_id):
    """قفل منع التكرار في الريبو نفسه: commit لملف tools/claims/<id>.lock.
    201 = خدناه. 409/422 = حد خده قبله. أي خطأ تاني = مانمنعش العمل (زي سلوك fs_claim)."""
    if DRY or not (GH and REPO):
        return True
    path = "tools/claims/%s.lock" % item_id
    u = "https://api.github.com/repos/%s/contents/%s" % (REPO, path)
    payload = json.dumps({"message": "claim " + item_id,
                          "content": base64.b64encode(json.dumps({"by": MODE, "at": int(time.time())}).encode()).decode()}).encode()
    r = urllib.request.Request(u, data=payload, method="PUT",
                               headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json",
                                        "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(r, timeout=30).read()
        return True
    except urllib.error.HTTPError as e:
        if e.code in (409, 422):
            # 422 مش معناها دايمًا "الملف موجود" — نتأكد إن الملف فعلًا موجود قبل ما نمنع العمل،
            # عشان أي رفض تاني (صيغة/صلاحية) ما يوقفش الفيد كله
            g = urllib.request.Request(u, headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
            try:
                with urllib.request.urlopen(g, timeout=20) as f:
                    d = json.loads(f.read().decode())
            except Exception:
                # الملف مش موجود بس الـPUT اترفض (422): نجرّب قفل بالـref — إنشاء ref ذرّي
                # ومابيعملش commits، وبيشتغل بنفس صلاحية contents
                return _ref_claim(item_id)
            # القفل مش أبدي: لو عدّى CLAIM_TTL_H ساعة من غير نشر، البند يرجع للطابور
            # (قفل سايب من تشغيلة فشلت مكانش هيمنع العنصر للأبد)
            try:
                at = int(json.loads(base64.b64decode(d.get("content") or "").decode()).get("at") or 0)
            except Exception:
                at = 0
            ttl = int(float(os.environ.get("CLAIM_TTL_H", "2")) * 3600)   # Adel 17:35: سقف الوظيفة بقى ساعة، فالقفل ساعتين (لازم يعيش أطول من التشغيلة الجارية) والبند المتقتول يرجع في الدورة اللي بعدها
            if at and time.time() - at < ttl:
                return False
            payload2 = json.dumps({"message": "reclaim " + item_id, "sha": d.get("sha"),
                                   "content": base64.b64encode(json.dumps({"by": MODE, "at": int(time.time())}).encode()).decode()}).encode()
            r2 = urllib.request.Request(u, data=payload2, method="PUT",
                                        headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json",
                                                 "Content-Type": "application/json"})
            try:
                urllib.request.urlopen(r2, timeout=30).read()
                log("   ~ قفل قديم (%dh) — اتعاد الحجز" % int((time.time() - at) / 3600))
                return True
            except Exception as e2:
                log("  ! gh claim reclaim", str(e2)[:60])
                return False
        log("  ! gh claim", e.code)
        # Adel 18:42 (7 Dec): الحجز لازم يمنع التصادم - رد مش واضح => قفل بالـref،
        # ولو الـref كمان فشل البند يتأجل دورة بدل ما يتشغل مرتين. الاستثناء الوحيد: 403/429
        # (حد API مش مشكلة منطق) - برضه بنأجّل، عشان ما نعملش نسختين من نفس الفيلم.
        if e.code in (403, 429):
            log("   ! claims API limited (%s) - البند يتأجل الدورة الجاية بدل مخاطرة تكرار" % e.code)
            return False
        try:
            return _ref_claim(item_id)
        except Exception as e2:
            log("  ! gh claim ref", str(e2)[:60])
            return False
    except Exception as e:
        log("  ! gh claim", e)
        try:
            return _ref_claim(item_id)
        except Exception as e2:
            log("  ! gh claim ref", str(e2)[:60])
            return False


_HEAD_SHA = {}


def _ref_claim(item_id):
    """قفل بديل: refs/claims/<id> — إنشاء الـref ذرّي (201 = خدناه، 422 = موجود)."""
    if DRY or not (GH and REPO):
        return True
    if REPO not in _HEAD_SHA:
        u0 = "https://api.github.com/repos/%s/git/ref/heads/main" % REPO
        try:
            r0 = urllib.request.Request(u0, headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(r0, timeout=20) as f0:
                _HEAD_SHA[REPO] = json.loads(f0.read().decode())["object"]["sha"]
        except Exception as e0:
            log("  ! ref claim head", str(e0)[:60])
            return True
    u = "https://api.github.com/repos/%s/git/refs" % REPO
    payload = json.dumps({"ref": "refs/claims/" + item_id, "sha": _HEAD_SHA[REPO]}).encode()
    r = urllib.request.Request(u, data=payload, method="POST",
                               headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json",
                                        "Content-Type": "application/json"})
    try:
        urllib.request.urlopen(r, timeout=30).read()
        return True
    except urllib.error.HTTPError as e:
        if e.code == 422:
            return False
        log("  ! ref claim", e.code)
        return True
    except Exception as e:
        log("  ! ref claim", str(e)[:60])
        return True


def _live_dispatched(item_id):
    """تشغيلة حية (لسه ما خلصتش) للبند ده؟ في وضع meta دي بس اللي بتمنع إعادة الإرسال."""
    if item_id in _moved_all():
        return True
    for repo, tok in _accts():
        try:
            runs = _runs(repo, tok)
        except Exception:
            continue
        if repo not in _LOAD:
            _LOAD[repo] = sum(1 for x in runs if x.get("status") != "completed")
        if any((x.get("display_title") or "") == "fetch " + item_id and x.get("status") != "completed" for x in runs):
            return True
    return False


def _disp_blocked(item_id):
    """وضع meta: تشغيلة لسه شغالة أو البند منشور = ممنوع الإرسال. تشغيلة خلصت من غير نشر = البند لسه محتاج شغل."""
    if MODE == "meta":
        return _live_dispatched(item_id)
    return dispatched_before(item_id)


def _pick():
    """least-loaded account (in-flight fetch runs); the main repo wins ties"""
    best = None
    for repo, tok in _accts():
        if repo not in _LOAD:
            try:
                _LOAD[repo] = sum(1 for x in _runs(repo, tok, 100) if x.get("status") != "completed")
            except Exception:
                continue
        if best is None or _LOAD[repo] < _LOAD[best[0]]:
            best = (repo, tok)
    return best or (REPO, GH)


_BATCH = []                      # Adel 19:20 (7 Dec): تجميع عناصر في تشغيلة واحدة بدل تشغيلة لكل عنصر
BATCH_N = int(float(os.environ.get("BATCH_N", "20")))
BATCH_MAX_LIVE = int(float(os.environ.get("BATCH_MAX_LIVE", "3")))
SINGLE_CAP = int(float(os.environ.get("SINGLE_CAP", "2")))   # عنصر-واحد شغال لكل حساب (Adel 20:57)

# اسم الدفعة "fetch batch manual" واسم العنصر "fetch <id>" — أي حاجة تانية مش من التشغيلات دي
_SINGLE_RE = re.compile(r"^fetch [0-9A-Za-z_-]+$")


def _active_counts(repo, tok):
    """(دفعات حية, عنصر-واحد حي) على الحساب ده — queued + in_progress."""
    nb = ns = 0
    for st in ("in_progress", "queued"):
        u = "https://api.github.com/repos/%s/actions/runs?status=%s&per_page=100" % (repo, st)
        try:
            r = urllib.request.Request(u, headers={"Authorization": "Bearer " + tok,
                                                  "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(r, timeout=30) as f:
                d = json.loads(f.read().decode())
        except Exception:
            return nb, ns
        for x in d.get("workflow_runs", []):
            nm = x.get("name") or ""
            if nm.startswith("fetch batch"):
                nb += 1
            elif _SINGLE_RE.match(nm):
                ns += 1
    return nb, ns


def _batch_live_repo(repo, tok):
    """عدد تشغيلات fetch batch الشغالة على حساب واحد (queued + in_progress)."""
    n = 0
    for st in ("in_progress", "queued"):
        u = "https://api.github.com/repos/%s/actions/runs?status=%s&per_page=100" % (repo, st)
        try:
            r = urllib.request.Request(u, headers={"Authorization": "Bearer " + tok, "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(r, timeout=30) as f:
                d = json.loads(f.read().decode())
            n += sum(1 for x in d.get("workflow_runs", []) if (x.get("name") or "").startswith("fetch batch"))
        except Exception:
            pass
    return n


def _batch_live():
    """إجمالي تشغيلات fetch batch على كل الحسابات (السقف BATCH_MAX_LIVE لكل حساب)."""
    return sum(_batch_live_repo(rp, tk) for rp, tk in _accts())


def _flush_batch():
    """يبعت اللي اتجمع كتشغيلة fetch_batch واحدة. True = اتبعتت (أو مفيش حاجة)."""
    global _BATCH
    if not _BATCH:
        return True
    if DRY:
        log("    [dry] batch", len(_BATCH), "items")
        _BATCH = []
        return True
    # توزيع على الحسابات: كل حساب له سقفه BATCH_MAX_LIVE (20 مكنة لكل حساب — قرار المستخدم)،
    # والدفعة تروح لأقل حساب مشغول. قبل كده كانت كلها على home فالحسابات التانية قاعدة فاضية.
    best = None
    for rp, tk in _accts():
        c = _batch_live_repo(rp, tk)
        if c < BATCH_MAX_LIVE and (best is None or c < best[0]):
            best = (c, rp, tk)
    if best is None:
        log("   ! batch: كل الحسابات على السقف %d — %d عنصر هيتأجلوا للدورة الجاية" % (BATCH_MAX_LIVE, len(_BATCH)))
        _BATCH = []
        return False
    items = "\n".join("%s|%s" % (i, u) for i, u in _BATCH)
    body = json.dumps({"ref": "main", "inputs": {"items": items, "limit": str(len(_BATCH))}}).encode()
    TREPO, TTOK = best[1], best[2]
    u = "https://api.github.com/repos/%s/actions/workflows/fetch_batch.yml/dispatches" % TREPO
    try:
        r = urllib.request.Request(u, data=body, method="POST",
                                   headers={"Authorization": "Bearer " + TTOK, "Accept": "application/vnd.github+json",
                                            "Content-Type": "application/json"})
        urllib.request.urlopen(r, timeout=40).read()
        log("    batch dispatched:", len(_BATCH), "عنصر ->", TREPO)
        _BATCH = []
        return True
    except Exception as e:
        log("  ! batch dispatch", str(e)[:80])
        _BATCH = []
        return False


def dispatch(item_id, url, referer="", doc_path="", sec=""):
    if DRY:
        log("    [dry] dispatch", item_id, url[:70], doc_path)
        return True
    if BATCH_N > 1 and not doc_path and not PRIO:
        _BATCH.append((item_id, url))
        log("    + batch", len(_BATCH), "/", BATCH_N, item_id, "[%s]" % (SEC_AR.get(sec) or sec or "?"))
        if len(_BATCH) >= BATCH_N:
            _flush_batch()
        return True
    ins = {"id": item_id, "url": url, "detach": "1"}   # fetch يخرج بعد توزيع الشرائح (seg_watch بيكمل) فمايمسكش slot
    if doc_path:
        ins["doc_path"] = doc_path     # حلقة مسلسل: النشر بيكتب على مستند الحلقة، مش مستند العمل
    if PRIO:
        ins["prio"] = "1"   # بالاسم: كل المكنات للفيلم ده
    if referer:
        ins["referer"] = q(referer)      # سيرفرات الملفات بترفض من غير Referer
    body = json.dumps({"ref": "main", "inputs": ins}).encode()
    trepo, ttok = _pick()
    # Adel 20:57 (7 Dec): الأولوية للدفعات. تشغيلة عنصر-واحد ما تتنفذش لو فيه دفعة حية على نفس الحساب،
    # وبحد أقصى 2 عنصر-واحد لكل حساب (3 دفعات + 2 عنصر-واحد = 5 من 20 سلوت، والباقي للترميز والنشر والكتالوج).
    nb, ns = _active_counts(trepo, ttok)
    if nb >= 1:
        log("    = single deferred: %d batch live on %s - %s waits" % (nb, trepo, item_id))
        return False
    if ns >= SINGLE_CAP:
        log("    = single deferred: %d singles live on %s (cap %d) - %s waits" % (ns, trepo, SINGLE_CAP, item_id))
        return False
    u = "https://api.github.com/repos/%s/actions/workflows/fetch.yml/dispatches" % trepo
    r = urllib.request.Request(u, data=body, method="POST",
                               headers={"Authorization": "Bearer " + ttok, "Accept": "application/vnd.github+json",
                                        "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            ok = f.status in (200, 204)
            if ok:
                _LOAD[trepo] = _LOAD.get(trepo, 0) + 1
                log("    dispatched on", trepo, "(load now %d)" % _LOAD[trepo], "[%s]" % (SEC_AR.get(sec) or sec or "?"))
            return ok
    except Exception as e:
        log("    ! dispatch failed", e)
        return False


TMDB = os.environ.get("TMDB_KEY") or ""


LANGS_AR = {"ar": "العربية", "en": "الإنجليزية", "hi": "الهندية", "tr": "التركية", "ko": "الكورية", "ja": "اليابانية",
            "fr": "الفرنسية", "es": "الإسبانية", "de": "الألمانية", "it": "الإيطالية", "zh": "الصينية", "ru": "الروسية",
            "pt": "البرتغالية", "fa": "الفارسية", "ur": "الأردية", "th": "التايلاندية", "id": "الإندونيسية"}
CTRY_AR = {"EG": "مصر", "SA": "السعودية", "AE": "الإمارات", "KW": "الكويت", "LB": "لبنان", "SY": "سوريا", "JO": "الأردن",
           "MA": "المغرب", "DZ": "الجزائر", "TN": "تونس", "IQ": "العراق", "QA": "قطر", "BH": "البحرين", "OM": "عُمان",
           "PS": "فلسطين", "SD": "السودان", "LY": "ليبيا", "YE": "اليمن", "US": "الولايات المتحدة", "GB": "المملكة المتحدة",
           "FR": "فرنسا", "DE": "ألمانيا", "IT": "إيطاليا", "ES": "إسبانيا", "TR": "تركيا", "IN": "الهند", "KR": "كوريا الجنوبية",
           "JP": "اليابان", "CN": "الصين", "CA": "كندا", "AU": "أستراليا", "RU": "روسيا", "MX": "المكسيك", "BR": "البرازيل",
           "HK": "هونغ كونغ", "TH": "تايلاند", "SE": "السويد", "DK": "الدنمارك", "NO": "النرويج", "IE": "أيرلندا", "NL": "هولندا",
           "BE": "بلجيكا", "PL": "بولندا", "AR": "الأرجنتين", "NZ": "نيوزيلندا", "ZA": "جنوب أفريقيا"}


def _tm(path, **kw):
    kw["api_key"] = TMDB
    try:
        return json.loads(get("https://api.themoviedb.org/3" + path + "?" + urllib.parse.urlencode(kw)) or "{}")
    except Exception:
        return {}


def _latin(t):
    t = t or ""
    return bool(t) and sum(1 for ch in t if ch.isalpha() and ord(ch) < 0x250) >= max(1, len([c for c in t if c.isalpha()]) * 0.6)


def _pick_poster(imgs, langs):
    ps = imgs.get("posters") or []
    for lg in langs:
        cand = [x for x in ps if x.get("iso_639_1") == lg]
        if cand:
            cand.sort(key=lambda x: -(x.get("vote_average") or 0))
            return cand[0].get("file_path") or ""
    return ""


def to_ar(text):
    """Arabic text as is; otherwise automatic translation (free, no key). Returns the original if translation fails."""
    t = (text or "").strip()
    if not t or re.search(r"[\u0600-\u06FF]", t):
        return text or ""
    import urllib.parse as _up, urllib.request as _ur
    def _get(u):
        with _ur.urlopen(u, timeout=20) as f:
            return json.loads(f.read().decode())
    def _one(c):
        for cl in ("at", "gtx"):
            try:
                o = "".join(x[0] for x in _get("https://translate.googleapis.com/translate_a/single?client=%s&sl=auto&tl=ar&dt=t&q=%s" % (cl, _up.quote(c)))[0])
                if re.search(r"[\u0600-\u06FF]", o): return o
            except Exception:
                pass
        o = ""
        for m in re.findall(r"[\s\S]{1,450}(?:[.!?\n]|$)", c) or [c]:
            try:
                x = _get("https://api.mymemory.translated.net/get?langpair=en|ar&q=" + _up.quote(m))["responseData"]["translatedText"]
            except Exception:
                return ""
            if not re.search(r"[\u0600-\u06FF]", x or ""): return ""
            o += x + " "
        return o.strip()
    out = ""
    for ch in re.findall(r"[\s\S]{1,1200}(?:[.!?\n]|$)", t) or [t]:
        o = _one(ch)
        if not o:
            return text
        out += o + " "
    return out.strip()


def tmdb_full(tid, kind):
    """بيانات كاملة للتطبيق. عربي: الاسم والبوستر والأبطال بالعربي. أجنبي: الاسم والبوستر بلغته، القصة بالعربي."""
    tvk = kind in ("series", "tv")
    base = "/tv/%s" % tid if tvk else "/movie/%s" % tid
    det = _tm(base, language="ar", append_to_response="credits")
    if not det.get("id"):
        return {}
    lc = det.get("original_language") or ""
    arabic = lc == "ar"
    imgs = _tm(base + "/images", include_image_language="ar,en,%s,null" % (lc or "en"))
    orig = det.get("original_name") if tvk else det.get("original_title")
    ar_name = det.get("name") if tvk else det.get("title")
    if arabic:
        name = ar_name if ar_name else orig
        if not re.search(r"[\u0600-\u06FF]", name or "") and re.search(r"[\u0600-\u06FF]", orig or ""):
            name = orig
        poster = _pick_poster(imgs, ["ar", "en"]) or det.get("poster_path") or ""
    else:
        name = orig if _latin(orig) else ""
        if not name:
            en = _tm(base, language="en-US")
            name = (en.get("name") if tvk else en.get("title")) or orig or ar_name
        poster = _pick_poster(imgs, [lc, "en"]) or ""
        if not poster:
            poster = det.get("poster_path") or ""
    story = det.get("overview") or ""
    if not story:
        story = (_tm(base, language="en-US").get("overview") or "")
    story = to_ar(story)
    crew = [c for c in ((det.get("credits") or {}).get("cast") or []) if c.get("name") and c.get("id")][:12]
    cast = [c["name"] for c in crew]
    cast_ids = [int(c["id"]) for c in crew]
    codes = (det.get("origin_country") or []) if tvk else [c.get("iso_3166_1") for c in (det.get("production_countries") or [])]
    country = "، ".join([CTRY_AR.get(c, c) for c in codes if c][:2])
    yr = (det.get("first_air_date") if tvk else det.get("release_date")) or ""
    return {"name": name, "year": yr[:4], "releaseDate": (yr or "")[:10], "rd": (yr or "")[:10], "poster": ("https://image.tmdb.org/t/p/w500" + poster) if poster else "",
            "story": story, "rating": round((det.get("vote_average") or 0), 1),
            "genre": "، ".join([g.get("name", "") for g in (det.get("genres") or []) if g.get("name")]),
            "country": country, "language": LANGS_AR.get(lc, lc), "cast": cast, "tmdb": det.get("id"),
            "castIds": cast_ids, "lc": lc, "seasons": (det.get("number_of_seasons") or 0) if tvk else 0,
            "section": ("ar" if arabic else "fo") + ("_series" if tvk else "_movie")}


def _norm_t(t):
    return re.sub(r"[^\w]+", "", (t or "").lower())


def src_poster(url):
    """بوستر العمل من صفحة المصدر نفسها (og:image) — بديل لما العمل مش موجود على TMDb."""
    try:
        h = get(url)
        if not h:
            return ""
        m = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', h, re.I)
        if m:
            return m.group(1).strip()
        m = re.search(r'<img[^>]+class="[^"]*poster[^"]*"[^>]+src="([^"]+)"', h, re.I)
        return m.group(1).strip() if m else ""
    except Exception:
        return ""


def src_meta(info, sec=""):
    """بيانات العمل من صفحة المصدر (اسم + سنة + بوستر) لما TMDb مالوش نتيجة."""
    name = (info.get("title") or "").strip()
    if not name:
        return {}
    kind = info.get("kind") or "series"
    year = str(info.get("year") or "")[:4]
    return {"name": name, "year": year, "releaseDate": year, "rd": year,
            "poster": src_poster(info.get("url") or ""), "story": "", "rating": "",
            "genre": "", "country": "", "language": "العربية", "cast": "", "castIds": [],
            "tmdb": 0, "seasons": 0, "srcMeta": True,
            "section": {"am": "ar_movie", "fm": "fo_movie", "as": "ar_series", "fs": "fo_series"}.get(sec, "")}


def tmdb_meta(title, year, kind, tid=None):
    """بيانات TMDb للعمل. tid = اللي ادمن أكّده بالكارت (دقيق). غير كده بنختار أحسن نتيجة بالاسم والسنة."""
    if not TMDB:
        return {}
    kind_k = "tv" if kind == "series" else "movie"
    if tid:
        return tmdb_full(tid, kind_k)
    q = re.sub(r"\b(19|20)\d{2}\b", "", title or "").strip()
    q = re.sub(r"(مترجم|مدبلج|كامل|HD|4K|1080p|720p)", "", q, flags=re.I).strip()
    q = re.sub(r"\s*الموس[مي]\s+\S+(\s+\S+)?\s*$", "", q).strip() or q   # "... الموسم الثاني": الموسم مش جزء من اسم TMDb
    if not q:
        return {}
    try:
        best, bs = None, -1
        for lg in ("ar", "en-US"):
            d = _tm("/search/" + kind_k, language=lg, query=q)
            for h in (d.get("results") or [])[:8]:
                nm = h.get("title") or h.get("name") or ""
                on = h.get("original_title") or h.get("original_name") or ""
                hy = (h.get("release_date") or h.get("first_air_date") or "")[:4]
                sc = 0
                if _norm_t(q) in (_norm_t(nm), _norm_t(on)): sc += 5
                elif _norm_t(q) and (_norm_t(q) in _norm_t(nm) or _norm_t(q) in _norm_t(on)): sc += 2
                if year and hy == str(year): sc += 3
                elif year and hy and abs(int(hy) - int(year)) <= 1: sc += 1
                sc += min(1.0, (h.get("popularity") or 0) / 50.0)
                if sc > bs: best, bs = h, sc
            if best and bs >= 5:
                break
        if not best or bs < 2:
            return {}
        return tmdb_full(best.get("id"), kind_k)
    except Exception as e:
        log("   ! TMDb:", str(e)[:60])
        return {}


def tmdb_candidates(name):
    """كروت للتأكيد: أقرب 4 أعمال (فيلم أو مسلسل) بالاسم اللي اتكتب"""
    out = []
    seen = set()
    for lg in ("ar", "en-US"):
        d = _tm("/search/multi", language=lg, query=name)
        for h in (d.get("results") or []):
            if h.get("media_type") not in ("movie", "tv"):
                continue
            key = (h.get("media_type"), h.get("id"))
            if key in seen:
                continue
            seen.add(key)
            out.append(key)
        if len(out) >= 4:
            break
    cards = []
    for mt, tid in out[:4]:
        m = tmdb_full(tid, mt)
        if m:
            m["kind"] = "series" if mt == "tv" else "movie"
            m["story"] = (m.get("story") or "")[:400]
            m["cast"] = (m.get("cast") or [])[:8]
            cards.append(m)
    return cards


def ensure_actors(meta):
    """بروفايل كل ممثل في actors/<id> (صورة + نبذة + ميلاد) عشان كرت الممثل وصوره يشتغلوا في التطبيق.
    بيتكتب مرة واحدة: لو المستند موجود مابنلمسوش (مفيش تكرار ولا مسح)."""
    if DRY or not TMDB:
        return
    for pid in (meta.get("castIds") or [])[:12]:
        try:
            if fs("actors/%s" % pid):
                continue
            pr = _tm("/person/%s" % pid, language="ar")
            if not pr.get("id"):
                continue
            bio = pr.get("biography") or ""
            if not bio:
                bio = _tm("/person/%s" % pid, language="en-US").get("biography") or ""
            bio = to_ar(bio); pr["place_of_birth"] = to_ar(pr.get("place_of_birth") or "")
            photo = ("https://image.tmdb.org/t/p/w185" + pr["profile_path"]) if pr.get("profile_path") else ""
            doc = {"name": pr.get("name") or "", "photo": photo, "bio": bio[:1500], "birth": pr.get("birthday") or "",
                   "place": pr.get("place_of_birth") or "", "death": pr.get("deathday") or ""}
            fs("actors/%s?currentDocument.exists=false" % pid, "PATCH", {"fields": {k: fsv(v) for k, v in doc.items()}})
        except Exception as e:
            log("   ! actor", pid, str(e)[:50])


def applog(key, text):
    """سطر في تاب السجل جوه التطبيق (التاب بيعرض مستندات pjstatus: stage + state + at)."""
    if DRY or not (PROJ and TOK):
        return
    m = "updateMask.fieldPaths=stage&updateMask.fieldPaths=state&updateMask.fieldPaths=reason&updateMask.fieldPaths=reasonAr&updateMask.fieldPaths=at"
    body = {"fields": {"stage": {"stringValue": text}, "state": {"stringValue": "ok"}, "reason": {"stringValue": ""},
                       "reasonAr": {"stringValue": ""}, "at": {"timestampValue": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}}
    fs("pjstatus/%s?%s" % (key, m), "PATCH", body)


def retry_tmdb():
    """عناوين اتنشرت من غير بيانات TMDb: نحاول تاني تلقائي في كل تشغيلة، ولو نجح نملا الحقول الفاضية بس."""
    n = 0
    for doc_id, f in (fs_query("catalog") or []):
        if n >= 12:
            break
        if str(f.get("noTmdb")).lower() != "true":
            continue
        item_id = "ak" + doc_id[:10]
        meta = tmdb_meta(str(f.get("title") or ""), str(f.get("year") or ""), str(f.get("kind") or "movie"))
        n += 1
        if not meta or not meta.get("tmdb"):
            continue
        body = {k: meta.get(k) for k in ("poster", "story", "rating", "genre", "country", "language", "cast", "castIds", "seasons", "tmdb")}
        body["id"] = item_id
        ensure_actors(meta)
        r = subprocess.run(["node", "tools/title_refresh.mjs"], input=json.dumps(body), text=True, capture_output=True, timeout=120)
        if r.returncode == 0:
            fs_set("catalog/" + doc_id, {"noTmdb": False})
            applog("tmdbfix-" + item_id, "اتحدّثت بيانات TMDb - %s" % f.get("title"))
            log("   TMDb اتحدّث:", f.get("title"), (r.stdout or "").strip()[:60])
        else:
            log("   ! تحديث TMDb فشل:", f.get("title"), (r.stderr or r.stdout or "")[:80])


def next_qn(item_id):
    """رقم الفيلم القصير وقت الحجز، مش وقت بناء الكتالوج.
    الأساس = أكبر رقم متسجل فعلاً (tools/cat_qn_base.json + أرقام البذور)، +1، + بصمة العمل.
    البصمة بتخلي نفس العمل ياخد نفس الرقم لو اتعاد، وبتقلل تصادم تشغيلتين متوازيتين.
    الأرقام المشتقة (100000+) مش بتدخل في الأساس عشان الرقم يفضل صغير وقابل للقراءة."""
    nums = set()
    try:
        d = json.load(open("tools/cat_qn_base.json", encoding="utf-8"))
        nums |= {int(k) for k in (d.get("qn") or {}) if str(k).isdigit()}
    except Exception:
        pass
    try:
        for x in json.load(open("tools/cat_seed_auto.json", encoding="utf-8")):
            q = int(x.get("qn") or 0)
            if 0 < q < 100000:
                nums.add(q)
    except Exception:
        pass
    base = max(nums) if nums else 0
    if base < 1000:
        base = 1000
    import zlib
    return base + 1 + (zlib.crc32(str(item_id).encode()) % 97)


def make_title(item_id, info, meta, sec):
    """مدخل التطبيق: مستند titles/<id> مختوم بمفتاح التطبيق، مخفي لحد ما خط الأنابيب ينشر اللينكات."""
    body = {
        "id": item_id,
        # الاسم دايماً من المصدر (أكوام). TMDb بيملّي البيانات بس، وعمره ما بيغيّر الاسم
        "name": ((meta.get("name") or info["title"]) if info["kind"] == "series" else info["title"]),
        "year": (meta.get("year") or info["year"]),
        "type": info["kind"],
        "section": meta.get("section") or {"am": "ar_movie", "fm": "fo_movie", "as": "ar_series", "fs": "fo_series"}.get(sec, sec),
        "seasons": meta.get("seasons") or 0,
        "tmdb": meta.get("tmdb") or 0,
        "tmdbName": meta.get("name") or "",
        "poster": meta.get("poster") or "",
        "story": meta.get("story") or "",
        "rating": meta.get("rating") or 0,
        "genre": meta.get("genre") or "",
        "country": meta.get("country") or "",
        "language": meta.get("language") or "",
        "cast": meta.get("cast") or [],
        "castIds": meta.get("castIds") or [],
        "quality": "1080p",
        "qn": next_qn(item_id),
    }
    if DRY:
        log("    [dry] title", body["id"], body["name"])
        return True
    # بذرة الكتالوج من TMDb/المصدر وقت الحجز: الاسم والبوستر والسنة بيتكتبوا هنا،
    # فالنشر بعد كده مش محتاج أي قراءة Firestore عشان يعرف الاسم (أمر عادل 4:25).
    try:
        _sp = "tools/cat_seed_auto.json"
        _cur = json.load(open(_sp)) if os.path.exists(_sp) else []
        _ent = {k: body.get(k) for k in ("id", "name", "year", "type", "section", "tmdb", "poster", "story", "qn")}
        _ent["page"] = info.get("url") or ""
        _ent["src"] = sec
        _cur = [x for x in _cur if x.get("id") != body["id"]] + [_ent]
        json.dump(_cur, open(_sp, "w"), ensure_ascii=False, indent=0)
        log("    seed:", body["id"], body["name"])
    except Exception as _e:
        log("    ! seed:", str(_e)[:60])
    ensure_actors(meta)
    try:
        r = subprocess.run(["node", "tools/akwam_title.mjs"], input=json.dumps(body), text=True,
                           capture_output=True, timeout=120)
        out = (r.stdout or "").strip()
        if r.returncode != 0:
            log("    title: فشل مستند Firestore (best-effort، الحجز مكمل) -", ((r.stderr or "").strip().splitlines() or [""])[-1][:80])
            return False
        log("    title:", out[:80])
        return True
    except Exception as e:
        log("    ! title:", str(e)[:60])
        return False



def fs_query(coll, limit=200):
    """كل مستندات كولكشن (للتصحيح الذاتي: نشوف اللي اتاخد واتنشر فعلاً)"""
    if not (PROJ and TOK):
        return []
    url = ("https://firestore.googleapis.com/v1/projects/%s/databases/(default)/documents:runQuery" % PROJ)
    body = {"structuredQuery": {"from": [{"collectionId": coll}], "limit": limit}}
    r = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                               headers={"Authorization": "Bearer " + TOK, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as f:
            rows = json.loads(f.read().decode() or "[]")
        out = []
        for row in rows:
            d = row.get("document")
            if not d:
                continue
            doc_id = d["name"].split("/")[-1]
            fields = {k: list(v.values())[0] for k, v in (d.get("fields") or {}).items()}
            out.append((doc_id, fields))
        return out
    except Exception as e:
        if "429" in str(e):
            RO[0] = True
        log("  ! query", coll, str(e)[:60])
        return []


def fs_del(path):
    if DRY or not (PROJ and TOK):
        return
    url = "https://firestore.googleapis.com/v1/projects/%s/databases/(default)/documents/%s" % (PROJ, path)
    r = urllib.request.Request(url, method="DELETE", headers={"Authorization": "Bearer " + TOK})
    try:
        urllib.request.urlopen(r, timeout=20)
    except Exception:
        pass


def reconcile():
    """تصحيح ذاتي: كل اللي في الكتالوج بيتشاف على الحقيقة."""
    rows = fs_query("catalog")
    if not rows:
        return
    fixed = 0
    for doc_id, f in rows:
        if str(f.get("state")) == "done":
            continue
        item_id = "ak" + doc_id[:10]
        st = fs_get_fields("pjstatus/" + item_id)
        state = str(st.get("state") or "")
        title = fs_get_fields("titles/" + item_id)
        if title and str(title.get("published")).lower() == "true":
            fs_set("catalog/" + doc_id, {"state": "done"})
            fixed += 1
            continue
        if state in ("failed", "error") or (state == "ok" and not title):
            fs_del("catalog/" + doc_id)
            fixed += 1
    if fixed:
        log("تصحيح ذاتي: ظبطت %d عمل في الكتالوج" % fixed)

AR_ORD = {"الاول": 1, "الأول": 1, "الثاني": 2, "الثالث": 3, "الرابع": 4,
          "الخامس": 5, "السادس": 6, "السابع": 7, "الثامن": 8, "التاسع": 9, "العاشر": 10}


def series_season(url, html):
    """رقم الموسم من رابط/وصف صفحة المسلسل عند المصدر."""
    txt = (url or "") + " " + (html or "")[:4000]
    for k, v in AR_ORD.items():
        if re.search(r"الموسم[- _]*" + k, txt):
            return v
    m = re.search(r"(?:season|الموسم)[- _]*([0-9]{1,2})", txt, re.I)
    return int(m.group(1)) if m else 1


def series_episodes(url):
    """حلقات المسلسل من صفحته: (موسم، رقم الحلقة، اسم، صفحة الحلقة). مفتاح الحلقة = موسم+رقم."""
    h = get(url)
    if not h:
        return []
    season = series_season(url, h)
    found = {}
    for m in re.finditer(r'href="(https://[^"]*/episode/[^"]+)"', h):
        u = m.group(1)
        slug = urllib.parse.unquote(u.rsplit("/", 1)[-1])
        n = None
        mm = re.search(r"(?:الحلقة|episode)[- _]*([0-9]+)", slug, re.I)
        if mm:
            n = int(mm.group(1))
        if n is None:
            mm = re.search(r"([0-9]+)$", slug)
            if mm:
                n = int(mm.group(1))
        if not n:
            continue
        found.setdefault(n, {"season": season, "number": n, "name": "", "url": u})
    return [found[k] for k in sorted(found)]


def pick_best(info):
    """أحسن لينك تحميل حقيقي من صفحة (فيلم أو حلقة): أكبر ملف بيفتح."""
    dls = sorted(info.get("dls") or [], key=lambda d: -d["size_mb"])[:5]
    best, size = None, 0
    for d in dls:
        l = direct_link(d["page"], info["url"])
        if not l:
            continue
        ok, total, ctype = head_ok(l, referer=info["url"])
        if ok and (total > size or (total == size and qrank(l) > (qrank(best["link"]) if best else -1))):
            best, size = {"link": l, "q": qrank(l), "page": d["page"]}, total
        time.sleep(1)
    return best, size


def find_series_doc(info, meta):
    """نفس المسلسل بدون تكرار: (1) مفتاح المصدر (2) الاسم+السنة (3) TMDb id للموسم الجديد."""
    src, ident = src_key(info.get("url", ""))
    if ident:
        prev = fs_get_fields(srckey_path(src, ident))
        if prev.get("titleId"):
            return str(prev["titleId"]), "srckey"
    k = cat_key(info["title"], info["year"], info["kind"])
    if fs_get_fields("catalog/" + k):
        return "ak" + k[:10], "catalog"
    tid = int(meta.get("tmdb") or 0) if meta else 0
    if tid:
        for doc_id, f in (fs_query("catalog") or []):
            if str(f.get("kind")) == "series" and str(f.get("tmdb") or "") == str(tid):
                return "ak" + doc_id[:10], "tmdb"
    return "", ""


def ep_have(item_id):
    """حلقات المسلسل عندنا: {(موسم، رقم): منشورة؟} من subcollection الحلقات (منشورة = فيها لينك play)."""
    out = {}
    tok = ""
    for _ in range(10):
        d = fs("titles/%s/episodes?pageSize=300%s" % (item_id, ("&pageToken=" + tok) if tok else ""))
        if not d:
            break
        for doc in d.get("documents", []):
            m = re.match(r"s(\d+)e(\d+)$", doc["name"].rsplit("/", 1)[-1])
            if m:
                out[(int(m.group(1)), int(m.group(2)))] = any(str(k).startswith("play") for k in (doc.get("fields") or {}))
        tok = d.get("nextPageToken") or ""
        if not tok:
            break
    return out


def season_need(tmdb_id, season):
    """عدد حلقات الموسم حسب TMDb (0 = مجهول)."""
    try:
        d = _tm("/tv/%s/season/%d" % (tmdb_id, season), language="en-US")
        return len(d.get("episodes") or [])
    except Exception:
        return 0


def take_series(info, sec):
    """مسلسل: مستند عمل واحد لكل مسلسل (published يتقلب مع أول حلقة) + مستند وتنزيل لكل حلقة جديدة بس.
    التكرار ممنوع على 3 مستويات: مفتاح مصدر الحلقة، حلقة (موسم+رقم) موجودة، claim ذري."""
    eps = series_episodes(info["url"])
    if not eps:
        log("   ! مفيش حلقات مقروءة من صفحة المسلسل:", info["title"])
        return "none"
    meta = {}
    for _try in range(4):
        meta = tmdb_meta(info["title"], info["year"], info["kind"], tid=(NAME_TID if PRIO and NAME_TID else None))
        if meta and meta.get("tmdb") and meta.get("poster") and meta.get("name"):
            break
        time.sleep(6)
    item_id, how = ("", "")
    if not RO[0]:
        item_id, how = find_series_doc(info, meta)
    if not item_id:
        item_id = cat_find(info["title"], info["year"], info["kind"], int((meta or {}).get("tmdb") or 0))
        how = "static" if item_id else ""
    if not item_id and not (meta and meta.get("tmdb") and meta.get("poster") and meta.get("name")):
        meta = src_meta(info, sec) or meta
        if meta and meta.get("name"):
            log("   = TMDb مفيش نتيجة — بيانات من صفحة المصدر (noTmdb):", info["title"], "| بوستر:", bool(meta.get("poster")))
        else:
            log("   ! المصدر كمان مارجّعش اسم لـ", info["title"], "- هيتراجع في التشغيلة الجاية")
        applog("wait-tmdb-ak" + cat_key(info["title"], info["year"], info["kind"])[:10], "مسلسل مستني بيانات TMDb كاملة قبل النشر - %s" % info["title"])
        return "none"
    k = cat_key(info["title"], info["year"], info["kind"])
    if item_id:
        log("   = مسلسل موجود (%s): %s" % (how, item_id))
    else:
        item_id = "ak" + k[:10]
        make_title(item_id, info, meta, sec)
    # الترتيب إجباري: موسم أحدث ما ينزلش قبل ما اللي قبله يكتمل (كل حلقاته منشورة)، والحلقات جوه الموسم بالترتيب بدون فجوات
    cur_season = eps[0]["season"]
    have_map = {}
    if item_id:
        have_map = ep_have(item_id) if (how and how != "static") else {}
        if not have_map:
            have_map = cat_have(item_id)
    if cur_season > 1:
        tmid = int((meta or {}).get("tmdb") or 0)
        for ps in range(1, cur_season):
            got = sorted(n for (sn, n), pub in have_map.items() if sn == ps and pub)
            allhave = sorted(n for (sn, n) in have_map if sn == ps)
            need = season_need(tmid, ps) if tmid else 0
            ok = bool(got) and got == allhave and (got == list(range(1, len(got) + 1))) and (need == 0 or len(got) >= need)
            if not ok:
                log("   = مسلسل %s موسم %d مستني: موسم %d مش كامل عندنا (منشور %d من %s) - الترتيب إجباري" % (info["title"], cur_season, ps, len(got), need or "؟"))
                applog("order-wait-%s-s%d" % (item_id, cur_season), "موسم %d متأجل لحد ما موسم %d يكمل - %s" % (cur_season, ps, info["title"]))
                return "none"
    ssrc, sident = src_key(info["url"])
    if sident and not DRY:
        fs_set(srckey_path(ssrc, sident), {"src": ssrc, "ident": sident, "titleId": item_id,
                                            "name": info["title"], "at": int(time.time() * 1000)}, merge=False)
    n_new, have = 0, 0
    if os.environ.get("EP_LIMIT"):
        eps = eps[:int(os.environ["EP_LIMIT"])]    # تجربة: أول N حلقات بس
    expect = 1
    for e in eps:
        if e["number"] != expect:
            log("   ! فجوة في ترتيب الحلقات عند المصدر: متوقع %d لقيت %d - هقف هنا (الترتيب إجباري)" % (expect, e["number"]))
            applog("order-gap-%s-s%d" % (item_id, e["season"]), "حلقة %d ناقصة عند المصدر، وقفنا عندها - %s" % (expect, info["title"]))
            break
        expect += 1
        sk = "s%02de%03d" % (e["season"], e["number"])
        ep_id = "%s%s" % (item_id, sk)
        doc = "titles/%s/episodes/%s" % (item_id, sk)
        es, eident = src_key(e["url"])
        epath = srckey_path(es, "ep" + (eident or hashlib.sha1(e["url"].encode()).hexdigest()[:8]))
        if have_map.get((e["season"], e["number"])):
            have += 1
            continue    # الحلقة ظاهرة في الكتالوج اللي التطبيق بيعرضه: مفيش إعادة تنزيل
        edoc = fs_get_fields(doc)
        if any(str(k).startswith("play") for k in edoc):
            have += 1
            continue    # الحلقة منشورة فعلاً (لينك تشغيل موجود): مفيش إعادة تنزيل
        if fs_get_fields(epath).get("epId") or (edoc.get("createdAt") and dispatched_before(ep_id)):
            if episode_dead(ep_id):
                log("   ~ حلقة %s: التشغيلة السابقة فشلت، هتتعاد (الشرائح الخالصة بتتستخدم تاني)" % sk)
                fs_unclaim(ep_id)
            else:
                have += 1
                continue
        einfo = item_info(e["url"])
        best, size = pick_best(einfo) if einfo else (None, 0)
        if not best:
            log("   ! حلقة %s: مفيش لينك شغال، هتتأجل وبعدها مش هننزل (الترتيب إجباري)" % sk)
            break
        if _rel_tag_any("v-" + ep_id):
            log("   ~ حلقة %s: منشورة بالفعل على حساب من الفليت" % sk)
            have += 1
            continue
        if not gh_claim(ep_id):
            if gh_unclaim_stale(ep_id, 75) and gh_claim(ep_id):
                log("   ~ حلقة %s: قفل قديم اتشال - اتحجزت من جديد" % sk)
            else:
                log("   ~ حلقة %s: محجوزة (claim موجود)" % sk)
                break
        if not fs_claim(ep_id):
            break
        # مستند الحلقة مايتكتبش هنا: كان بيعمل سجل في الكتالوج قبل ما الفيديو ينزل،
        # فالمستخدم يشوف "لسه هتنزل" والضغط مايعملش حاجة. بيتكتب وقت النشر (publish_ext).
        if not dispatch(ep_id, best["page"], e["url"], doc_path=doc, sec=sec):
            fs_unclaim(ep_id)
            break
        fs_set(epath, {"epId": ep_id, "title": item_id, "at": int(time.time() * 1000)}, merge=False)
        n_new += 1
        time.sleep(1)
    fs_set("catalog/" + k, {"title": info["title"], "year": info["year"], "kind": info["kind"],
                            "src": sec, "page": info["url"], "eps": len(eps), "tmdb": int(meta.get("tmdb") or 0) if meta else 0, "noTmdb": (not meta) or bool(meta.get("srcMeta")),
                            "at": int(time.time() * 1000), "state": "queued"}, merge=False)
    log("   + مسلسل:", info["title"], "[%s]" % (SEC_AR.get(sec) or sec), "— على المصدر", len(eps), "حلقة، موجودة عندنا", have, "، ناقصة وهتتنزل", n_new)
    return "new" if n_new else "dup"


def _safe_fields(path):
    """قراءة حقول Firestore بترجع {} لو الخدمة واقفة (429/شبكة) بدل ما ترمي وتوقف العنصر."""
    try:
        return fs_get_fields(path)
    except Exception:
        return {}


SRCKEYS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "state", "srckeys.tsv")
SKIP_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "state", "skipped.tsv")
_SRCKEYS = [None]
SKIPS = {}


def srckeys_local():
    """سجل محلي لعناصر المصدر اللي اتاخدت — منع التكرار من غير Firestore (الملف بيتعمله commit مع كل تشغيلة)."""
    if _SRCKEYS[0] is None:
        st = set()
        try:
            for line in open(SRCKEYS_FILE, encoding="utf-8"):
                line = line.strip()
                if line:
                    st.add(line)
        except Exception:
            pass
        _SRCKEYS[0] = st
    return _SRCKEYS[0]


def srckeys_add(src, ident):
    k = "%s:%s" % (src, ident)
    st = srckeys_local()
    if k in st:
        return
    st.add(k)
    try:
        os.makedirs(os.path.dirname(SRCKEYS_FILE), exist_ok=True)
        with open(SRCKEYS_FILE, "a", encoding="utf-8") as f:
            f.write(k + "\n")
    except Exception:
        pass


def skip(reason, name, url=""):
    """التخطي لازم يبقى مسموع: عدّاد لكل سبب + سطر في state/skipped.tsv."""
    SKIPS[reason] = SKIPS.get(reason, 0) + 1
    try:
        os.makedirs(os.path.dirname(SKIP_FILE), exist_ok=True)
        with open(SKIP_FILE, "a", encoding="utf-8") as f:
            f.write("%s\t%s\t%s\n" % (reason, str(name)[:80], str(url)[:160]))
    except Exception:
        pass
    log("   ! SKIP[%s] %s" % (reason, str(name)[:60]))


def take(info, sec):
    """عمل واحد: كتالوج → أعلى جودة → تأكيد الملف → إرسال للمهام"""
    if info.get("kind") == "series":
        return take_series(info, sec)
    # 1) مفتاح المصدر الأول: نفس العمل من نفس المصدر = نفس المستند، مهما اتغيّر اسمه
    src, ident = src_key(info.get("url", ""))
    if ident and ("%s:%s" % (src, ident)) in srckeys_local():
        log("   = نفس عمل المصدر (سجل محلي) — موجود، تحديث مش إنشاء")
        return "dup"
    spath = srckey_path(src, ident) if ident else ""
    if spath and not RO[0]:
        try:
            prev = fs_get_fields(spath)
        except Exception:
            prev = {}   # فايرستور واقف: منمنعش العنصر بسبب قراءة فشلت، التكرار لسه محمي بمفاتيح /cat
        if prev.get("titleId"):
            log("   = نفس عمل المصدر (%s #%s) — موجود، تحديث مش إنشاء" % (src, ident))
            return "dup"
    # 2) مفتاح الاسم/السنة كخط دفاع تاني
    k = cat_key(info["title"], info["year"], info["kind"])
    if k[:10] in cat_seen_keys():
        log("   = مكرر (كتالوج /cat):", info["title"], info["year"])
        return "dup"
    if ident:
        srckeys_add(src, ident)
    if RO[0]:
        # قراءة واقفة: المنع من التكرار بالإنشاء الذرّي (409 = اتاخد قبل كده)
        if fs_create("catalog", k, {"title": info["title"], "year": info["year"], "kind": info["kind"], "src": sec, "state": "claiming", "at": int(time.time() * 1000)}) is False:
            log("   = مكرر (كتابة بس):", info["title"], info["year"])
            return "dup"
    elif _safe_fields("catalog/" + k):
        log("   = مكرر:", info["title"], info["year"], "— اتاخد قبل كده")
        if spath and ident:
            fs_set(spath, {"src": src, "ident": ident, "at": int(time.time() * 1000)})
        return "dup"
    if not info["dls"]:
        skip("no_download_pages", info["title"], info.get("url", ""))
        if RO[0]:
            try:
                fs_del("catalog/" + k)
            except Exception:
                pass
        return "none"
    # الترتيب مهم: الفحص الرخيص (اتبعت/منشور) قبل فحص اللينكات الغالي — العنصر اللي خلص
    # مايكلفش ثواني فحص فيد كل دورة.
    if _disp_blocked("ak" + k[:10]):
        log("   = اتبعت قبل كده:", info["title"])
        return "dup"
    item_id = "ak" + k[:10]
    if _rel_tag_any("v-" + item_id):
        log("   = منشور بالفعل (إصدار v- موجود في حساب من الفليت):", info["title"])
        return "dup"
    # أعلى جودة = أكبر ملف حقيقي بيفتح. الحجم هو الإشارة الأصدق (بعض السيرفرات بتحط الجودة
    # في الاسم وبعضها لأ)، وترتيب الجودة بيكسر التعادل.
    dls = sorted(info["dls"], key=lambda d: -d["size_mb"])[: (2 if os.environ.get("META_FAST") == "1" else 5)]
    best, link, size = None, "", 0
    for d in dls:
        l = direct_link(d["page"], info["url"])
        if not l:
            continue
        ok, total, ctype = head_ok(l, referer=info["url"])
        if ok and (total > size or (total == size and qrank(l) > (qrank(best["link"]) if best else -1))):
            best, link, size = {"link": l, "q": qrank(l), "page": d["page"]}, l, total
        time.sleep(1)
    if not best:
        log("   ! اللينك مش شغال:", info["title"])
        if RO[0]:
            fs_del("catalog/" + k)
        return "dead"
    if not gh_claim(item_id):
        log("   = محجوز (ملف claim موجود في الريبو):", info["title"])
        return "dup"
    if not fs_claim(k):
        log("   = حارس تاني أخد نفس العمل في نفس اللحظة:", info["title"])
        return "dup"
    meta = tmdb_meta(info["title"], info["year"], info["kind"], tid=(NAME_TID if PRIO and NAME_TID else None))
    if RO[0] and not (meta and meta.get("tmdb") and meta.get("poster") and meta.get("name") and (meta.get("year") or info.get("year"))):
        meta = src_meta(info, sec) or meta
        if not (meta and meta.get("name") and (meta.get("year") or info.get("year"))):
            log("   ! المصدر مارجّعش بيانات كافية لـ", info["title"], "— مش هيتاخد دلوقتي (هيتجرّب في دورة تانية)")
            fs_del("catalog/" + k)
            fs_unclaim(k)
            return "none"
        log("   = بيانات من صفحة المصدر (noTmdb):", info["title"], "| بوستر:", bool(meta.get("poster")))
    if not meta:
        log("   ! TMDb ما رجّعش بيانات لـ", info["title"], "- هيتنشر بالاسم بس")
        applog("nodata-" + item_id, "نُشر بدون بيانات TMDb - %s" % info["title"])
    make_title(item_id, info, meta, sec)
    if not dispatch(item_id, best["page"], info["url"], sec=sec):
        fs_unclaim(k)
        if RO[0]:
            fs_del("catalog/" + k)
        return "err"
    if RO[0]:
        pregate(item_id)
    fs_set("catalog/" + k, {"title": info["title"], "year": info["year"], "kind": info["kind"],
                            "src": sec, "link": link, "page": best["page"], "size": size, "noTmdb": (not meta) or bool(meta.get("srcMeta")),
                            "at": int(time.time() * 1000), "state": "queued"})
    if spath and ident:
        fs_set(spath, {"src": src, "ident": ident, "titleId": item_id,
                       "name": info["title"], "at": int(time.time() * 1000)})
    log("   + اتاخد:", info["title"], "[%s]" % (SEC_AR.get(sec) or sec), info["year"], "—", round(size / 1048576), "MB —", link[:60])
    return "new"


# ---------------------------------------------------------------- مصدر جديد بيتعلم لوحده
def learn(sample):
    """من لينك واحد بنطلع بصمة المصدر: دومين الملفات والامتداد.
    بعد كده أي مصدر بنحطه في config/akwam.url بيتفهم بنفس البصمة، فمش لازم كود جديد لكل موقع."""
    if not sample:
        return {}
    try:
        u = urllib.parse.urlparse(sample)
        host = u.netloc
        parts = host.split(".")
        root = ".".join(parts[-2:]) if len(parts) >= 2 else host
        ext = (u.path.rsplit(".", 1)[-1] if "." in u.path else "mp4").lower()
        return {"host": root, "ext": ext, "sample": sample}
    except Exception:
        return {}


def root_of(url):
    n = urllib.parse.urlparse(url).netloc.split(".")
    return ".".join(n[-2:]) if len(n) >= 2 else urllib.parse.urlparse(url).netloc


def generic_pages(base, sig, pages=3):
    """لما المصدر مش أكوام: بنمشي على صفحات القائمة ونجمع روابط الأعمال اللي على نفس الموقع"""
    out = []
    rb = root_of(base)
    for p in range(1, pages + 1):
        u = base if p == 1 else base + ("&" if "?" in base else "?") + "page=%d" % p
        h = get(u)
        if not h:
            continue
        for m in re.finditer(r'href="(https?://[^"]+)"', h):
            x = m.group(1)
            if root_of(x) != rb:
                continue
            path = urllib.parse.urlparse(x).path
            if re.search(r"/(movie|movies|series|watch|film|post|video|episode)/", path) or re.search(r"/\d{3,}", path):
                if x not in out:
                    out.append(x)
        time.sleep(1)
    return out


def generic_direct(page_url, sig):
    """من صفحة العمل: أول لينك مطابق لبصمة المصدر (نفس دومين الملفات ونفس الامتداد)"""
    h = get(page_url)
    if not h:
        return ""
    cand = []
    for m in re.finditer(r'https?://[^"\'\s<>]+', h):
        x = m.group(0)
        if root_of(x) != sig.get("host", ""):
            continue
        if not x.lower().split("?")[0].endswith("." + sig.get("ext", "mp4")):
            continue
        cand.append(x)
    return cand[0] if cand else ""


def take_generic(page_url, sig, sec):
    info = item_info(page_url)
    if not info:
        return "err"
    k = cat_key(info["title"], info["year"], info["kind"])
    if fs_get_fields("catalog/" + k):
        log("   = مكرر:", info["title"])
        return "dup"
    link = generic_direct(page_url, sig)
    if not link:
        log("   ! مفيش لينك مطابق للبصمة:", info["title"])
        return "none"
    ok, total, _ = head_ok(link, referer=page_url)
    if not ok:
        log("   ! اللينك مش شغال:", info["title"])
        return "dead"
    gsrc, gident = src_key(page_url)
    if gident and fs_get_fields(srckey_path(gsrc, gident)).get("titleId"):
        log("   = نفس عمل المصدر — موجود:", info["title"])
        return "dup"
    if dispatched_before("ak" + k[:10]):
        log("   = اتبعت قبل كده:", info["title"])
        return "dup"
    if not fs_claim(k):
        log("   = حارس تاني أخد نفس العمل:", info["title"])
        return "dup"
    gmeta = tmdb_meta(info["title"], info["year"], info["kind"])
    if not gmeta:
        log("   ! TMDb ما رجّعش بيانات لـ", info["title"], "- هيتنشر بالاسم بس، بدون بوستر/وصف/تقييم/كاست")
        applog("nodata-ak" + k[:10], "نُشر بدون بيانات TMDb - %s" % info["title"])
    make_title("ak" + k[:10], info, gmeta, sec)
    if not dispatch("ak" + k[:10], link, page_url, sec=sec):
        fs_unclaim(k)
        return "err"
    if gident:
        fs_set(srckey_path(gsrc, gident), {"src": gsrc, "ident": gident, "titleId": "ak" + k[:10],
                                            "name": info["title"], "at": int(time.time() * 1000)}, merge=False)
    fs_set("catalog/" + k, {"title": info["title"], "year": info["year"], "kind": info["kind"],
                            "src": sec, "link": link, "size": total, "noTmdb": not gmeta,
                            "at": int(time.time() * 1000), "state": "queued"})
    log("   + اتاخد:", info["title"], "—", round(total / 1048576), "MB")
    return "new"


def preflight(c):
    """كل تشغيلة بتفحص نفسها: القاعدة بتكتب؟ GitHub بيرد؟ المصدر شغال؟
    أي حاجة واقعة بتتسجل والحراس بيكملوا باللي شغال بدل ما يقفوا."""
    st = {}
    if not (PROJ and TOK):
        st["db"] = "no token"
    else:
        _w = fs_set("config/akwam", {"beat": int(time.time() * 1000)})
        st["db"] = "ok" if fs_get_fields("config/akwam").get("beat") else "read-back failed"
        if st["db"] != "ok" and RO[0] and _w:
            st["db"] = "ok"
            st["mode"] = "write-only (reads 429)"
    if GH and REPO:
        try:
            r = urllib.request.Request("https://api.github.com/repos/" + REPO,
                                       headers={"Authorization": "Bearer " + GH, "Accept": "application/vnd.github+json"})
            with urllib.request.urlopen(r, timeout=20) as f:
                st["gh"] = "ok" if f.status == 200 else str(f.status)
        except Exception as e:
            st["gh"] = str(e)[:40]
    else:
        st["gh"] = "no token"
    log("فحص ذاتي:", json.dumps(st, ensure_ascii=False))
    if st.get("db") != "ok" and not DRY:
        # فايربيز 429 / الكتابة واقفة: الشغل يكمّل بوضع static. منع التكرار من الكتالوج الثابت
        # /cat (index + e/<id>) + state/srckeys.tsv + البذرة tools/cat_seed_auto.json،
        # والحالة (مؤشر الصفحات) بتتكتب في tools/akwam_state.json في المستودع.
        # مفيش حاجة تستنى حاجة: الحارس ما يقفش عشان الكتابة واقفة.
        try:
            seen = cat_seen_keys()
        except Exception:
            seen = set()
        if len(seen) >= 100:
            st["mode"] = "static (db down: /cat + srckeys + seed)"
            STATIC[0] = True   # مفيش أي نداء فايربيز باقي التشغيلة
            log("وضع static: القاعدة واقفة — بكمل. منع التكرار من الكتالوج الثابت (%d عنوان) + srckeys + البذرة" % len(seen))
            return True
        # التشخيص لازم يقول الرقم مش بس إنه فشل: الرقم هو اللي بيفرّق بين عطل حقيقي وملاحظة قديمة
        log("تحذير: القاعدة مش بتكتب والكتالوج الثابت رجّع %d عنوان (الحد الأدنى 100) — مش هكمّل من غير كتالوج." % len(seen))
        st["cat_seen"] = len(seen)
        return False
    return True


CUR_CFG = {}


def main():
    global CUR_CFG
    c = cfg()
    if MODE in ("card", "name", "cardfail"):
        try:
            _nr = name_timeout()
            if _nr.get("state"):
                c["nameState"] = _nr.get("state")
            if _nr.get("req"):
                c["nameReq"] = _nr.get("req")
            if _nr.get("tmdb"):
                c["nameTmdb"] = _nr.get("tmdb")
        except Exception as e:
            log("  ! name timeout", str(e)[:60])
    CUR_CFG = c if isinstance(c, dict) else {}
    if not c:
        log("config/akwam مش موجود")
        return 0
    _shape_from(c)      # شكل المصدر من الإعدادات (الافتراضي: شكل أكوام)
    gk = {"auto": "1", "old": "3", "name": "2"}.get(MODE, "1")
    gurl = (c.get("url" + gk) or c.get("url") or "https://akwam.ss").rstrip("/")
    base = gurl
    sig = learn((c.get("sample" + gk) or c.get("sample") or "").strip())
    akwam_src = root_of(base) == "akwam.ss"
    if not akwam_src and not sig:
        log("مصدر جديد من غير لينك نموذج — حط لينك واحد من المصدر في خانة sample وأنا أتعلمه")
        return 0
    force = os.environ.get("FORCE") == "1"
    on = c.get("on") is True or c.get("on") == "true" or (force and MODE == "auto")
    old_on = c.get("oldOn") is True or c.get("oldOn") == "true" or (force and MODE == "old")
    name_on = c.get("nameOn") is True or c.get("nameOn") == "true" or (force and MODE == "name")
    req = (c.get("nameReq") or "").strip()
    if MODE != "card":
        try:
            retry_tmdb()      # عناوين ناقصة بيانات TMDb: محاولة تلقائية في كل تشغيلة، من أي حارس
        except Exception as e:
            log("! إعادة TMDb:", str(e)[:80])

    if MODE == "meta":
        # ميتا جاهزة (صفحة العمل محلولة سلفًا: عنوان/سنة/نوع/صفحات التحميل) — الحارس بيقرا السطر
        # ويكمّل على طول لاختيار أعلى جودة وTMDb والكتالوج والطابور، من غير ما ينزّل صفحة العمل.
        path = os.environ.get("META_FILE") or "tools/items_meta.tsv"
        A = int(os.environ.get("SLICE_A") or 0); B = int(os.environ.get("SLICE_B") or 0)
        SECMAP = {"ar_movies": "am", "en_movies": "fm", "ar_series": "as", "en_series": "fs"}
        rows = [l.rstrip("\n").split("\t") for l in open(path, encoding="utf-8") if l.strip()]
        body = rows[1:]
        if A > 0:
            body = body[A - 1:B] if B else body[A - 1:]
        t0 = time.time(); budget = int(os.environ.get("BUDGET_MIN") or 60) * 60
        cnt = {"new": 0, "dup": 0, "dead": 0, "none": 0}
        log("META start rows=%d slice=%s-%s" % (len(body), A or "-", B or "-"))
        for f in body:
            if time.time() - t0 > budget:
                log("BUDGET_REACHED after", sum(cnt.values()), "works")
                break
            url = f[0] if f else ""
            title = f[1] if len(f) > 1 else ""
            year = f[2] if len(f) > 2 else ""
            kind = f[3] if len(f) > 3 else "movie"
            secname = f[5] if len(f) > 5 else ""
            sec = SECMAP.get(secname) or ("as" if kind == "series" else "am")
            try:
                dls = json.loads(f[4]) if len(f) > 4 and f[4] else []
            except Exception:
                dls = []
            info = {"url": url, "title": title, "year": year, "kind": kind, "dls": dls}
            try:
                r = take(info, sec)
            except Exception as e:
                log("! META error", title, str(e)[:120]); r = "none"
            cnt[r if r in cnt else "none"] += 1
            log("META", r, "|", title, year, sec, "dls=%d" % len(dls))
        log("META_END", json.dumps(cnt, ensure_ascii=False))
        return 0

    if MODE == "repair":
        # ONLY_URL = "<titleId>|<TMDb search name>|<year or empty>" : يصلّح مستند مسلسل اتنشر ناقص (TMDb كامل + قسم من TMDb + اسم كامل + حلقات من غير اسم مكرر)
        rid, rq, ry = (os.environ.get("ONLY_URL", "||").split("|") + ["", "", ""])[:3]
        meta = {}
        for _try in range(5):
            meta = tmdb_meta(rq, ry, "series")
            if meta and meta.get("tmdb") and meta.get("poster") and meta.get("name"):
                break
            time.sleep(6)
        if not (meta and meta.get("tmdb") and meta.get("poster") and meta.get("name")):
            log("REPAIR فشل: TMDb ناقص لـ", rq)
            return 1
        ensure_actors(meta)
        patch = {k: meta.get(k) for k in ("name", "year", "poster", "story", "rating", "genre", "country", "language", "cast", "castIds", "seasons", "tmdb", "section")}
        patch["tmdbName"] = meta.get("name")
        patch["type"] = "series"
        r = subprocess.run(["node", "tools/title_fix.mjs", rid, json.dumps(patch, ensure_ascii=False)], capture_output=True, text=True, timeout=120)
        log("REPAIR title:", (r.stdout or r.stderr or "").strip()[:200])
        r = subprocess.run(["node", "tools/ep_fix.mjs", rid, json.dumps({"name": ""})], capture_output=True, text=True, timeout=120)
        log("REPAIR proof:\n" + (r.stdout or r.stderr or "").strip()[:3000])
        for doc_id, f in (fs_query("catalog") or []):
            if "ak" + doc_id[:10] == rid:
                fs_set("catalog/" + doc_id, {"noTmdb": False, "tmdb": int(meta.get("tmdb") or 0)})
        applog("repair-" + rid, "اتصلّح مستند المسلسل (بوستر/قسم/اسم/حلقات) - %s" % meta.get("name"))
        return 0

    if MODE == "find":
        qq = os.environ.get("ONLY_URL", "")
        seen = set()
        for u in [base + "/search?q=" + urllib.parse.quote(qq), base + "/series?q=" + urllib.parse.quote(qq)] + [str(f.get("page")) for _, f in (fs_query("catalog") or []) if qq.lower() in str(f.get("title", "")).lower() and f.get("page")]:
            h = get(u) or ""
            log("FIND page", u[:90], "len", len(h))
            for m in re.finditer(r'href="(https://[^"]*/series/\d+/[^"]*)"', h):
                if m.group(1) not in seen:
                    seen.add(m.group(1))
                    log("FIND", urllib.parse.unquote(m.group(1))[:150])
        return 0

    if MODE == "show":
        r = subprocess.run(["node", "tools/ep_fix.mjs", os.environ.get("ONLY_URL", ""), "{}"], capture_output=True, text=True, timeout=120)
        log("SHOW:\n" + (r.stdout or r.stderr or "").strip()[:3000])
        return 0

    if MODE == "tmdbfix":
        rows = [x for x in (fs_query("catalog") or []) if str(x[1].get("noTmdb")).lower() == "true"]
        log("TMDB-FIX catalog rows without TMDb:", len(rows), "of", len(fs_query("catalog") or []))
        return 0

    if MODE == "cfgdump":
        for k in sorted(c):
            if not re.search(r"token|key|secret|pass|cards", k, re.I):
                log("CFG", k, "=", str(c[k])[:120])
        return 0

    if MODE == "series_watch":
        # كشف حلقات جديدة لمسلسلات منشورة (نفس الحارس، نفس منع التكرار). ONLY_URL = تجربة مسلسل واحد بعينه.
        only = os.environ.get("ONLY_URL", "").strip()
        urls = [only] if only else [str(f.get("page")) for _, f in (fs_query("catalog") or [])
                                    if str(f.get("kind")) == "series" and f.get("page")]
        if not urls and not only:
            urls = [p for _, p in cat_series_pages()]   # قراءة Firestore واقفة: الكتالوج الثابت
        if not only and not _series_on():
            log("المسلسلات مقفولة (series_enabled=false) — مفيش كشف حلقات")
            return 0
        added = 0
        for u in urls:
            info = item_info(u)
            if info:
                if take(info, "as") == "new":
                    added += 1
            time.sleep(0.5)
        log("series_watch خلص، مسلسلات فيها حلقات جديدة:", added)
        return 0

    if MODE == "card":
        # الخطوة الأولى بالاسم: كروت TMDb للتأكيد في التطبيق. مفيش تحميل هنا.
        if not req:
            # سباق مع كتابة التطبيق: لازم ينتهي بحالة ظاهرة قابلة لإعادة المحاولة، مش رجوع صامت
            cfg_set(nameState="failed", lastNote="الطلب ما وصلش للخادم — ابعته تاني")
            log("مفيش طلب بالاسم — كتبت حالة فشل عشان التطبيق ما يفضلش مستني")
            return 0
        # اختيار مؤكد (queued/running/done مع tmdb) ما يتمسحش من تشغيلة كروت — بس طلب جديد بيمسحه
        _cur = _fresh_name_req()
        _cs, _cr, _ct = str(_cur.get("state") or ""), str(_cur.get("req") or ""), int(_cur.get("tmdb") or 0)
        if _cr and norm(_cr) == norm(req) and _cs in ("queued", "running", "done") and _ct > 0:
            log("فيه اختيار مؤكد بالفعل (state=%s tmdb=%d) — مش بلمسه" % (_cs, _ct))
            cfg_set(nameState=_cs, nameTmdb=_ct, lastNote="فيه اختيار مؤكد — مستني التنزيل")
            return 0
        cards = tmdb_candidates(req)
        for _c in cards:
            _sc, _why = name_match(req, _c.get("name") or _c.get("title") or "")
            _c["match"] = _sc
            _c["why"] = _why
        cards.sort(key=lambda x: -int(x.get("match") or 0))
        log("كروت TMDb للتأكيد:", len(cards), [(c.get("name") or "")[:30] + " " + str(c.get("match")) + "%" for c in cards[:4]])
        cfg_set(nameCards=json.dumps(cards, ensure_ascii=False), nameState=("pick" if cards else "nocard"),
                lastNote=("اختار العمل الصح من الكروت" if cards else "مالقيتش على TMDb: %s" % req))
        return 0

    if MODE == "cardfail":
        # الطلب بالاسم لازم ينتهي دايماً بحالة ظاهرة: لو التشغيلة فشلت أو عدّت المدة، بنكتب الحالة والسبب
        # بدل ما التطبيق يفضل مستني "search" للأبد.
        why = os.environ.get("CARD_FAIL", "").strip() or "التشغيلة ما كملتش"
        cfg_set(nameState="failed", lastNote="الخادم ما جابش الكروت: " + why[:160])
        log("كتبت حالة فشل للطلب بالاسم:", why[:160])
        return 0

    def _confirmed():
        """التأكيد ممكن ييجي من الإعدادات (فايربيز) أو من state/name_req.json — المستودع أولاً
        عشان المسار يشتغل من غير فايربيز خالص."""
        d = _fresh_name_req()
        if str(d.get("state") or ""):
            try:
                return str(d.get("state")) == "queued" and int(d.get("tmdb") or 0) > 0
            except Exception:
                return False
        try:
            return str(c.get("nameState")) == "queued" and int(c.get("nameTmdb") or 0) > 0
        except Exception:
            return False

    if MODE == "name" or (name_on and req and _confirmed()):
        if not req:
            log("مفيش طلب بالاسم")
            return 0
        if not _confirmed():
            log("بالاسم: مفيش تنزيل قبل ما تأكد الكارت — الحالة:", c.get("nameState"), "— مستني اختيارك")
            return 0
        log("حارس بالاسم:", req)
        global NAME_TID
        _nr = _fresh_name_req()
        try:
            NAME_TID = int(c.get("nameTmdb") or 0) or int(_nr.get("tmdb") or 0) or None
        except Exception:
            NAME_TID = None
        want_kind = str(c.get("nameKind") or _nr.get("kind") or "")
        alts = [req]
        cm = {}
        if NAME_TID:
            cm = tmdb_full(NAME_TID, "series" if want_kind == "series" else "movie")
            for x in (cm.get("name"),):
                if x and x not in alts:
                    alts.append(x)
            log("بيانات TMDb المؤكدة:", cm.get("name"), cm.get("year"))
        want_kind = "series" if want_kind == "series" else "movie"
        name_req_put(state="running", note="بيدور في المصدر")
        cfg_set(nameState="running")
        want_year = str((cm.get("year") if NAME_TID else "") or "").strip()[:4]
        try:
            max_pages = int(os.environ.get("NAME_PAGES") or os.environ.get("MAX_PAGES") or (c.get("namePages") or SHAPE.get("pages") or 8))
        except Exception:
            max_pages = 8
        try:
            budget = float(os.environ.get("NAME_BUDGET_SEC") or 300)
        except Exception:
            budget = 300.0
        t0 = time.time()
        bases = _bases(base)
        hit, hit_sec, near = None, None, None
        pages_read, secs_read = 0, []
        # 1) بحث الموقع نفسه الأول: أدق وأسرع من اللف على صفحات الأقسام
        #    (اللف بيدور على الأحدث، ففيلم 2014 ممكن يبقى في صفحة 50)
        #    بحث الموقع بيرتّب بالكلمة، فالعنوان الكامل بيرجع نتايج ملهاش علاقة
        #    (The Last Rodeo → لستة أفلام فيها last). بنجرّب كلمة مميزة كمان.
        _stop = {"the", "a", "an", "of", "and", "or", "in", "on", "for", "to", "at", "by",
                 "part", "film", "movie", "فيلم", "مسلسل", "الجزء"}
        _qs = [req]
        for _w in sorted({w for w in re.split(r"[\s:،,.\-–_]+", req) if len(w) >= 3 and w.lower() not in _stop}, key=len, reverse=True):
            if len(_qs) >= 3:
                break
            _qs.append(_w)
        for mbase in bases:
            for sp in range(1, 4):
                if time.time() - t0 > budget * 0.5:
                    break
                su = mbase.rstrip("/") + "/search?q=" + urllib.parse.quote(_qs[min(len(_qs) - 1, sp - 1)])
                h = get(su)
                if not h:
                    log("  بحث الموقع:", root_of(mbase), "صفحة", sp, "— مفيش رد")
                    break
                srows = _rows_from_html(h)
                log("  بحث الموقع:", root_of(mbase), "صفحة", sp, "—", len(srows), "نتيجة")
                if srows:
                    log("    أول النتائج:", " | ".join(((r.get("title") or "")[:40] or urllib.parse.unquote(r["url"].rsplit("/", 1)[-1])[:40]) for r in srows[:6]))
                if not srows:
                    break
                for r in srows:
                    if (r.get("kind") == "series") != (want_kind == "series"):
                        continue
                    if not any(name_hit(a, r.get("title") or "") for a in alts):
                        continue
                    k = "as" if r.get("kind") == "series" else "am"
                    if not want_year or str(r.get("year") or "")[:4] == want_year:
                        hit, hit_sec = r, k
                        log("  لقيتها من بحث الموقع:", r.get("title"), r.get("year"))
                        break
                    if near is None:
                        near = (r, k)
                if hit:
                    break
            if hit:
                break
        # 2) اللف على صفحات الأقسام (لما بحث الموقع ما يرجعش حاجة)
        for sec in ("am", "fm", "as", "fs"):
            if hit:
                break
            if (sec in ("as", "fs")) != (want_kind == "series"):
                continue    # الكارت المؤكد نوعه معروف: فيلم يدور في أقسام الأفلام، مسلسل في المسلسلات
            if sec not in SEC:
                log("  تخطّيت", SEC_AR.get(sec, sec), "— المسلسلات لسه مقفولة في الكود")
                continue
            if not (c.get("s_" + sec) is True or c.get("s_" + sec) == "true"):
                log("  تخطّيت", SEC_AR[sec], "— القسم مقفول من اختيارك")
                continue
            secs_read.append(SEC_AR[sec])
            for mbase in bases:
                for page in range(1, max_pages + 1):
                    if time.time() - t0 > budget:
                        log("  ~ ميزانية البحث خلصت عند", SEC_AR[sec], "صفحة", page)
                        break
                    rows, last = listing_rows(mbase, sec, page)
                    pages_read += 1
                    log("  بالاسم:", SEC_AR[sec], "صفحة", page, "—", len(rows), "عمل", "(" + root_of(mbase) + ")")
                    if not rows and page == 1:
                        continue      # صفحة فاضية: جرّب المرآة اللي بعدها
                    for r in rows:
                        t = snorm(r.get("title") or "")
                        if not t or not any(snorm(a) and (snorm(a) in t or name_match(a, r.get("title") or "")[0] >= 90) for a in alts if snorm(a)):
                            continue
                        if not want_year or str(r.get("year") or "")[:4] == want_year:
                            hit, hit_sec = r, sec
                            break
                        if near is None:
                            near = (r, sec)
                    if hit or page >= last:
                        break
                    time.sleep(0.4)
                if hit:
                    break
            if hit:
                break
        if not hit and near:
            # مفيش نسخة بنفس السنة: ما بناخدش "أقرب اسم" لوحده — ده ممكن ينزّل فيلم تاني.
            # بنعرضها كارت للمستخدم يأكد أو يرفض.
            _r, _sec = near
            _card = {"tmdb": NAME_TID or 0, "name": cm.get("name") or req, "year": cm.get("year") or "",
                     "poster": cm.get("poster") or "", "match": name_match(req, _r.get("title") or "")[0],
                     "why": "مفيش نسخة %s — أقرب نسخة في المصدر: %s (%s) في %s" % (
                         want_year or "بالسنة", _r.get("title"), _r.get("year") or "؟", SEC_AR.get(_sec, _sec))}
            name_req_put(state="pick", cards=[_card], tryN=0, nextAt=0,
                         note="مفيش نسخة بنفس السنة — راجع أقرب نسخة (%s %s) وأكّد" % (_r.get("title"), _r.get("year") or "؟"))
            cfg_set(nameState="pick", nameCards=json.dumps([_card], ensure_ascii=False),
                    lastNote="مفيش نسخة بنفس السنة — أقرب نسخة %s" % _r.get("title"))
            log("  مفيش نسخة بنفس السنة (%s) — عرضت أقرب نسخة كارت للمستخدم: %s %s" % (
                want_year, _r.get("title"), _r.get("year") or "؟"))
            log("خلص وضع الاسم، نتائج: 0 | صفحات:", pages_read, "| أقسام:", ",".join(secs_read) or "-")
            return 0
        found, got_url, blocked = 0, "", ""
        if hit:
            log("  مطابقة:", hit.get("title"), hit.get("year"), "—", SEC_AR.get(hit_sec, hit_sec), hit.get("url", "")[:90])
            info = item_info(hit["url"])
            if not info or not info.get("dls"):
                alt = _alt_url(hit["url"], bases)     # مسار بديل: نفس العمل من مرآة تانية
                if alt:
                    log("  مسار بديل:", alt[:100])
                    info2 = item_info(alt)
                    if info2 and info2.get("dls"):
                        info = info2
            if info and info.get("dls"):
                r = take(info, hit_sec)
                if r in ("new", "dup"):
                    found, got_url = 1, info["url"]
                    log("  خلص بالاسم:", info["title"], "—", r)
                else:
                    blocked = "العمل اتلقط بس التنزيل مش جاهز (%s)" % r
            else:
                blocked = "العمل موجود بس صفحته من غير لينكات تحميل"
            log("  نتيجة:", blocked or "اتنزّل", got_url[:80])
        tries = 0
        try:
            tries = int(c.get("nameTry") or _nr.get("tryN") or 0)
        except Exception:
            tries = 0
        if found:
            name_req_put(state="done", note="اتنزّل: %s" % (hit.get("title") or req), tryN=0, nextAt=0)
            cfg_set(nameState="done", nameTry=0, nameNextAt=0, lastNote="الاسم: %s" % req)
        else:
            tries += 1
            why = blocked or ("مالقيتش %s — %d قسم (%s) × %d صفحة على %s" % (
                req, len(secs_read), ",".join(secs_read) or "-", max_pages, ",".join(root_of(b) for b in bases)))
            if tries < 3:
                nxt = int((time.time() + 600) * 1000)
                name_req_put(state="retry", note=why + " — محاولة %d من 3، هعيد بعد 10 دقايق" % tries, tryN=tries, nextAt=nxt)
                cfg_set(nameState="retry", nameTry=tries, nameNextAt=nxt, lastNote=why)
                log("  هعيد بعد 10 دقايق (محاولة %d من 3)" % tries)
            else:
                name_req_put(state="failed", note="فشل نهائي بعد %d محاولات: %s" % (tries, why), tryN=tries, nextAt=0)
                cfg_set(nameState="failed", nameTry=tries, lastNote="فشل نهائي: " + why)
                log("  فشل نهائي بعد", tries, "محاولات")
        log("خلص وضع الاسم، نتائج:", found, "| صفحات:", pages_read, "| أقسام:", ",".join(secs_read) or "-")
        return 0

    def run_old(cap):
        log("حارس القديم (حد %d أعمال جديدة)" % cap)
        total_new = 0
        sec_add = {}
        pages = _as_dict(state_get().get("oldPages")) or _as_dict(c.get("oldPages"))
        if PAGES_FIXED:
            try:
                _pf = int(PAGES_FIXED)
                pages = {sec: _pf for sec in SEC}
                log("PAGES=%d مفروضة على كل الأقسام في التشغيلة دي" % _pf)
            except Exception:
                log("PAGES غير صالحة (%s) - بنكمل بالمؤشر" % PAGES_FIXED)
        # all sections in parallel (same rule as the new guard): fetch each section's page once, then take one new work per section per round
        lists, last_of, ptr = {}, {}, {}
        for sec in SEC:
            if not (c.get("s_" + sec) is True or c.get("s_" + sec) == "true"):
                continue
            p = int(pages.get(sec) or 1) if isinstance(pages, dict) else 1
            rows, last = [], 1
            for _try in (1, 2):      # إعادة محاولة في نفس الدورة بدل ما القسم يفشل للدورة الجاية
                try:
                    rows, last = listing_rows(base, sec, p)
                except Exception as e:
                    rows, last = [], 1
                    log("  ! قائمة", SEC_AR[sec], "فشلت (محاولة %d):" % _try, str(e)[:80])
                if rows:
                    break
                time.sleep(2)
            # فلتر مسبق: العنصر اللي مفتاحه موجود في الكتالوج يتخطى من غير طلب صفحة.
            # اللي مقدرناش نقرا عنوانه (title فاضي) بيفضل في الليستة وبيتفحص بالطريقة القديمة.
            known = cat_seen_keys()
            kept, skipped_known, unknown = [], 0, 0
            for r in rows:
                if not r.get("title"):
                    unknown += 1; kept.append(r); continue
                try:
                    k = cat_key(r["title"], r.get("year") or "", r.get("kind") or "movie")
                except Exception:
                    kept.append(r); continue
                if k[:10] in known:
                    skipped_known += 1
                else:
                    kept.append(r)
            lists[sec] = kept; last_of[sec] = (p, last); ptr[sec] = 0
            log(" ", SEC_AR[sec], "صفحة", p, "من", last, "—", len(rows), "عمل؛",
                "تخطّي معروف:", skipped_known, "| بدون عنوان (هيتفحص):", unknown, "| باقي:", len(kept))
        while total_new < cap and any(ptr[x] < len(lists[x]) for x in lists):
            for sec in lists:
                if total_new >= cap:
                    break
                while ptr[sec] < len(lists[sec]):
                    _row = lists[sec][ptr[sec]]; ptr[sec] += 1
                    u = _row["url"] if isinstance(_row, dict) else _row
                    try:
                        info = item_info(u)
                        if not info:
                            continue
                        if take(info, sec) == "new":
                            total_new += 1
                            sec_add[sec] = sec_add.get(sec, 0) + 1
                            break
                    except Exception as e:
                        skip("error:" + str(e)[:40], _row.get("title") if isinstance(_row, dict) else "", u)
                    time.sleep(0.15)   # كان 0.5: 300 عنصر = دقيقتين ونص انتظار صافي
        if not PAGES_FIXED:
            for sec in lists:
                p, last = last_of[sec]
                if not isinstance(pages, dict):
                    pages = {}
                if ptr[sec] >= len(lists[sec]):
                    pages[sec] = (p % max(last, 1)) + 1
            state_put(oldPages=pages, oldAt=int(time.time() * 1000), oldAdded=total_new)
        else:
            log("PAGES مفروضة - مش بنكتب مؤشر oldPages")
        cfg_set(oldDone=int(c.get("oldDone") or 0) + total_new,
                oldTotal=int(c.get("oldTotal") or 0), lastAt=int(time.time() * 1000),
                lastAdded=total_new)
        for _s in lists:
            if lists[_s]:
                sec_stats_put(_s, sec_add.get(_s, 0))
        log("خلص القديم، جديد:", total_new)
        if SKIPS:
            log("SKIPPED_COUNTS:", json.dumps(SKIPS, ensure_ascii=False, sort_keys=True))
        else:
            log("SKIPPED_COUNTS: none")
        return 0

    if MODE == "old":
        return run_old(MAX_ITEMS)
    if MODE == "auto" and old_on and not on:
        return run_old(MAX_ITEMS)

    if not on:
        log("الحارس واقف")
        return 0
    if PRIO == 0 and name_on and (c.get("nameState") in ("queued", "running") or False):
        log("فيه طلب بالاسم شغال — الحارس التلقائي بيسيب المكنات له")
        return 0
    if not preflight(c):
        cfg_set(lastAt=int(time.time() * 1000), lastNote="الكتالوج مش شغال — وقفت من غير ما أنزّل حاجة")
        return 0
    try:
        reconcile()
    except Exception as e:
        log("! تصحيح ذاتي:", str(e)[:80])

    log("حارس الجديد" + ("" if akwam_src else " — مصدر متعلم: " + str(sig.get("host"))))
    total_new, seen = 0, 0
    CAP = MAX_ITEMS    # أقصى 6 أعمال جديدة في الدورة (المستخدم ضاعف الحد من 3 لـ6 الساعة 4:14)
    if akwam_src and _series_on() and not os.environ.get("ONLY_URL"):
        # أولوية للمسلسلات الناقصة (موسم/حلقات لسه ما نزلتش بالترتيب) قبل أي فيلم جديد
        _rows = [f for _, f in (fs_query("catalog") or []) if str(f.get("kind")) == "series" and f.get("page")]
        if not _rows:
            _rows = [{"page": p} for _, p in cat_series_pages()]   # قراءة Firestore واقفة: الكتالوج الثابت
        for f in _rows:
            if total_new >= CAP:
                break
            try:
                info = item_info(str(f.get("page")))
                if info and take(info, "as") == "new":
                    total_new += 1
                    log("   (أولوية مسلسل ناقص)", info["title"])
            except Exception as e:
                log("   ! مسلسل ناقص:", str(e)[:80])
    if not akwam_src:
        for sec in [k for k in SEC if (c.get("s_" + k) is True or c.get("s_" + k) == "true")]:
            for u in generic_pages(base, sig, MAX_PAGES):
                if total_new >= MAX_ITEMS:
                    break
                seen += 1
                if take_generic(u, sig, sec) == "new":
                    total_new += 1
                time.sleep(0.5)
            break
        cfg_set(lastAt=int(time.time() * 1000), lastSeen=seen, lastAdded=total_new,
                sig=json.dumps(sig), lastNote="" if total_new else "مفيش جديد")
        log("خلص (مصدر متعلم)، شاف %d وضاف %d" % (seen, total_new))
        return 0
    # all sections in parallel: round-robin, one new work per section per pass, until CAP (user rule 17:20: no section waits behind another)
    sec_add = {}
    skip_urls = set()   # works already judged "not new" in this run: later passes skip them (each pass used to re-scan ~100 duplicates, ~6 min per pass, so the run hit its time limit)
    # كل قسم له شريحة من زمن التشغيلة: قبل كده قسم واحد (مسلسلات عربي) كان بياكل الـ20 دقيقة كلها
    _run_t0 = time.time()
    _budget = float(os.environ.get("RUN_BUDGET_SEC") or 1080)
    _on = [k for k in SEC if (c.get("s_" + k) is True or c.get("s_" + k) == "true")]
    for QUOTA in [1] * max(CAP, 1):
        if total_new >= CAP:
            break
        for sec in SEC:
            if not (c.get("s_" + sec) is True or c.get("s_" + sec) == "true"):
                continue
            _slice = max(120.0, (_budget - (time.time() - _run_t0)) / max(1, len(_on)))
            _sec_t0 = time.time()
            sec_start = total_new
            for page in range(1, MAX_PAGES + 1):
                ids, last = [], 1
                for _try in (1, 2):
                    try:
                        ids, last = listing(base, sec, page)
                    except Exception as e:
                        ids, last = [], 1
                        log("  ! قائمة", SEC_AR[sec], "فشلت (محاولة %d):" % _try, str(e)[:80])
                    if ids:
                        break
                    time.sleep(2)
                if os.environ.get("ONLY_URL"):   # تجربة: الحارس التلقائي يعالج عمل واحد بعينه بس
                    ids = [os.environ["ONLY_URL"]] if (sec == list(SEC)[0] and page == 1) else []
                log(" ", SEC_AR[sec], "صفحة", page, "—", len(ids), "عمل")
                for ui, u in enumerate(ids):
                    if time.time() - _sec_t0 > _slice:
                        log("   ~ شريحة", SEC_AR[sec], "خلصت (%.0f ثانية) — القسم اللي بعده" % (time.time() - _sec_t0))
                        break
                    if total_new >= CAP or total_new - sec_start >= QUOTA:
                        left = len(ids) - ui
                        log("   = متأجل لحد الدورة الجاية: %d عمل (الحد %d أعمال جديدة في الدورة)" % (left, CAP))
                        applog("defer-%d" % int(time.time() // 600), "متأجل لحد الدورة الجاية: %d عمل (الحد %d في الدورة)" % (left, CAP))
                        break
                    if u in skip_urls:
                        continue
                    seen += 1
                    try:
                        info = item_info(u)
                        if not info:
                            skip_urls.add(u)
                            continue
                        if take(info, sec) == "new":
                            total_new += 1
                            sec_add[sec] = sec_add.get(sec, 0) + 1
                        else:
                            skip_urls.add(u)
                    except Exception as e:
                        log("   ! خطأ في العمل، بنكمل اللي بعده:", str(e)[:80])
                        skip_urls.add(u)
                    time.sleep(0.5)
                if total_new >= CAP or total_new - sec_start >= QUOTA or page >= last:
                    break
    cfg_set(lastAt=int(time.time() * 1000), lastSeen=seen, lastAdded=total_new,
            lastNote="" if total_new else "مفيش جديد", health=int(time.time() * 1000))
    for _s in SEC:
        if (c.get("s_" + _s) is True or c.get("s_" + _s) == "true"):
            sec_stats_put(_s, sec_add.get(_s, 0))
    log("خلص، شاف %d وضاف %d" % (seen, total_new))
    if MODE == "auto" and old_on and total_new < CAP:
        return run_old(CAP - total_new)    # القديم بيكمل في نفس الدورة بالباقي من الحد (نفس take والـclaims: مفيش تكرار)
    return 0


if __name__ == "__main__":
    _rc = 0
    try:
        _rc = main()
    finally:
        _flush_batch()      # اللي اتجمع وماوصلش 20 بيتشحن آخر التشغيلة بدل ما يضيع
    sys.exit(_rc)
