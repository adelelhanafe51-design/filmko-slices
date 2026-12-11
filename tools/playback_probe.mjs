// tools/playback_probe.mjs - prove the playback path really serves byte ranges.
// For each published file it asks the Worker /s for the first 1 KB with Range and prints
// the raw status + headers, so "does it support 206 / seeking" is answered with evidence, not a guess.
// Env: SEAL_KEY (decrypt the sealed catalog), FIREBASE_SA (only for the Firestore fallback), WORKER, WEB_KEY, IDS, REFS.
import crypto from 'node:crypto';

const BASE = process.env.SITE_URL || 'https://filmko-main.web.app';
const W = process.env.WORKER || 'https://filmko-cron.maser0000000.workers.dev';
const K = process.env.WEB_KEY || 'AIzaSyDlEh6-H-kMIFcMGPmw-KTml1LMVAy1-FU';
const KEY = Buffer.from(process.env.SEAL_KEY || '', 'base64');

function open(id, c) {
  try {
    const p = String(c || '').split('.');
    if (p.length < 3 || p[0] !== '1') return null;
    const raw = Buffer.from(p[2].replace(/-/g, '+').replace(/_/g, '/'), 'base64');
    const iv = raw.subarray(0, 12), ct = raw.subarray(12);
    const d = crypto.createDecipheriv('aes-256-gcm', KEY, iv);
    d.setAAD(Buffer.from(id, 'utf8'));
    d.setAuthTag(ct.subarray(ct.length - 16));
    return JSON.parse(Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]).toString('utf8'));
  } catch { return null; }
}

function refsIn(obj, out) {
  const s = typeof obj === 'string' ? obj : JSON.stringify(obj || '');
  for (const m of s.matchAll(/tg:\/\/[A-Za-z0-9_\-]+\/[A-Za-z0-9_:.\-]+/g)) out.add(m[0]);
  return out;
}

async function getJson(u) {
  try { const r = await fetch(u, { headers: { 'cache-control': 'no-cache' } }); if (!r.ok) return null; return await r.json(); } catch { return null; }
}

// an anonymous Firebase ID token is enough: the Worker only checks that the token is a real one for this project
async function idToken() {
  try {
    const r = await fetch('https://identitytoolkit.googleapis.com/v1/accounts:signUp?key=' + K, {
      method: 'POST', headers: { 'content-type': 'application/json' }, body: '{"returnSecureToken":true}',
    });
    const j = await r.json();
    if (!j.idToken) console.log('id token: FAILED', JSON.stringify(j).slice(0, 200));
    return j.idToken || '';
  } catch (e) { console.log('id token: error', String(e).slice(0, 120)); return ''; }
}


// Firestore vmirrors holds the tg:// refs of published media (the same docs warm_heads reads).
async function refsFromFirestore(ids) {
  const out = new Set();
  try {
    const { fsToken } = await import('./fs.mjs');
    const { token, project } = await fsToken(process.env.FIREBASE_SA);
    const H = { Authorization: 'Bearer ' + token };
    const base = `https://firestore.googleapis.com/v1/projects/${project}/databases/(default)/documents/vmirrors`;
    let docs = [];
    if (ids.length) {
      for (const id of ids) {
        const r = await fetch(`${base}/${id}`, { headers: H });
        if (r.ok) docs.push(await r.json());
      }
    } else {
      let pt = '';
      do {
        const r = await (await fetch(`${base}?pageSize=300${pt ? '&pageToken=' + pt : ''}`, { headers: H })).json();
        docs.push(...(r.documents || [])); pt = r.nextPageToken || '';
      } while (pt);
    }
    for (const d of docs) for (const v of Object.values(d.fields || {}))
      for (const x of (v.arrayValue?.values || [])) refsIn(x.stringValue || '', out);
  } catch (e) { console.log('vmirrors read failed:', String(e).slice(0, 140)); }
  return out;
}

const t = await idToken();
console.log('worker:', W, '| id token:', t ? 'ok' : 'missing');

const refs = new Set();
for (const line of String(process.env.REFS || '').split('\n')) {
  const v = line.trim();
  if (v.startsWith('tg://')) refs.add(v);
}

let ids = String(process.env.IDS || '').split(/\s+/).filter(Boolean);
if (!ids.length && !refs.size) {
  const idx = await getJson(`${BASE}/cat/index.json?x=${Date.now()}`);
  ids = (idx && idx.titles ? idx.titles : []).map((x) => x.id).slice(0, 40);
  console.log('no ids given: probing the first', ids.length, 'titles');
}

for (const id of ids) {
  for (const kind of ['k', 'e']) {
    const d = await getJson(`${BASE}/cat/${kind}/${id}.json?x=${Date.now()}`);
    if (!d) continue;
    const walk = (o) => {
      if (!o || typeof o !== 'object') return;
      for (const [k, v] of Object.entries(o)) {
        if (k === '_c' && typeof v === 'string') { const dec = open(id, v); if (dec) refsIn(dec, refs); }
        else if (v && typeof v === 'object') walk(v);
      }
    };
    walk(d);
  }
}

if (!refs.size) {
  const fs = await refsFromFirestore(ids);
  for (const r of fs) refs.add(r);
  console.log('vmirrors refs added:', fs.size);
}
console.log('tg refs found:', refs.size);
if (!refs.size) {
  console.log('NO_REFS: the sealed catalog carries no tg:// ref for these ids (media may be on a mirror only)');
  process.exit(0);
}

let n206 = 0, n200 = 0, nBad = 0, i = 0;
for (const ref of refs) {
  i++;
  if (i > 24) { console.log('... stopping at 24 refs'); break; }
  const u = `${W}/s?ref=${encodeURIComponent(ref)}&t=${encodeURIComponent(t)}`;
  try {
    const r = await fetch(u, { headers: { range: 'bytes=0-1023', 'user-agent': 'Mozilla/5.0' } });
    const buf = Buffer.from(await r.arrayBuffer());
    const cr = r.headers.get('content-range') || '';
    const ar = r.headers.get('accept-ranges') || '';
    const ct = r.headers.get('content-type') || '';
    const cl = r.headers.get('content-length') || '';
    if (r.status === 206) n206++; else if (r.status === 200) n200++; else nBad++;
    console.log(`[${r.status}] range=${cr || '-'} accept-ranges=${ar || '-'} type=${ct || '-'} len=${cl || buf.length} ref=${ref.slice(0, 48)}`);
    if (r.status !== 206) {
      const body = buf.subarray(0, 160).toString('utf8').replace(/\s+/g, ' ');
      if (body) console.log('     body:', body);
    }
  } catch (e) {
    nBad++;
    console.log('[ERR]', String(e).slice(0, 120), ref.slice(0, 48));
  }
}
console.log(`SUMMARY 206=${n206} 200=${n200} bad=${nBad} of ${Math.min(refs.size, 24)} files`);
