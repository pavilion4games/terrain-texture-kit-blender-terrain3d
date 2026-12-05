# Image processing shared by the preview and the export: reading the source maps, Terrain3D packing,
# PNG / DDS writers, Godot import settings.
#
# Terrain3D (docs: texture_prep, and Terrain3DUtil.pack_image) wants per texture two RGBA files:
#   albedo_height: RGB albedo (sRGB), A height (white = high, stretched over 0..1)
#   normal_rough:  RGB normal (OpenGL, +Y) shortened by the AO, A roughness
# AO: the unit normal is scaled by sqrt(ao) * 0.5 + 0.5; Terrain3D's shader reads it back from the length.
# Every albedo file the same size and format, every normal file the same size and format.
import os
import struct
import zlib

import bpy
import numpy as np

LUMA = np.array([0.2126, 0.7152, 0.0722], np.float32)
DEFAULT_ROUGH = 0.9


def rel(path):
    """Path relative to the saved .blend ('//...'), so the .blend + textures folder can be moved / shared."""
    if not path or not bpy.data.filepath:
        return path
    try:
        return bpy.path.relpath(path).replace('\\', '/')    # forward slashes: also valid on Linux / macOS
    except ValueError:                 # other drive on Windows
        return path


# ------------------------------------------------------------------ reading
def raw_colorspace(img):
    for cs in ('Non-Color', 'Raw', 'Generic Data'):
        try:
            img.colorspace_settings.name = cs
            return
        except TypeError:
            continue


def read(path):
    """Raw pixel values (no colour conversion), float32 (h, w, 4), Blender order (bottom row first)."""
    img = bpy.data.images.load(path, check_existing=False)
    try:
        raw_colorspace(img)
        w, h = img.size
        if not w or not h:
            raise RuntimeError(f'cannot read {path}')
        a = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(a)
        return a.reshape(h, w, 4)
    finally:
        bpy.data.images.remove(img)


def resize(a, n):
    """Square resample to n x n, wrapping (the textures tile). Box filter when shrinking by a whole factor."""
    h, w = a.shape[:2]
    if (h, w) == (n, n):
        return a
    if h == w and h % n == 0:
        f = h // n
        return a.reshape(n, f, n, f, -1).mean(axis=(1, 3))

    def axis(arr, ax):
        src = arr.shape[ax]
        x = (np.arange(n) + 0.5) * src / n - 0.5
        x0 = np.floor(x).astype(int)
        t = (x - x0).astype(np.float32)
        a0 = np.take(arr, x0 % src, axis=ax)
        a1 = np.take(arr, (x0 + 1) % src, axis=ax)
        shape = [1] * arr.ndim
        shape[ax] = n
        t = t.reshape(shape)
        return a0 * (1 - t) + a1 * t

    return axis(axis(a, 0), 1)


# ------------------------------------------------------------------ the channels (keep in step with preview.py)
def height_raw(s, size):
    """Height map (red channel) or, without one, the albedo brightness."""
    maps = s.maps()
    if 'height' in maps:
        return resize(read(maps['height']), size)[..., 0]
    return resize(read(maps['albedo']), size)[..., :3] @ LUMA


def height_levels(s):
    """0.5th / 99.5th percentile of the raw height: stretched to 0..1 so Terrain3D's height blending
    gets the whole range (its docs: troughs and peaks just about 0 and 1)."""
    h = height_raw(s, 256)
    lo, hi = float(np.percentile(h, 0.5)), float(np.percentile(h, 99.5))
    return lo, max(hi, lo + 1e-4)


def tune_height(h, s):
    h = np.clip((h - s.height_lo) / max(s.height_hi - s.height_lo, 1e-4), 0.0, 1.0)
    return 1.0 - h if s.invert_height else h


def rough_source(s):
    """(path, channel) of the roughness: its own map, else the green of an ARM map."""
    maps = s.maps()
    if 'rough' in maps:
        return maps['rough'], 0
    if 'arm' in maps:
        return maps['arm'], 1
    return None, 0


def ao_source(s):
    maps = s.maps()
    if 'ao' in maps:
        return maps['ao'], 0
    if 'arm' in maps:
        return maps['arm'], 0
    return None, 0


