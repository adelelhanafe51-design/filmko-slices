// tools/cat_unseal.mjs - read-only: what is inside the sealed _c of the PUBLIC static catalog files.
// No Firestore: reads /cat/index.json and /cat/e/<id>.json, unseals with SEAL_KEY, prints field names only.
import crypto from 'node:crypto';
const BASE = process.env.SITE_URL || 'https://filmko-main.web.app';
const KEY = Buffer.from(process.env.SEAL_KEY || '', 'base64');
function open(id, c) {
  try {
    const p = String(c).split('.');
    if (p.length < 3 || p[0] !== '1') return null;
    const raw = Buffer.from(p[2].replace(/-/g, '+').replace(/_/g, '/'), 'base64');
    const iv = raw.subarray(0, 12), ct = raw.subarray(12);
    const d = crypto.createDecipheriv('aes-256-gcm', KEY, iv);
    d.setAAD(Buffer.from(id, 'utf8'));
    d.setAuthTag(ct.subarray(ct.length - 16));
    return JSON.parse(Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]).toString('utf8'));
  } catch (e) { return { __error: String(e.message || e) }; }
}
const idx = await (await fetch(`${BASE}/cat/index.json?x=${Date.now()}`)).json();
const titles = idx.titles || [];
let shown = 0, withLink = 0;
for (const t of titles) {
  if (shown >= 4) break;
  const inner = (t.d && t.d._c) ? open(t.id, t.d._c) : null;
  if (!inner) continue;
  shown++;
  console.log('title ' + t.id + ' _c fields: ' + Object.keys(inner).sort().join(', '));
  const urlish = Object.entries(inner).filter(([k, v]) => typeof v === 'string' && /^https?:\/\//.test(v));
  for (const [k, v] of urlish) console.log('   title link field: ' + k + ' -> ' + v.slice(0, 70));
  if (urlish.length) withLink++;
  // one episode file per title
  const ef = await (await fetch(`${BASE}/cat/e/${t.id}.json?x=${Date.now()}`)).json().catch(() => null);
  const ep = ef && (ef.eps || [])[0];
  if (ep && ep.d && ep.d._c) {
    const ei = open(ep.id, ep.d._c);
    console.log('   episode ' + ep.id + ' _c fields: ' + (ei ? Object.keys(ei).sort().join(', ') : 'FAILED'));
    if (ei) {
      const el = Object.entries(ei).filter(([k, v]) => typeof v === 'string' && /^https?:\/\//.test(v));
      for (const [k, v] of el) console.log('   episode link field: ' + k + ' -> ' + v.slice(0, 70));
      if (el.length) withLink++;
    }
  }
}
console.log('titles with a link inside _c: ' + withLink + ' of ' + shown);
