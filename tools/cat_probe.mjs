// tools/cat_probe.mjs - read-only: prints name/type/section/year for specific ids from the live static catalog.
// No Firestore. Ids come from PROBE_IDS (comma separated). Names are public catalog values.
import crypto from 'node:crypto';
const BASE = process.env.SITE_URL || 'https://filmko-main.web.app';
const KEY = Buffer.from(process.env.SEAL_KEY || '', 'base64');
const IDS = (process.env.PROBE_IDS || '').split(',').map((s) => s.trim()).filter(Boolean);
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
  } catch { return null; }
}
const idx = await (await fetch(`${BASE}/cat/index.json?x=${Date.now()}`)).json();
const byId = new Map((idx.titles || []).map((t) => [t.id, t]));
for (const id of IDS) {
  const t = byId.get(id);
  if (!t) { console.log(id + ': NOT IN INDEX'); continue; }
  const inner = (t.d && t.d._c) ? open(id, t.d._c) : null;
  const m = Object.assign({}, inner || {}, t.d || {});
  console.log(id + ': type=' + JSON.stringify(m.type ?? null) + ' section=' + JSON.stringify(m.section ?? null) +
    ' name=' + JSON.stringify(m.name ?? null) + ' year=' + JSON.stringify(m.year ?? null) +
    ' seasons=' + JSON.stringify(m.seasons ?? null) + ' poster=' + (m.poster ? 'yes' : 'no') +
    ' quality=' + JSON.stringify(m.quality ?? null));
}
