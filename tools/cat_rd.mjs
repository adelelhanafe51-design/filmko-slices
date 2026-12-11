// tools/cat_rd.mjs - print what a title id maps to in the source: id, rd (source doc id), name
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
    return JSON.parse(Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]).toString('utf8'));
  } catch { return null; }
}
const r = await fetch(`${BASE}/cat/index.json?x=${Date.now()}`, { headers: { 'Cache-Control': 'no-cache' } });
const idx = await r.json();
for (const t of idx.titles || []) {
  const m = Object.assign({}, (t.d && t.d._c) ? open(t.id, t.d._c) : null || {}, t.d || {});
  const rd = m.rd || (t.d && t.d.rd) || '';
  console.log([t.id, rd, m.type || '', m.section || '', String(m.name || '').slice(0, 30)].join('\t'));
}
