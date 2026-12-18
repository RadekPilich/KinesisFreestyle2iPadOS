import re, struct, sys
from pathlib import Path

MAGIC0, MAGIC1, MAGIC_END = 0x0A324655, 0x9E5D5157, 0x0AB16F30
CFG_SIG_V137 = bytes.fromhex(
    "09022200010100a032"      # Configuration (34 B, 100 mA, remote wakeup)
    "090400000103010100"      # Interface 0 (HID / Boot / Keyboard)
    "09211101000122ef00"      # HID (Report len 0x00EF = 239 B)
    "07058103400001"          # Endpoint 0x81 IN (64 B, 1 ms)
)
KB_PFX   = bytes.fromhex("05010906a1018501")  # offset   0, len 67
MO_PFX   = bytes.fromhex("05010902a1018502")  # offset  67, len 79
CONS_PFX = bytes.fromhex("050c0901a1018503")  # offset 146, len 25
GAME_PFX = bytes.fromhex("05010905a1018504")  # offset 171, len 68

def load_uf2(path: Path):
    raw = bytearray(path.read_bytes())
    if len(raw) % 512:
        sys.exit("Invalid UF2: size not a multiple of 512 bytes.")
    blocks = []
    for off in range(0, len(raw), 512):
        m0, m1, flags, addr, psize, bno, nblk, fid = struct.unpack_from("<IIIIIIII", raw, off)
        mend = struct.unpack_from("<I", raw, off + 508)[0]
        if (m0, m1, mend) != (MAGIC0, MAGIC1, MAGIC_END):
            sys.exit(f"Bad UF2 magic at file offset 0x{off:x}")
        if flags & 0x1:  # not main flash
            continue
        blocks.append((off, addr, psize))
    blocks.sort(key=lambda b: b[1])
    img = bytearray()
    expect = blocks[0][1]
    for off, addr, psize in blocks:
        if addr != expect:
            sys.exit(f"Non-contiguous UF2 at 0x{addr:08x} (expected 0x{expect:08x})")
        img.extend(raw[off + 32 : off + 32 + psize])
        expect += psize
    return raw, blocks, img

def save_uf2(path: Path, raw: bytearray, blocks, img: bytearray):
    pos = 0
    for off, addr, psize in blocks:
        raw[off + 32 : off + 32 + psize] = img[pos : pos + psize]
        pos += psize
    path.write_bytes(raw)

def find_all(pattern, data, regex=False):
    if regex:
        return [m.start() for m in re.finditer(pattern, data, re.DOTALL)]
    out, start = [], 0
    while (i := data.find(pattern, start)) != -1:
        out.append(i)
        start = i + 1
    return out

if len(sys.argv) < 2:
    sys.exit("Usage: python patch_kb800.py <in.uf2> [inspect|serial|nogame|kbonly|kbcons] [out.uf2] [--nonboot]")

in_path = Path(sys.argv[1])
mode = sys.argv[2] if len(sys.argv) >= 3 else "inspect"
nonboot = "--nonboot" in sys.argv
out_args = [a for a in sys.argv[3:] if not a.startswith("--")]
raw, blocks, img = load_uf2(in_path)
base = blocks[0][1]
print(f"Loaded {len(blocks)} flash blocks, {len(img)} B, base=0x{base:08x}")

dev_hits = find_all(rb"\x12\x01\x00\x02\x00\x00\x00\x40\xea\x29\x0a\x80..\x01\x02\x03\x01", img, regex=True)
cfg_hits = find_all(CFG_SIG_V137, img)
if not cfg_hits:
    for h in find_all(rb"\x09\x21\x11\x01\x00\x01\x22..", img, regex=True):
        c0 = h - 18
        if (
            c0 >= 0
            and h + 16 <= len(img)
            and img[c0 : c0 + 2] == b"\x09\x02"
            and struct.unpack_from("<H", img, c0 + 2)[0] == 34
            and img[c0 + 9 : c0 + 11] == b"\x09\x04"
            and img[c0 + 14] == 0x03
            and img[c0 + 27 : c0 + 29] == b"\x07\x05"
        ):
            cfg_hits.append(c0)
            diffs = [
                f"+{i}: v133={img[c0+i]:02x}/v137={CFG_SIG_V137[i]:02x}"
                for i in range(34)
                if img[c0 + i] != CFG_SIG_V137[i]
            ]
            print(f"Matched v1.33 Config desc @ 0x{base+c0:08x}: {img[c0:c0+34].hex()}")
            print(f"  Diff vs v1.37: {', '.join(diffs)}")
            print(
                f"  bmAttr=0x{img[c0+7]:02x} bMaxPower={img[c0+8]*2}mA "
                f"SubClass={img[c0+15]} Protocol={img[c0+16]} "
                f"EP=0x{img[c0+29]:02x} wMaxPacketSize={struct.unpack_from('<H', img, c0+31)[0]} "
                f"bInterval={img[c0+33]} wDescLen={struct.unpack_from('<H', img, c0+25)[0]}"
            )
        else:
            print(f"Raw around HID @ 0x{base+h:08x}: {img[max(0, c0):h+16].hex()}")
