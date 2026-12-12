// tools/cat_cast.mjs - صور الممثلين: كل عنوان بياخد فريق التمثيل من TMDb مع صورة لكل ممثل
// مخزّنة على تخزيننا احنا (/cat/p/p<personId>.jpg) زي البوسترات بالظبط، عشان التطبيق يعرض كارت
// لكل ممثل من غير أي نداء لطرف تالت وقت التشغيل (بوسترات المصدر كانت بتفشل في التطبيق).
//
// بيتكتب جوّه الـ_c المقفول أربع قوايم بنفس الترتيب:
//   cast      = أسماء الممثلين            (موجودة أصلاً في الكتالوج)
//   castIds   = أرقام TMDb للأشخاص        (موجودة أصلاً)
//   castChars = اسم الشخصية في العمل       (جديد)
//   castPhotos= لينك صورتنا لكل ممثل، "" لو مفيش صورة (جديد)
//
// الترتيب: شرايح الرئيسية الأول، وبعدها الأحدث إضافة — عشان أول تشغيلة تغطي اللي المستخدم شايفه.
// العنوان اللي عنده castPhotos مش فاضي بيتخطى، فاللي اتعمل مش بيتعاد واللي فشل بيتجرب تاني.
// مفيش Firestore، ومفيش لمس للفيديو، ومفيش حذف لأي عنوان.
import fs from 'node:fs';
import { sealEnc, sealDec } from './fs.mjs';

const KEY = process.env.SEAL_KEY;
const API = process.env.TMDB_KEY || '';
if (!KEY) { console.error('cat_cast: SEAL_KEY missing'); process.exit(1); }
if (!API) { console.error('cat_cast: TMDB_KEY missing'); process.exit(1); }

const SITE = process.env.SITE || 'filmko-main';
const BASE = `https://${SITE}.web.app/cat/`;
const MAX_CAST = Number(process.env.CAST_MAX || 6);
const MAX_TITLES = Number(process.env.CAST_TITLES || 400);
const CONC = Number(process.env.CAST_CONC || 6);
const P = 'work/cat/index.json';
if (!fs.existsSync(P)) { console.log('cat_cast: no build in this run - nothing to patch'); process.exit(0); }
const idx = JSON.parse(fs.readFileSync(P, 'utf8'));
const dir = 'work/cat/p';
fs.mkdirSync(dir, { recursive: true });

