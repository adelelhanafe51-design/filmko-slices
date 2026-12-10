// tools/queue_mirror.mjs - نسخة المستودع من طابور النشر (pqueue): المعرّف + صفحة المصدر العلنية + مستند الهدف.
// بتشتغل بس لما Firestore ترد. لو ردّت 429 مفيش كتابة خالص (الملف القديم بيفضل زي ما هو، مش بيتفضى).
// روابط التنزيل المشفّرة مش بتتكتب في المستودع: بنكتب صفحة المصدر، وfetch بيستخرج اللينك منها بنفسه.
// مخرجات: state/queue.tsv بالأعمدة اللي redo-drain بيقراها: id \t page_url \t doc_path \t referer
import fs from 'node:fs';
import { fsToken, fsClient, sealDec, strField } from './fs.mjs';

const OUT = process.env.QUEUE_MIRROR_FILE || 'state/queue.tsv';
const KEY = process.env.SEAL_KEY || '';
const CAP = Number(process.env.QUEUE_MIRROR_CAP || 3000);

const { token, project } = await fsToken(process.env.FIREBASE_SA);
const fsx = fsClient(token, project);

// رابط التنزيل -> صفحة المصدر العلنية (نفس الشكل اللي في tools/redo_queue.tsv)
export function pageOf(u) {
  try {
    const x = new URL(u);
    const p = x.pathname.split('/').filter(Boolean);
    if (p[0] !== 'download') return '';
    const rest = p.slice(3); // بعد download/<x>/<y>
    if (rest.length >= 2) return `${x.origin}/episode/${p[2]}/${rest.join('/')}`;
    return `${x.origin}/movie/${p[2]}/${rest.join('/')}`;
  } catch { return ''; }
}

let jobs = [];
try { jobs = await fsx.listDocs('pqueue', 300); } catch (e) {
  console.log('pqueue unreadable (%s) - mirror left untouched', String(e.message || e).slice(0, 80));
  process.exit(0);
}
const rows = [];
let skippedNoLink = 0;
for (const j of jobs) {
  const jid = j.name.split('/').pop();
  const jf = j.fields || {};
  if (strField(j, 'state') === 'done') continue;
  const titleId = strField(j, 'titleId') || '';
  const type = strField(j, 'type') || '';
  const cardMsg = strField(j, 'cardMsg') || '';
  let links = [];
  if (cardMsg && KEY) {
    try {
      const msg = await fsx.getDoc(`adminsupport/main/msgs/${cardMsg}`);
      const inner = sealDec(KEY, cardMsg, strField(msg, '_c') || '');
      links = (inner.card && inner.card.links) || [];
    } catch { /* كارت مقفول: من غير روابط */ }
  }
  const items = (jf.items && jf.items.arrayValue && jf.items.arrayValue.values) || [];
  for (const v of items) {
    const f = (v.mapValue && v.mapValue.fields) || {};
    const id = (f.id && f.id.stringValue) || '';
    if (!id) continue;
    if ((f.ext && f.ext.stringValue) === 'done') continue;
    const season = Number((f.season && f.season.integerValue) || 0);
    const number = Number((f.number && f.number.integerValue) || 0);
    const pick = links.find((l) => (l.s || 0) === season && (l.e || 0) === number) || (type === 'series' ? null : links[0]);
    const page = pick && pick.u ? pageOf(pick.u) : '';
    if (!page) { skippedNoLink++; continue; }
    const doc = type === 'series' && titleId && number > 0
      ? `titles/${titleId}/episodes/s${String(season).padStart(2, '0')}e${String(number).padStart(3, '0')}`
      : '';
    rows.push([id, page, doc, page].join('\t'));
  }
  if (rows.length > CAP) break;
}
if (!rows.length) { console.log('queue mirror: 0 rows (jobs=%d, no page url for %d items) - file left untouched', jobs.length, skippedNoLink); process.exit(0); }
const seen = new Set(); const uniq = rows.filter((r) => { const id = r.split('\t')[0]; if (seen.has(id)) return false; seen.add(id); return true; });
fs.mkdirSync('state', { recursive: true });
fs.writeFileSync(OUT, uniq.join('\n') + '\n');
console.log('queue mirror: %d item(s) -> %s (jobs=%d, no page url for %d)', uniq.length, OUT, jobs.length, skippedNoLink);
