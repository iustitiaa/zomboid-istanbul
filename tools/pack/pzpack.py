"""Reader for Project Zomboid .pack texture atlases: extract named sprites as PIL images.

v1 ('PZPK' magic): int version, int pages; page = name, int n, int alpha, n entries, int pngLen, png.
v0 (no magic):     int pages; page = name, int n, int alpha, n entries, png bytes, 0xDEADBEEF.
entry = name, x, y, w, h, offX, offY, frameW, frameH (strings: int len + utf8)."""
import io
import struct

from PIL import Image

END = bytes([0xEF, 0xBE, 0xAD, 0xDE])


def _s(f):
    n = struct.unpack("<i", f.read(4))[0]
    return f.read(n).decode("utf-8", "replace")


def index(path):
    """{sprite: (page_offset, png_len, x, y, w, h, ox, oy, fw, fh)}"""
    out = {}
    with open(path, "rb") as f:
        magic = f.read(4)
        if magic == b"PZPK":
            ver, npages = struct.unpack("<ii", f.read(8))
        else:
            ver, npages = 0, struct.unpack("<i", magic)[0]
        for _ in range(npages):
            _s(f)
            n, alpha = struct.unpack("<ii", f.read(8))
            ents = []
            for _ in range(n):
                name = _s(f)
                ents.append((name, struct.unpack("<8i", f.read(32))))
            if ver >= 1:
                ln = struct.unpack("<i", f.read(4))[0]
                off = f.tell()
                f.seek(ln, 1)
            else:
                off = f.tell()
                buf = bytearray()
                while True:
                    chunk = f.read(1 << 20)
                    if not chunk:
                        raise ValueError("no page terminator")
                    start = max(0, len(buf) - 3)
                    buf += chunk
                    k = buf.find(END, start)
                    if k >= 0:
                        ln = k
                        f.seek(off + k + 4)
                        break
            for name, r in ents:
                out[name] = (off, ln) + r
    return out


class Pack:
    def __init__(self, *paths):
        self.idx = {}
        for p in paths:
            for k, v in index(p).items():
                self.idx.setdefault(k, (p,) + v)
        self._pages = {}

    def get(self, name):
        if name not in self.idx:
            return None
        p, off, ln, x, y, w, h, ox, oy, fw, fh = self.idx[name]
        key = (p, off)
        if key not in self._pages:
            with open(p, "rb") as f:
                f.seek(off)
                self._pages[key] = Image.open(io.BytesIO(f.read(ln))).convert("RGBA")
        img = Image.new("RGBA", (fw, fh))
        img.paste(self._pages[key].crop((x, y, x + w, y + h)), (ox, oy))
        return img
