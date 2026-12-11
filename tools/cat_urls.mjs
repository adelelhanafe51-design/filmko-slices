// tools/cat_urls.mjs - what the catalog can supply for the queue.
// Decrypts /cat/index.json with SEAL_KEY and prints, for the first few titles, the field names it found,
// then one "id<TAB>url" line per title that carries a usable source url. Nothing secret is printed.
import crypto from 'node:crypto';
const BASE = process.env.SITE_URL || 'https://filmko-main.web.app';
const KEY = Buffer.from(process.env.SEAL_KEY || '', 'base64');
function open(id, c) {
  try {
    const p = c.split('.');
    if (p.length < 3 || p[0] !== '1') return null;
    const raw = Buffer.from(p[2].replace(/-/g, '+').replace(/_/g, '/'), 'base64');
    const iv = raw.subarray(0, 12), ct = raw.subarray(12);
    const d = crypto.createDecipheriv('aes-256-gcm', KEY, iv);
    d.setAAD(Buffer.from(id, 'utf8'));
    d.setAuthTag(ct.subarray(ct.length - 16));
    const out = Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]);
    return JSON.parse(out.toString('utf8'));
  } catch { return null; }
}
const r = await fetch(`${BASE}/cat/index.json?x=${Date.now()}`, { headers: { 'Cache-Control': 'no-cache' } });
const idx = await r.json();
const titles = idx.titles || [];
let ok = 0, withUrl = 0, shown = 0;
const keys = new Set();
for (const t of titles) {
  const inner = (t.d && t.d._c) ? open(t.id, t.d._c) : null;
  if (inner) ok++;
  const m = Object.assign({}, inner || {}, t.d || {});
  Object.keys(m).forEach((k) => keys.add(k));
  if (shown < 2) {
    console.log('fields[' + t.id + ']: ' + Object.keys(m).sort().join(', '));
    shown++;
  }
  let cand = '';
  for (const [k, v] of Object.entries(m)) {
    if (k === 'poster' || k === 'story' || k === '_c') continue;
    if (typeof v === 'string' && /^https?:\/\//.test(v)) {
      if (/\/(download|movie|series|episode)\//.test(v) || k === 'src') { cand = v; break; }
      if (!cand) cand = v;
    }
  }
  if (shown <= 2) console.log('sample[' + t.id + '] src=' + String(m.src || '').slice(0, 60) + ' dl720=' + String(m.dl720 || '').slice(0, 60));
  if (typeof cand === 'string' && cand.startsWith('http')) {
    console.log(t.id + '\t' + cand);
    withUrl++;
  } else {
    const nm = String(m.name || m.title || m.ar || '').replace(/\s+/g, ' ').trim();
    const sr = String(m.src || m.page || m.url || '');
    console.log(t.id + '\tSRC\t' + nm + '\t' + sr + '\t' + String(m.nameEn || '') + '\t' + String(m.originalName || '') + '\t' + String(m.published || m.createdAt || '') + '\t' + String(m.section || ''));
  }
  if (Array.isArray(m.episodes)) {
    for (const e of m.episodes) {
      const eu = e && (e.url || e.src || e.page || e.link || '');
      if (typeof eu === 'string' && eu.startsWith('http')) { console.log(t.id + 's' + String(e.s || e.season || 1).padStart(2, '0') + 'e' + String(e.e || e.ep || e.n || 1).padStart(3, '0') + '\t' + eu); withUrl++; }
    }
  }
}
console.log('titles: ' + titles.length + ', decrypted: ' + ok + ', with a url field: ' + withUrl);
console.log('all field names: ' + [...keys].sort().join(', '));
