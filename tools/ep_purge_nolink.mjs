// tools/ep_purge_nolink.mjs — يمسح مستندات الحلقات اللي ملهاش لينك تشغيل.
// الحلقة اللي مش شغالة أسوأ من الحلقة الغايبة: المستخدم بيشوفها في القايمة والضغط مبيعملش حاجة.
// الحلقة بترجع تتكتب لوحدها وقت النشر (publish_ext بيكتب المستند المختوم + لينكات play*).
// env: FIREBASE_SA, DRY=1 للعرض بس
import { fsToken } from './fs.mjs';

const { token, project } = await fsToken(process.env.FIREBASE_SA);
const base = `https://firestore.googleapis.com/v1/projects/${project}/databases/(default)/documents`;
const H = { Authorization: `Bearer ${token}` };
const DRY = process.env.DRY === '1';

async function listAll(path, pageSize = 300) {
  let out = [], tok = '';
  for (let i = 0; i < 400; i++) {
    const u = `${base}/${path}?pageSize=${pageSize}` + (tok ? `&pageToken=${encodeURIComponent(tok)}` : '');
    let r, tries = 0;
    for (;;) {
      r = await fetch(u, { headers: H });
      if (r.status !== 429 && r.status < 500) break;
      if (++tries > 40) break;
      await new Promise((res) => setTimeout(res, Math.min(45000, 3000 * tries)));
    }
    if (r.status === 404) return out;
    if (!r.ok) throw new Error(`list ${path}: ${r.status}`);
    const j = await r.json();
    out = out.concat(j.documents || []);
    tok = j.nextPageToken || '';
    if (!tok) break;
  }
  return out;
}

const hasLink = (doc) =>
  Object.keys(doc.fields || {}).some((k) => /^play/i.test(k) && String(doc.fields[k].stringValue || '').trim());

const titles = await listAll('titles', 300);
let total = 0, withLink = 0, del = 0, titlesWithEp = 0, errs = 0;
for (const t of titles) {
  const tid = String(t.name).split('/').pop();
  let eps = [];
  try { eps = await listAll(`titles/${tid}/episodes`, 300); } catch (e) { errs++; continue; }
  if (eps.length) titlesWithEp++;
  for (const d of eps) {
    total++;
    if (hasLink(d)) { withLink++; continue; }
    const ep = String(d.name).split('/').pop();
    if (DRY) { del++; if (del <= 15) console.log('would delete', tid, ep); continue; }
    let r, tries2 = 0;
    for (;;) {
      r = await fetch(`${base}/titles/${tid}/episodes/${ep}`, { method: 'DELETE', headers: H });
      if (r.status !== 429 && r.status < 500) break;
      if (++tries2 > 6) break;
      await new Promise((res) => setTimeout(res, Math.min(20000, 1500 * tries2)));
    }
    if (r.ok || r.status === 404) del++;
    else { errs++; if (errs <= 10) console.log('delete failed', tid, ep, r.status); }
  }
}
console.log('RESULT ' + JSON.stringify({ titles: titles.length, titlesWithEp, episodes: total, withLink, deleted: del, errors: errs, dry: DRY }));