rep_hits = find_all(KB_PFX, img)

print(f"Device desc hits : {[hex(base + x) for x in dev_hits]}")
print(f"Config desc hits : {[hex(base + x) for x in cfg_hits]}")
print(f"Report KB hits   : {[hex(base + x) for x in rep_hits]}")

if not dev_hits:
    print("Fallback VID:PID hits:", [hex(base + x) for x in find_all(b"\xea\x29\x0a\x80", img)])
if not cfg_hits:
    hid_hits = find_all(rb"\x09\x21\x11\x01\x00\x01\x22..", img, regex=True)
    for h in hid_hits:
        print(f"Fallback HID desc @ 0x{base+h:08x}: {img[h:h+9].hex()}")

if mode == "inspect":
    for d in dev_hits:
        print(f"  DEV bcdDevice={img[d+12]:02x}{img[d+13]:02x} (LE) iSerialNumber={img[d+16]}")
    for r in rep_hits:
        ok = (
            img[r + 66] == 0xC0
            and img[r + 67 : r + 75] == MO_PFX
            and img[r + 145] == 0xC0
            and img[r + 146 : r + 154] == CONS_PFX
            and img[r + 170] == 0xC0
            and img[r + 171 : r + 179] == GAME_PFX
            and img[r + 238] == 0xC0
        )
        print(f"  REP @ 0x{base+r:08x}: matches exact 239 B 4-collection layout = {ok}")
    sys.exit(0)

if len(dev_hits) != 1 or len(cfg_hits) != 1 or len(rep_hits) != 1:
    sys.exit("Expected exactly 1 match for each descriptor; inspect output above before patching.")

d, c, r = dev_hits[0], cfg_hits[0], rep_hits[0]
assert min(d, c, r) >= 0x100, "Refusing to patch inside boot2 region!"
assert img[r + 67 : r + 75] == MO_PFX and img[r + 146 : r + 154] == CONS_PFX and img[r + 171 : r + 179] == GAME_PFX
assert img[r + 66] == img[r + 145] == img[r + 170] == img[r + 238] == 0xC0

# All patch modes fix iSerialNumber = 0
img[d + 16] = 0x00

if mode == "nogame":
    struct.pack_into("<H", img, c + 25, 171)  # 0x00AB: KB + Mouse + Consumer
elif mode == "kbonly":
    struct.pack_into("<H", img, c + 25, 67)   # 0x0043: KB only
elif mode == "kbcons":
    img[r + 67 : r + 92] = img[r + 146 : r + 171]  # relocate Consumer (25 B) after KB
    struct.pack_into("<H", img, c + 25, 92)        # 0x005C: KB + Consumer
elif mode != "serial":
    sys.exit(f"Unknown mode: {mode}")

if nonboot:
    img[c + 15] = 0x00  # bInterfaceSubClass = None
    img[c + 16] = 0x00  # bInterfaceProtocol = None

out_path = Path(out_args[0]) if out_args else in_path.with_stem(f"{in_path.stem}_{mode}{'_nb' if nonboot else ''}")
save_uf2(out_path, raw, blocks, img)
print(f"Wrote {out_path} (iSerialNumber=0, wDescriptorLength={struct.unpack_from('<H', img, c + 25)[0]}, SubClass={img[c+15]}, Protocol={img[c+16]})")