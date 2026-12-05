# Preview: one node group per texture set doing the same maths as core.pack (so what you see is what
# gets exported), a board of quads (one per set) and a blend plane that mixes two sets the way
# Terrain3D does (height blending on a painted base / overlay weight).
import math
import os

import bpy

from . import core

GROUP_VERSION = 3
COLL = 'T3DK_Preview'
BLEND_ATTR = 't3d_blend'
TILE = 16.0                                            # preview quad size in metres
VIEW_OUTPUT = {'ALBEDO': 'Albedo sRGB', 'HEIGHT': 'Height', 'ROUGH': 'Roughness', 'NORMAL': 'Normal Map',
               'AO': 'AO'}
OUTPUTS = (('Color', 'NodeSocketColor'), ('Albedo sRGB', 'NodeSocketColor'), ('Roughness', 'NodeSocketFloat'),
           ('Normal', 'NodeSocketVector'), ('Normal Map', 'NodeSocketColor'), ('Height', 'NodeSocketFloat'),
           ('AO', 'NodeSocketFloat'))


def group_name(s):
    return f'T3DK_{s.name}'


# ------------------------------------------------------------------ small node helpers
class B:
    def __init__(self, tree):
        self.t, self.x = tree, 0

    def new(self, kind, name=None, **props):
        n = self.t.nodes.new(kind)
        if name:
            n.name = n.label = name
        for k, v in props.items():
            setattr(n, k, v)
        self.x += 160
        n.location = (self.x, -len(self.t.nodes) * 25)
        return n

    def link(self, a, b):
        self.t.links.new(a, b)

    def math(self, op, a=None, b=None, name=None, clamp=False, c=None):
        n = self.new('ShaderNodeMath', name, operation=op, use_clamp=clamp)
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                self.link(v, n.inputs[i])
        return n

    def vmath(self, op, a=None, b=None, name=None, scale=None):
        n = self.new('ShaderNodeVectorMath', name, operation=op)
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float, tuple)):
                n.inputs[i].default_value = v if isinstance(v, tuple) else (v, v, v)
            else:
                self.link(v, n.inputs[i])
        if scale is not None:
            n.inputs['Scale'].default_value = scale
        return n

    def mix(self, dt, name, a, b):
        """ShaderNodeMix: factor 0 = a (a constant: the stand-in for a missing map), 1 = b (a socket)."""
        m = self.new('ShaderNodeMix', name, data_type=dt)
        mix_in(m, 'A').default_value = a
        self.link(b, mix_in(m, 'B'))
        m.inputs['Factor'].default_value = 0.0
        return m

    def out(self, n, name=0):
        return n.outputs[name]


def mix_in(m, which):
    """ShaderNodeMix has A/B sockets per data type; return the enabled one."""
    return [i for i in m.inputs if i.name == which and i.enabled][0]


def mix_out(m):
    return next(o for o in m.outputs if o.enabled)


def _image(path):
    if not path:
        return None
    path = bpy.path.abspath(path)
    for img in bpy.data.images:
        if os.path.normcase(os.path.normpath(bpy.path.abspath(img.filepath))) == os.path.normcase(os.path.normpath(path)):
            return img
    img = bpy.data.images.load(path, check_existing=True)
    img.filepath = core.rel(path)             # relative to the .blend: the folder can be shared / moved
    core.raw_colorspace(img)                  # raw values, like core.read: the maths matches the export
    return img


