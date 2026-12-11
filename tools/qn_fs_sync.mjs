// tools/qn_fs_sync.mjs - نسخة تانية من أرقام الـ qn في فايرستور (titles/<id>.qn).
// best-effort بالكامل: لو فايرستور رد 429 أو أي فشل، بنطبع سطر وبنكمل من غير ما نعطّل أي حاجة.
// المصدر الأساسي يفضل /cat/qn.json؛ ده مجرد نسخة، ومفيش حاجة في التطبيق بتعتمد عليه.
import crypto from 'node:crypto';
import fs from 'node:fs';

const b64u = (b) => Buffer.from(b).toString('base64url');

async function accessToken(sa) {
  const now = Math.floor(Date.now() / 1000);
  const h = b64u(JSON.stringify({ alg: 'RS256', typ: 'JWT' }));
  const p = b64u(JSON.stringify({
    iss: sa.client_email,
    scope: 'https://www.googleapis.com/auth/datastore',
    aud: 'https://oauth2.googleapis.com/token',
    iat: now, exp: now + 3600,
  }));
  const s = crypto.createSign('RSA-SHA256').update(`${h}.${p}`).sign(sa.private_key, 'base64url');
  const r = await fetch('https://oauth2.googleapis.com/token', {
    method: 'POST',
    headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
    body: new URLSearchParams({ grant_type: 'urn:ietf:params:oauth:grant-type:jwt-bearer', assertion: `${h}.${p}.${s}` }),
  });
  if (!r.ok) throw new Error('token http ' + r.status);
  return (await r.json()).access_token;
}

export async function syncQn(mapFile) {
  const raw = process.env.FIREBASE_SA;
  if (!raw) { console.log('qn->firestore: skipped (no FIREBASE_SA)'); return; }
  let sa = null, map = null;
  try { sa = JSON.parse(raw); } catch { try { sa = JSON.parse(fs.readFileSync(raw, 'utf8')); } catch { /* below */ } }
  if (!sa || !sa.client_email) { console.log('qn->firestore: skipped (bad FIREBASE_SA)'); return; }
  try { map = JSON.parse(fs.readFileSync(mapFile, 'utf8')).qn || {}; } catch { console.log('qn->firestore: skipped (no map file)'); return; }
  const ids = Object.entries(map)
    .map(([n, rec]) => ({ n: Number(n), id: rec && rec.id }))
    .filter((x) => x.id && x.n > 0);
  if (!ids.length) { console.log('qn->firestore: nothing to write'); return; }

  let tok;
  try { tok = await accessToken(sa); } catch (e) { console.log('qn->firestore: no token (%s) - skipped', e.message); return; }

  const base = `https://firestore.googleapis.com/v1/projects/${sa.project_id}/databases/(default)/documents`;
  let ok = 0, failed = 0, lastErr = '';
  for (let i = 0; i < ids.length; i += 400) {
    const chunk = ids.slice(i, i + 400);
    const body = {
      writes: chunk.map((x) => ({
        update: { name: `${base}/titles/${x.id}`, fields: { qn: { integerValue: String(x.n) } } },
        updateMask: { fieldPaths: ['qn'] },
      })),
    };
    try {
      const r = await fetch(`${base}:commit`, {
        method: 'POST',
        headers: { Authorization: 'Bearer ' + tok, 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      });
      if (r.ok) { ok += chunk.length; continue; }
      failed += chunk.length; lastErr = 'http ' + r.status;
    } catch (e) { failed += chunk.length; lastErr = e.message; }
  }
  console.log('qn->firestore: written=%d failed=%d%s', ok, failed, failed ? ` (${lastErr})` : '');
}
