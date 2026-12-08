import struct
def find_box(b, name, start=0, end=None):
    end = len(b) if end is None else end
    i = start
    while i + 8 <= end:
        size = struct.unpack('>I', b[i:i+4])[0]
        typ = b[i+4:i+8]
        if size == 1:
            size = struct.unpack('>Q', b[i+8:i+16])[0]
            hdr = 16
        else:
            hdr = 8
        if size == 0: size = end - i
        if typ == name:
            return i + hdr, i + size
        i += size if size >= 8 else 8
    return None, None
def duration(b):
    # descend moov -> mvhd
    i, e = find_box(b, b'moov')
    if i is None: return None
    j, k = find_box(b, b'mvhd', i, e)
    if j is None: return None
    ver = b[j]
    if ver == 1:
        timescale = struct.unpack('>I', b[j+20:j+24])[0]
        dur = struct.unpack('>Q', b[j+24:j+32])[0]
    else:
        timescale = struct.unpack('>I', b[j+12:j+16])[0]
        dur = struct.unpack('>I', b[j+16:j+20])[0]
    return (dur / timescale) if timescale else None