const NOW = new Date().getUTCFullYear();
const plausible = (y) => Number.isFinite(y) && y >= 1900 && y <= NOW;
const norm = (s) => String(s || '').toLowerCase().replace(/^(فيلم|مسلسل)\s+/, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
const magic = (b) => b.length > 1000 && ((b[0] === 0xff && b[1] === 0xd8) || (b[0] === 0x89 && b[1] === 0x50) || b.slice(0, 4).toString() === 'RIFF');

async function api(path, lang = 'en-US') {
  try {
    const r = await fetch(`https://api.themoviedb.org/3${path}${path.includes('?') ? '&' : '?'}api_key=${API}&language=${lang}`, { signal: AbortSignal.timeout(20000) });
    if (!r.ok) return { err: 'http ' + r.status };
    return { j: await r.json() };
  } catch (e) { return { err: String(e).slice(0, 50) }; }
}

function pickHit(list, want, kind) {
  const w = norm(want);
  if (!w) return null;
  for (const r of (list || [])) {
    const t = norm(r.title || r.name || '');
    if (!t) continue;
    if (!(t === w || (w.length > 4 && (t.startsWith(w) || w.startsWith(t))))) continue;
    const y = Number(String(r.release_date || r.first_air_date || '').slice(0, 4));
    if (!plausible(y)) continue;
    return { id: r.id, kind };
  }
  return null;
}

async function findId(name, year, kind) {
  for (const k of [kind, kind === 'movie' ? 'tv' : 'movie']) {
    const yr = plausible(year) ? `&year=${year}` : '';
    const { j } = await api(`/search/${k}?query=${encodeURIComponent(name)}&include_adult=false${yr}`);
    const hit = pickHit(j && j.results, name, k);
    if (hit) return hit;
  }
  for (const k of [kind, kind === 'movie' ? 'tv' : 'movie']) {
    const { j } = await api(`/search/${k}?query=${encodeURIComponent(name)}&include_adult=false`);
    const hit = pickHit(j && j.results, name, k);
    if (hit) return hit;
  }
  return null;
}

// صورة الممثل: بننزّلها مرة واحدة على تخزيننا. الملف بيتحفظ باسم الشخص في TMDb فالتكرار بيتشال لوحده.
async function photo(pid, profile, stats) {
  if (!pid || !profile) return '';
  const f = `${dir}/p${pid}.jpg`;
  const url = `${BASE}p/p${pid}.jpg`;
  if (fs.existsSync(f) && fs.statSync(f).size > 1000) { stats.dl++; return url; }
  try {
    const r = await fetch('https://image.tmdb.org/t/p/w185' + profile, { headers: { 'User-Agent': 'Mozilla/5.0 (Linux; Android 13) Chrome/120' }, signal: AbortSignal.timeout(20000) });
    if (!r.ok) { stats.photoErr++; return ''; }
    const b = Buffer.from(await r.arrayBuffer());
    if (!magic(b)) { stats.photoErr++; return ''; }
    fs.writeFileSync(f, b);
    stats.dl++;
    return url;
  } catch { stats.photoErr++; return ''; }
}

const stats = { titles: 0, done: 0, withCast: 0, withPhoto: 0, photos: 0, dl: 0, noTmdb: 0, noCast: 0, err: 0, photoErr: 0, left: 0, written: 0 };

// ترتيب الأولوية: شرايح الرئيسية (hero) الأول، وبعدها الأحدث createdAt
const slideIds = new Set((idx.slides || []).map(String));
const order = [...(idx.titles || [])].sort((a, b) => {
  const sa = slideIds.has(a.id) ? 1 : 0, sb = slideIds.has(b.id) ? 1 : 0;
  if (sa !== sb) return sb - sa;
  return Number(b.d?.createdAt || 0) - Number(a.d?.createdAt || 0);
});

const queue = [];
for (const t of order) {
  stats.titles++;
  let m = {};
  try { m = sealDec(KEY, t.id, t.d?._c || ''); } catch { stats.err++; continue; }
  const have = Array.isArray(m.castPhotos) ? m.castPhotos.filter((x) => String(x || '').startsWith(BASE)) : [];
  if (have.length) { stats.done++; stats.withCast++; stats.withPhoto++; continue; }
  if (queue.length >= MAX_TITLES) { stats.left++; continue; }
  queue.push({ t, m });
}

let cursor = 0;
await Promise.all(Array.from({ length: CONC }, async () => {
  for (let i; (i = cursor++) < queue.length;) {
    const { t, m } = queue[i];
    const name = String(m.name || '').trim();
    const kind = String(m.type || '') === 'series' ? 'tv' : 'movie';
    let tmdb = Number(m.tmdb) || 0;
    if (!tmdb) {
      if (!name) { stats.noTmdb++; continue; }
      const hit = await findId(name, Number(String(m.year || '').slice(0, 4)), kind);
      if (!hit) { stats.noTmdb++; continue; }
      tmdb = hit.id;
      m.tmdb = tmdb;
    }
    const cr = await api(`/${kind}/${tmdb}/credits`, 'en-US');
    if (cr.err || !cr.j || !Array.isArray(cr.j.cast)) { stats.err++; continue; }
    const people = cr.j.cast.filter((x) => x && x.name).slice(0, MAX_CAST);
    if (!people.length) { stats.noCast++; continue; }
    const photos = await Promise.all(people.map((x) => photo(Number(x.id) || 0, x.profile_path || '', stats)));
    const withPhoto = photos.filter(Boolean).length;
    m.cast = people.map((x) => String(x.name).trim());
    m.castIds = people.map((x) => Number(x.id) || 0);
    m.castChars = people.map((x) => String(x.character || '').trim());
    m.castPhotos = photos;
    stats.withCast++;
    if (withPhoto) stats.withPhoto++;
    stats.photos += withPhoto;
    delete m.published;
    t.d = { ...t.d, _c: sealEnc(KEY, t.id, m) };
    stats.written++;
  }
}));

if (stats.written) {
  idx.at = Date.now();
  fs.writeFileSync(P, JSON.stringify(idx));
}
const files = fs.readdirSync(dir).filter((f) => /^p\d+\.jpg$/.test(f)).length;
// تقرير مقروء (مش مقفول) عشان نتحقق من الأرقام من غير ما نفكّ الفهرس
const sample = fs.readdirSync(dir).filter((f) => /^p\d+\.jpg$/.test(f)).slice(0, 5).map((f) => BASE + 'p/' + f);
const casters = (idx.titles || []).length;
try {
  fs.writeFileSync('work/cat/cast.json', JSON.stringify({
    at: new Date().toISOString(), titles: casters, with_cast: stats.withCast,
    with_photo: stats.withPhoto, photos: stats.photos, actor_files: files,
    no_tmdb: stats.noTmdb, no_cast: stats.noCast, err: stats.err, left: stats.left, sample,
  }, null, 1));
} catch (e) { console.log('cast.json not written:', String(e).slice(0, 60)); }
console.log(`cat_cast: titles=${stats.titles} done_before=${stats.done} with_cast=${stats.withCast} with_photo=${stats.withPhoto} photos=${stats.photos} downloaded=${stats.dl} photo_err=${stats.photoErr} no_tmdb=${stats.noTmdb} no_cast=${stats.noCast} err=${stats.err} left=${stats.left} written=${stats.written} actor_files=${files}`);
