// tools/catalog_add.mjs <addDir> - additive static-catalog update with NO Firestore access at all.
// Input: catadd-<id>.json files written by publish_ext (play/dl fields, mirrors, raw key) + tools/cat_seed.json (title/episode content).
// It only ADDS: new title entries, new episode entries, new k/ files. Every existing entry/file is kept byte-identical.
// Writes only changed files under work/cat/. Aborts (writes nothing) if any old entry would change.
import fs from 'node:fs';
import { sealEnc, sealDec } from './fs.mjs';
const DIR = process.argv[2] || 'catadd', SITE = process.env.SITE || 'filmko-main', BASE = `https://${SITE}.web.app/cat/`, KEY = process.env.SEAL_KEY;
// Adel 06:23: بدون timeout أي اتصال معلّق بيفضل معلّق للأبد وبيوقف خطوة البناء كلها (شوفناها 14 دقيقة مرتين).
const get = async (n, tries = 2) => {
  for (let i = 0; i < tries; i++) {
    try {
      const r = await fetch(BASE + n + '?x=' + Date.now(), { headers: { 'Cache-Control': 'no-cache' }, signal: AbortSignal.timeout(8000) });
      if (r.ok) return await r.json();
      if (r.status === 404) return null;
    } catch {}
  }
  return null;
};
const put = (n, o) => { const p = 'work/cat/' + n; fs.mkdirSync(p.slice(0, p.lastIndexOf('/')), { recursive: true }); fs.writeFileSync(p, JSON.stringify(o)); };
const plainOf = (f) => Object.fromEntries(Object.entries(f || {}).map(([k, v]) => [k,
  v && typeof v === 'object' ? ('stringValue' in v ? v.stringValue : 'booleanValue' in v ? v.booleanValue : 'integerValue' in v ? Number(v.integerValue) : null) : v]));
