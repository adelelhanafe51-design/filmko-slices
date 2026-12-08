// tools/ep_purge_list.mjs — يمسح مستندات حلقات محددة من غير أي قراءة (القراءة 429).
// القايمة tools/purge_list.json = [{tid, ep}] اتبنت من الكتالوج الثابت، ومتشيّك عليها إن مفيش
// إصدار v-<tid><ep> في أي حساب — يعني الحلقة ملهاش فيديو أصلاً.
import { readFileSync } from 'node:fs';
import { fsToken } from './fs.mjs';

const { token, project } = await fsToken(process.env.FIREBASE_SA);
const base = `https://firestore.googleapis.com/v1/projects/${project}/databases/(default)/documents`;
const list = JSON.parse(readFileSync('tools/purge_list.json', 'utf8'));
let ok = 0, fail = 0;
for (const x of list) {
  const path = `titles/${x.tid}/episodes/${x.ep}`;
  let r, tries = 0;
  for (;;) {
    r = await fetch(`${base}/${path}`, { method: 'DELETE', headers: { Authorization: `Bearer ${token}` } });
    if (r.status !== 429 && r.status < 500) break;
    if (++tries > 6) break;
    await new Promise((res) => setTimeout(res, 1500 * tries));
  }
  if (r.ok || r.status === 404) ok++;
  else { fail++; if (fail <= 10) console.log('fail', path, r.status); }
}
console.log('RESULT ' + JSON.stringify({ targets: list.length, deleted: ok, failed: fail }));