# ------------------------------------------------------------------ the per-set group
def _build_group(ng):
    ng.nodes.clear()
    ng.links.clear()
    ng.interface.clear()
    ng.interface.new_socket('UV', in_out='INPUT', socket_type='NodeSocketVector')
    for name, kind in OUTPUTS:
        ng.interface.new_socket(name, in_out='OUTPUT', socket_type=kind)
    b = B(ng)
    gi, go = b.new('NodeGroupInput'), b.new('NodeGroupOutput')
    uv = b.vmath('MULTIPLY', gi.outputs['UV'], (0.25, 0.25, 1.0), name='tk_uv')
    tex = {}
    for key in ('albedo', 'normal', 'rough', 'ao', 'height'):
        t = b.new('ShaderNodeTexImage', f'tk_{key}', interpolation='Linear', extension='REPEAT')
        b.link(uv.outputs[0], t.inputs['Vector'])
        tex[key] = t
    alb = tex['albedo'].outputs['Color']
    b.link(alb, go.inputs['Albedo sRGB'])
    lum = b.vmath('DOT_PRODUCT', alb, tuple(float(v) for v in core.LUMA), name='tk_lum')
    # height: height map red, else albedo brightness; auto levels; optional invert (core.tune_height)
    hsep = b.new('ShaderNodeSeparateColor', 'tk_height_sep')
    b.link(tex['height'].outputs['Color'], hsep.inputs[0])
    hm = b.new('ShaderNodeMix', 'tk_has_height', data_type='FLOAT')
    b.link(b.out(lum, 'Value'), mix_in(hm, 'A'))
    b.link(hsep.outputs[0], mix_in(hm, 'B'))
    h = b.math('SUBTRACT', mix_out(hm), 0.0, name='tk_hlo')
    h = b.math('DIVIDE', b.out(h), 1.0, name='tk_hspan', clamp=True)
    h = b.math('MULTIPLY_ADD', b.out(h), 1.0, name='tk_hinv', clamp=True, c=0.0)
    b.link(b.out(h), go.inputs['Height'])
    # roughness: own map or ARM green (channel picked in sync_group), optional invert, 0.9 when missing
    rsep = b.new('ShaderNodeSeparateColor', 'tk_rough_sep')
    b.link(tex['rough'].outputs['Color'], rsep.inputs[0])
    rm = b.mix('FLOAT', 'tk_has_rough', core.DEFAULT_ROUGH, rsep.outputs[0])
    r = b.math('MULTIPLY_ADD', mix_out(rm), 1.0, name='tk_rinv', clamp=True, c=0.0)
    b.link(b.out(r), go.inputs['Roughness'])
    # AO: own map or ARM red, 1 when missing
    asep = b.new('ShaderNodeSeparateColor', 'tk_ao_sep')
    b.link(tex['ao'].outputs['Color'], asep.inputs[0])
    am = b.mix('FLOAT', 'tk_has_ao', 1.0, asep.outputs[0])
    b.link(mix_out(am), go.inputs['AO'])
    # normal: flip green for DirectX, renormalise (core.pack); flat when missing
    nm = b.mix('RGBA', 'tk_has_normal', (0.5, 0.5, 1.0, 1.0), tex['normal'].outputs['Color'])
    sep = b.new('ShaderNodeSeparateColor')
    b.link(mix_out(nm), sep.inputs[0])
    xs = b.math('MULTIPLY_ADD', sep.outputs[0], 2.0, c=-1.0)
    ys = b.math('MULTIPLY', b.out(b.math('MULTIPLY_ADD', sep.outputs[1], 2.0, c=-1.0)), 1.0, name='tk_ny')
    zs = b.math('MAXIMUM', b.out(b.math('MULTIPLY_ADD', sep.outputs[2], 2.0, c=-1.0)), 1e-3)
    comb = b.new('ShaderNodeCombineXYZ')
    for i, n in enumerate((xs, ys, zs)):
        b.link(b.out(n), comb.inputs[i])
    nn = b.vmath('NORMALIZE', comb.outputs[0])
    packed = b.new('ShaderNodeVectorMath', operation='MULTIPLY_ADD')
    b.link(b.out(nn), packed.inputs[0])
    packed.inputs[1].default_value = (0.5, 0.5, 0.5)
    packed.inputs[2].default_value = (0.5, 0.5, 0.5)
    nmap = b.new('ShaderNodeNormalMap')
    b.link(packed.outputs[0], nmap.inputs['Color'])
    b.link(nmap.outputs[0], go.inputs['Normal'])
    b.link(packed.outputs[0], go.inputs['Normal Map'])
    # lit colour: linear albedo, darkened by half the AO (a stand-in for Terrain3D's AO strength 0.5)
    lin = b.new('ShaderNodeGamma')
    lin.inputs['Gamma'].default_value = 2.2
    b.link(alb, lin.inputs['Color'])
    aof = b.math('MULTIPLY_ADD', mix_out(am), 0.5, c=0.5)
    col = b.vmath('MULTIPLY', lin.outputs[0], None)
    b.link(b.out(aof), col.inputs[1])
    b.link(b.out(col), go.inputs['Color'])
    ng['t3dk_ver'] = GROUP_VERSION


