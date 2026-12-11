// tools/cat_drop.mjs --ids id1,id2 [--dry] - يسقط أعمال من الكتالوج الاستاتيك ومن البذور في كوميت واحد،
// ويطبع قائمة الاسترجاع. مبيلمسش أي حاجة تانية: مش بيمسح فيديو، ومش بيغيّر الحراس.
// الاسترجاع: git revert <الكوميت> (بيرجّع البذور وقائمة الإسقاط مع بعض).
import fs from 'node:fs';

const argv = process.argv.slice(2);
const arg = (k) => { const i = argv.indexOf(k); return i >= 0 ? argv[i + 1] : ''; };
const ids = (arg('--ids') || '').split(/[,\s]+/).filter(Boolean);
const DRY = argv.includes('--dry');
const SITE = process.env.SITE || 'filmko-main';
if (!ids.length) { console.error('usage: cat_drop.mjs --ids akXXXXXXXXXX[,akYYYY...] [--dry]'); process.exit(2); }

const idx = await (async () => {
  for (const u of [`https://${SITE}.web.app/cat/index.json?x=${Date.now()}`, `https://${SITE}.web.app/cat/index.json`]) {
    try { const r = await fetch(u, { headers: { 'Cache-Control': 'no-cache' } }); if (r.ok) return await r.json(); } catch {}
  }
  return null;
})();
if (!idx || !Array.isArray(idx.titles)) { console.error('ABORT: the live catalog index is unreadable - nothing changed'); process.exit(1); }
const live = new Map(idx.titles.map((t) => [t.id, t]));
const missing = ids.filter((i) => !live.has(i));
if (missing.length) { console.error('ABORT: not in the live catalog: %s - nothing changed', missing.join(', ')); process.exit(1); }

const readJ = (f) => { try { const j = JSON.parse(fs.readFileSync(f, 'utf8')); return Array.isArray(j) ? j : []; } catch { return []; } };
const seedFiles = ['tools/cat_seed.json', 'tools/cat_seed_auto.json'];
const seedHits = [];
const seeds = seedFiles.map((f) => ({ f, list: readJ(f) }));
for (const s of seeds) for (const t of s.list) if (ids.includes(t.id)) seedHits.push(`${s.f}:${t.id}`);

const dropPath = 'tools/cat_remove.json';
let drop = { v: 1, ids: [], at: 0 };
try { drop = JSON.parse(fs.readFileSync(dropPath, 'utf8')); } catch {}
drop.ids = [...new Set([...(drop.ids || []), ...ids])];
drop.at = Date.now();

console.log('drop: %s', ids.join(', '));
console.log('  in the live catalog: %s', ids.map((i) => `${i} (${(live.get(i).d && (live.get(i).d.name || 'sealed name')) || 'no name'})`).join(', '));
console.log('  seed entries that will be removed: %s', seedHits.length ? seedHits.join(', ') : 'none');
console.log('  restore list: git revert <this commit> brings back %s', ids.join(', '));
if (DRY) { console.log('DRY: nothing written'); process.exit(0); }

fs.writeFileSync(dropPath, JSON.stringify(drop, null, 0) + '\n');
for (const s of seeds) {
  const kept = s.list.filter((t) => !ids.includes(t.id));
  if (kept.length !== s.list.length) fs.writeFileSync(s.f, JSON.stringify(kept, null, 0) + '\n');
}
// الكتالوج المنشور: نفس الفهرس الحقيقي بدون الأعمال المسقوطة (بيتنشر بخطوة catalog_deploy بعد كده)
fs.mkdirSync('work/cat', { recursive: true });
const out = { ...idx, titles: idx.titles.filter((t) => !ids.includes(t.id)) };
fs.writeFileSync('work/cat/index.json', JSON.stringify(out));
console.log('wrote %s (%d -> %d titles), seeds updated', 'work/cat/index.json', idx.titles.length, out.titles.length);
