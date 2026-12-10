// tools/cat_field_audit.mjs - يفتح الكتالوج الاستاتيك المنشور (index.json -> d._c) ويقول لكل حقل:
// موجود ولا ناقص، والعربي فيه عربي ولا لأ. مفيش أي كتابة ومفيش أي Firestore: قراءة بس.
// usage: SEAL_KEY=... node tools/cat_field_audit.mjs   -> state/cat_field_audit.json + ملخص على الشاشة
import fs from 'node:fs';
import { sealDec } from './fs.mjs';

const SITE = process.env.SITE || 'filmko-main';
const KEY = process.env.SEAL_KEY || '';
const AR = /[\u0600-\u06FF]/;
const LAT = /[A-Za-z]/;

async function liveIndex() {
  for (const u of [`https://${SITE}.web.app/cat/index.json?x=${Date.now()}`, `https://${SITE}.web.app/cat/index.json`]) {
    try {
      const r = await fetch(u, { headers: { 'Cache-Control': 'no-cache' } });
      if (r.ok) return await r.json();
    } catch { /* الشبكة وقعت: بنكمل */ }
  }
  return null;
}
const seed = (f) => { try { const j = JSON.parse(fs.readFileSync(f, 'utf8')); return Array.isArray(j) ? j : []; } catch { return []; } };
const seeds = new Map([...seed('tools/cat_seed.json'), ...seed('tools/cat_seed_auto.json')].filter((t) => t && t.id).map((t) => [t.id, t]));

const idx = await liveIndex();
if (!idx || !Array.isArray(idx.titles)) { console.log('no index.json'); process.exit(1); }
const ids = idx.titles.map((t) => t.id).filter(Boolean);
const keyUnion = new Map();
const rows = [];
let opened = 0, failed = 0;

for (const t of idx.titles) {
  const id = t.id;
  const d = t.d || {};
  let p = null;
  if (d._c && KEY) {
    try { p = sealDec(KEY, id, d._c); opened++; } catch { failed++; }
  }
  for (const k of Object.keys(p || {})) keyUnion.set(k, (keyUnion.get(k) || 0) + 1);
  const s = seeds.get(id) || {};
  const name = String((p && p.name) || s.name || '').trim();
  const story = String((p && p.story) || s.story || '').trim();
  const cast = Array.isArray(p && p.cast) ? p.cast.filter(Boolean) : (Array.isArray(s.cast) ? s.cast.filter(Boolean) : []);
  const castIds = Array.isArray(p && p.castIds) ? p.castIds.filter((x) => Number(x) > 0) : [];
  rows.push({
    id,
    opened: !!p,
    published: d.published !== false,
    type: (p && p.type) || s.type || '',
    section: (p && p.section) || s.section || '',
    name,
    name_ar: AR.test(name), name_lat: LAT.test(name), name_len: name.length,
    story_len: story.length, story_ar: AR.test(story), story_lat: LAT.test(story),
    cast: cast.length, cast_ids: castIds.length,
    genre: String((p && p.genre) || '').trim(), country: String((p && p.country) || '').trim(),
    language: String((p && p.language) || '').trim(), year: String((p && p.year) || s.year || '').trim(),
    poster: String((p && p.poster) || s.poster || '').trim(),
    tmdb: Number((p && p.tmdb) || 0),
    keys: Object.keys(p || {}),
  });
}

const n = rows.length;
const cnt = (f) => rows.filter(f).length;
const emptyStory = rows.filter((r) => r.story_len === 0);
const storyNotAr = rows.filter((r) => r.story_len > 0 && !r.story_ar);
const noCast = rows.filter((r) => r.cast === 0);
const noCastIds = rows.filter((r) => r.cast_ids === 0);
const arNameNoEn = rows.filter((r) => r.name_ar && !r.name_lat);
const noName = rows.filter((r) => !r.name);
const noPoster = rows.filter((r) => !r.poster.startsWith('https://'));
const out = {
  at: new Date().toISOString(), site: SITE, titles: n, opened, failed,
  key_union: [...keyUnion.entries()].sort((a, b) => b[1] - a[1]),
  counts: {
    story_empty: emptyStory.length, story_without_arabic: storyNotAr.length,
    cast_empty: noCast.length, cast_ids_empty: noCastIds.length,
    cast_under_3: rows.filter((r) => r.cast > 0 && r.cast < 3).length,
    name_empty: noName.length, name_arabic_only: arNameNoEn.length,
    name_latin: cnt((r) => r.name_lat), poster_missing: noPoster.length,
    genre_empty: rows.filter((r) => !r.genre).length, country_empty: rows.filter((r) => !r.country).length,
    language_empty: rows.filter((r) => !r.language).length, year_empty: rows.filter((r) => !r.year).length,
    tmdb_zero: rows.filter((r) => !r.tmdb).length,
  },
  offenders: {
    story_empty: emptyStory.map((r) => r.id),
    story_without_arabic: storyNotAr.map((r) => ({ id: r.id, name: r.name, len: r.story_len })),
    cast_empty: noCast.map((r) => r.id),
    cast_ids_empty: noCastIds.map((r) => r.id),
    name_arabic_only: arNameNoEn.map((r) => ({ id: r.id, name: r.name })),
    name_empty: noName.map((r) => r.id),
  },
  rows,
};
fs.mkdirSync('state', { recursive: true });
fs.writeFileSync('state/cat_field_audit.json', JSON.stringify(out, null, 1));
console.log('titles=%d opened=%d failed=%d', n, opened, failed);
console.log('keys in sealed docs:', out.key_union.map(([k, v]) => `${k}:${v}`).join(' '));
console.log('counts:', JSON.stringify(out.counts));
console.log('story without arabic:', JSON.stringify(out.offenders.story_without_arabic.slice(0, 12)));
console.log('cast empty:', JSON.stringify(out.offenders.cast_empty.slice(0, 12)));
console.log('name arabic only:', JSON.stringify(out.offenders.name_arabic_only.slice(0, 12)));
