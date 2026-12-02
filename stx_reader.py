"""Read SW:ROTS .stx textures and measure their exact size on disk.

The extractor needs to know where a texture file ends, because the game's
segment bundles store each resource padded out to an alignment boundary.

The layout follows the format notes in jedijosh920/SWROTS-PC
(docs/modding/file-formats.md, "STX texture"): a magic, a size field, then a
run of 'BIR\\0' blocks that hold the pixels.

Most textures have one BIR block, so the file ends at the first block plus the
size in the header. A handful of icon textures carry three blocks instead, and
for those the first block starts later than usual, so the block position has
to be measured rather than assumed.
"""

import struct


MAGIC = b'STX\0'
BIR_MAGIC = b'BIR\0'

# The pixel format byte at 0x3C. The same choice also sits as a u32 at 0x08
# (3 for DXT1, 4 for DXT5), and the two always agree on the files seen.
PIXEL_FORMATS = {
    0x40: 'DXT1',
    0x52: 'DXT5',
    0x56: 'BGRA',
}


def find_bir_block(data):
    """Return the offset of the first BIR block, or None if there is none."""
    return data.find(BIR_MAGIC)


def texture_size(data):
    """Return the exact number of bytes a texture occupies, or None if it cannot be read."""
    if len(data) < 0x38 or data[:4] != MAGIC:
        return None

    first_block = find_bir_block(data)
    if first_block < 0:
        return None

    # The header's size field counts the BIR blocks, not the whole file.
    blocks_size = struct.unpack_from('<I', data, 0x34)[0]
    if blocks_size == 0:
        return None

    size = first_block + blocks_size
    if size > len(data):
        return None
    return size


def read_stx(data):
    """Parse a texture's header.

    Returns a dictionary with the width, height, pixel format, the name the
    engine looks the texture up by, and the size of the file.
    """
    if data[:4] != MAGIC:
        raise ValueError('not an stx texture')

    size = texture_size(data)
    if size is None:
        raise ValueError('stx texture has no readable BIR block')

    width = struct.unpack_from('<I', data, 0x0C)[0]
    height = struct.unpack_from('<I', data, 0x10)[0]
    fmt = PIXEL_FORMATS.get(data[0x3C], f'unknown {data[0x3C]:#04x}')
    name = data[0x40:0x60].split(b'\0')[0].decode('latin1')

    return {
        'width': width,
        'height': height,
        'format': fmt,
        'name': name,
        'size': size,
    }
