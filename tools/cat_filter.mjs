// tools/cat_filter.mjs - يطبق قائمة الإسقاط tools/cat_remove.json على الكتالوج الاستاتيك قبل النشر،
// وبيرفع الإسقاط تلقائيًا لأي عمل رجع في catadd (اتنشر من جديد) — فالإسقاط مؤقت ومش بيمنع إعادة النشر.
// الملف نفسه هو اللي بيتعدل (بيت commmit مع الـrun)، والرجوع في git بيمسح الإسقاط كله.
import fs from 'node:fs';

const P = 'tools/cat_remove.json';
const read = (f) => { try { return JSON.parse(fs.readFileSync(f, 'utf8')); } catch { return null; } };
const state = read(P) || { v: 1, ids: [], at: 0, note: 'ids dropped from the static catalog; removed automatically when the id shows up in catadd again' };
let ids = Array.isArray(state.ids) ? state.ids.slice() : [];

// أعمال اتنشرت من جديد (catadd) بتخرج من قائمة الإسقاط: الحارس شافها ورجّعها
const dir = process.argv[2] || 'catadd';
let back = [];
try {
  for (const f of fs.readdirSync(dir).filter((x) => /^catadd-.*\.json$/.test(x))) {
    const a = JSON.parse(fs.readFileSync(`${dir}/${f}`, 'utf8'));
    for (const id of [a.id, a.doc && a.doc.split('/').pop()].filter(Boolean)) {
      if (ids.includes(id)) { ids = ids.filter((x) => x !== id); back.push(id); }
    }
  }
} catch { /* مفيش catadd: مفيش رجوع */ }

// تصفية الكتالوج المبني قبل النشر
const idxPath = 'work/cat/index.json';
let dropped = [];
try {
  const idx = JSON.parse(fs.readFileSync(idxPath, 'utf8'));
  if (Array.isArray(idx.titles) && ids.length) {
    const before = idx.titles.length;
    idx.titles = idx.titles.filter((t) => {
      const hit = ids.includes(t.id);
      if (hit) dropped.push(t.id);
      return !hit;
    });
    if (idx.titles.length !== before) {
      fs.writeFileSync(idxPath, JSON.stringify(idx));
      // ملف /cat/e/<id>.json بيفضل موجود من نسخة قديمة، بس مش مُشار إليه من الفهرس، فمش بيظهر ولا بيشتغل
    }
  }
} catch { /* مفيش كتالوج مبني في الـrun ده: التصفية بتحصل في بناء الكتالوج */ }

const changed = back.length || JSON.stringify(ids) !== JSON.stringify(state.ids || []);
if (changed) {
  state.ids = ids; state.at = Date.now();
  fs.writeFileSync(P, JSON.stringify(state, null, 0) + '\n');
}
console.log('drop list: %d id(s) %s | removed from this build: %d | back in catadd (un-dropped): %s',
  ids.length, ids.length ? JSON.stringify(ids) : '[]', dropped.length, back.length ? JSON.stringify(back) : 'none');
if (changed) console.log('cat_remove.json changed (commit it)');
