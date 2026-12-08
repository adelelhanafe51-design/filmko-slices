// tools/vkeys_export.mjs — تصدير مفاتيح الفيديو لملفات /cat/k الساكنة (167 بلا فايرستور).
// المصادر بالترتيب:
//   1) سجلات النشر catadd (فيها المفتاح: 32 بايت خام، أو blob ملفوف RSA-3072 بيتفك بـENC_KEY_B64) — مفيش Firestore.
//   2) Firestore vkeys (احتياطي؛ لو الكوتا خلصانة بيفشل بهدوء).
// اللي بيتكتب: vks = { <itemId>: "<base64 32 bytes>" }، و vk.k لو المفتاح للعنوان نفسه. المفتاح بس — مفيش أي سر تاني.
// علامة tools/vkeys_export.done بتمنع إعادة القراءة كل run؛ FORCE=1 بيتجاهلها.
import fs from 'node:fs';
import crypto from 'node:crypto';
import { createRequire } from 'node:module';
const require = createRequire(import.meta.url);
import { fsToken } from './fs.mjs';

const CAT = 'work/cat';
const FLAG = 'tools/vkeys_export.done';
if (fs.existsSync(FLAG) && process.env.FORCE !== '1') {
  console.log('VKEYS: already exported (', fs.readFileSync(FLAG, 'utf8').trim(), ') — skip');
  process.exit(0);
}

const keys = new Map();          // itemId -> base64(32)
let fromCatadd = 0, unwrapped = 0, unwrapFail = 0, fromFs = 0, bad = 0;

// ---------- 1) catadd records ----------
let priv = null;
function unwrap(b64) {
  if (priv === null) {
    try {
      const der = Buffer.from(process.env.ENC_KEY_B64 || '', 'base64');
      priv = der.length ? crypto.createPrivateKey({ key: der, format: 'der', type: 'pkcs8' }) : false;
    } catch { priv = false; }
  }
  if (!priv) return null;
  try {
    const raw = crypto.privateDecrypt({ key: priv, padding: crypto.constants.RSA_PKCS1_OAEP_PADDING, oaepHash: 'sha256' }, Buffer.from(b64, 'base64'));
    return raw.length === 32 ? raw.toString('base64') : null;
  } catch { return null; }
}

const dirs = ['catadd', 'tools/catadd'];
const seen = new Set();
for (const dir of dirs) {
  if (!fs.existsSync(dir)) continue;
  for (const f of fs.readdirSync(dir)) {
    if (!f.endsWith('.json')) continue;
    let d;
    try { d = JSON.parse(fs.readFileSync(`${dir}/${f}`, 'utf8')); } catch { continue; }
    const id = d.id || '';
    const k = d.k || '';
    if (!id || !k || seen.has(id)) continue;
    seen.add(id);
    const raw = Buffer.from(k, 'base64');
    if (raw.length === 32) { keys.set(id, k); fromCatadd++; }
    else if (raw.length > 32) {
      const u = unwrap(k);
      if (u) { keys.set(id, u); unwrapped++; } else { unwrapFail++; }
    } else { bad++; }
  }
}
console.log(`VKEYS catadd: raw=${fromCatadd} unwrapped=${unwrapped} unwrap_fail=${unwrapFail} bad=${bad}`);

// ---------- 1b) مفاتيح من إصدارات v-<id> على الحسابات التلاتة (بدون فايرستور) ----------
// كل إصدار فيه <id>.key2 = المفتاح ملفوف بـAES-256-CBC بمفتاح SEAL_KEY. بنفكّه بـopenssl محليًا.
const SEAL = process.env.SEAL_KEY || '';
const GH = process.env.GH_TOKEN || process.env.CATADD_TOKEN || '';
const REPOS = ['aaaaaaaaaaaaaana-tech/filmko-jobs', 'adelelhanafe51-design/filmko-pipeline', 'ahmedsalahes-byte/filmko-videos'];
const TMP = '/tmp/vk';
fs.mkdirSync(TMP, { recursive: true });

function ghJson(args) {
  try {
    const out = require('node:child_process').execFileSync('gh', args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], env: { ...process.env, GH_TOKEN: GH } });
    return JSON.parse(out);
  } catch { return null; }
}

function keyFromKey2(repo, id) {
  const rel = ghJson(['api', `repos/${repo}/releases/tags/v-${id}`]);
  if (!rel || !Array.isArray(rel.assets)) return null;
  const asset = rel.assets.find((a) => a.name === `${id}.key2`);
  if (!asset) return null;
  const raw = `${TMP}/${id}.key2`;
  try {
    const buf = require('node:child_process').execFileSync('gh', ['api', `repos/${repo}/releases/assets/${asset.id}`, '-H', 'Accept: application/octet-stream'],
      { maxBuffer: 1 << 20, env: { ...process.env, GH_TOKEN: GH } });
    fs.writeFileSync(raw, buf);
    const out = require('node:child_process').execFileSync('openssl', ['enc', '-d', '-aes-256-cbc', '-pbkdf2', '-pass', 'env:SEAL_KEY', '-base64', '-A', '-in', raw],
      { maxBuffer: 1 << 20, env: { ...process.env, SEAL_KEY: SEAL } });
    return out.length === 32 ? out.toString('base64') : null;
  } catch { return null; } finally { try { fs.unlinkSync(raw); } catch { } }
}