def ensure_group(s):
    ng = bpy.data.node_groups.get(group_name(s))
    if ng is None:
        ng = bpy.data.node_groups.new(group_name(s), 'ShaderNodeTree')
    if ng.get('t3dk_ver') != GROUP_VERSION:
        _build_group(ng)
    sync_group(s, ng)
    return ng


def sync_group(s, ng=None):
    ng = ng or bpy.data.node_groups.get(group_name(s))
    if ng is None or ng.get('t3dk_ver') != GROUP_VERSION:
        return
    N = ng.nodes
    maps = s.maps()
    rpath, rch = core.rough_source(s)
    apath, ach = core.ao_source(s)
    for key, path in (('albedo', maps.get('albedo')), ('normal', maps.get('normal')), ('rough', rpath),
                      ('ao', apath), ('height', maps.get('height'))):
        img = _image(path)
        if N[f'tk_{key}'].image != img:
            N[f'tk_{key}'].image = img
    for node, sep, ch in (('tk_has_rough', 'tk_rough_sep', rch), ('tk_has_ao', 'tk_ao_sep', ach)):
        dst = mix_in(N[node], 'B')
        if not dst.links or dst.links[0].from_socket != N[sep].outputs[ch]:
            ng.links.new(N[sep].outputs[ch], dst)
    _set(N['tk_has_height'].inputs['Factor'], 1.0 if 'height' in maps else 0.0)
    _set(N['tk_has_rough'].inputs['Factor'], 1.0 if rpath else 0.0)
    _set(N['tk_has_ao'].inputs['Factor'], 1.0 if apath else 0.0)
    _set(N['tk_has_normal'].inputs['Factor'], 1.0 if 'normal' in maps else 0.0)
    _set(N['tk_uv'].inputs[1], (s.uv_scale, s.uv_scale, 1.0))
    _set(N['tk_hlo'].inputs[1], s.height_lo)
    _set(N['tk_hspan'].inputs[1], max(s.height_hi - s.height_lo, 1e-4))
    _set(N['tk_hinv'].inputs[1], -1.0 if s.invert_height else 1.0)
    _set(N['tk_hinv'].inputs[2], 1.0 if s.invert_height else 0.0)
    _set(N['tk_rinv'].inputs[1], -1.0 if s.invert_rough else 1.0)
    _set(N['tk_rinv'].inputs[2], 1.0 if s.invert_rough else 0.0)
    _set(N['tk_ny'].inputs[1], -1.0 if s.flip_green else 1.0)


def _set(sock, v):
    cur = sock.default_value
    cur = tuple(cur) if hasattr(cur, '__len__') else cur
    if cur != v:
        sock.default_value = v


# ------------------------------------------------------------------ materials
def _output_block(b, color, rough, normal, mat):
    """Principled BSDF + an emission used by the channel view modes."""
    bsdf = b.new('ShaderNodeBsdfPrincipled', 'tk_bsdf')
    b.link(color, bsdf.inputs['Base Color'])
    b.link(rough, bsdf.inputs['Roughness'])
    b.link(normal, bsdf.inputs['Normal'])
    gam = b.new('ShaderNodeGamma', 'tk_view_gamma')          # show raw values as they are stored
    gam.inputs['Gamma'].default_value = 2.2
    emi = b.new('ShaderNodeEmission', 'tk_view')
    b.link(gam.outputs[0], emi.inputs['Color'])
    b.new('ShaderNodeOutputMaterial', 'tk_out')
    mat['t3dk_ver'] = GROUP_VERSION


def tile_material(s):
    name = f'T3DK_{s.name}'
    mat = bpy.data.materials.get(name)
    if mat is not None and mat.get('t3dk_ver') == GROUP_VERSION:
        mat.node_tree.nodes['tk_set'].node_tree = ensure_group(s)
        return mat
    mat = mat or bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    b = B(nt)
    uv = b.new('ShaderNodeUVMap')
    g = b.new('ShaderNodeGroup', 'tk_set')
    g.node_tree = ensure_group(s)
    b.link(uv.outputs[0], g.inputs['UV'])
    _output_block(b, g.outputs['Color'], g.outputs['Roughness'], g.outputs['Normal'], mat)
    return mat


