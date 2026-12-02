"""Read SW:ROTS .msh meshes and measure their exact size on disk.

The extractor needs to know where a mesh file ends, because the game's segment
bundles store each resource padded out to an alignment boundary. This module
parses a mesh far enough to find its real length.

The layout follows the format notes in jedijosh920/SWROTS-PC
(docs/modding/file-formats.md, "Character meshes"), which describe the file as
a magic, a version, a header, an array of models, and then one bool per mesh.
That trailing block of bools is why a mesh is a few bytes longer than the
point where its models end.
"""

import struct


MAGIC = 0xF8C203A1


class Reader:
    """Sequential reader for the game's archive types."""

    def __init__(self, data):
        self.data = data
        self.pos = 0
        self.version = 0

    def u32(self):
        v, = struct.unpack_from('<I', self.data, self.pos)
        self.pos += 4
        return v

    def i32(self):
        v, = struct.unpack_from('<i', self.data, self.pos)
        self.pos += 4
        return v

    def u16(self):
        v, = struct.unpack_from('<H', self.data, self.pos)
        self.pos += 2
        return v

    def s16(self):
        v, = struct.unpack_from('<h', self.data, self.pos)
        self.pos += 2
        return v

    def f32(self):
        v, = struct.unpack_from('<f', self.data, self.pos)
        self.pos += 4
        return v

    def b32(self):
        """A bool in this format is stored in four bytes."""
        return self.u32()

    def raw(self, n):
        b = self.data[self.pos:self.pos + n]
        self.pos += n
        return b

    def string(self):
        n = self.u32()
        return self.raw(n)

    def tarray(self, elem_fn):
        """An array is a capacity, a count, then the elements."""
        cap = self.i32()
        count = self.i32()
        return [elem_fn(self) for _ in range(count)]


def read_msh(data):
    """Parse a mesh and return its structure.

    The returned dictionary has 'version', 'header', 'models' and 'size', where
    'size' is the number of bytes the mesh actually occupies.
    """
    r = Reader(data)
    magic = r.u32()
    if magic != MAGIC:
        raise ValueError(f'not a mesh (magic {magic:#08x})')
    version = r.u32()
    r.version = version

    header = r.tarray(lambda ar: {
        'name': ar.string(),
        'names': ar.tarray(lambda a2: a2.string()),
    })

    models = r.tarray(lambda ar: _read_model(ar))

    # The file ends with one bool per mesh.
    mesh_flags = []
    if version >= 0x5202F:
        for model in models:
            mesh_flags.append([r.b32() for _ in model['meshes']])

    return {
        'version': version,
        'header': header,
        'models': models,
        'mesh_flags': mesh_flags,
        'size': r.pos,
    }


def mesh_size(data):
    """Return the exact number of bytes a mesh occupies, or None if it cannot be read."""
    try:
        return read_msh(data)['size']
    except Exception:
        return None


def _read_model(ar):
    m = {}
    m['name'] = ar.string()
    m['b5d'] = ar.b32()
    m['meshes'] = ar.tarray(lambda a2: _read_mesh(a2))
    if ar.version < 0x48001:
        raise NotImplementedError('legacy bones')
    m['bones'] = ar.tarray(lambda a2: _read_bone(a2))
    m['matrix'] = ar.raw(48)
    if ar.version >= 0x9000F:
        m['matrix2'] = ar.raw(48)
    if ar.version >= 0x52030:
        m['flags'] = ar.tarray(lambda a2: a2.b32())
    return m


def _read_bone(ar):
    name_bytes = ar.raw(32)
    name = name_bytes.split(b'\0')[0].decode('latin1')
    return {
        'name': name,
        'matrix': ar.raw(48),
        'parent': ar.s16(),
    }


