import os

import bpy

from . import core, ops

MAP_LABELS = (('albedo', 'Albedo'), ('normal', 'Normal'), ('rough', 'Roughness'), ('ao', 'AO'),
              ('height', 'Height'), ('arm', 'ARM'))


class T3DK_UL_sets(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_prop, index=0):
        row = layout.row(align=True)
        row.prop(item, 'enabled', text='')
        row.label(text=item.name, icon='TEXTURE' if 'albedo' in item.maps() else 'ERROR')
        row.label(text=f'{1 / item.uv_scale:.1f} m')


class T3DK_PT_base(bpy.types.Panel):
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'T3D Kit'


class T3DK_PT_sets(T3DK_PT_base):
    bl_label = '1. Textures'

    def draw(self, context):
        p = context.scene.t3dk
        lay = self.layout
        lay.prop(p, 'folder', text='')
        lay.operator('t3dk.scan', icon='VIEWZOOM')
        if not p.sets:
            col = lay.column(align=True)
            col.label(text='Put downloaded PBR textures in a folder', icon='INFO')
            col.label(text='(ambientCG, Poly Haven, Megascans...),')
            col.label(text='pick it above and press Scan.')
            return
        row = lay.row()
        row.template_list('T3DK_UL_sets', '', p, 'sets', p, 'active', rows=5)
        col = row.column(align=True)
        col.operator('t3dk.remove', text='', icon='REMOVE')
        col.operator('t3dk.reload', text='', icon='FILE_REFRESH')


class T3DK_PT_adjust(T3DK_PT_base):
    bl_label = '2. Adjust'

    def draw(self, context):
        s = ops.active_set(context)
        lay = self.layout
        if s is None:
            lay.label(text='Pick a texture in the list or click its quad')
            return
        maps = s.maps()
        lay.label(text=s.name, icon='TEXTURE')
        box = lay.box()
        col = box.column(align=True)
        for key, label in MAP_LABELS:
            path = maps.get(key)
            if key == 'arm' and not path:
                continue
            row = col.row()
            row.label(text=label, icon='CHECKMARK' if path else 'X')
            row.label(text=os.path.basename(path) if path else _missing(key, maps))
        lay.use_property_split = True
        col = lay.column()
        col.prop(s, 'uv_scale')
        col.label(text=f'One tile = {1 / s.uv_scale:.2f} m. Use the same UV Scale in Terrain3D')
        col = lay.column(heading='Fix')
        sub = col.row()
        sub.active = 'normal' in maps
        sub.prop(s, 'flip_green')
        sub = col.row()
        sub.active = core.rough_source(s)[0] is not None
        sub.prop(s, 'invert_rough')
        col.prop(s, 'invert_height')


def _missing(key, maps):
    if key == 'rough' and 'arm' in maps:
        return 'from ARM (green)'
    if key == 'ao' and 'arm' in maps:
        return 'from ARM (red)'
    return {'albedo': 'needed', 'normal': 'flat', 'rough': f'{core.DEFAULT_ROUGH}', 'ao': 'none',
            'height': 'from albedo brightness'}.get(key, '')


class T3DK_PT_preview(T3DK_PT_base):
    bl_label = '3. Preview'

    def draw(self, context):
        p = context.scene.t3dk
        lay = self.layout
        lay.operator('t3dk.build_preview', icon='MESH_GRID')
        lay.row().prop(p, 'view', expand=True)


class T3DK_PT_blend(T3DK_PT_base):
    bl_label = 'Blend Test'
    bl_parent_id = 'T3DK_PT_preview'
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        p = context.scene.t3dk
        lay = self.layout
        lay.label(text='Two textures mixed like Terrain3D', icon='INFO')
        lay.prop_search(p, 'blend_base', p, 'sets')
        lay.prop_search(p, 'blend_overlay', p, 'sets')
        lay.prop(p, 'blend_sharpness', slider=True)
        lay.operator('t3dk.paint_blend', icon='BRUSH_DATA')


class T3DK_PT_export(T3DK_PT_base):
    bl_label = '4. Export'

    def draw(self, context):
        p = context.scene.t3dk
        lay = self.layout
        lay.prop(p, 'export_dir', text='')
        lay.row().prop(p, 'export_size', expand=True)
        lay.row().prop(p, 'export_format', expand=True)
        if p.export_format == 'PNG':
            lay.row().prop(p, 'quality', expand=True)
        n = sum(s.enabled for s in p.sets)
        lay.label(text=f'{n} textures -> {2 * n} files')
        if core.godot_root(bpy.path.abspath(p.export_dir) + 'x') is None:
            lay.label(text='Not in a Godot project: no import settings', icon='INFO')
        lay.operator('t3dk.export', icon='EXPORT')


classes = (T3DK_UL_sets, T3DK_PT_sets, T3DK_PT_adjust, T3DK_PT_preview, T3DK_PT_blend, T3DK_PT_export)
