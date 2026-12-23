"""Linux F01 download using the read requests in Lyli lib/camera.cpp.
Run with --all for the entire roll or without arguments for the last entry.
Requires Linux x86-64 sg access. No camera writes or deletes.
"""

import os, ctypes as c, fcntl, struct, pathlib

P = pathlib.Path
sg = next(
    (
        p
        for p in P("/sys/class/scsi_generic").glob("sg*")
        if (p / "device/vendor").read_text().strip() == "Lytro"
        and (p / "device/model").read_text().strip() == "8GB Camera"
    ),
    None,
)
if sg is None:
    raise SystemExit(
        "Connect and power on an 8 GB Lytro F01. Linux must expose a SCSI generic device."
    )
fd = os.open("/dev/" + sg.name, os.O_RDWR)
fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def cmd(op, k=0, n=0, data=b""):
    a = c.create_string_buffer(bytes([op, 0, k, 0, 0, n]) + bytes(6))
    s = c.create_string_buffer(64)
    z = 65536 if op != 194 else len(data)
    b = c.create_string_buffer(data, max(z, 1))
    h = bytearray(
        struct.pack(
            "@iiBBHI PPP IIIiP BBBB HHiII",
            83,
            -3 if op != 194 else (-2 if data else -1),
            12,
            64,
            0,
            z,
            c.addressof(b),
            c.addressof(a),
            c.addressof(s),
            10000,
            0,
            0,
            0,
            0,
            *([0] * 9),
        )
    )
    fcntl.ioctl(fd, 0x2285, h)
    if h[64] or any(h[68:72]):
        raise IOError((h[64:72].hex(), s.raw[:16].hex()))
    return b.raw[: z - struct.unpack_from("i", h, 72)[0]]


def get(k, path=""):
    cmd(194, k, data=path.encode() + b"\0" if path else b"")
    cmd(198)
    out = bytearray()
    for i in range(256):
        b = cmd(196, 1, i)
        out.extend(b)
        if len(b) < 65536:
            return bytes(out)
    raise IOError("oversize")


def copy_pair(base, dest):
    import json

    dest.parent.mkdir(exist_ok=True)
    for ext in [".RAW", ".TXT"]:
        f = dest.with_suffix(ext)
        if f.exists() and f.stat().st_size >= (16137600 if ext == ".RAW" else 1):
            continue
        b = get(1, base + ext)
        if ext == ".RAW" and len(b) < 16137600:
            raise IOError((base, len(b)))
        if ext == ".TXT":
            json.JSONDecoder().raw_decode(b.decode(errors="replace"))
        tmp = f.with_suffix(ext + ".part")
        tmp.write_bytes(b)
        tmp.replace(f)
    print(dest, flush=True)


if __name__ == "__main__":
    import sys

    root = P(__file__).resolve().parent
    info = get(0)
    serial = info[256:512].split(b"\0")[0]
    if not serial:
        raise SystemExit("Missing serial number")
    marker = root / ".camera-id"
    if not marker.exists():
        with marker.open("xb") as out:
            out.write(serial)
    if marker.read_bytes() != serial:
        raise SystemExit("Different camera. Use a separate library.")
    l = get(2)
    size, count = struct.unpack_from("<II", l, 4)
    print("Camera photos:", (len(l) - 12 - count * 8) // size)
    for off in reversed(range(12 + count * 8, len(l) - size + 1, size)):
        d, f, di, fi = struct.unpack_from("<8s8sII", l, off)
        if d.rstrip(b"\0") != b"PHOTO" or f.rstrip(b"\0") != b"IMG_":
            raise ValueError("Unknown layout")
        name = f"IMG_{fi:04d}"
        folder = root / "fotos"
        if not list(folder.glob(f"foto_*_{di}_{name}.TXT")):
            num = (
                max(
                    [int(x.name.split("_")[1]) for x in folder.glob("foto_*.RAW")] + [0]
                )
                + 1
            )
            copy_pair(
                rf"I:\DCIM\{di}PHOTO\{name}", folder / f"foto_{num:03d}_{di}_{name}"
            )
        if "--all" not in sys.argv:
            break
    for i in range(62):
        name = f"MOD_{i:04d}"
        copy_pair("C:\\T1CALIB\\" + name, root / "calib" / name)