def pack(s, size):
    """-> (albedo_height, normal_rough), float32 (size, size, 4), Blender row order."""
    maps = s.maps()
    alb = resize(read(maps['albedo']), size)[..., :3]
    hgt = tune_height(height_raw(s, size), s)
    if 'normal' in maps:
        n = resize(read(maps['normal']), size)[..., :3] * 2.0 - 1.0
        if s.flip_green:
            n[..., 1] *= -1.0
        n[..., 2] = np.maximum(n[..., 2], 1e-3)
        n /= np.linalg.norm(n, axis=-1, keepdims=True)
    else:
        n = np.broadcast_to(np.array([0.0, 0.0, 1.0], np.float32), (size, size, 3)).copy()
    path, ch = ao_source(s)
    if path:
        ao = np.clip(resize(read(path), size)[..., ch], 0.0, 1.0)
        n *= (np.sqrt(ao) * 0.5 + 0.5)[..., None]
    path, ch = rough_source(s)
    if path:
        rgh = np.clip(resize(read(path), size)[..., ch], 0.0, 1.0)
        if s.invert_rough:
            rgh = 1.0 - rgh
    else:
        rgh = np.full((size, size), DEFAULT_ROUGH, np.float32)
    ah = np.dstack([np.clip(alb, 0.0, 1.0), hgt])
    nr = np.dstack([n * 0.5 + 0.5, rgh])
    return ah.astype(np.float32), nr.astype(np.float32)


def to_u8(a):
    """float (Blender order) -> uint8, top row first (files)."""
    return (np.clip(a[::-1], 0.0, 1.0) * 255.0 + 0.5).astype(np.uint8)


# ------------------------------------------------------------------ PNG
def _chunk(tag, data):
    return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)


def write_png(path, rgba):
    """rgba: uint8 (h, w, 4), top row first. Straight (not premultiplied) alpha."""
    h, w = rgba.shape[:2]
    raw = np.concatenate([np.zeros((h, 1), np.uint8), rgba.reshape(h, w * 4)], axis=1).tobytes()
    with open(path, 'wb') as f:
        f.write(b'\x89PNG\r\n\x1a\n')
        f.write(_chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0)))
        f.write(_chunk(b'IDAT', zlib.compress(raw, 6)))
        f.write(_chunk(b'IEND', b''))


