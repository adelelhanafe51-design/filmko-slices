// ينسخ بوسترات كل عنوان على تخزيننا: بينزّل الصورة ويكتبها في work/cat/p/<id>.jpg
// ويحدّث poster جوّه _c وفي d.poster للينك بتاعنا. السبب: بوسترات المصدر بتفشل في التطبيق
// (سكرين المستخدم = مربعات فاضية) مع إن اللينك بيرجّع صورة من برّه — فبنشيل اعتماد الطرف التالت.
import fs from 'node:fs';
import { sealEnc, sealDec } from './fs.mjs';

const KEY = process.env.SEAL_KEY;
const SITE = process.env.SITE || 'filmko-main';
const BASE = `https://${SITE}.web.app/cat/`;
const idx = JSON.parse(fs.readFileSync('work/cat/index.json', 'utf8'));
const dir = 'work/cat/p';
fs.mkdirSync(dir, { recursive: true });
const magic = (b) => (b.length > 3 && (b[0] === 0xff && b[1] === 0xd8 || b[0] === 0x89 && b[1] === 0x50 || b.slice(0, 4).toString() === 'RIFF' || b.slice(0, 3).toString() === 'GIF'));
let kept = 0, local = 0, failed = 0, skipped = 0;
for (const t of idx.titles || []) {
  const id = t.id;
  let m = {};
  try { m = sealDec(KEY, id, t.d?._c || ''); } catch { skipped++; continue; }
  const cur = String(m.poster || t.d?.poster || '');
  // التطبيق بيدمج _c الأول وبعدين بيكتب فوقه أي مفتاح تاني (Seal.open) — فـ poster فاضي
  // في d.poster بيمسح البوستر المقفول. أي مفتاح فاضي لازم يتشال مش يتكتب.
  const clearEmpty = () => { if (t.d && !String(t.d.poster || '').trim()) delete t.d.poster; };
  if (!cur) { clearEmpty(); skipped++; continue; }
  if (cur.startsWith(BASE)) { kept++; continue; }
  const f = `${dir}/${id}.jpg`;
  let ok = false;
  if (fs.existsSync(f) && fs.statSync(f).size > 1000) ok = true;
  if (!ok) {
    try {
      const r = await fetch(cur, { headers: { 'User-Agent': 'Mozilla/5.0 (Linux; Android 13) Chrome/120' }, signal: AbortSignal.timeout(20000) });
      if (r.ok) {
        const b = Buffer.from(await r.arrayBuffer());
        if (b.length > 1000 && magic(b)) { fs.writeFileSync(f, b); ok = true; }
      }
    } catch {}
  }
  if (!ok) { failed++; clearEmpty(); continue; }
  const url = `${BASE}p/${id}.jpg`;
  m.poster = url;
  delete m.published;
  t.d = { ...t.d, poster: url, _c: sealEnc(KEY, id, m) };
  local++;
}
fs.writeFileSync('work/cat/index.json', JSON.stringify(idx));
console.log(`posters: localized=${local} already_ours=${kept} failed=${failed} skipped=${skipped} files=${fs.readdirSync(dir).length}`);
// توزيع الأقسام + عدد العناوين اللاتينية اللي وقعت في قسم عربي
const secs = {}, ar = /[\u0621-\u064A]/, inAr = [];
for (const t of idx.titles || []) {
  let m = {};
  try { m = sealDec(KEY, t.id, t.d?._c || ''); } catch { continue; }
  const s = String(m.section || '');
  secs[s] = (secs[s] || 0) + 1;
  if (s.startsWith('ar_') && !ar.test(String(m.name || ''))) inAr.push(`${t.id}:${m.name}`);
}
console.log('sections:', Object.entries(secs).sort((a, b) => b[1] - a[1]).map(([k, v]) => `${k || '(none)'}=${v}`).join(' '));
console.log(`latin_titles_in_arabic_section=${inAr.length}`, inAr.slice(0, 12).join(' | '));
// تغطية البوستر لكل قسم: العدد الكلي / اللي عنده صورة / اللي عنده لينك تشغيل — دي الأرقام اللي بنتحقق بيها
const secAgg = {};
for (const t of idx.titles || []) {
  let m = {};
  try { m = sealDec(KEY, t.id, t.d?._c || ''); } catch { continue; }
  const s = String(m.section || '(none)');
  const a = secAgg[s] || (secAgg[s] = { n: 0, poster: 0, play: 0, story: 0, cast: 0 });
  a.n++;
  if (String(m.poster || '').startsWith(BASE)) a.poster++;
  if (String(m.story || '').trim()) a.story++;
  if (String(m.cast || '').trim()) a.cast++;
  const d = t.d || {};
  if (Object.entries(d).some(([k, v]) => k.startsWith('play') && String(v || '').startsWith('http'))) a.play++;
}
for (const [s, a] of Object.entries(secAgg).sort((x, y) => y[1].n - x[1].n)) console.log(`section ${s}: titles=${a.n} poster=${a.poster} story=${a.story} cast=${a.cast} play=${a.play}`);
