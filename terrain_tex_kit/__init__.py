if 'bpy' in locals():
    import importlib
    for _m in (core, detect, props, preview, ops, ui):          # noqa: F821
        importlib.reload(_m)
else:
    from . import core, detect, props, preview, ops, ui

import bpy


def register():
    props.register()
    for c in ops.classes + ui.classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(ops.classes + ui.classes):
        bpy.utils.unregister_class(c)
    props.unregister()
