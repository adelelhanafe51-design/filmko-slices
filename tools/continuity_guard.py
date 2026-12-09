#!/usr/bin/env python3
"""continuity_guard.py — حارس الاستمرارية: النشر ما يقفش أبدًا.

كل 10 دقايق (workflow continuity.yml):
  1) يعدّ tags الـ`v-` اللي اتعملت في آخر 30 و60 دقيقة على كل الحسابات (معدل العناصر/ساعة).
  2) لو مفيش ولا tag في 30 دقيقة، أو المعدل أقل من 10/ساعة:
     - يجمع التشخيص: كل حساب، عدد in_progress/queued/pending، وأقدم تشغيلة (اسمها وعمرها).
     - force-cancel للعنصر-واحد المعلّق (^fetch <id>$ وعمره >= 30 دقيقة)، مرتين كحد أقصى للتشغيلة.
     - يعيد الإرسال: akwam auto مرة واحدة (اللي بيبعت الدفعات) — البوابة بعدها بتمنع زحمة العنصر-واحد.
  3) يكتب status/continuity.json ويعمله commit+push عشان الـwake يقراه ويبلّغ.

بيقرا /tmp/accts.txt (من tools/accts.sh): سطر لكل حساب "owner/repo|token".
"""
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request

SINGLE = re.compile(r"^fetch (?!batch$)[0-9A-Za-z_-]+$")   # "batch" نفسها alphanumeric — بنستثنيها صريح عشان الدفعات ما تتلغيش
HUNG_MIN = int(os.environ.get("HUNG_MIN", "30"))
RATE_FLOOR = int(os.environ.get("RATE_FLOOR", "10"))
NOW = datetime.datetime.now(datetime.timezone.utc)
OUT = os.environ.get("OUT", "status/continuity.json")


def accts():
    rows = []
    try:
        for line in open("/tmp/accts.txt", encoding="utf-8"):
            line = line.strip()
            if "|" in line:
                repo, tok = line.split("|", 1)
                rows.append((repo, tok))
    except FileNotFoundError:
        repo, tok = os.environ.get("REPO", ""), os.environ.get("GH_TOKEN", "")
        if repo:
            rows.append((repo, tok))
    return rows


def gh(tok, method, path, data=None):
    r = urllib.request.Request("https://api.github.com/" + path, method=method,
                               data=json.dumps(data).encode() if data is not None else None,
                               headers={"Authorization": "Bearer " + tok,
                                        "Accept": "application/vnd.github+json",
                                        "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=45) as f:
            body = f.read()
            return f.status, (json.loads(body) if body else {})
    except urllib.error.HTTPError as e:
        return e.code, {}
    except Exception:
        return 0, {}


def age_min(ts):
    return int((NOW - datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))).total_seconds() / 60)


def main():
    rows = accts()
    v30 = v60 = 0
    per = {}
    tried = {}
    cancelled = []
    for repo, tok in rows:
        st, rel = gh(tok, "GET", "repos/%s/releases?per_page=100" % repo)
        for r in (rel if isinstance(rel, list) else (rel.get("releases") or [])):
            if not r["tag_name"].startswith("v-"):
                continue
            a = age_min(r["created_at"])
            if a <= 60:
                v60 += 1
            if a <= 30:
                v30 += 1
        info = {"in_progress": 0, "queued": 0, "pending": 0, "oldest": None}
        for status in ("in_progress", "queued", "pending"):
            _, d = gh(tok, "GET", "repos/%s/actions/runs?status=%s&per_page=100" % (repo, status))
            runs = d.get("workflow_runs") or []
            info[status] = len(runs)
            if status == "in_progress":
                for x in runs:
                    nm = x.get("name") or ""
                    a = age_min(x["created_at"])
                    if info["oldest"] is None or a > info["oldest"]["age"]:
                        info["oldest"] = {"run": x["id"], "name": nm, "age": a}
                    if SINGLE.match(nm) and a >= HUNG_MIN and tried.get(x["id"], 0) < 2:
                        tried[x["id"]] = tried.get(x["id"], 0) + 1
                        code, _ = gh(tok, "POST", "repos/%s/actions/runs/%d/force-cancel" % (repo, x["id"]))
                        if code not in (202, 204):
                            code, _ = gh(tok, "POST", "repos/%s/actions/runs/%d/cancel" % (repo, x["id"]))
                        cancelled.append({"repo": repo, "run": x["id"], "name": nm, "age": a, "code": code})
        per[repo] = info

    rate = v60  # items in the last hour = items/hour
    stalled = (v30 == 0) or (rate < RATE_FLOOR)
    # الطابور العميق هو اللي بيمنع: لو المعدل تحت السقف، بنقص العنصر-واحد الـqueued ونسيب 2 لكل حساب
    # عشان الدفعات والكتالوج يطلعوا قدامه. الدفعات ما تتلمسش، والعنصر بيرجع قابل للإرسال تاني.
    queued_cancelled = []
    if stalled:
        for repo, tok in rows:
            _, d = gh(tok, "GET", "repos/%s/actions/runs?status=queued&per_page=100" % repo)
            singles = [x for x in (d.get("workflow_runs") or []) if SINGLE.match(x.get("name") or "")]
            for x in singles[2:]:
                code, _ = gh(tok, "POST", "repos/%s/actions/runs/%d/cancel" % (repo, x["id"]))
                queued_cancelled.append({"repo": repo, "run": x["id"], "name": x.get("name"), "code": code})
        if queued_cancelled:
            print("queue trimmed: %d queued singles cancelled" % len(queued_cancelled))
    redispatch = False
    if stalled and rows:
        # إعادة الإرسال: akwam auto على الحساب الأقل زحمة (بيجمّع الدفعات بنفسه)
        repo, tok = min(rows, key=lambda rt: per.get(rt[0], {}).get("in_progress", 0) + per.get(rt[0], {}).get("queued", 0))
        code, _ = gh(tok, "POST", "repos/%s/actions/workflows/akwam.yml/dispatches" % repo,
                     {"ref": "main", "inputs": {"mode": "auto"}})
        redispatch = code in (202, 204)
        # النشر ما يقفش: لو واقف، نبعّت ext-watch كمان (اللي بيبعت publish_ext للعناصر المستنية)
        code2, _ = gh(tok, "POST", "repos/%s/actions/workflows/ext_watch.yml/dispatches" % repo, {"ref": "main"})
        redispatch = redispatch or code2 in (202, 204)

    report = {
        "at": NOW.isoformat(),
        "v30": v30,
        "v60": v60,
        "rate_per_hour": rate,
        "stalled": stalled,
        "floor": RATE_FLOOR,
        "hung_min": HUNG_MIN,
        "cancelled": cancelled,
        "queued_cancelled": queued_cancelled,
        "redispatch": redispatch,
        "accounts": per,
    }
    os.makedirs(os.path.dirname(OUT) or ".", exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    print("CONTINUITY v30=%d v60=%d rate=%d/h stalled=%s cancelled=%d redispatch=%s"
          % (v30, v60, rate, stalled, len(cancelled), redispatch))
    for repo, info in per.items():
        o = info["oldest"]
        print("  %s in_progress=%d queued=%d pending=%d oldest=%s"
              % (repo, info["in_progress"], info["queued"], info["pending"],
                 ("%s (%d min)" % (o["name"], o["age"])) if o else "-"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
