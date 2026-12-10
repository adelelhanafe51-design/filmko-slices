#!/usr/bin/env python3
"""hf_mirror: copy /cat files to the HuggingFace dataset and put the HF url first.

Why: github accounts get suspended for hosting video (ahmedsalahes-byte was), and the
whole catalog then 404s. HF is free, public and stable, so HF becomes the primary url
and github stays as the second mirror.

usage: HF_TOKEN=... python3 tools/hf_mirror.py [id ...]     (no args -> tools/hf_queue.txt)

For every quality of the id that has a working http url it downloads the file, uploads it
to the dataset as <name>.flk, then writes the HF url FIRST in tools/k_mirror_fix.json.
"""
import json, os, sys, urllib.request, shutil

REPO = 'maser0000000/filmko-storage'
BASE = 'https://filmko-main.web.app'
HFURL = 'https://huggingface.co/datasets/%s/resolve/main/%%s' % REPO
HERE = os.path.dirname(os.path.abspath(__file__))
FIX = os.path.join(HERE, 'k_mirror_fix.json')


def get(url, timeout=60):
    req = urllib.request.Request(url, headers={'User-Agent': 'curl/8'})
    return urllib.request.urlopen(req, timeout=timeout)


CAP = int(float(os.environ.get('HF_CAP_GB', '250')) * (1024 ** 3))


def hf_used():
    d = jget('https://huggingface.co/api/datasets/%s?full=true' % REPO)
    try:
        return int(d.get('usedStorage') or 0)
    except Exception:
        return 0


def jget(url):
    try:
        return json.loads(get(url, 40).read())
    except Exception:
        return None


def main():
    tok = os.environ.get('HF_TOKEN', '')
    if not tok:
        print('hf_mirror: no HF_TOKEN secret - nothing done')
        return 0
    ids = sys.argv[1:]
    if not ids:
        q = os.path.join(HERE, 'hf_queue.txt')
        if os.path.exists(q):
            ids = [l.strip() for l in open(q) if l.strip() and not l.startswith('#')]
    if not ids:
        print('hf_mirror: empty queue')
        return 0
    from huggingface_hub import HfApi
    api = HfApi(token=tok)
    try:
        me = api.whoami()
        print('hf_mirror: token ok for', me.get('name'))
    except Exception as e:
        print('HF AUTH FAILED:', str(e)[:200])
        return 0
    used = hf_used()
    print('hf_mirror: dataset uses %.1f GB of the %.0f GB cap' % (used / (1024.0 ** 3), CAP / (1024.0 ** 3)))
    if used >= CAP:
        print('HF CAP REACHED - nothing uploaded, tell the owner before adding more')
        return 0
    fix = json.load(open(FIX, encoding='utf-8')) if os.path.exists(FIX) else {}
    done = 0
    for tid in ids:
        m = jget('%s/cat/m/%s.json' % (BASE, tid))
        if not m or 'vm' not in m:
            print(tid, 'no /cat/m vm'); continue
        quals = {}
        for name, urls in m['vm'].items():
            if not name.startswith(tid):
                continue
            q = name.replace(tid, '').lstrip('-_')
            if not q or not q.isdigit():
                continue
            urls = urls if isinstance(urls, list) else [urls]
            http = [u for u in urls if isinstance(u, str) and u.startswith('http')]
            if not http:
                continue
            have = any('huggingface.co' in u for u in urls)
            if have:
                quals[q] = None            # already on HF, just keep it first
                continue
            quals[q] = http[0]
        # HF space is finite: by default mirror ONE quality per title (720, else 480/1080/360/240/144).
        # HF_QUALS='480,720' mirrors more; HF_QUALS=all mirrors everything.
        want = os.environ.get('HF_QUALS', '720,480,1080,360,240,144')
        if want.strip() != 'all' and quals:
            order = [q.strip() for q in want.split(',') if q.strip()]
            pick = next((q for q in order if q in quals), None)
            if pick:
                quals = {pick: quals[pick]}
        for q, src in quals.items():
            name = '%s-%s.flk' % (tid, q)
            hf = HFURL % name
            if src:
                try:
                    with get(src, 120) as r, open('/tmp/' + name, 'wb') as f:
                        shutil.copyfileobj(r, f, 1024 * 1024)
                    size = os.path.getsize('/tmp/' + name)
                    if size < 4096:
                        print(tid, q, 'download too small', size); continue
                    api.upload_file(path_or_fileobj='/tmp/' + name, path_in_repo=name,
                                    repo_id=REPO, repo_type='dataset')
                    os.remove('/tmp/' + name)
                    print(tid, q, 'uploaded', size)
                except Exception as e:
                    print(tid, q, 'UPLOAD FAILED', str(e)[:160]); continue
            e = fix.get(tid) or {}
            for k in ('%s-%s' % (tid, q), '%s_%s' % (tid, q)):
                old = [u for u in (e.get(k) or []) if isinstance(u, str) and 'huggingface.co' not in u]
                e[k] = [hf] + old
            fix[tid] = e
            done += 1
        used = hf_used()
        if used >= CAP:
            print('HF CAP REACHED after %s (%.1f GB) - stopping, tell the owner' % (tid, used / (1024.0 ** 3)))
            break
    json.dump(fix, open(FIX, 'w', encoding='utf-8'), ensure_ascii=False)
    print('hf_mirror: qualities on HF now first:', done, 'titles in map:', len(fix))
    return 0


if __name__ == '__main__':
    sys.exit(main())
