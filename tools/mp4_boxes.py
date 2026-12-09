#!/usr/bin/env python3
# tools/mp4_boxes.py <file> - هل ملف mp4 كامل؟
# بيقرا صناديق المستوى الأول ويجمع أحجامها المعلنة. لو المجموع أكبر من حجم الملف،
# يبقى النقل اتقطع في النص: الصندوق (غالبًا mdat) بيقول حجم أكبر من اللي موجود.
# الميزة إنه مش معتمد على Content-Length ولا على moov: بيحكم من الملف نفسه.
# exit 0 = كامل | 3 = مقطوع | 4 = مش mp4 مفهوم
import sys, struct, os

def boxes(path):
    size = os.path.getsize(path)
    out, off, bad = [], 0, None
    with open(path, 'rb') as f:
        while off + 8 <= size:
            f.seek(off)
            hdr = f.read(16)
            if len(hdr) < 8:
                break
            bsz, typ = struct.unpack('>I4s', hdr[:8])
            typ = typ.decode('latin1')
            hlen = 8
            if bsz == 1:
                if len(hdr) < 16: break
                bsz = struct.unpack('>Q', hdr[8:16])[0]; hlen = 16
            elif bsz == 0:
                bsz = size - off
            if bsz < hlen:
                bad = (typ, bsz); break
            out.append((typ, off, bsz))
            off += bsz
    return size, out, bad, off

def main():
    p = sys.argv[1]
    size, bx, bad, walked = boxes(p)
    if bad:
        print(f"boxes: bad header at {bad[0]} (size {bad[1]}) - not a readable mp4")
        return 4
    if not bx:
        print("boxes: none - not an mp4")
        return 4
    total = sum(b[2] for b in bx)
    names = ",".join(b[0] for b in bx[:8])
    if total > size:
        print(f"boxes: TRUNCATED - boxes declare {total} bytes, file is {size} bytes (missing {total-size}); top: {names}")
        return 3
    print(f"boxes: complete - {size} bytes, boxes {total}, walked {walked}; top: {names}")
    return 0

if __name__ == '__main__':
    try:
        sys.exit(main())
    except FileNotFoundError:
        print(f"boxes: no such file {sys.argv[1]}"); sys.exit(4)
    except Exception as e:
        print(f"boxes: cannot read {sys.argv[1]} ({e.__class__.__name__}: {e})"); sys.exit(4)
