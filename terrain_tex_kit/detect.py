# Finds PBR texture sets in a folder from their file names, the way the big free libraries name them:
#   ambientCG    Ground054_2K-PNG_Color.png, _NormalGL, _NormalDX, _Roughness, _AmbientOcclusion, _Displacement
#   Poly Haven   forest_leaves_02_diffuse_2k.jpg, _nor_gl_2k, _nor_dx_2k, _rough_2k, _ao_2k, _disp_2k, _arm_2k
#   Megascans    Forest_Floor_ukxkdbgl_4K_Albedo.jpg, _Normal, _Roughness, _AO, _Displacement
#   Substance    rock_BaseColor.png, rock_Base_Color.png, _Normal, _Roughness, _AmbientOcclusion, _Height
#   Material Maker ("Blender" export)  dirt_a_albedo.png, _normal, _rough, _displace
# The map word is the last word of the file name, after dropping resolution / format words (2K, PNG...).
import os
import re

EXTS = ('.png', '.jpg', '.jpeg', '.tga', '.tif', '.tiff', '.exr', '.bmp', '.webp')

# map word -> (map, extra hint)
WORDS = {}
for _w in ('albedo', 'basecolor', 'basecolour', 'color', 'colour', 'diffuse', 'diff', 'col', 'alb'):
    WORDS[_w] = ('albedo', None)
for _w in ('normal', 'normals', 'nor', 'nrm', 'norm', 'nml', 'normalmap'):
    WORDS[_w] = ('normal', None)
WORDS['normalgl'] = ('normal', 'gl')
WORDS['normaldx'] = ('normal', 'dx')
for _w in ('roughness', 'rough', 'rgh'):
    WORDS[_w] = ('rough', None)
for _w in ('gloss', 'glossiness', 'smoothness', 'smooth'):
    WORDS[_w] = ('rough', 'gloss')                     # inverted roughness
for _w in ('ao', 'ambientocclusion', 'occlusion', 'occ'):
    WORDS[_w] = ('ao', None)
for _w in ('height', 'heightmap', 'displacement', 'displace', 'disp', 'bump'):
    WORDS[_w] = ('height', None)
WORDS['depth'] = ('height', 'depth')                   # white = low: inverted height
for _w in ('arm', 'orm'):
    WORDS[_w] = ('arm', None)                          # R = AO, G = roughness, B = metallic
# known but not used by Terrain3D: the file is skipped quietly
for _w in ('metallic', 'metalness', 'metal', 'specular', 'spec', 'opacity', 'alpha', 'mask', 'emission',
           'emissive', 'cavity', 'translucency', 'transmission', 'sss', 'preview', 'thumb', 'thumbnail', 'idmap'):
    WORDS[_w] = (None, None)

PAIRS = {('base', 'color'): 'basecolor', ('base', 'colour'): 'basecolour', ('ambient', 'occlusion'): 'ambientocclusion',
         ('normal', 'map'): 'normalmap', ('height', 'map'): 'heightmap'}
NOISE = re.compile(r'^(\d+k|\d+px|512|1024|2048|4096|8192|png|jpg|jpeg|exr|tif|tiff|tga|\d+bit|gl|dx|opengl|directx|ogl)$')
SPLIT = re.compile(r'[_\-\s.]+')


def parse(filename):
    """file name -> (set name, map, hint) or None. hint: 'gl', 'dx', 'gloss', 'depth' or None."""
    stem, ext = os.path.splitext(filename)
    if ext.lower() not in EXTS:
        return None
    toks = [t for t in SPLIT.split(stem) if t]
    low = [t.lower() for t in toks]
    hint = None
    i = len(toks) - 1
    while i >= 0 and NOISE.match(low[i]):             # 2k, png, gl / dx after the map word
        if low[i] in ('gl', 'opengl', 'ogl'):
            hint = 'gl'
        elif low[i] in ('dx', 'directx'):
            hint = 'dx'
        i -= 1
    if i < 0:
        return None
    word, start = low[i], i
    if i > 0 and (low[i - 1], low[i]) in PAIRS:
        word, start = PAIRS[(low[i - 1], low[i])], i - 1
    if word not in WORDS:
        return None
    kind, extra = WORDS[word]
    if kind is None:
        return None
    hint = extra or hint
    name = toks[:start]
    while name and NOISE.match(name[-1].lower()):     # ambientCG: Ground054_1K-PNG_Color
        name.pop()
    if not name:
        return None
    return '_'.join(name), kind, hint


def _score(path, kind, hint):
    """Several files for one map (jpg + png, 1K + 2K, GL + DX): the highest score wins."""
    ext = os.path.splitext(path)[1].lower()
    s = {'.png': 3, '.tif': 3, '.tiff': 3, '.exr': 2, '.tga': 2}.get(ext, 1)
    if kind == 'height' and ext == '.exr':
        s = 4                                          # full precision height
    if kind == 'normal':
        s += {'gl': 20, None: 10, 'dx': 0}.get(hint, 10)
    if kind == 'rough' and hint != 'gloss':
        s += 20                                        # real roughness before gloss
    m = re.search(r'(?<![a-z0-9])(\d+)k(?![a-z])', os.path.basename(path).lower())
    s += int(m.group(1)) * 0.01 if m else 0            # bigger source first; the export resizes anyway
    return s


def find_sets(folder):
    """{set name: {'albedo': path, 'normal': path, ..., 'hints': {map: hint}}}, searched in subfolders."""
    best = {}
    for root, _dirs, files in os.walk(folder):
        for fn in files:
            r = parse(fn)
            if r is None:
                continue
            name, kind, hint = r
            path = os.path.join(root, fn)
            key = (name.lower(), kind)
            sc = _score(path, kind, hint)
            if key not in best or sc > best[key][0]:
                best[key] = (sc, name, path, hint)
    sets = {}
    for (lname, kind), (_sc, name, path, hint) in sorted(best.items()):
        s = sets.setdefault(lname, {'name': name, 'hints': {}})
        s[kind] = path
        s['hints'][kind] = hint
    return {v.pop('name'): v for v in sets.values()}