const adds = fs.existsSync(DIR) ? fs.readdirSync(DIR).filter((f) => /^catadd-.*\.json$/.test(f)).map((f) => JSON.parse(fs.readFileSync(`${DIR}/${f}`, 'utf8'))) : [];
if (!adds.length && !process.env.REORDER) { console.log('no catadd files: nothing to do'); process.exit(0); }
if (!KEY) { console.error('SEAL_KEY missing'); process.exit(1); }
const seedFile = (f) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return []; } };
// cat_seed.json = 60 عنوان قديم، cat_seed_auto.json = كل عمل بيحجزه الحارس (اسم/سنة/بوستر/tmdb من TMDb) فلا حاجة لقراءة Firestore
// cat_meta_tmdb.json = ميتاداتا TMDb أولاً (اسم عربي/إنجليزي، سنة، بوستر، نوع) ومصدرها مسجل في metaSrc.
// ترتيب المستخدم: TMDb قبل المصدر الأساسي، فبنجمعها الأخيرة عشان تفوز عند التعارض.
// ترتيب المستخدم (6:35): TMDb الأول للممثلين/القصة/البوستر، وأكوام يكمّل الناقص. القسم من أكوام دايماً
// (TMDb مش بيفرّق عربي/أجنبي ولا فيلم/مسلسل بالشكل اللي التطبيق محتاجه). مفيش فايرستور في أي خطوة.
const _tm = Object.fromEntries(Object.values(seedFile('tools/cat_meta_tmdb.json')).map((t) => [t.id, t]));
// cat_batch340.json = الدفعة الكبيرة (342 عمل اتنزّلوا وبره الفهرس) — سكان أكوام طازج بنفس الشكل،
// فبتاخد نفس معاملة TMDb-first ونفس قاعدة القسم من أكوام.
const _tm2 = Object.fromEntries(Object.values(seedFile('tools/cat_meta_tmdb2.json')).map((t) => [t.id, t]));
// cat_meta_tmdb2 = قصة/ممثلين/نوع/بوستر من TMDb بالعربي (tmdb_meta_fill.mjs). TMDb الأول وأكوام يكمّل.
const _ak = Object.fromEntries([...Object.values(seedFile('tools/cat_meta_akwam.json')), ...Object.values(seedFile('tools/cat_batch340.json'))].map((t) => [t.id, t]));
for (const id of Object.keys(_ak)) {
  const a = { ..._ak[id] }, t = { ...(_tm2[id] || {}), ...(_tm[id] || {}) };
  for (const f of ['poster', 'story', 'year', 'genre', 'cast', 'name', 'rating', 'country', 'language']) {
    const tv = t[f];
    if (tv === undefined || tv === null) continue;
    if (typeof tv === 'string' && !tv.trim()) continue;
    if (Array.isArray(tv) && !tv.length) continue;
    a[f] = tv;
  }
  a.section = _ak[id].section || a.section;
  _ak[id] = a;
}
const seed = Object.fromEntries([...seedFile('tools/cat_seed.json'), ...seedFile('tools/cat_seed_auto.json'), ...Object.values(seedFile('tools/cat_meta_tmdb.json')), ...Object.values(_ak)].map((t) => [t.id, t]));
// الاسم الحقيقي من ميتاداتا المصدر: الـid محسوب من sha1(norm(title)|year|kind)، فبنعيد الحساب ونطابق.
// (Adel 20:44) العنوان اللي بيتنشر من غير NAME كان بيتسجل باسم معرّفه، فالتطبيق يعرض "akdfe2e07748".
import crypto from 'node:crypto';
const _norm = (x) => (x || '').normalize('NFKD').replace(/[\u064B-\u0652\u0640]/g, '').toLowerCase().replace(/[^0-9a-z\u0621-\u064A]+/g, ' ').replace(/\s+/g, ' ').trim();
const _base = (x) => (x || '').replace(/\s*(?:[-\u2013\u2014:|]\s*)?(?:الموسم\s+(?:الاول|الأول|الثاني|الثالث|الرابع|الخامس|السادس|السابع|الثامن|التاسع|العاشر|\d+)|season\s*\d+)\s*$/i, '').trim();
const _ck = (title, year, kind) => crypto.createHash('sha1').update(`${_norm(kind === 'series' ? _base(title) : title)}|${year || ''}|${kind}`).digest('hex').slice(0, 20);
const srcNames = {};
try {
  const lines = fs.readFileSync('tools/items_meta_dls.tsv', 'utf8').split('\n');
  const head = (lines.shift() || '').split('\t');
  const iu = head.indexOf('title'), iy = head.indexOf('year'), ik = head.indexOf('kind'), is = head.indexOf('section');
  for (const ln of lines) {
    if (!ln.trim()) continue;
    const c = ln.split('\t');
    const id = 'ak' + _ck(c[iu] || '', c[iy] || '', c[ik] || '');
    if (iu >= 0 && !srcNames[id]) srcNames[id] = { name: (c[iu] || '').trim(), year: (c[iy] || '').trim(), kind: c[ik] || '', section: c[is] || '' };
  }
  console.log('source names loaded:', Object.keys(srcNames).length);
} catch (e) { console.log('items_meta_dls unreadable:', e.message); }
const idx = await get('index.json'); if (!idx || !Array.isArray(idx.titles)) { console.error('live index.json unreadable: abort, nothing written'); process.exit(1); }
const before = JSON.stringify(idx.titles);
const oldIds = new Set(idx.titles.map((t) => t.id));
const newTitles = [], epFiles = {}; let nk = 0, ne = 0;
adds.sort((a, b) => a.ts - b.ts);
for (const a of adds) {
  const f = plainOf(a.fields), tid = a.title, isEp = /^titles\/[^/]+\/episodes\/[^/]+$/.test(a.doc), createdAt = a.ts * 1000 + 864000000;
  const oldk = await get(`k/${a.id}.json`);
  if (!(oldk && oldk.vm && oldk.vk)) { put(`k/${a.id}.json`, { vm: a.vm, vk: { k: a.k, at: a.ts * 1000 } }); nk++; }
  // معرّف حلقة اتكتب له مستند عنوان (titles/ak…s01e002): مكانه /cat/e (خطوة cat_episodes_add
  // بتبنيه من نفس سجلات catadd) مش فهرس العناوين. قبل كده كان بيتضاف عنوان باسم = الـid،
  // فحارس الاسم بيشيله كل دورة والفهرس بيفضل ثابت. مفيش أي طلب شبكة زيادة هنا.
  if (!isEp && /^ak[0-9a-f]+s\d{2}e\d{3,4}$/i.test(tid)) {
    console.log('episode id kept out of the titles index:', tid);
    continue;
  }
  // ممنوع النشر يقف بسبب غياب البذرة (أمر عادل 4:21): لو مفيش بذرة ولا tseed،
  // نضيف العمل بمعرّفه كاسم مؤقت لحد ما الاسم الحقيقي يرجع من Firestore ويُصحح.
  // no seed: infer the kind from the doc path so a series is never filed as a movie
  const _sn = srcNames[tid];
  const s0 = seed[tid] || a.tseed || { id: tid, type: (_sn && _sn.kind) || (isEp ? 'series' : 'movie'), section: (_sn && _sn.section) || (isEp ? 'ar_series' : 'ar_movie'), name: '', poster: '', year: (_sn && _sn.year) || '', story: '' };
  const s = { ...s0 };
  // سجل النشر بيحمل العنوان الحقيقي (title). لو البذرة اسمها المعرّف نفسه، الاسم ده هو اللي بيتاخد،
  // وإلا حارس الاسم بيخفي العمل ويبقى الفهرس ناقص من غير سبب.
  const _real = (x) => { const v = String(x == null ? '' : x).trim(); return v && v !== tid ? v : ''; };
  const _recName = _real(a.title) || _real(a.name) || _real(a.tname);
  if (_recName) s.name = _recName;
  if (!_real(s.name)) s.name = _real(_sn && _sn.name) || tid;
  if (isEp) {
    const epId = a.doc.split('/').pop();
    const ef = epFiles[tid] || (epFiles[tid] = (await get(`e/${tid}.json`)) || { eps: [] });
    if (!ef.eps.some((e) => e.id === epId)) {
      const m = /^s(\d+)e(\d+)$/.exec(epId), se = s && (s.episodes || []).find((e) => e.id === epId);
      const plain = se ? { season: se.season, number: se.number, name: se.name || '', thumb: se.thumb || '', quality: se.quality || '1080p', createdAt: se.createdAt, duration: se.duration || 0 }
        : { season: Number(m[1]), number: Number(m[2]), name: '', thumb: '', quality: f.quality || '1080p', createdAt: a.ts * 1000, duration: 0 };
      const d = { _c: sealEnc(KEY, epId, plain), createdAt: plain.createdAt };
      for (const [k, v] of Object.entries(f)) if (/^(play|dl)\d+$/.test(k) || k === 'quality') d[k] = v;
      ef.eps.push({ id: epId, d }); ne++;
    }
    if (!oldIds.has(tid) && !newTitles.some((t) => t.id === tid)) {
      if (!s) { console.log('no seed for series', tid, ': episode file/k written, title entry skipped'); continue; }
      const { id, episodes, published, main, ...rest } = s; for (const k of Object.keys(rest)) if (/^(play|dl)\d+$/.test(k)) delete rest[k];
      newTitles.push({ id: tid, d: { _c: sealEnc(KEY, tid, rest), createdAt, poster: s.poster || '', published: true } });
    }
  } else if (!oldIds.has(tid) && !newTitles.some((t) => t.id === tid)) {
    if (!s || f.published !== true) { console.log('movie', tid, 'not added (no seed or not published)'); continue; }
    const { id, episodes, published, main, ...rest } = s; for (const k of Object.keys(rest)) if (/^(play|dl)\d+$/.test(k)) delete rest[k];
    const d = { _c: sealEnc(KEY, tid, rest), createdAt, poster: s.poster || '', published: true };
    for (const [k, v] of Object.entries(f)) if (/^(play|dl)\d+$/.test(k) || k === 'quality' || k === 'main') d[k] = v;
    if (s.qn) d.qn = s.qn;
    newTitles.push({ id: tid, d });
  }
}
const out = { ...idx, titles: [...idx.titles, ...newTitles] };
// order: newest PRODUCTION date first (release date, then year), createdAt only as the tiebreak (Adel 02:49). The date lives inside the sealed _c, so decrypt it here with SEAL_KEY.
const prodKey = (t) => { try { const c = sealDec(KEY, t.id, t.d._c); const rd = String(c.rd || c.releaseDate || c.release_date || c.date || ''); const y = Number(c.year) || 0; return [rd.slice(0, 10) || (y ? y + '-00-00' : ''), y]; } catch { return ['', 0]; } };
const pk = new Map(out.titles.map((t) => [t.id, prodKey(t)]));
out.titles.sort((x, y) => { const a = pk.get(x.id), b = pk.get(y.id); return (b[0] > a[0] ? 1 : b[0] < a[0] ? -1 : 0) || (y.d.createdAt || 0) - (x.d.createdAt || 0); }); out.at = Date.now();
out.slides = [...out.titles].sort((x, y) => (y.d.createdAt || 0) - (x.d.createdAt || 0)).slice(0, 12).map((t) => t.id);   // top carousel: newest ADDED first (createdAt)
console.log('order sample (first 5):', out.titles.slice(0, 5).map((t) => t.id + ':' + pk.get(t.id)[0]).join(' '));
// guard: every old entry must still be there, byte-identical
const keep = JSON.stringify(out.titles.filter((t) => oldIds.has(t.id)).sort((x, y) => x.id < y.id ? -1 : 1)), was = JSON.stringify([...idx.titles].sort((x, y) => x.id < y.id ? -1 : 1));
if (keep !== was || out.titles.length !== idx.titles.length + newTitles.length) { console.error('VERIFY FAIL: old entries changed, nothing written'); process.exit(2); }
// حارس (Adel 20:44): كل اسم مختوم في الفهرس الجديد لازم يفك بالمفتاح، وإلا مفيش كتابة خالص.
let _ok = 0; const _bad = [];
const _newIds = new Set(newTitles.map((t) => t.id));
for (const t of out.titles) { try { sealDec(KEY, t.id, t.d._c); _ok++; } catch { _bad.push(t.id); } }
const _badNew = _bad.filter((id) => _newIds.has(id));
console.log(`SEAL_OK ok=${_ok} total=${out.titles.length} new=${newTitles.length} bad=${_bad.length} badNew=${_badNew.length}${_bad.length ? ' badIds=' + _bad.join(',') : ''}`);
// الحارس على الجديد بس: مدخل قديم بايظ ميكسرش النشر كله، بس بيتسجل باسمه عشان يتصلح.
if (_badNew.length) { console.error('VERIFY FAIL: a NEW title name does not decrypt, nothing written'); process.exit(3); }
if (_bad.length) console.log('WARN: legacy title(s) whose sealed name does not decrypt (kept as-is): ' + _bad.join(','));
for (const [tid, ef] of Object.entries(epFiles)) put(`e/${tid}.json`, ef);
// اكتب الفهرس في كل دورة حتى لو مفيش إضافات: من غيره work/cat/index.json بيغيب، فالخطوة اللي بعده
// (cat_index_from_moved) بتفشل، وcat_km والحارسين وapp.json والنشر كلهم بيتخطوا — يعني الكتالوج بيقف ساكن بين الإضافات.
put('index.json', out);
console.log(`catalog_add: old titles ${idx.titles.length} unchanged (byte-identical), new titles ${newTitles.length} [${newTitles.map((t) => t.id)}], new episodes ${ne}, new k files ${nk}`);
