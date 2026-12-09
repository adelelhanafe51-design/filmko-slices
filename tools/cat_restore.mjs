// يرجّع أي عنوان اتشال من الفهرس بالغلط: بيبني مدخل الفهرس من جديد من بذور الميتاداتا (cat_seed/cat_seed_auto/cat_meta_tmdb)
// + ملف المفاتيح/المرايا اللايف /cat/k/<id>.json. بيضيف بس - مابيلمسش أي مدخل موجود.
// السبب: catalog_add بيقرا الفهرس اللايف ويضيف عليه بس، فأي عنوان يتشال من اللايف مابيرجعش لوحده.
import fs from 'node:fs';
import { sealEnc, sealDec } from './fs.mjs';

const KEY = process.env.SEAL_KEY;
const SITE = process.env.SITE || 'filmko-main';
const BASE = `https://${SITE}.web.app/cat/`;
const p = 'work/cat/index.json';
const idsFile = 'tools/cat_restore_ids.json';
if (!fs.existsSync(idsFile) || !fs.existsSync(p)) { console.log('restore: nothing to do'); process.exit(0); }
if (!KEY) { console.error('restore: SEAL_KEY missing'); process.exit(1); }
const idx = JSON.parse(fs.readFileSync(p, 'utf8'));
const have = new Set((idx.titles || []).map((t) => t.id));
const ids = JSON.parse(fs.readFileSync(idsFile, 'utf8')).filter((x) => !have.has(x));
const seedFile = (f) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return []; } };
const seed = Object.fromEntries([...seedFile('tools/cat_seed.json'), ...seedFile('tools/cat_seed_auto.json'), ...Object.values(seedFile('tools/cat_meta_tmdb.json'))].map((t) => [t.id, t]));
const get = async (n) => { try { const r = await fetch(BASE + n + '?x=' + Date.now(), { headers: { 'Cache-Control': 'no-cache' } }); if (r.ok) return await r.json(); } catch {} return null; };

const added = [];
for (const tid of ids) {
  const s = seed[tid];
  if (!s) { console.log('restore: no seed for', tid, '- skipped'); continue; }
  const k = await get(`k/${tid}.json`);
  const vm = (k && k.vm) || {};
  const { id, episodes, published, main, ...rest } = s;
  for (const key of Object.keys(rest)) if (/^(play|dl)\d+$/.test(key)) delete rest[key];
  const d = { _c: sealEnc(KEY, tid, rest), createdAt: s.createdAt || Date.now(), poster: s.poster || '', published: true };
  const qs = [];
  for (const [key, v] of Object.entries(vm)) {
    const m = /[-_](\d{3,4})$/.exec(key);
    if (!m) continue;
    const q = m[1];
    qs.push(q);
    if (!d[`play${q}`]) d[`play${q}`] = `flk://${tid}/${key.replace('_', '-')}.flk`;
    const http = (Array.isArray(v) ? v : [v]).find((u) => typeof u === 'string' && /^https?:\/\//i.test(u));
    if (http && !d[`dl${q}`]) d[`dl${q}`] = http;
  }
  if (qs.length) d.quality = Math.max(...qs.map(Number)) + 'p';
  try { sealDec(KEY, tid, d._c); } catch { console.log('restore: seal check failed for', tid, '- skipped'); continue; }
  idx.titles.push({ id: tid, d });
  added.push(tid);
}
if (!added.length) { console.log('restore: nothing added'); process.exit(0); }
const prodKey = (t) => { try { const c = sealDec(KEY, t.id, t.d._c); const rd = String(c.rd || c.releaseDate || c.release_date || c.date || ''); const y = Number(c.year) || 0; return [rd.slice(0, 10) || (y ? y + '-00-00' : ''), y]; } catch { return ['', 0]; } };
const pk = new Map(idx.titles.map((t) => [t.id, prodKey(t)]));
idx.titles.sort((x, y) => { const a = pk.get(x.id), b = pk.get(y.id); return (b[0] > a[0] ? 1 : b[0] < a[0] ? -1 : 0) || (y.d.createdAt || 0) - (x.d.createdAt || 0); });
idx.at = Date.now();
idx.slides = [...idx.titles].sort((x, y) => (y.d.createdAt || 0) - (x.d.createdAt || 0)).slice(0, 12).map((t) => t.id);
fs.writeFileSync(p, JSON.stringify(idx));
console.log(`restore: added=${added.length} total=${idx.titles.length} [${added.slice(0, 20)}]`);
