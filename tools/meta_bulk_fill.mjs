// tools/meta_bulk_fill.mjs - تعبئة ميتاداتا TMDb لكل ما في المصدر (أكوام) بالجملة:
// كل اللي اتجمع من الأول (tools/catalog_src.tsv) + أي حاجة جديدة تدخل بعده، لحد ما الطابور يفضى.
// شغال بمساحة عمل محفوظة (tools/cat_meta_bulk.json): كل عنوان بيتعالج مرة واحدة، واللي فشل بيتسجل
// بسبب ومش بيتعاد كل دورة، فمفيش شغل بيضيع ومفيش عينة جزئية بتتساب.
// مفيش Firestore، ومفيش أي لمس للفيديو أو التخزين.
// usage: TMDB_KEY=... node tools/meta_bulk_fill.mjs [--budget 2700] [--conc 8]
import fs from 'node:fs';

const API = process.env.TMDB_KEY || '';
if (!API) { console.error('TMDB_KEY missing'); process.exit(1); }
const arg = (n, d) => { const i = process.argv.indexOf(n); return i > 0 ? Number(process.argv[i + 1]) : d; };
const BUDGET = arg('--budget', 2700) * 1000;
const CONC = arg('--conc', 8);
const MAP = 'tools/cat_meta_bulk.json';
const SRC = 'tools/catalog_src.tsv';
const META = 'tools/items_meta.tsv';
const NOW = new Date().getUTCFullYear();
const plausible = (y) => Number.isFinite(y) && y >= 1900 && y <= NOW;
const norm = (s) => String(s || '').toLowerCase().replace(/^(فيلم|مسلسل)\s+/, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();

const tsv = (f) => {
  const out = [];
  let txt = '';
  try { txt = fs.readFileSync(f, 'utf8'); } catch { return out; }
  const lines = txt.split('\n');
  const head = (lines.shift() || '').split('\t');
  for (const ln of lines) {
    if (!ln.trim()) continue;
    const c = ln.split('\t');
    const o = {};
    head.forEach((h, i) => { o[h] = c[i] ?? ''; });
    out.push(o);
  }
  return out;
};
const key = (u) => { const m = String(u || '').match(/\/(movie|series)\/(\d+)/); return m ? m[1] + m[2] : ''; };

const src = tsv(SRC);
const metaBy = new Map();
for (const m of tsv(META)) { const k = key(m.url); if (k) metaBy.set(k, m); }
let map = {};
try { map = JSON.parse(fs.readFileSync(MAP, 'utf8')); } catch { map = {}; }
map.items = map.items || {};

async function api(path, lang = 'ar') {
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

const queue = [];
for (const s of src) {
  const id = String(s.id || '').trim();
  if (!id || map.items[id]) continue;
  const k = key(s.url);
  const m = metaBy.get(k) || {};
  const sec = String(s.section || '');
  const isTv = String(s.kind || m.kind || '') === 'series' || sec.includes('series');
  const name = String(m.title || '').trim() || decodeURIComponent(String(s.slug || '').replace(/-/g, ' ')).trim();
  const year = Number(String(m.year || '').slice(0, 4));
  if (!name) { map.items[id] = { why: 'no name' }; continue; }
  queue.push({ id, name, year: plausible(year) ? year : 0, kind: isTv ? 'tv' : 'movie', sec });
}
const total = Object.keys(map.items).length + queue.length;
console.log(`meta_bulk: source=${src.length} done=${Object.keys(map.items).length} queued=${queue.length}`);

const t0 = Date.now();
let cursor = 0, ok = 0, miss = 0, err = 0;
async function one(it) {
  const out = { at: Date.now() };
  let hit = null;
  for (const k of [it.kind, it.kind === 'movie' ? 'tv' : 'movie']) {
    const yr = it.year ? `&year=${it.year}` : '';
    const { j, err: e } = await api(`/search/${k}?query=${encodeURIComponent(it.name)}&include_adult=false${yr}`);
    if (e) { out.err = e; continue; }
    hit = pickHit(j.results, it.name, k);
    if (hit) break;
  }
  if (!hit) {
    for (const k of [it.kind, it.kind === 'movie' ? 'tv' : 'movie']) {
      const { j, err: e } = await api(`/search/${k}?query=${encodeURIComponent(it.name)}&include_adult=false`);
      if (e) { out.err = e; continue; }
      hit = pickHit(j.results, it.name, k);
      if (hit) break;
    }
  }
  if (!hit) { out.why = out.err ? 'tmdb error' : 'no match'; return out; }
  const d = await api(`/${hit.kind}/${hit.id}`);
  if (d.err || !d.j || d.j.success === false) { out.why = 'details failed'; return out; }
  const j = d.j;
  const y = Number(String(j.release_date || j.first_air_date || '').slice(0, 4));
  out.tmdb = hit.id;
  out.kind = hit.kind;
  if (plausible(y)) out.year = String(y);
  if (j.poster_path) out.poster = 'https://image.tmdb.org/t/p/w500' + j.poster_path;
  if (String(j.overview || '').trim()) out.story = String(j.overview).trim();
  if (Array.isArray(j.genres) && j.genres.length) out.genre = j.genres.map((g) => g.name).filter(Boolean).join('، ');
  const c = (Array.isArray(j.origin_country) && j.origin_country[0]) || (Array.isArray(j.production_countries) && j.production_countries[0] && (j.production_countries[0].name || j.production_countries[0].iso_3166_1)) || '';
  if (c) out.country = String(c);
  if (j.original_language) out.language = String(j.original_language);
  const loc = String(j.title || j.name || '').trim();
  if (loc) out.name = loc;
  const cr = await api(`/${hit.kind}/${hit.id}/credits`, 'en-US');
  const cast = cr.j && Array.isArray(cr.j.cast) ? cr.j.cast.filter((x) => x && x.name).slice(0, 8) : [];
  if (cast.length) { out.cast = cast.map((x) => String(x.name).trim()); out.castIds = cast.map((x) => Number(x.id) || 0).filter((x) => x > 0); }
  return out;
}

await Promise.all(Array.from({ length: CONC }, async () => {
  for (let i; (i = cursor++) < queue.length;) {
    if (Date.now() - t0 > BUDGET) { cursor = queue.length; break; }
    const it = queue[i];
    try {
      const r = await one(it);
      map.items[it.id] = r;
      if (r.tmdb) ok++; else if (r.err) err++; else miss++;
    } catch (e) { map.items[it.id] = { why: 'exception', err: String(e).slice(0, 40) }; err++; }
    if ((ok + miss + err) % 200 === 0) {
      map.at = new Date().toISOString();
      fs.writeFileSync(MAP, JSON.stringify(map));
      console.log(`meta_bulk: progress ${ok + miss + err}/${queue.length} ok=${ok} miss=${miss} err=${err}`);
    }
  }
}));

map.at = new Date().toISOString();
fs.writeFileSync(MAP, JSON.stringify(map));
const left = src.filter((s) => !map.items[String(s.id || '').trim()]).length;
console.log(`meta_bulk: done=${Object.keys(map.items).length}/${total} this_run ok=${ok} miss=${miss} err=${err} remaining=${left}`);