def blend_material():
    mat = bpy.data.materials.get('T3DK_Blend')
    if mat is not None and mat.get('t3dk_ver') == GROUP_VERSION:
        return mat
    mat = mat or bpy.data.materials.new('T3DK_Blend')
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    b = B(nt)
    b.new('ShaderNodeUVMap')
    b.new('ShaderNodeGroup', 'tk_A')
    b.new('ShaderNodeGroup', 'tk_B')
    att = b.new('ShaderNodeAttribute', 'tk_blend', attribute_name=BLEND_ATTR)
    # Terrain3D: weight = (blend weight + texture height) ^ sharpness, sharpness = 8 + 56 * blend_sharpness
    wa = b.math('ADD', b.out(b.math('SUBTRACT', 1.0, att.outputs['Fac'])), None, name='tk_wa')
    wb = b.math('ADD', att.outputs['Fac'], None, name='tk_wb')
    pa = b.math('POWER', b.out(b.math('MAXIMUM', b.out(wa), 1e-3)), 36.0, name='tk_pa')
    pb = b.math('POWER', b.out(b.math('MAXIMUM', b.out(wb), 1e-3)), 36.0, name='tk_pb')
    t = b.math('DIVIDE', b.out(pb), b.out(b.math('ADD', b.out(pa), b.out(pb))), name='tk_t')
    mixes = {}
    for key, kind in OUTPUTS:
        dt = {'NodeSocketColor': 'RGBA', 'NodeSocketFloat': 'FLOAT', 'NodeSocketVector': 'VECTOR'}[kind]
        m = b.new('ShaderNodeMix', f'tk_mix_{key}', data_type=dt)
        b.link(b.out(t), m.inputs['Factor'])
        mixes[key] = m
    nrm = b.vmath('NORMALIZE', mix_out(mixes['Normal']))
    _output_block(b, mix_out(mixes['Color']), mix_out(mixes['Roughness']), b.out(nrm), mat)
    return mat


def sync_blend(scene):
    mat = bpy.data.materials.get('T3DK_Blend')
    if mat is None or mat.get('t3dk_ver') != GROUP_VERSION:
        return
    p = scene.t3dk
    N = mat.node_tree.nodes
    links = mat.node_tree.links
    uv = next(n for n in N if n.type == 'UVMAP')
    for node_name, set_name, wnode in (('tk_A', p.blend_base, 'tk_wa'), ('tk_B', p.blend_overlay, 'tk_wb')):
        s = p.sets.get(set_name)
        g = N[node_name]
        ng = ensure_group(s) if s is not None else None
        if g.node_tree != ng:
            g.node_tree = ng
        if ng is None:
            continue
        if not g.inputs['UV'].links:
            links.new(uv.outputs[0], g.inputs['UV'])
        if not N[wnode].inputs[1].links:
            links.new(g.outputs['Height'], N[wnode].inputs[1])
        for key, _kind in OUTPUTS:
            dst = mix_in(N[f'tk_mix_{key}'], 'A' if node_name == 'tk_A' else 'B')
            if not dst.links:
                links.new(g.outputs[key], dst)
    sharp = 8.0 + 56.0 * p.blend_sharpness
    _set(N['tk_pa'].inputs[1], sharp)
    _set(N['tk_pb'].inputs[1], sharp)
    set_view_material(mat, p.view)


def set_view_material(mat, view):
    nt = mat.node_tree
    N = nt.nodes
    out = N.get('tk_out')
    if out is None:
        return
    surf = out.inputs['Surface']
    if view == 'LIT':
        want = N['tk_bsdf'].outputs[0]
    else:
        key = VIEW_OUTPUT[view]
        src = N['tk_set'].outputs[key] if 'tk_set' in N else mix_out(N[f'tk_mix_{key}'])
        gin = N['tk_view_gamma'].inputs['Color']
        if not gin.links or gin.links[0].from_socket != src:
            nt.links.new(src, gin)
        want = N['tk_view'].outputs[0]
    if not surf.links or surf.links[0].from_socket != want:
        nt.links.new(want, surf)


def set_view(scene):
    for mat in bpy.data.materials:
        if mat.name.startswith('T3DK_') and mat.node_tree is not None and 'tk_out' in mat.node_tree.nodes:
            set_view_material(mat, scene.t3dk.view)


