#!/usr/bin/env python3
"""Read a SW:ROTS level PAK (res_<level>.pak) and list or extract what is inside.

The PAK format was worked out by the people of jedijosh920/SWROTS-PC. See
their notes in src/game/pak.cpp of that project.

A PAK is one long stream of entries. Every entry starts with a small header
that points back at itself, so the entries can be found by walking through the
file without needing to know where the leading tables end.
"""
import struct
import os
import argparse

# The type numbers the game uses for the files it cares about.
TYPE_NAMES = {
    0: "stx",   # texture
    4: "msh",   # mesh
    10: "bnm",  # animation
    31: "xbl_xml",  # compiled event tree xml
    38: "xml",  # class definition xml
}

HDR = 0x18  # bytes of header before the file name
TAIL = 0x18  # bytes of header after the file name
KFIXED = HDR + TAIL  # header size without the name


def u32(data, p):
    return struct.unpack_from('<I', data, p)[0]


def parse_pak(path):
    """Return the whole file, the memory image location and a list of entries."""
    data = open(path, 'rb').read()
    length = len(data)
    image_block = u32(data, 0x14) if length >= 0x18 else 0
    image_block_size = u32(data, 0x18) if length >= 0x1c else 0

    entries = []
    for p in range(0, length - KFIXED - 4 + 1):
        # An entry header is only valid if it says it starts here.
        if u32(data, p + 4) != p:
            continue
        h = data[p:]
        flag = u32(h, 0)
        entry_size = u32(h, 8)
        manual = u32(h, 16)
        name_length = u32(h, 20)
        if flag > 1 or manual > 1:
            continue
        if name_length < 4 or name_length > 200:
            continue
        name_end = p + HDR + name_length
        if name_end + TAIL > length:
            continue
        if entry_size < KFIXED + name_length:
            continue
        if p + entry_size > length:
            continue
        name_bytes = h[HDR:HDR + name_length]
        n = 0
        printable = True
        for b in name_bytes:
            if b == 0:
                break
            if b < 0x20 or b >= 0x7F:
                printable = False
                break
            n += 1
        if not printable or n < 4:
            continue
        tail = h[HDR + name_length:]
        tail_flag = u32(tail, 0)
        tail_seg = u32(tail, 4)
        if tail_flag > 1 or tail_seg > 1:
            continue
        type_id = u32(tail, 8)
        seg_index = struct.unpack_from('<i', tail, 12)[0]
        img_off = struct.unpack_from('<i', tail, 16)[0]
        img_size = struct.unpack_from('<i', tail, 20)[0]

        name = name_bytes[:n].decode('latin1')
        dot = name.rfind('.')
        if dot != -1:
            # The game marks some xml files with a prefix in the extension.
            # Drop it so the file gets a normal name on disk.
            if name[dot + 1:dot + 5] == 'xbl_':
                name = name[:dot + 1] + name[dot + 5:]
            elif name[dot + 1:dot + 4] == 'xb_':
                name = name[:dot + 1] + name[dot + 4:]

        # The file data sits right after the header.
        data_offset = p + HDR + name_length + TAIL
        raw_size = u32(h, 12)
        if manual and raw_size == 0:
            raw_size = entry_size - (KFIXED + name_length)
        if data_offset + raw_size > p + entry_size:
            raw_size = 0

        entries.append({
            'offset': p,
            'size': entry_size,
            'type_id': type_id,
            'type': TYPE_NAMES.get(type_id, 'unk%02x' % type_id),
            'data_offset': data_offset,
            'raw_size': raw_size,
            'image_offset': img_off,
            'image_size': img_size,
            'segmented': tail_seg == 1,
            'segment_index': seg_index,
            'manual': manual == 1,
            'flag': flag,
            'name': name,
        })
    return data, image_block, image_block_size, entries


def entry_data(data, image_block, entry):
    """Return the bytes of one entry.

    Some entries point into the big memory image at the end of the PAK, the
    rest hold their data straight after their own header.
    """
    if entry['image_offset'] >= 0 and entry['image_size'] > 0:
        off = image_block + entry['image_offset']
        size = entry['image_size']
    else:
        off = entry['data_offset']
        size = entry['raw_size']
    return data[off:off + size]


def main():
    ap = argparse.ArgumentParser(description='List/extract SW:ROTS PAK entries')
    ap.add_argument('pak', help='path to a .pak file')
    ap.add_argument('-x', '--extract', metavar='DIR', help='extract all entries with data to DIR')
    ap.add_argument('-t', '--type', help='only show entries of this type (msh, stx, bnm, ...)')
    ap.add_argument('-v', '--verbose', action='store_true')
    args = ap.parse_args()

    data, image_block, image_block_size, entries = parse_pak(args.pak)
    print('PAK: %s  size=%d  image_block=0x%x size=0x%x' % (
        args.pak, len(data), image_block, image_block_size))
    print('entries found: %d' % len(entries))
    print()

    count = 0
    for e in entries:
        if args.type and e['type'] != args.type:
            continue
        count += 1
        has_data = (e['raw_size'] > 0 and not e['segmented']) or (e['image_offset'] >= 0 and e['image_size'] > 0)
        print('  %08x  size=%7d raw=%7d imgOff=%+d imgSz=%7d %s%s %s' % (
            e['offset'], e['size'], e['raw_size'], e['image_offset'], e['image_size'],
            e['type'], ' (seg)' if e['segmented'] else '', e['name']))
        if args.verbose and has_data:
            payload = entry_data(data, image_block, e)
            print('         first16: %s' % ' '.join('%02x' % b for b in payload[:16]))

    print()
    print('matching entries with data: %d' % count)

    if args.extract:
        os.makedirs(args.extract, exist_ok=True)
        extracted = 0
        for e in entries:
            if args.type and e['type'] != args.type:
                continue
            has_data = (e['raw_size'] > 0 and not e['segmented']) or (e['image_offset'] >= 0 and e['image_size'] > 0)
            if not has_data:
                continue
            payload = entry_data(data, image_block, e)
            outpath = os.path.join(args.extract, e['name'])
            os.makedirs(os.path.dirname(outpath), exist_ok=True)
            with open(outpath, 'wb') as f:
                f.write(payload)
            extracted += 1
        print('extracted %d files to %s' % (extracted, args.extract))


if __name__ == '__main__':
    main()
