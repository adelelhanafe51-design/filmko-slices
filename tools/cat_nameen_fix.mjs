// tools/cat_nameen_fix.mjs - يقرا nameEn الفعلي من الفهرس الحي، ويصلّح أي قيمة مش لاتينية.
// القاعدة: nameEn لازم يكون حروف لاتينية فعلية. لو TMDb عنده اسم إنجليزي (en-US) بنكتبه،
// ولو مفيش بنشيل الحقل خالص (العنوان عربي أصلاً وده صح مش نقص). مفيش أي مساس بالـid أو اللينكات أو الحلقات.
// env: SEAL_KEY, TMDB_KEY, FIREBASE_SA
import crypto from 'node:crypto';
import fs from 'node:fs';
const BASE = process.env.SITE_URL || 'https://filmko-main.web.app';
const KEY = Buffer.from(process.env.SEAL_KEY || '', 'base64');
const TK = process.env.TMDB_KEY || '';
const SEED = (() => { try { return JSON.parse(fs.readFileSync('tools/cat_meta_tmdb.json', 'utf8')); } catch { return {}; } })();
const latin = (s) => /[A-Za-z]/.test(String(s || ''));
function unseal(id, c) {
  try {
    const p = String(c).split('.');
    if (p.length < 3 || p[0] !== '1') return null;
    const raw = Buffer.from(p[2].replace(/-/g, '+').replace(/_/g, '/'), 'base64');
    const iv = raw.subarray(0, 12), ct = raw.subarray(12);
    const d = crypto.createDecipheriv('aes-256-gcm', KEY, iv);
    d.setAAD(Buffer.from(id, 'utf8'));
    d.setAuthTag(ct.subarray(ct.length - 16));
    return { plain: JSON.parse(Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]).toString('utf8')), mid: p[1] };
  } catch { return null; }
}
function seal(id, plain, mid) {
  const iv = crypto.randomBytes(12);
  const c = crypto.createCipheriv('aes-256-gcm', KEY, iv);
  c.setAAD(Buffer.from(id, 'utf8'));
  const ct = Buffer.concat([c.update(JSON.stringify(plain), 'utf8'), c.final()]);
  return '1.' + mid + '.' + Buffer.concat([iv, ct, c.getAuthTag()]).toString('base64').replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}
const idx = await (await fetch(`${BASE}/cat/index.json?x=${Date.now()}`)).json();
if (!idx || !Array.isArray(idx.titles)) { console.error('live index unreadable'); process.exit(1); }
let badBefore = 0, fixedWithEn = 0, cleared = 0, badAfter = 0, noTmdb = 0;
for (const t of idx.titles) {
  const u = unseal(t.id, t.d && t.d._c);
  if (!u) continue;
  const p = u.plain;
  const cur = p.nameEn;
  if (!cur || latin(cur)) continue;           // مفيش حقل أو لاتيني: سليم
  badBefore++;
  const s = SEED[t.id] || {};
  let en = latin(s.nameEn) ? s.nameEn : '';
  if (!en && s.tmdb && TK) {
    const kind = (p.type === 'series' || p.section === 'ar_series') ? 'tv' : 'movie';
    try {
      const r = await fetch(`https://api.themoviedb.org/3/${kind}/${s.tmdb}?api_key=${TK}&language=en-US`);
      const d = await r.json();
      const n = d.name || d.title || '';
      if (latin(n) && n !== p.name) en = n;
    } catch {}
  }
  if (en) { p.nameEn = en; fixedWithEn++; console.log(`${t.id}: nameEn "${cur}" -> "${en}"`); }
  else { delete p.nameEn; cleared++; console.log(`${t.id}: nameEn "${cur}" removed (no english title on TMDb)`); if (!s.tmdb) noTmdb++; }
  t.d._c = seal(t.id, p, u.mid);
}
for (const t of idx.titles) {
  const u = unseal(t.id, t.d && t.d._c);
  if (u && u.plain.nameEn && !latin(u.plain.nameEn)) badAfter++;
}
console.log(`nameEn: bad_before=${badBefore} fixed_with_english=${fixedWithEn} cleared=${cleared} no_tmdb=${noTmdb} bad_after=${badAfter}`);
if (!badBefore) process.exit(0);
fs.mkdirSync('work/cat', { recursive: true });
fs.writeFileSync('work/cat/index.json', JSON.stringify(idx));
console.log('wrote work/cat/index.json');
const { execSync } = await import('node:child_process');
execSync('python3 tools/catalog_deploy.py', { stdio: 'inherit' });
