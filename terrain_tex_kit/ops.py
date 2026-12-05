import os
import time

import bpy

from . import core, detect, preview, props

UV_DEFAULT = 0.25                                      # one tile every 4 m


def active_set(context):
    """The set of the selected preview quad, else the one picked in the list."""
    p = context.scene.t3dk
    ob = context.active_object
    name = ob.get('t3dk_set') if ob is not None else None
    if isinstance(name, str) and name in p.sets:
        return p.sets[name]
    if 0 <= p.active < len(p.sets):
        return p.sets[p.active]
    return None


class T3DK_OT_scan(bpy.types.Operator):
    bl_idname = 't3dk.scan'
    bl_label = 'Scan'
    bl_description = ('Find the texture sets in the folder from their file names (ambientCG, Poly Haven, '
                      'Megascans...). Sets already in the list keep their settings')
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        p = context.scene.t3dk
        folder = bpy.path.abspath(p.folder)
        if not p.folder or not os.path.isdir(folder):
            self.report({'WARNING'}, 'Pick the folder with your downloaded textures first')
            return {'CANCELLED'}
        found = detect.find_sets(folder)
        if not found:
            self.report({'WARNING'}, f'No texture sets found in {folder}')
            return {'CANCELLED'}
        new = 0
        for name, maps in found.items():
            s = p.sets.get(name)
            hints = maps.get('hints', {})
            if s is None:
                s = p.sets.add()
                s.name = name
                s.uv_scale = UV_DEFAULT
                s.flip_green = hints.get('normal') == 'dx'
                s.invert_rough = hints.get('rough') == 'gloss'
                s.invert_height = hints.get('height') == 'depth'
                new += 1
            for key in props.MAPS:
                setattr(s, key, core.rel(maps.get(key, '')))
            if 'albedo' in s.maps():
                s.height_lo, s.height_hi = core.height_levels(s)
            preview.ensure_group(s)
        missing = [s.name for s in p.sets if s.name not in found]
        if bpy.data.collections.get(preview.COLL) is not None:
            preview.build(context.scene)
        msg = f'{len(found)} texture sets ({new} new)'
        if missing:
            msg += f'; not in this folder any more, kept: {", ".join(missing)}'
        self.report({'INFO'}, msg)
        return {'FINISHED'}


class T3DK_OT_remove(bpy.types.Operator):
    bl_idname = 't3dk.remove'
    bl_label = 'Remove From List'
    bl_description = 'Remove the set picked in the list (its files are not touched)'
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        p = context.scene.t3dk
        return 0 <= p.active < len(p.sets)

    def execute(self, context):
        p = context.scene.t3dk
        name = p.sets[p.active].name
        p.sets.remove(p.active)
        p.active = min(p.active, len(p.sets) - 1)
        for kind, coll in (('tile', bpy.data.objects), ('label', bpy.data.objects)):
            ob = coll.get(f'T3DK_{kind}_{name}')
            if ob is not None:
                bpy.data.objects.remove(ob)
        return {'FINISHED'}


class T3DK_OT_reload(bpy.types.Operator):
    bl_idname = 't3dk.reload'
    bl_label = 'Reload Images'
    bl_description = 'Re-read the image files after changing them in another program'

    def execute(self, context):
        preview.reload_images(context.scene)
        for s in context.scene.t3dk.sets:
            if 'albedo' in s.maps():
                s.height_lo, s.height_hi = core.height_levels(s)
            preview.sync_group(s)
        return {'FINISHED'}


class T3DK_OT_build_preview(bpy.types.Operator):
    bl_idname = 't3dk.build_preview'
    bl_label = 'Build Preview'
    bl_description = ('One quad per texture set (click a quad to adjust it) and a blend plane that mixes two sets '
                      'like Terrain3D')
    bl_options = {'REGISTER', 'UNDO'}

    @classmethod
    def poll(cls, context):
        return len(context.scene.t3dk.sets) > 0

    def execute(self, context):
        preview.build(context.scene)
        return {'FINISHED'}


class T3DK_OT_paint_blend(bpy.types.Operator):
    bl_idname = 't3dk.paint_blend'
    bl_label = 'Paint Blend'
    bl_description = 'Vertex-paint the blend plane: white = overlay, black = base'
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        ob = bpy.data.objects.get('T3DK_blend')
        if ob is None:
            self.report({'WARNING'}, 'Build the preview first')
            return {'CANCELLED'}
        if context.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        bpy.ops.object.mode_set(mode='VERTEX_PAINT')
        return {'FINISHED'}


# ------------------------------------------------------------------ export
class T3DK_OT_export(bpy.types.Operator):
    bl_idname = 't3dk.export'
    bl_label = 'Export for Terrain3D'
    bl_description = ('Write <name>_albedo_height and <name>_normal_rough for every ticked set, all at the '
                      'same size and format (Terrain3D rule)')

    @classmethod
    def poll(cls, context):
        return any(s.enabled for s in context.scene.t3dk.sets)

    def execute(self, context):
        p = context.scene.t3dk
        sets = [s for s in preview.ordered(p.sets) if s.enabled]
        no_albedo = [s.name for s in sets if 'albedo' not in s.maps()]
        if no_albedo:
            self.report({'ERROR'}, f'No albedo file for {", ".join(no_albedo)}: untick it or rescan')
            return {'CANCELLED'}
        out = bpy.path.abspath(p.export_dir)
        os.makedirs(out, exist_ok=True)
        size = int(p.export_size)
        ext = '.png' if p.export_format == 'PNG' else '.dds'
        wm = context.window_manager
        wm.progress_begin(0, len(sets))
        t0 = time.time()
        imports = 0
        try:
            for i, s in enumerate(sets):
                ah, nr = core.pack(s, size)
                files = (os.path.join(out, f'{s.name}_albedo_height{ext}'),
                         os.path.join(out, f'{s.name}_normal_rough{ext}'))
                if ext == '.png':
                    core.write_png(files[0], core.to_u8(ah))
                    core.write_png(files[1], core.to_u8(nr))
                    imports += sum(core.write_import(f, p.quality == 'HIGH') for f in files)
                else:
                    core.write_dds(files[0], ah)
                    core.write_dds(files[1], nr)
                wm.progress_update(i + 1)
        finally:
            wm.progress_end()
        msg = f'{len(sets)} textures, {2 * len(sets)} files at {size} px {p.export_format} in {out}'
        if ext == '.png' and not imports:
            msg += ' (not inside a Godot project: set the import settings in Godot by hand, see README)'
        self.report({'INFO'}, f'{msg}, {time.time() - t0:.1f} s')
        return {'FINISHED'}


classes = (T3DK_OT_scan, T3DK_OT_remove, T3DK_OT_reload, T3DK_OT_build_preview, T3DK_OT_paint_blend,
           T3DK_OT_export)
