# SPDX-License-Identifier: GPL-3.0-or-later
"""UI-only state. Never write disclosure or navigation state into a .blend or the source model."""
from collections import OrderedDict
from contextlib import contextmanager
from contextvars import ContextVar

import bpy
from bpy.app.handlers import persistent
from bpy.props import StringProperty
from . import owner, props, select, session


_OPEN = OrderedDict()
_PAIRS = OrderedDict()


def _put(table, key, value):
    table[key] = value
    table.move_to_end(key)
    while len(table) > 384:
        table.popitem(last=False)


def identity(context):
    root = session.find_root(context)
    if root is None:
        return None
    return (context.scene.session_uid, root.session_uid, session._uid_key(root))


def _target(context, P, sel, key):
    hm = context.scene.hairmesh
    if key.startswith('fo_') or P.conv:
        return identity(context), 'output', hm.output_scope
    if key.startswith('pen_'):
        return identity(context), 'drawing', hm.draw_mode
    return (identity(context), 'point' if sel.anchors else 'item',
            tuple(sel.anchors or sel.items), hm.subtool)


def current_section(context, P, sel, key):
    return _OPEN.get(_target(context, P, sel, key), '')


class HAIRMESH_OT_focus_fold(bpy.types.Operator):
    """只展开这一组，切回同一个对象时保留上次展开的位置"""
    bl_idname = 'hairmesh.focus_fold'
    bl_label = '展开或收起这一组'
    bl_options = {'INTERNAL'}

    key: StringProperty(options={'SKIP_SAVE', 'HIDDEN'})

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    def execute(self, context):
        root, P, sel = select.current(context)
        if P is None or not self.key:
            return {'CANCELLED'}
        token = _target(context, P, sel, self.key)
        _put(_OPEN, token, '' if _OPEN.get(token) == self.key else self.key)
        select.redraw(context)
        if context.region:
            context.region.tag_redraw()
        return {'FINISHED'}


def leave_panel(layout, context, operator, text, icon='NONE', depress=False):
    """Close D for tools which take the next click. Keep normal sidebar buttons."""
    if (getattr(context, 'region_popup', None) is not None
            or getattr(context.region, 'type', None) == 'TEMPORARY'):
        return layout.template_popup_confirm(operator, text=text, icon=icon, cancel_text='')
    return layout.operator(operator, text=text, icon=icon, depress=depress)


_sections = ContextVar('hairmesh_sections', default=None)


@contextmanager
def fixed_sections(layout):
    """Keep primary controls fixed above the inline disclosure groups."""
    main = layout.column(align=True)
    token = _sections.set(layout.column(align=True))
    try:
        yield main
    finally:
        _sections.reset(token)


def section(layout, context, P, sel, key, label, summary=''):
    """A single compact summary row, also usable in a transient region (no layout.panel)."""
    expanded = current_section(context, P, sel, key) == key
    groups = _sections.get()
    parent = layout if groups is None else groups
    row = parent.row(align=True)
    if summary:
        row = row.split(factor=.46, align=True)
    left = row.row(align=True)
    left.operator('hairmesh.focus_fold', text=label, emboss=expanded, depress=expanded,
                  icon='TRIA_DOWN' if expanded else 'TRIA_RIGHT').key = key
    if summary:
        right = row.row(align=True)
        right.operator('hairmesh.focus_fold', text=str(summary), emboss=expanded, depress=expanded).key = key
    if expanded:
        return parent.box().column(align=True)
    return None


def field(layout, context, attr, label, *, slider=False, enabled=True):
    hm = context.scene.hairmesh
    data = props.data_of(context, attr, hm)
    row = layout.row(align=True)
    row.enabled = enabled
    row.use_property_split = False
    row.use_property_decorate = False
    split = row.split(factor=.39, align=True)
    left = split.row(align=True)
    left.alignment = 'RIGHT'
    left.label(text=label)
    split.prop(data, attr, text='', slider=slider)
    return row


def remember(context, sel):
    """Remember the exact edge pair, even if the insert operation replaces selection with one point."""
    if sel.anchors or len(sel.items) != 2:
        return
    root = session.find_root(context)
    if root is None:
        return
    try:
        P = session.get_project(root)
    except (ValueError, KeyError):
        return
    curves = select.curves_of(P, sel)
    if len(curves) == 2:
        _put(_PAIRS, identity(context), tuple(c.id for c in curves))


def source_pair(context, P, sel):
    pair = _PAIRS.get(identity(context))
    if not pair or not sel.anchors:
        return ()
    cs = [P.items.get(i) for i in pair]
    if any(c is None or c.type != 'curve' for c in cs):
        return ()
    return pair if set(sel.anchors).issubset({a.id for c in cs for a in c.anchors}) else ()


@persistent
def clear(*_):
    _OPEN.clear()
    _PAIRS.clear()


def register():
    clear()
    bpy.utils.register_class(HAIRMESH_OT_focus_fold)
    select.FOLLOW.append(remember)
    bpy.app.handlers.load_post.append(clear)


def unregister():
    bpy.app.handlers.load_post.remove(clear)
    select.FOLLOW.remove(remember)
    bpy.utils.unregister_class(HAIRMESH_OT_focus_fold)
    clear()