# ------------------------------------------------------------------ preview board
def ordered(sets):
    return sorted(sets, key=lambda s: s.name.lower())


def _quad_mesh(name, x0, y0, size, cuts=1):
    me = bpy.data.meshes.get(name) or bpy.data.meshes.new(name)
    me.clear_geometry()
    n = cuts + 1
    verts = [(x0 + size * i / cuts, y0 + size * j / cuts, 0.0) for j in range(n) for i in range(n)]
    faces = [(j * n + i, j * n + i + 1, (j + 1) * n + i + 1, (j + 1) * n + i) for j in range(cuts) for i in range(cuts)]
    me.from_pydata(verts, [], faces)
    uv = me.uv_layers.new(name='UVMap')
    for loop in me.loops:                          # UV = world metres (Terrain3D tiles in world space)
        co = verts[loop.vertex_index]
        uv.data[loop.index].uv = (co[0], co[1])
    me.update()
    return me


def _object(name, data, coll):
    ob = bpy.data.objects.get(name)
    if ob is None:
        ob = bpy.data.objects.new(name, data)
    elif ob.data != data:
        ob.data = data
    if ob.name not in coll.objects:
        coll.objects.link(ob)
    return ob


def build(scene):
    p = scene.t3dk
    coll = bpy.data.collections.get(COLL)
    if coll is None:
        coll = bpy.data.collections.new(COLL)
    if coll.name not in scene.collection.children:
        scene.collection.children.link(coll)
    for ob in list(coll.objects):
        bpy.data.objects.remove(ob)
    gap = TILE * 0.15
    sets = ordered(p.sets)
    cols = max(1, math.ceil(math.sqrt(len(sets))))
    for i, s in enumerate(sets):
        r, c = divmod(i, cols)
        x, y = c * (TILE + gap), -r * (TILE + gap * 2)
        me = _quad_mesh(f'T3DK_tile_{s.name}', x, y, TILE)
        me.materials.clear()
        me.materials.append(tile_material(s))
        ob = _object(f'T3DK_tile_{s.name}', me, coll)
        ob['t3dk_set'] = s.name
        cu = bpy.data.curves.get(f'T3DK_label_{s.name}') or bpy.data.curves.new(f'T3DK_label_{s.name}', 'FONT')
        cu.body = s.name
        cu.size = TILE * 0.07
        lab = _object(f'T3DK_label_{s.name}', cu, coll)
        lab.location = (x, y + TILE + cu.size * 0.4, 0.0)
        lab.hide_select = True
    # blend plane, to the right of the board
    bx = cols * (TILE + gap) + gap * 2
    bsize = TILE * 2 + gap
    me = _quad_mesh('T3DK_blend', bx, -bsize + TILE, bsize, cuts=96)
    att = me.color_attributes.get(BLEND_ATTR) or me.color_attributes.new(BLEND_ATTR, 'FLOAT_COLOR', 'POINT')
    for v, d in zip(me.vertices, att.data):         # left = base, right = overlay, soft ramp between
        t = (v.co.x - bx) / bsize
        t = min(max((t - 0.2) / 0.6, 0.0), 1.0)
        d.color = (t, t, t, 1.0)
    me.color_attributes.active_color = att
    me.materials.clear()
    me.materials.append(blend_material())
    _object('T3DK_blend', me, coll)
    if sets and not p.sets.get(p.blend_base):
        p.blend_base = sets[0].name
    if len(sets) > 1 and not p.sets.get(p.blend_overlay):
        p.blend_overlay = next(s.name for s in sets if s.name != p.blend_base)
    sync_blend(scene)
    if not any(o.type == 'LIGHT' for o in scene.objects):
        sun = bpy.data.lights.get('T3DK_Sun') or bpy.data.lights.new('T3DK_Sun', 'SUN')
        sun.energy = 3.0
        so = _object('T3DK_Sun', sun, coll)
        so.rotation_euler = (0.7, 0.2, 0.6)
    set_view(scene)
    return coll


def reload_images(scene):
    seen = set()
    for s in scene.t3dk.sets:
        for path in s.maps().values():
            img = _image(path)
            if img is not None and img.name not in seen:
                img.reload()
                seen.add(img.name)
