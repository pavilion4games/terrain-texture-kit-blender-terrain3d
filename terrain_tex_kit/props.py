import os

import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)

MAPS = ('albedo', 'normal', 'rough', 'ao', 'height', 'arm')


def _path_options():
    """Blender 5.x warns about '//' paths unless the property says it supports them (older: no such flag)."""
    try:
        StringProperty(options={'PATH_SUPPORTS_BLEND_RELATIVE'})
        return {'PATH_SUPPORTS_BLEND_RELATIVE'}
    except TypeError:
        return set()


PATH_OPTS = _path_options()


def _set_upd(self, context):
    from . import preview
    preview.sync_group(self)


def _blend_upd(self, context):
    from . import preview
    preview.sync_blend(context.scene)


def _view_upd(self, context):
    from . import preview
    preview.set_view(context.scene)


def _active_upd(self, context):
    """Picking a set in the list selects its preview quad (the Selected panel follows the active object)."""
    if not (0 <= self.active < len(self.sets)):
        return
    ob = bpy.data.objects.get(f'T3DK_tile_{self.sets[self.active].name}')
    if ob is None or ob.name not in context.view_layer.objects or context.mode != 'OBJECT':
        return
    for o in context.selected_objects:
        o.select_set(False)
    ob.select_set(True)
    context.view_layer.objects.active = ob


class T3DK_Set(bpy.types.PropertyGroup):
    albedo: StringProperty(name='Albedo', subtype='FILE_PATH', options=PATH_OPTS, update=_set_upd)
    normal: StringProperty(name='Normal', subtype='FILE_PATH', options=PATH_OPTS, update=_set_upd)
    rough: StringProperty(name='Roughness', subtype='FILE_PATH', options=PATH_OPTS, update=_set_upd)
    ao: StringProperty(name='AO', subtype='FILE_PATH', options=PATH_OPTS, update=_set_upd)
    height: StringProperty(name='Height', subtype='FILE_PATH', options=PATH_OPTS, update=_set_upd)
    arm: StringProperty(name='ARM', subtype='FILE_PATH', options=PATH_OPTS, update=_set_upd,
                        description='Packed AO (R) / Roughness (G) / Metallic (B), used when AO or roughness '
                                    'has no own file')
    enabled: BoolProperty(name='Export', default=True, description='Include this texture in the export')
    uv_scale: FloatProperty(name='UV Scale', default=0.25, min=0.001, soft_min=0.02, soft_max=1.0, step=1,
                            precision=3, update=_set_upd,
                            description='Terrain3D UV scale: one tile covers 1 / UV Scale metres. For the preview; '
                                        'set the same value on the texture in Terrain3D. The pixels are not changed')
    flip_green: BoolProperty(name='DirectX Normal', default=False, update=_set_upd,
                             description='The normal map is DirectX (-Y). Flips green: Terrain3D wants OpenGL (+Y)')
    invert_rough: BoolProperty(name='Gloss Map', default=False, update=_set_upd,
                               description='The roughness file is really gloss / smoothness (white = shiny). '
                                           'Inverts it')
    invert_height: BoolProperty(name='Invert Height', default=False, update=_set_upd,
                                description='The height file is a depth map (white = low). Check it in the '
                                            'Height view: stones and clumps should be white')
    height_lo: FloatProperty(default=0.0)              # auto levels, measured by Scan / Reload
    height_hi: FloatProperty(default=1.0)

    def maps(self):
        out = {}
        for key in MAPS:
            p = getattr(self, key)
            if p and os.path.isfile(bpy.path.abspath(p)):
                out[key] = bpy.path.abspath(p)
        return out


class T3DK_SceneProps(bpy.types.PropertyGroup):
    folder: StringProperty(name='Texture Folder', subtype='DIR_PATH', options=PATH_OPTS, default='',
                           description='Folder with downloaded PBR textures (ambientCG, Poly Haven, Megascans...). '
                                       'Subfolders are searched too')
    sets: CollectionProperty(type=T3DK_Set)
    active: IntProperty(update=_active_upd)
    view: EnumProperty(name='View', update=_view_upd, items=(
        ('LIT', 'Lit', 'Shaded material'),
        ('ALBEDO', 'Albedo', 'Exported albedo (RGB of albedo_height)'),
        ('HEIGHT', 'Height', 'Exported height (alpha of albedo_height), white = high: drives Terrain3D blending'),
        ('ROUGH', 'Rough', 'Exported roughness (alpha of normal_rough), white = rough'),
        ('NORMAL', 'Normal', 'Exported normal (RGB of normal_rough), OpenGL'),
        ('AO', 'AO', 'Ambient occlusion, packed into the normal for Terrain3D')))
    blend_base: StringProperty(name='Base', update=_blend_upd)
    blend_overlay: StringProperty(name='Overlay', update=_blend_upd)
    blend_sharpness: FloatProperty(name='Blend Sharpness', default=0.5, min=0.0, max=1.0, update=_blend_upd,
                                   description='Same as the Terrain3D material setting (default 0.5)')
    export_dir: StringProperty(name='Export Folder', subtype='DIR_PATH', options=PATH_OPTS, default='//t3d_export/',
                               description='Best inside the Godot project: then the Godot import settings are written too')
    export_size: EnumProperty(name='Resolution', default='2048', items=(
        ('1024', '1K', '1024 x 1024'), ('2048', '2K', '2048 x 2048'),
        ('4096', '4K', '4096 x 4096: 4x the video memory of 2K')))
    export_format: EnumProperty(name='Format', default='PNG', items=(
        ('PNG', 'PNG', 'Godot compresses it on import (recommended by Terrain3D). The import settings are '
                       'written next to it'),
        ('DDS', 'DDS', 'BC3 / DXT5 with mipmaps, used as-is by Godot (desktop only)')))
    quality: EnumProperty(name='Quality', default='STANDARD', items=(
        ('STANDARD', 'Standard', 'PNG import: DXT5 compression, fast import'),
        ('HIGH', 'High', 'PNG import: BPTC compression, sharper, about 4x import time')))


classes = (T3DK_Set, T3DK_SceneProps)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.t3dk = PointerProperty(type=T3DK_SceneProps)


def unregister():
    del bpy.types.Scene.t3dk
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