def _read_mesh(ar):
    me = {}
    name_bytes = ar.raw(32)
    me['name'] = name_bytes.split(b'\0')[0].decode('latin1')
    me['centre'] = ar.raw(12)
    me['radius'] = ar.f32()
    if ar.version < 0x5203C:
        raise NotImplementedError('mesh before 0x5203C')
    me['b5e'] = ar.b32()
    me['b5c'] = ar.b32()
    me['b5d'] = ar.b32()
    me['b5f'] = ar.b32()
    me['colour'] = ar.u32()
    me['i6c'] = ar.i32()
    me['b67'] = ar.b32()
    me['body'] = _read_body(ar)
    me['bmin'] = ar.raw(12)
    me['bmax'] = ar.raw(12)
    me['b63'] = ar.b32()
    if ar.version >= 0x52049 and me['b63']:
        me['pairs'] = ar.tarray(lambda a2: [a2.u32(), a2.u32()])
        me['x120'] = ar.raw(12)
        me['x12c'] = ar.raw(12)
    me['b64'] = ar.b32()
    if ar.version >= 0x90007:
        me['b65'] = ar.b32()
    return me


def _read_body(ar):
    b = {}
    b['newFormat'] = ar.b32()
    if not b['newFormat']:
        raise NotImplementedError('legacy mesh body')
    ar.tarray(lambda a2: None)
    if ar.version < 0x90003:
        raise NotImplementedError('mesh body before 0x90003')
    b['groups'] = ar.tarray(lambda a2: _read_group(a2))
    b['textures'] = _read_string_table(ar)
    if ar.version >= 0x90008:
        b['materials'] = _read_string_table(ar)
    else:
        b['materials'] = None
    ar.tarray(lambda a2: None)
    b['attachments'] = ar.tarray(lambda a2: _read_attachment(a2))
    return b


def _read_string_table(ar):
    t = {}
    t['total'] = ar.u32()
    t['x'] = ar.u32()
    t['used'] = ar.u32()
    t['offsets'] = ar.tarray(lambda a2: a2.u32())
    t['text'] = ar.raw(t['used'])
    names = []
    for off in t['offsets']:
        end = t['text'].index(b'\0', off)
        names.append(t['text'][off:end].decode('latin1'))
    t['names'] = names
    return t


def _read_group(ar):
    g = {}
    g['flags'] = ar.u32()
    g['colour'] = ar.u32()
    g['f8'] = ar.f32()
    g['fc'] = ar.f32()
    g['u72'] = ar.raw(1)[0]
    g['material'] = _read_material(ar)
    g['render'] = _read_render_data(ar)
    return g


def _read_material(ar):
    mat = {}
    mat['shader'] = ar.u32()
    layers = []
    for _ in range(4):
        layers.append({
            'u8': ar.raw(1)[0],
            'uv': [ar.s16() for _ in range(4)],
            'texture': ar.u32(),
        })
    mat['layers'] = layers
    return mat


def _read_render_data(ar):
    r = {}
    r['present'] = ar.b32()
    if not r['present']:
        return r
    r['format'] = ar.raw(35)
    stride = r['format'][0x22]
    count = ar.i32()
    r['count'] = count
    r['stride'] = stride
    r['vertices'] = ar.raw(count * stride)
    r['prims'] = ar.tarray(lambda a2: _read_prim(a2))
    return r


def _read_prim(ar):
    p = {}
    p['palette'] = ar.tarray(lambda a2: a2.u16())
    p['indices'] = ar.tarray(lambda a2: a2.u16())
    p['b22'] = ar.b32()
    p['b23'] = ar.b32()
    p['u18'] = ar.u16()
    if ar.version >= 0x9001C:
        p['s20'] = ar.s16()
    else:
        p['s20'] = None
    if ar.version > 0x90014:
        p['u1c'] = ar.u32()
    else:
        p['u1c'] = None
    return p


def _read_attachment(ar):
    return {
        'type': ar.u32(),
        'i': ar.i32(),
        'm': ar.raw(48),
    }
