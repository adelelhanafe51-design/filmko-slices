// tools/vkey_read.mjs <titleId>
// يطبع المفتاح الرئيسي (hex، 32 بايت) من vkeys/<id>.k، أو لا شيء لو مش موجود/مش سليم.
// الغرض: إعادة تشغيل عمل منشور لازم تشفّر بنفس المفتاح اللي التطبيق شايفه، وإلا الفيديو مايتفتحش.
import { fsToken } from './fs.mjs';

const id = process.argv[2] || '';
if (!id || !process.env.FIREBASE_SA) process.exit(0);
try {
  const { token, project } = await fsToken(process.env.FIREBASE_SA);
  const u = `https://firestore.googleapis.com/v1/projects/${project}/databases/(default)/documents/vkeys/${id}`;
  const r = await fetch(u, { headers: { Authorization: 'Bearer ' + token } });
  if (!r.ok) process.exit(0);
  const j = await r.json();
  const k = j.fields?.k?.stringValue || '';
  const buf = Buffer.from(k, 'base64');
  if (buf.length !== 32) process.exit(0);
  process.stdout.write(buf.toString('hex'));
} catch {
  process.exit(0);
}
