#!/usr/bin/env python3
"""يستخرج جسم خطوة "download and publish" من fetch.yml ويكتبه /tmp/one.sh.
مصدر واحد للكود: أي إصلاح في fetch.yml يمشي على الـbatch تلقائي، مفيش نسخة تانية."""
import sys, re
src = ".github/workflows/fetch.yml"
out = sys.argv[1] if len(sys.argv) > 1 else "/tmp/one.sh"
lines = open(src, encoding="utf-8").read().splitlines()
start = None
for i, l in enumerate(lines):
    if l.strip() == "- name: download and publish":
        j = i
        while j < len(lines) and lines[j].strip() != "run: |":
            j += 1
        start = j + 1
        break
if start is None:
    sys.exit("batch_body: step not found")
body = []
for l in lines[start:]:
    if re.match(r"^      - name:", l):
        break
    body.append(l[10:] if l.startswith(" " * 10) else l)
open(out, "w", encoding="utf-8").write("\n".join(body) + "\n")
print("batch_body: wrote", out, len(body), "lines")
