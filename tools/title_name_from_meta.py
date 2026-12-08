#!/usr/bin/env python3
"""tools/title_name_from_meta.py <title_id>
يطبع اسم العمل الحقيقي من ميتاداتا المصدر: الـid = "ak" + sha1(norm(title)|year|kind)[:10].
الخرج سطر واحد مفصول بـtab: name <TAB> year <TAB> kind <TAB> section
مفيش شبكة ومفيش مصدر خارجي: بيقرا tools/items_meta_dls.tsv بس. لو مش لاقيه يطبع سطر فاضي.
"""
import csv
import hashlib
import os
import re
import sys
import unicodedata

SEASON = re.compile(
    r"\s*(?:[-\u2013\u2014:|]\s*)?(?:الموسم\s+(?:الاول|الأول|الثاني|الثالث|الرابع|الخامس|السادس|السابع|الثامن|التاسع|العاشر|\d+)|season\s*\d+)\s*$",
    re.I,
)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = re.sub(r"[\u064B-\u0652\u0640]", "", s).lower()
    s = re.sub(r"[^0-9a-z\u0621-\u064A]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def cat_key(title, year, kind):
    t = SEASON.sub("", title).strip() if kind == "series" else title
    return hashlib.sha1(("%s|%s|%s" % (norm(t), year or "", kind)).encode()).hexdigest()[:20]


def main():
    if len(sys.argv) < 2:
        return 0
    want = sys.argv[1]
    base = os.path.dirname(os.path.abspath(__file__))
    path = os.path.join(base, "items_meta_dls.tsv")
    if not os.path.exists(path):
        return 0
    for row in csv.DictReader(open(path, encoding="utf-8"), delimiter="\t"):
        iid = "ak" + cat_key(row.get("title", ""), row.get("year", ""), row.get("kind", ""))[:10]
        if iid == want:
            print("\t".join([(row.get("title") or "").strip(), (row.get("year") or "").strip(),
                             (row.get("kind") or "").strip(), (row.get("section") or "").strip()]))
            return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
