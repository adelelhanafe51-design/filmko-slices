// tools/cat_qn.mjs - يبني work/cat/qn.json: خريطة الرقم القصير (qn) -> {id,name,poster} اللي الصفحة بتقراها
// للرابط المختصر /w/<n> و /<n>.jpg. مفيش أي قراءة من Firestore: بيقرا الكتالوج الاستاتيك اللي منشور أصلًا
// (work/cat/index.json لو موجود، وإلا /cat/index.json الحقيقي) + بذور المستودع، وبيفك الـ_c بـ SEAL_KEY لو موجود.
import fs from 'node:fs';
import { sealDec } from './fs.mjs';

const SITE = process.env.SITE || 'filmko-main';
const KEY = process.env.SEAL_KEY || '';
const OUT = 'work/cat/qn.json';

async function liveIndex() {
  for (const u of [`https://${SITE}.web.app/cat/index.json?x=${Date.now()}`, `https://${SITE}.web.app/cat/index.json`]) {
    try {
      const r = await fetch(u, { headers: { 'Cache-Control': 'no-cache' } });
      if (r.ok) return await r.json();
    } catch { /* النت واقع أو الملف مش موجود: بنكمل */ }
  }
  return null;
}
const local = () => { try { return JSON.parse(fs.readFileSync('work/cat/index.json', 'utf8')); } catch { return null; } };
const merge = (a, b) => {
  const m = new Map();
  for (const t of [...((b && b.titles) || []), ...((a && a.titles) || [])]) if (t && t.id) m.set(t.id, t);
  return [...m.values()];
};
const seed = (f) => { try { const j = JSON.parse(fs.readFileSync(f, 'utf8')); return Array.isArray(j) ? j : []; } catch { return []; } };
const seeds = new Map([...seed('tools/cat_seed.json'), ...seed('tools/cat_seed_auto.json')].filter((t) => t && t.id).map((t) => [t.id, t]));

const lc = local();
const lv = await liveIndex();
const titles = merge(lc, lv);
const qn = {};
let sealed_ok = 0, sealed_fail = 0, from_seed = 0, no_key = 0;
for (const t of titles) {
  const d = (t && t.d) || {};
  let inner = {};
  if (d._c && KEY) {
    try { inner = sealDec(KEY, t.id, d._c) || {}; sealed_ok++; } catch { sealed_fail++; }
  } else if (d._c && !KEY) no_key++;
  const s = seeds.get(t.id) || {};
  const n = Number(d.qn || inner.qn || s.qn || 0);
  if (!n || n < 1) continue;
  if (d.published === false || inner.published === false) continue;
  if (qn[n]) continue; // أول عمل بالرقم ده بيكسب (زي الكتالوج نفسه)
  const rec = {
    id: t.id,
    name: String(d.name || inner.name || s.name || '').trim(),
    poster: String(d.poster || inner.poster || s.poster || '').trim(),
  };
  if (!rec.name && s.name) { rec.name = String(s.name).trim(); from_seed++; }
  if (rec.published === false) continue;
  qn[n] = rec;
}
const fresh = qn;
// قاعدة الخريطة: كل رقم موجود في المنشور الحالي أو في tools/cat_qn_base.json يفضل زي ما هو.
// الأرقام هي لينكات /w/<n> شغالة في الإيدين، فضياعها مش تفصيلة تجميلية.
const baseQn = (() => { try { return JSON.parse(fs.readFileSync('tools/cat_qn_base.json', 'utf8')).qn || {}; } catch { return {}; } })();
const liveQn = await (async () => {
  try {
    const r = await fetch(`https://${SITE}.web.app/cat/qn.json?x=${Date.now()}`, { headers: { 'Cache-Control': 'no-cache' } });
    if (r.ok) { const j = await r.json(); return (j && j.qn) || {}; } 
  } catch { /* المنشور مش مقروء: بنكمل بالقاعدة */ }
  return {};
})();
const merged = { ...baseQn, ...liveQn };
let added = 0;
for (const [n, rec] of Object.entries(fresh)) if (!merged[n]) { merged[n] = rec; added++; }