# ------------------------------------------------------------------ DDS (BC3 / DXT5 + mipmaps)
def _blocks(a):
    h, w = a.shape[:2]
    if h % 4 or w % 4:
        a = np.pad(a, ((0, -h % 4), (0, -w % 4), (0, 0)), mode='edge')
        h, w = a.shape[:2]
    return a.reshape(h // 4, 4, w // 4, 4, 4).transpose(0, 2, 1, 3, 4).reshape(-1, 16, 4).astype(np.float32)


def _alpha_blocks(al):
    a0 = al.max(1).round()
    a1 = al.min(1).round()
    rng = np.maximum(a0 - a1, 1.0)
    lvl = np.clip(np.rint((al - a1[:, None]) / rng[:, None] * 7.0), 0, 7).astype(np.uint64)
    code = np.where(lvl == 7, 0, np.where(lvl == 0, 1, 8 - lvl)).astype(np.uint64)
    code[a0 == a1] = 0
    bits = np.zeros(len(al), np.uint64)
    for i in range(16):
        bits |= code[:, i] << np.uint64(3 * i)
    out = np.zeros((len(al), 8), np.uint8)
    out[:, 0] = a0.astype(np.uint8)
    out[:, 1] = a1.astype(np.uint8)
    for k in range(6):
        out[:, 2 + k] = ((bits >> np.uint64(8 * k)) & np.uint64(0xff)).astype(np.uint8)
    return out


def _to565(c):
    r = np.clip(np.rint(c[:, 0] * 31 / 255), 0, 31).astype(np.uint32)
    g = np.clip(np.rint(c[:, 1] * 63 / 255), 0, 63).astype(np.uint32)
    b = np.clip(np.rint(c[:, 2] * 31 / 255), 0, 31).astype(np.uint32)
    return (r << 11) | (g << 5) | b


def _from565(v):
    r, g, b = (v >> 11) & 31, (v >> 5) & 63, v & 31
    return np.stack([(r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)], -1).astype(np.float32)


def _color_blocks(rgb):
    mean = rgb.mean(1, keepdims=True)
    d = rgb - mean
    cov = np.einsum('nki,nkj->nij', d, d)
    axis = np.ones((len(rgb), 3), np.float32)
    for _ in range(6):                                 # power iteration: main colour direction
        axis = np.einsum('nij,nj->ni', cov, axis)
        axis /= np.maximum(np.linalg.norm(axis, axis=1, keepdims=True), 1e-6)
    t = np.einsum('nki,ni->nk', d, axis)
    e0 = mean[:, 0] + axis * t.max(1, keepdims=True)
    e1 = mean[:, 0] + axis * t.min(1, keepdims=True)
    c0, c1 = _to565(np.clip(e0, 0, 255)), _to565(np.clip(e1, 0, 255))
    swap = c0 < c1                                       # c0 > c1: four-colour mode on every decoder
    c0, c1 = np.where(swap, c1, c0), np.where(swap, c0, c1)
    p0, p1 = _from565(c0), _from565(c1)
    pal = np.stack([p0, p1, (2 * p0 + p1) / 3, (p0 + 2 * p1) / 3], 1)          # (n, 4, 3)
    idx = ((rgb[:, :, None, :] - pal[:, None, :, :]) ** 2).sum(-1).argmin(-1).astype(np.uint32)
    idx[c0 == c1] = 0
    bits = np.zeros(len(rgb), np.uint32)
    for i in range(16):
        bits |= idx[:, i] << np.uint32(2 * i)
    out = np.zeros((len(rgb), 8), np.uint8)
    out[:, 0:2] = c0.astype('<u2').view(np.uint8).reshape(-1, 2)
    out[:, 2:4] = c1.astype('<u2').view(np.uint8).reshape(-1, 2)
    out[:, 4:8] = bits.astype('<u4').view(np.uint8).reshape(-1, 4)
    return out


def bc3(rgba):
    b = _blocks(rgba)
    out = []
    for i in range(0, len(b), 65536):                  # in chunks: a 4K image is a million blocks
        c = b[i:i + 65536]
        out.append(np.concatenate([_alpha_blocks(c[:, :, 3]), _color_blocks(c[:, :, :3])], 1).tobytes())
    return b''.join(out)


def mip_chain(a):
    """float (h, w, 4) in 0..1 -> list of levels down to 1x1, plain 2x2 average like Godot's own mipmaps
    (normals are not renormalised: their length carries the AO)."""
    levels = [a]
    while max(a.shape[:2]) > 1:
        h, w = a.shape[:2]
        a = a.reshape(max(h // 2, 1), min(h, 2), max(w // 2, 1), min(w, 2), 4).mean(axis=(1, 3))
        levels.append(a)
    return levels


def write_dds(path, a):
    """a: float (h, w, 4) Blender row order. BC3 / DXT5 with a full mip chain (Terrain3D DDS route)."""
    levels = mip_chain(a)
    h, w = a.shape[:2]
    flags = 0x1 | 0x2 | 0x4 | 0x1000 | 0x20000 | 0x80000
    linear = max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 16
    header = struct.pack('<4sIIIIIII44x', b'DDS ', 124, flags, h, w, linear, 0, len(levels))
    header += struct.pack('<II4sIIIII', 32, 0x4, b'DXT5', 0, 0, 0, 0, 0)
    header += struct.pack('<IIIII', 0x1000 | 0x400000 | 0x8, 0, 0, 0, 0)
    with open(path, 'wb') as f:
        f.write(header)
        for lv in levels:
            f.write(bc3(to_u8(lv).astype(np.float32)))


# ------------------------------------------------------------------ Godot side
IMPORT_PARAMS = """[params]

compress/mode=2
compress/high_quality={hq}
compress/lossy_quality=0.7
compress/uastc_level=0
compress/rdo_quality_loss=0.0
compress/hdr_compression=1
compress/normal_map=2
compress/channel_pack=0
mipmaps/generate=true
mipmaps/limit=-1
roughness/mode=0
roughness/src_normal=""
process/channel_remap/red=0
process/channel_remap/green=1
process/channel_remap/blue=2
process/channel_remap/alpha=3
process/fix_alpha_border=false
process/premult_alpha=false
process/normal_map_invert_y=false
process/hdr_as_srgb=false
process/hdr_clamp_exposure=false
process/size_limit=0
detect_3d/compress_to=0
"""


def godot_root(path):
    d = os.path.dirname(os.path.abspath(path))
    while True:
        if os.path.exists(os.path.join(d, 'project.godot')):
            return d
        up = os.path.dirname(d)
        if up == d:
            return None
        d = up


def res_path(path):
    root = godot_root(path)
    if root is None:
        return None
    return 'res://' + os.path.relpath(os.path.abspath(path), root).replace('\\', '/')


def write_import(path, high_quality=False):
    """Terrain3D PNG import settings (VRAM Compressed, Normal Map off, mipmaps on, alpha untouched).
    Keeps the uid / remap Godot already wrote; Godot reimports the file with these params."""
    res = res_path(path)
    if res is None:
        return False
    imp = path + '.import'
    head = f'[remap]\n\nimporter="texture"\ntype="CompressedTexture2D"\n\n[deps]\n\nsource_file="{res}"\n\n'
    if os.path.exists(imp):
        old = open(imp, encoding='utf-8').read()
        if '[params]' in old:
            head = old[:old.index('[params]')]
    with open(imp, 'w', encoding='utf-8', newline='\n') as f:
        f.write(head + IMPORT_PARAMS.format(hq='true' if high_quality else 'false'))
    return True
