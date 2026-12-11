// tools/unseal_bkpass.js - يفتح ختم كلمة سر النسخ اللي التطبيق كتبه (tools/bkpass.sealed).
// الصيغة زي Seal في التطبيق: "1.1." + base64url(iv12 + ciphertext + tag16)، AES-256-GCM، AAD = "bkpass".
// المفتاح = SEAL_KEY (سر في نفس المستودع). مفيش طباعة للقيمة: بتتحط في GITHUB_ENV مقنّعة.
const crypto = require("crypto"), fs = require("fs");
const key = Buffer.from(process.env.SEAL_KEY || "", "base64");
if (key.length !== 32) { console.error("SEAL_KEY مش موجود أو مش 32 بايت"); process.exit(1); }
let raw = "";
try { raw = fs.readFileSync("tools/bkpass.sealed", "utf8").trim(); } catch (e) { raw = ""; }
if (!raw) { console.error("مفيش كلمة سر مختومة في المستودع — اضغط «فعّل الباك أب على السيرفر» في التطبيق الأول"); process.exit(2); }
const parts = raw.split(".");
if (parts.length !== 3 || parts[0] !== "1") { console.error("صيغة الملف غلط"); process.exit(3); }
const buf = Buffer.from(parts[2].replace(/-/g, "+").replace(/_/g, "/"), "base64");
const iv = buf.subarray(0, 12), ct = buf.subarray(12);
try {
  const d = crypto.createDecipheriv("aes-256-gcm", key, iv);
  d.setAAD(Buffer.from("bkpass"));
  d.setAuthTag(ct.subarray(ct.length - 16));
  const out = Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]);
  const p = (JSON.parse(out.toString()).p || "").trim();
  if (p.length < 8) { console.error("كلمة السر قصيرة"); process.exit(4); }
  console.log("::add-mask::" + p);
  fs.appendFileSync(process.env.GITHUB_ENV, "BACKUP_PASSPHRASE=" + p + "\n");
  console.log("كلمة السر اتفكت (" + p.length + " حرف)");
} catch (e) { console.error("فك الختم فشل — المفتاح مش مطابق أو الملف اتغيّر"); process.exit(5); }