// عمل لسه من غير رقم: بياخد رقمًا ثابتًا مشتق من الـid بتاعه. مفيش Firestore ومفيش عدّاد، والتطبيق
// بيحسب نفس الرقم بنفس الدالة، فالرابط المختصر /<n>.jpg بيفضل يفتح على نفس العمل من غير أي قراءة.
function codeOf(id) {
  let h = 0x811c9dc5 >>> 0;
  for (let i = 0; i < String(id).length; i++) { h ^= String(id).charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
  return 100000 + (h % 900000);
}
const taken = new Set(Object.keys(merged).map(Number));
const idToNum = new Map(Object.entries(merged).map(([n, r]) => [String((r && r.id) || ''), Number(n)]));
let derived = 0;
for (const t of [...titles].sort((a, b) => String((a && a.id) || '').localeCompare(String((b && b.id) || '')))) {
  const id = t && t.id;
  if (!id || idToNum.has(id)) continue;
  const d = (t && t.d) || {};
  let inner = {};
  if (d._c && KEY) { try { inner = sealDec(KEY, id, d._c) || {}; } catch { inner = {}; } }
  const s = seeds.get(id) || {};
  if (d.published === false || inner.published === false) continue;
  let n = codeOf(id);
  let guard = 0;
  while (taken.has(n) && merged[n] && String(merged[n].id) !== String(id) && guard++ < 900000) n = 100000 + ((n - 100000 + 1) % 900000);
  if (taken.has(n)) continue;
  merged[n] = { id: id, name: String(d.name || inner.name || s.name || '').trim(), poster: String(d.poster || inner.poster || s.poster || '').trim() };
  taken.add(n); idToNum.set(id, n); derived++;
}
const count = Object.keys(merged).length;
const floor = Math.max(Object.keys(baseQn).length, Object.keys(liveQn).length);
if (!count) {
  // ممنوع نكتب فوق خريطة منشورة بخريطة فاضية
  console.log('qn map: 0 numbers known (sealed ok=%d fail=%d seed=%d no_key=%d) - nothing written', sealed_ok, sealed_fail, from_seed, no_key);
  process.exit(0);
}
if (count < floor) {
  console.log('qn map: merged %d < published/base %d - refusing to shrink the map', count, floor);
  process.exit(0);
}
console.log('qn map: base=%d live=%d fresh=%d added=%d derived=%d total=%d', Object.keys(baseQn).length, Object.keys(liveQn).length, Object.keys(fresh).length, added, derived, count);
fs.mkdirSync('work/cat', { recursive: true });
fs.writeFileSync(OUT, JSON.stringify({ v: 1, at: Date.now(), site: SITE, qn: merged }));
console.log('wrote %s: %d numbers (titles=%d sealed ok=%d fail=%d seed-name=%d no_key=%d)', OUT, count, titles.length, sealed_ok, sealed_fail, from_seed, no_key);
// ملف صغير لكل رقم: /cat/qn/<n>.json — الرابط المختصر /w/<n> بيقراه بدل ما ينزّل الخريطة الكبيرة،
// فالحل بيشتغل حتى لو نسخة الخريطة الكبيرة لسه قديمة في كاش المتصفح.
const qdir = 'work/cat/qn';
fs.mkdirSync(qdir, { recursive: true });
let perFile = 0;
for (const [n, rec] of Object.entries(merged)) {
  fs.writeFileSync(`${qdir}/${n}.json`, JSON.stringify({ v: 1, n: Number(n), id: rec.id, name: rec.name || '', poster: rec.poster || '' }));
  perFile++;
}
console.log('wrote %s/<n>.json: %d per-number files', qdir, perFile);

// نسخة تانية من نفس الأرقام في فايرستور (titles/<id>.qn): best-effort، ومش بتوقف النشر لو فشلت
try { const { syncQn } = await import('./qn_fs_sync.mjs'); await syncQn(OUT); } catch (e) { console.log('qn->firestore: skipped (%s)', (e && e.message) || e); }
