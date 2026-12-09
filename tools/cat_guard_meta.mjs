// tools/cat_guard_meta.mjs - حارس الميتاداتا في دورة الكتالوج.
// بيمنع أي عنوان يدخل أو يفضل في الفهرس بـ:
//   - سنة إنتاج أكبر من السنة الحالية، أو أصغر من 1900، أو صفر/ناقصة
//   - اسم فاضي أو اسمه = الـid
//   - قسم مش من الأربعة (ar_movie/fo_movie/ar_series/fo_series)
// الترتيب: بيانات TMDb المخزّنة في العنوان نفسه (m.tmdb) -> بحث TMDb بالاسم -> تسجيل للمراجعة.
// إصلاح بس: مفيش استبعاد ومفيش إخفاء لأي عنوان. اللي TMDb مايقدرش يصلّحه بيفضل في الفهرس
// زي ما هو وبيتسجّل في state/meta_guard.json إنه محتاج مراجعة. مفيش Firestore ومفيش لمس للفيديو.
// usage: SEAL_KEY=... TMDB_KEY=... node tools/cat_guard_meta.mjs
import fs from 'node:fs';
import { sealEnc, sealDec } from './fs.mjs';

const KEY = process.env.SEAL_KEY;
if (!KEY) { console.error('SEAL_KEY missing'); process.exit(1); }
const API = process.env.TMDB_KEY || '';
const p = 'work/cat/index.json';
if (!fs.existsSync(p)) { console.log('cat_guard_meta: no build in this run - nothing to do'); process.exit(0); }
const idx = JSON.parse(fs.readFileSync(p, 'utf8'));
const titles = idx.titles || [];
const NOW = new Date().getUTCFullYear();
const OKSEC = ['ar_movie', 'fo_movie', 'ar_series', 'fo_series'];
const AR = /[\u0600-\u06FF]/;
const plausible = (y) => Number.isFinite(y) && y >= 1900 && y <= NOW;
const norm = (s) => String(s || '').toLowerCase()
  .replace(/^(فيلم|مسلسل)\s+/, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

async function tmdbGet(path) {
  if (!API) return { err: 'no TMDB_KEY' };
  try {
    const r = await fetch(`https://api.themoviedb.org/3${path}${path.includes('?') ? '&' : '?'}api_key=${API}&language=ar`);
    if (!r.ok) return { err: 'http ' + r.status };
    return { j: await r.json() };
  } catch (e) { return { err: String(e).slice(0, 60) }; }
}

// نتيجة مطابقة واحدة: {tmdb, year, name, section} أو null
function pick(list, want) {
  const w = norm(want);
  if (!w) return null;
  const hits = (list || []).filter((r) => {
    const t = norm(r.title || r.name || '');
    return t && (t === w || (w.length > 4 && (t.startsWith(w) || w.startsWith(t))));
  });
  for (const r of hits) {
    const d = String(r.release_date || r.first_air_date || '');
    const y = Number(d.slice(0, 4));
    if (!plausible(y)) continue;
    return { tmdb: r.id, year: String(y), name: String(r.title || r.name || '').trim(), lang: String(r.original_language || '') };
  }
  return null;
}

async function repair(m, id) {
  // 1) العنوان نفسه عنده tmdb id: أدق حاجة
  const tid = Number(m.tmdb) || 0;
  if (tid > 0) {
    const kind = (String(m.section || '').endsWith('series') || m.type === 'series') ? 'tv' : 'movie';
    for (const k of [kind, kind === 'movie' ? 'tv' : 'movie']) {
      const { j, err } = await tmdbGet(`/${k}/${tid}`);
      if (err) return { err };
      if (j && !j.success) continue;
      const d = String(j.release_date || j.first_air_date || '');
      const y = Number(d.slice(0, 4));
      if (!plausible(y)) continue;
      const name = String(j.title || j.name || '').trim();
      const lang = String(j.original_language || '');
      return { tmdb: tid, year: String(y), name, lang, kind: k };
    }
  }
  // 2) بحث بالاسم
  const q = String(m.name || '').trim();
  if (!q || q === id) return { err: 'no name to search' };
  const out = [];
  for (const k of ['movie', 'tv']) {
    const { j, err } = await tmdbGet(`/search/${k}?query=${encodeURIComponent(q)}&include_adult=false`);
    if (err) return { err };
    const hit = pick(j.results, q);
    if (hit) out.push({ ...hit, kind: k });
  }
  if (!out.length) return { err: 'no tmdb match' };
  // مسلسل لو الاسم بيقول مسلسل، وإلا الفيلم
  const seriesHint = /مسلسل/.test(String(m.name || '')) || String(m.section || '').endsWith('series') || m.type === 'series';
  return seriesHint ? (out.find((x) => x.kind === 'tv') || out[0]) : (out.find((x) => x.kind === 'movie') || out[0]);
}

const fixed = [], excluded = [], skipped = [], kept = [];
const changed = new Set();
const out = [];
const before = JSON.stringify(idx.titles);
for (const t of titles) {
  const id = String(t?.id || '');
  let m = {};
  let ok = true;
  try { m = sealDec(KEY, id, t?.d?._c || ''); } catch { ok = false; }
  if (!ok) { kept.push(t); out.push(t); continue; }

  const yearRaw = String(m.year == null ? '' : m.year).trim();
  const year = Number(yearRaw.slice(0, 4));
  const name = String(m.name || '').trim();
  const sec = String(m.section || '').trim();
  const badYear = !plausible(year);
  const badName = !name || name === id;
  const badSec = !OKSEC.includes(sec);
  if (!badYear && !badName && !badSec) { kept.push(t); out.push(t); continue; }

  const r = await repair(m, id);
  if (r.err) {
    // TMDb مش راد: منستبعدش عنوان شغال بسبب عطل شبكة، بنسيبه ونسجّل
    skipped.push({ id, name, year: yearRaw, sec, why: r.err });
    console.log('guard_meta: SKIP', id, '|', name || '(no name)', '| year=' + (yearRaw || '0'), '|', r.err);
    out.push(t);
    continue;
  }
  const fix = {};
  if (badYear && plausible(Number(r.year))) fix.year = r.year;
  if (badName && r.name && r.name !== id) fix.name = r.name;
  if (badSec) {
    const kind = (r.kind === 'tv' || String(sec).endsWith('series') || m.type === 'series') ? 'series' : 'movie';
    const ar = r.lang === 'ar' || AR.test(fix.name || name);
    fix.section = (ar ? 'ar_' : 'fo_') + kind;
    fix.type = kind;
  }
  if (!Object.keys(fix).length) {
    // إصلاح بس: مفيش استبعاد. العنوان بيفضل في الفهرس وبيتسجّل إنه محتاج مراجعة بشرية
    skipped.push({ id, name, year: yearRaw, sec, why: 'TMDb gave nothing usable - needs review' });
    console.log('guard_meta: REVIEW', id, '|', name || '(no name)', '| year=' + (yearRaw || '0'), '| sec=' + (sec || '-'), '| TMDb gave nothing usable - left in the index');
    out.push(t);
    continue;
  }
  const next = { ...m, ...fix };
  delete next.published;
  out.push({ ...t, d: { ...t?.d, _c: sealEnc(KEY, id, next) } });
  changed.add(id);
  fixed.push({ id, name: name || r.name, before: { year: yearRaw, name: name === id ? '(id)' : name, sec }, after: fix });
  console.log('guard_meta: FIX', id, '|', (fix.name || name) , '|', yearRaw || '0', '->', fix.year || yearRaw, fix.section ? '| sec ' + (sec || '-') + ' -> ' + fix.section : '');
}

fs.mkdirSync('state', { recursive: true });
fs.writeFileSync('state/meta_guard.json', JSON.stringify({ at: new Date().toISOString(), now: NOW, fixed, excluded, skipped, kept: kept.length }, null, 1));

if (!fixed.length && !excluded.length) {
  console.log(`guard_meta: titles=${titles.length} ok=${kept.length} fixed=0 needs_review=${skipped.length} excluded=0 (index unchanged)`);
  process.exit(0);
}
const exIds = new Set(excluded.map((x) => x.id));
const beforeTitles = JSON.parse(before);
if (changed.size) {
  const uBefore = beforeTitles.filter((t) => !changed.has(t.id) && !exIds.has(t.id)).map((t) => JSON.stringify(t));
  const uAfter = out.filter((t) => !changed.has(t.id)).map((t) => JSON.stringify(t));
  if (JSON.stringify(uBefore) !== JSON.stringify(uAfter)) { console.error('VERIFY FAIL: an entry that was not changed moved, nothing written'); process.exit(2); }
}
idx.titles = out;
idx.slides = (idx.slides || []).filter((s) => !exIds.has(s));
idx.at = Date.now();
fs.writeFileSync(p, JSON.stringify(idx));
console.log(`guard_meta: titles=${titles.length} fixed=${fixed.length} needs_review=${skipped.length} excluded=0 kept=${out.length}`);
