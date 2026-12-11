// tools/cat_meta_fill_tmdb.mjs - تعبئة الميتاداتا الناقصة من TMDb لكل عنوان في الفهرس المبني.
// إصلاح بس: مفيش استبعاد ومفيش إخفاء، ومفيش لمس لأي حقل سليم.
// الحقول: سنة الإنتاج (لو غلط/ناقص)، البوستر، القصة، الممثلين (أسماء + ids)، التصنيف، البلد، اللغة،
// والاسم الإنجليزي للعناوين الأجنبية / العربي للعربية.
// المصدر: tmdb المخزّن في العنوان لو موجود، وإلا بحث بالاسم (+السنة) بمطابقة صارمة.
// usage: SEAL_KEY=... TMDB_KEY=... node tools/cat_meta_fill_tmdb.mjs
import fs from 'node:fs';
import { sealEnc, sealDec } from './fs.mjs';

const KEY = process.env.SEAL_KEY;
if (!KEY) { console.error('SEAL_KEY missing'); process.exit(1); }
const API = process.env.TMDB_KEY || '';
if (!API) { console.error('TMDB_KEY missing'); process.exit(1); }
const p = 'work/cat/index.json';
if (!fs.existsSync(p)) { console.log('cat_meta_fill_tmdb: no build in this run - nothing to do'); process.exit(0); }
const idx = JSON.parse(fs.readFileSync(p, 'utf8'));
// خريطة الجملة (tools/meta_bulk_fill.mjs): ميتاداتا TMDb لكل ما في المصدر. بنستخدمها الأول
// عشان العنوان المنشور مايستهلكش نداء TMDb تاني، وأي عنوان جديد بيلاقي بياناته جاهزة.
let BULK = {};
try { BULK = (JSON.parse(fs.readFileSync('tools/cat_meta_bulk.json', 'utf8')).items) || {}; } catch { BULK = {}; }
const NOW = new Date().getUTCFullYear();
const OKSEC = ['ar_movie', 'fo_movie', 'ar_series', 'fo_series'];
const AR = /[\u0600-\u06FF]/;
const LAT = /[A-Za-z]/;
const plausible = (y) => Number.isFinite(y) && y >= 1900 && y <= NOW;
const norm = (s) => String(s || '').toLowerCase().replace(/^(فيلم|مسلسل)\s+/, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const CONC = 6;

async function api(path, lang = 'ar') {
  try {
    const r = await fetch(`https://api.themoviedb.org/3${path}${path.includes('?') ? '&' : '?'}api_key=${API}&language=${lang}`);
    if (!r.ok) return { err: 'http ' + r.status };
    return { j: await r.json() };
  } catch (e) { return { err: String(e).slice(0, 60) }; }
}

function pickHit(list, want, kind) {
  const w = norm(want);
  if (!w) return null;
  const cands = (list || []).filter((r) => {
    const t = norm(r.title || r.name || '');
    if (!t) return false;
    return t === w || (w.length > 4 && (t.startsWith(w) || w.startsWith(t)));
  });
  for (const r of cands) {
    const d = String(r.release_date || r.first_air_date || '');
    const y = Number(d.slice(0, 4));
    if (!plausible(y)) continue;
    return { id: r.id, kind, date: d, lang: String(r.original_language || '') };
  }
  return null;
}

async function resolve(m, id) {
  const tid = Number(m.tmdb) || 0;
  const sec = String(m.section || '');
  const kind = (sec.endsWith('series') || m.type === 'series') ? 'tv' : 'movie';
  if (tid > 0) return { id: tid, kind };
  const q = String(m.name || '').trim();
  if (!q || q === id) return null;
  const y = Number(String(m.year || '').slice(0, 4));
  for (const k of [kind, kind === 'movie' ? 'tv' : 'movie']) {
    const yr = plausible(y) ? `&year=${y}` : '';
    const { j, err } = await api(`/search/${k}?query=${encodeURIComponent(q)}&include_adult=false${yr}`);
    if (err) continue;
    const hit = pickHit(j.results, q, k);
    if (hit) return hit;
  }
  // محاولة تانية بدون السنة (السنة المخزنة ممكن تكون هي الغلط)
  for (const k of [kind, kind === 'movie' ? 'tv' : 'movie']) {
    const { j, err } = await api(`/search/${k}?query=${encodeURIComponent(q)}&include_adult=false`);
    if (err) continue;
    const hit = pickHit(j.results, q, k);
    if (hit) return hit;
  }
  return null;
}

const before = JSON.parse(JSON.stringify(idx.titles || []));
const stats = { titles: before.length, cast: 0, story: 0, poster: 0, genre: 0, country: 0, language: 0, year: 0, name: 0, tmdbId: 0, no_tmdb: 0, err: 0 };
const noTmdb = [], errs = [], changedIds = new Set();
const results = new Array(before.length);

function isEmpty(v) { return v === undefined || v === null || String(v).trim() === '' || (Array.isArray(v) && !v.filter(Boolean).length); }

async function work(t, i) {
  const id = String(t?.id || '');
  let m = null;
  try { m = sealDec(KEY, id, t?.d?._c || ''); } catch { results[i] = { t, note: 'undecodable' }; return; }
  const sec = String(m.section || '');
  const isAr = sec.startsWith('ar_');
  const name = String(m.name || '').trim();
  const year = Number(String(m.year || '').slice(0, 4));
  const badYear = !plausible(year);
  const needName = isAr ? !AR.test(name) : !LAT.test(name);
  const needCast = !Array.isArray(m.cast) || !m.cast.filter(Boolean).length;
  const needStory = isEmpty(m.story);
  const needPoster = !String(m.poster || '').startsWith('https://');
  const needGenre = isEmpty(m.genre);
  const needCountry = isEmpty(m.country);
  const needLang = isEmpty(m.language);
  if (!badYear && !needName && !needCast && !needStory && !needPoster && !needGenre && !needCountry && !needLang && Number(m.tmdb) > 0) { results[i] = { t }; return; }

  // 1) من خريطة الجملة
  const b = BULK[id];
  if (b && !b.why) {
    const fix = {};
    if (badYear && plausible(Number(String(b.year || '').slice(0, 4)))) { fix.year = String(b.year).slice(0, 4); stats.year++; }
    if (needPoster && String(b.poster || '').startsWith('https://')) { fix.poster = b.poster; stats.poster++; }
    if (needStory && String(b.story || '').trim()) { fix.story = String(b.story).trim(); stats.story++; }
    if (needGenre && String(b.genre || '').trim()) { fix.genre = String(b.genre).trim(); stats.genre++; }
    if (needCountry && String(b.country || '').trim()) { fix.country = String(b.country).trim(); stats.country++; }
    if (needLang && String(b.language || '').trim()) { fix.language = String(b.language).trim(); stats.language++; }
    if (needCast && Array.isArray(b.cast) && b.cast.length) { fix.cast = b.cast; fix.castIds = Array.isArray(b.castIds) ? b.castIds : []; stats.cast++; }
    if (needName && String(b.name || '').trim()) {
      const nm = String(b.name).trim();
      if (isAr ? AR.test(nm) : LAT.test(nm)) { fix.name = nm; stats.name++; }
    }
    if (Number(m.tmdb) !== Number(b.tmdb || 0) && Number(b.tmdb) > 0) { fix.tmdb = Number(b.tmdb); stats.tmdbId++; }
    if (Object.keys(fix).length) {
      const next = { ...m, ...fix };
      delete next.published;
      results[i] = { t: { ...t, d: { ...t?.d, _c: sealEnc(KEY, id, next) } }, fixed: Object.keys(fix) };
      changedIds.add(id);
      return;
    }
  }
  const hit = await resolve(m, id);
  if (!hit) { stats.no_tmdb++; noTmdb.push({ id, name }); results[i] = { t }; return; }
  const d = await api(`/${hit.kind}/${hit.id}`);
  if (d.err || !d.j || d.j.success === false) { stats.err++; errs.push({ id, name, why: d.err || 'details failed' }); results[i] = { t }; return; }
  const j = d.j;
  const fix = {};
  const rel = String(j.release_date || j.first_air_date || '');
  const y2 = Number(rel.slice(0, 4));
  if (badYear && plausible(y2)) { fix.year = String(y2); stats.year++; }
  if (needPoster && j.poster_path) { fix.poster = 'https://image.tmdb.org/t/p/w500' + j.poster_path; stats.poster++; }
  if (needStory && String(j.overview || '').trim()) { fix.story = String(j.overview).trim(); stats.story++; }
  if (needGenre && Array.isArray(j.genres) && j.genres.length) { fix.genre = j.genres.map((g) => g.name).filter(Boolean).join('، '); stats.genre++; }
  if (needCountry) {
    const c = (Array.isArray(j.origin_country) && j.origin_country[0]) || (Array.isArray(j.production_countries) && j.production_countries[0] && (j.production_countries[0].name || j.production_countries[0].iso_3166_1)) || '';
    if (c) { fix.country = String(c); stats.country++; }
  }
  if (needLang && j.original_language) { fix.language = String(j.original_language); stats.language++; }
  if (needName) {
    const local = String(j.title || j.name || '').trim();
    const wantAr = isAr;
    if (wantAr && AR.test(local)) { fix.name = local; stats.name++; }
    else if (!wantAr && LAT.test(local)) { fix.name = local; stats.name++; }
    else {
      const en = await api(`/${hit.kind}/${hit.id}`, 'en-US');
      const t2 = en.j ? String(en.j.title || en.j.name || '').trim() : '';
      if (t2 && (wantAr ? AR.test(t2) : LAT.test(t2))) { fix.name = t2; stats.name++; }
    }
  }
  if (needCast) {
    const cr = await api(`/${hit.kind}/${hit.id}/credits`, 'en-US');
    const cast = cr.j && Array.isArray(cr.j.cast) ? cr.j.cast.filter((x) => x && x.name).slice(0, 8) : [];
    if (cast.length) {
      fix.cast = cast.map((x) => String(x.name).trim());
      fix.castIds = cast.map((x) => Number(x.id) || 0).filter((x) => x > 0);
      stats.cast++;
    }
  }
  if (Number(m.tmdb) !== Number(hit.id)) { fix.tmdb = Number(hit.id); stats.tmdbId++; }
  if (!Object.keys(fix).length) { results[i] = { t }; return; }
  const next = { ...m, ...fix };
  delete next.published;
  results[i] = { t: { ...t, d: { ...t?.d, _c: sealEnc(KEY, id, next) } }, fixed: Object.keys(fix) };
  changedIds.add(id);
}

let cursor = 0;
await Promise.all(Array.from({ length: CONC }, async () => {
  for (let i; (i = cursor++) < before.length;) { try { await work(before[i], i); } catch (e) { stats.err++; results[i] = { t: before[i] }; } }
}));

const out = results.map((r) => (r && r.t) || null).filter(Boolean);
const after = { cast: 0, story: 0, poster: 0, genre: 0, country: 0, language: 0, yearBad: 0, nameNoEn: 0, tmdb: 0 };
for (const t of out) {
  let m = null; try { m = sealDec(KEY, t.id, t?.d?._c || ''); } catch { continue; }
  if (Array.isArray(m.cast) && m.cast.filter(Boolean).length) after.cast++;
  if (!isEmpty(m.story)) after.story++;
  if (String(m.poster || '').startsWith('https://')) after.poster++;
  if (!isEmpty(m.genre)) after.genre++;
  if (!isEmpty(m.country)) after.country++;
  if (!isEmpty(m.language)) after.language++;
  if (!plausible(Number(String(m.year || '').slice(0, 4)))) after.yearBad++;
  const sec = String(m.section || '');
  if (!sec.startsWith('ar_') && !LAT.test(String(m.name || ''))) after.nameNoEn++;
  if (Number(m.tmdb) > 0) after.tmdb++;
}
fs.mkdirSync('state', { recursive: true });
fs.writeFileSync('state/meta_fill.json', JSON.stringify({ at: new Date().toISOString(), stats, after, noTmdb, errs }, null, 1));

if (!changedIds.size) { console.log(`meta_fill: nothing to fill (titles=${stats.titles} no_tmdb=${stats.no_tmdb} err=${stats.err})`); process.exit(0); }
const uBefore = before.filter((t) => !changedIds.has(t.id)).map((t) => JSON.stringify(t));
const uAfter = out.filter((t) => !changedIds.has(t.id)).map((t) => JSON.stringify(t));
if (JSON.stringify(uBefore) !== JSON.stringify(uAfter)) { console.error('VERIFY FAIL: an entry that was not changed moved, nothing written'); process.exit(2); }
if (out.length !== before.length) { console.error('VERIFY FAIL: title count changed, nothing written'); process.exit(2); }
idx.titles = out;
idx.at = Date.now();
fs.writeFileSync(p, JSON.stringify(idx));
console.log(`meta_fill: titles=${stats.titles} fixed cast=${stats.cast} story=${stats.story} poster=${stats.poster} genre=${stats.genre} country=${stats.country} language=${stats.language} year=${stats.year} name=${stats.name} tmdbId=${stats.tmdbId} | no_tmdb=${stats.no_tmdb} err=${stats.err} | now cast=${after.cast} story=${after.story} poster=${after.poster} genre=${after.genre} yearBad=${after.yearBad} tmdb=${after.tmdb}`);
