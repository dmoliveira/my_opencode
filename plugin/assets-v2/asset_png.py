"""Check PNG containers and scanlines without decoding or re-encoding colors."""

import struct
import zlib


HEADER = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR"
CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
DEPTHS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
# First column, first row, column step, row step for each Adam7 pass.
ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4),
         (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


def scanlines(width, height, bits, interlaced):
    for x, y, dx, dy in ADAM7 if interlaced else ((0, 0, 1, 1),):
        columns = len(range(x, width, dx))
        if columns:
            stride = 1 + (columns * bits + 7) // 8  # Filter byte and packed pixels.
            for _ in range(y, height, dy):
                yield stride


def valid_stream(parts, rows):
    stream = zlib.decompressobj()
    remaining = 0
    # Limit both the inflated block and zlib's copy of the unconsumed input.
    # Retain only the distance to the next filter, not the decoded image.
    block = 65536
    for part in parts:
        for start in range(0, len(part), block):
            payload = part[start:start+block]
            while payload:
                pixels = stream.decompress(payload, block)
                if stream.unused_data:
                    return False
                while remaining < len(pixels):
                    stride = next(rows, None)
                    if stride is None or pixels[remaining] > 4:
                        return False
                    remaining += stride
                remaining -= len(pixels)
                payload = stream.unconsumed_tail
    return stream.eof and remaining == 0 and next(rows, None) is None


def checked_png(data, *, engine=None):
    """Return the original PNG, or a stamp-free Blender preview, only if valid."""
    if len(data) < 45 or not data.startswith(HEADER):
        return None
    width, height, depth, color, compression, filtering, interlaced = struct.unpack_from(">IIBBBBB", data, 16)
    if not (0 < width <= 16384 and 0 < height <= 16384 and width * height <= 4096**2):
        return None
    if depth not in DEPTHS.get(color, ()) or compression or filtering or interlaced > 1:
        return None
    if engine and ((width, height, depth, interlaced) != (512, 512, 8, 0) or color == 3):
        return None

    source = memoryview(data)
    parts = []
    kept = [source[:8]]
    pos = 8
    palette = image_ended = False
    for _ in range(4096):
        if pos + 12 > len(data):
            return None
        length, kind = struct.unpack_from(">I4s", data, pos)
        end = pos + 8 + length
        if not kind.isalpha() or end + 4 > len(data):
            return None
        if zlib.crc32(source[pos+4:end]) != struct.unpack_from(">I", data, end)[0]:
            return None
        # Cycles writes timings even with all render stamps disabled.
        if engine == "blender" and kind not in (b"tEXt", b"zTXt", b"iTXt", b"tIME"):
            kept.append(source[pos:end+4])
        if kind == b"IDAT":
            if image_ended or (color == 3 and not palette):
                return None
            parts.append(source[pos+8:end])
        elif kind == b"IEND":
            if length or end + 4 != len(data):
                return None
            rows = scanlines(width, height, CHANNELS[color] * depth, interlaced)
            try:
                if not valid_stream(parts, rows):
                    return None
            except zlib.error:
                return None
            return b"".join(kept) if engine == "blender" else data
        elif kind == b"PLTE":
            if palette or parts or color in (0, 4) or not 0 < length <= 768 or length % 3:
                return None
            if color == 3 and length > 3 * (1 << depth):
                return None
            palette = True
        elif pos != 8 and kind[:1].isupper():
            return None  # Duplicate IHDR or unknown critical chunk.
        elif parts:
            image_ended = True  # IDAT chunks must be contiguous.
        pos = end + 4
    return None
