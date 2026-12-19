from struct import pack


def pgs_sample() -> bytes:
    """Display a white 32x8 rectangle for two seconds on a 128x72 canvas."""
    def segment(kind: int, data: bytes = b"", pts: int = 0) -> bytes:
        return pack(">2sIIBH", b"PG", pts, 0, kind, len(data)) + data

    # Start an epoch with one object in window 0, then clear it.
    show = pack(">HHBHBBBB", 128, 72, 0x20, 0, 0x80, 0, 0, 1)
    show += pack(">HBBHH", 0, 0, 0, 48, 56)
    clear = pack(">HHBHBBBB", 128, 72, 0x20, 1, 0, 0, 0, 0)
    window = pack(">BBHHHH", 1, 0, 48, 56, 32, 8)
    palette = bytes([0, 0, 1, 235, 128, 128, 255])  # opaque white at index 1
    pixels = bytes([0, 0x80 | 32, 1, 0, 0]) * 8  # run, end of line
    bitmap = pack(">HH", 32, 8) + pixels
    obj = pack(">HBB", 0, 0, 0xC0) + len(bitmap).to_bytes(3, "big") + bitmap
    return (
        segment(0x16, show)
        + segment(0x17, window)
        + segment(0x14, palette)
        + segment(0x15, obj)
        + segment(0x80)
        + segment(0x16, clear, 180_000)
        + segment(0x80, pts=180_000)
    )