let fromRel = 0, relMiss = 0;
if (SEAL && GH) {
  // العناصر الناقصة: كل ملف k ليه vk.k/vks فاضي — نكمّلهم من الإصدار
  const need = [];
  if (fs.existsSync(`${CAT}/k`)) {
    for (const f of fs.readdirSync(`${CAT}/k`)) {
      if (!f.endsWith('.json')) continue;
      const id = f.slice(0, -5);
      if (keys.has(id)) continue;
      try {
        const d = JSON.parse(fs.readFileSync(`${CAT}/k/${f}`, 'utf8'));
        if ((d.vk && d.vk.k) || (d.vks && Object.keys(d.vks).length)) continue;
      } catch { }
      need.push(id);
    }
  }
  console.log('VKEYS releases: candidates', need.length);
  for (const id of need.slice(0, 400)) {
    for (const repo of REPOS) {
      const k = keyFromKey2(repo, id);
      if (k) { keys.set(id, k); fromRel++; break; }
    }
    if (!keys.has(id)) relMiss++;
  }
  console.log('VKEYS releases: recovered', fromRel, 'missing', relMiss);
}

// ---------- 2) Firestore vkeys (احتياطي) ----------
const sa = process.env.FIREBASE_SA || '';
if (sa) {
  try {
    const { token, project } = await fsToken(sa);
    let pageToken = '', pages = 0;
    do {
      const u = `https://firestore.googleapis.com/v1/projects/${project}/databases/(default)/documents/vkeys?pageSize=300`
        + (pageToken ? `&pageToken=${encodeURIComponent(pageToken)}` : '');
      const r = await fetch(u, { headers: { Authorization: `Bearer ${token}` } });
      if (!r.ok) { console.log('VKEYS fs: list failed', r.status, (await r.text()).slice(0, 120)); break; }
      const j = await r.json();
      pages++;
      for (const d of j.documents || []) {
        const id = d.name.split('/').pop();
        const k = d.fields?.k?.stringValue || '';
        if (k && Buffer.from(k, 'base64').length === 32 && !keys.has(id)) { keys.set(id, k); fromFs++; }
      }
      pageToken = j.nextPageToken || '';
    } while (pageToken && pages < 40);
    console.log('VKEYS fs: added', fromFs);
  } catch (e) { console.log('VKEYS fs: failed', String(e).slice(0, 80)); }
}

if (!keys.size) { console.log('VKEYS: nothing to write'); process.exit(0); }

// ---------- اكتب في ملفات العنوان ----------
const byTitle = new Map();
for (const [id, k] of keys) {
  const tid = id.replace(/s[0-9]{2}e[0-9]{3}$/, '');
  if (!byTitle.has(tid)) byTitle.set(tid, new Map());
  byTitle.get(tid).set(id, k);
}
let patched = 0, missingFile = 0;
for (const [tid, map] of byTitle) {
  let any = false;
  for (const dir of [`${CAT}/k`, `${CAT}/m`]) {
    const p = `${dir}/${tid}.json`;
    if (!fs.existsSync(p)) continue;
    let d;
    try { d = JSON.parse(fs.readFileSync(p, 'utf8')); } catch { continue; }
    const vks = { ...(d.vks || {}) };
    for (const [id, k] of map) { if (!vks[id]) vks[id] = k; }   // fill gaps only: never clobber a key the verify pass (vkeys_from_key2) already proved against the live file
    d.vks = vks;
    const own = map.get(tid);
    if (own && !(d.vk && d.vk.k)) d.vk = { ...(d.vk || {}), k: own, at: Date.now() };
    fs.writeFileSync(p, JSON.stringify(d));
    patched++; any = true;
  }
  if (!any) missingFile++;
}

let nonEmpty = 0;
const kFiles = fs.existsSync(`${CAT}/k`) ? fs.readdirSync(`${CAT}/k`).filter((f) => f.endsWith('.json')) : [];
for (const f of kFiles) {
  try {
    const d = JSON.parse(fs.readFileSync(`${CAT}/k/${f}`, 'utf8'));
    if ((d.vk && d.vk.k) || (d.vks && Object.keys(d.vks).length)) nonEmpty++;
  } catch { }
}
const line = `items=${keys.size} titles=${byTitle.size} patched=${patched} k_with_key=${nonEmpty}/${kFiles.length} no_file=${missingFile} fs=${fromFs} rel=${fromRel}`;
console.log('VKEYS', line);
// العلامة بتتكتب بس لو كل الملفات بقى فيها مفتاح أو فايرستور راضي يقرا؛ غير كده بيعيد المحاولة كل run
if (fromFs > 0 || nonEmpty >= kFiles.length) {
  try { fs.writeFileSync(FLAG, new Date().toISOString() + ' ' + line + '\n'); } catch (e) { console.log('VKEYS: flag write failed', String(e).slice(0, 60)); }
} else {
  console.log('VKEYS: incomplete - will retry on the next run (fs 429 or keys still missing)');
}
