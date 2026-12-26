# SPDX-License-Identifier: GPL-3.0-or-later
"""Compact lock and anchor controls shared by the viewport and sidebar."""
import bpy
from bpy.props import FloatProperty, IntProperty, PointerProperty

from ..core import effects, rib
from ..core.js import truthy
from ..core.selection import Selection
from . import brush, ops_rib, props, select
from .coords import f32, field_same
from .focus_common import field, leave_panel, section


def _scope(P, sel):
    """Only offer whole-lock controls when every selected point has the same owner.

    In particular, sel.items can retain an unrelated curve after inserting points
    with a line. Never use it to guess the owner of an anchor selection.
    """
    pairs = rib.ribAnchorList(P, sel.anchors)
    if not pairs:
        return None, False
    c = pairs[0][1]
    if len(pairs) != len(sel.anchors) or any(owner is not c for _, owner in pairs):
        return None, True
    return c, True


def _anchor_owner(context):
    root, P, sel = select.current(context)
    c = _scope(P, sel)[0] if P is not None and sel.anchors else None
    return root, P, c


def _lock_value(key):
    # Same edit and undo path as the full panel, without selecting the curve.
    def get(self):
        _, _, c = _anchor_owner(bpy.context)
        return float(rib.ribPropValue(c, key)) if c is not None else 0.0

    def set_value(self, value):
        root, P, c = _anchor_owner(bpy.context)
        if c is not None and not field_same(rib.ribPropValue(c, key), f32(value)):
            rib.ribProp(c, key, f32(value))
            ops_rib._after(root, P, [c])
    return get, set_value


class HairMeshFocusLockProps(bpy.types.PropertyGroup):
    tip: FloatProperty(name='收尖长度', description='占整束长度的比例，设为 0 保留平切末端',
                       min=0.0, max=0.8, subtype='FACTOR', default=0.25,
                       get=_lock_value('tip')[0], set=_lock_value('tip')[1])
    smooth: FloatProperty(name='截面平滑', description='平滑整束宽度和扭转的过渡',
                          min=0.0, max=1.0, subtype='FACTOR', default=0.4,
                          get=_lock_value('smooth')[0], set=_lock_value('smooth')[1])


class HAIRMESH_OT_focus_lock_point(bpy.types.Operator):
    """只选一个锚点调整宽度和扭转，保留其他点的数值"""
    bl_idname = 'hairmesh.focus_lock_point'
    bl_label = '选择发束锚点'
    bl_options = {'UNDO', 'INTERNAL'}

    curve: IntProperty(default=-1, options={'HIDDEN', 'SKIP_SAVE'})
    anchor: IntProperty(default=-1, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def description(cls, context, properties):
        if properties.anchor < 0:
            return '仅选这束，调整整束轮廓或涂抹厚度'
        return cls.__doc__

    def execute(self, context):
        from . import tool
        _, P, sel = select.current(context)
        c = P.items.get(self.curve) if P is not None else None
        if c is None or c.type != 'curve' or not truthy(c.rib):
            return {'CANCELLED'}
        if sel.anchors:
            if not any(k is c for a, k in rib.ribAnchorList(P, sel.anchors)):
                return {'CANCELLED'}
        elif select.last_item(P, sel) is not c:
            return {'CANCELLED'}
        if self.anchor >= 0 and not any(a.id == self.anchor for a in c.anchors):
            return {'CANCELLED'}
        # A ribbon brush stays active in SELECT. Once the width button has
        # replaced the brush UI, the next viewport click must pick, not paint.
        paint = brush.running('RIB')
        if paint is not None:
            if paint.stroke is not None:
                return {'CANCELLED'}
            brush.stop(context)
        in_view = context.area is not None and context.area.type == 'VIEW_3D'
        if context.scene.hairmesh.subtool != 'SELECT' or (in_view and not tool.is_active(context)):
            bpy.ops.hairmesh.set_subtool(subtool='SELECT', activate=True)
        # click_anchor deliberately extends a multi-selection on an already
        # selected point. Here we explicitly want just one point, every time.
        nxt = Selection([c.id], []) if self.anchor < 0 else Selection([], [self.anchor])
        select.store(context.scene.hairmesh, nxt)
        select.redraw(context)
        return {'FINISHED'}


class HAIRMESH_OT_focus_match_points(bpy.types.Operator):
    """对齐到最后选中的点。只修改指定的一个参数"""
    bl_idname = 'hairmesh.focus_match_points'
    bl_label = '按末选点统一'
    bl_options = {'INTERNAL', 'UNDO'}

    rotation: bpy.props.BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        root, P, sel = select.current(context)
        c = _scope(P, sel)[0] if P is not None and not P.conv else None
        if (c is None or len(sel.anchors) < 2 or
                (rib.ribEnds(P, c) and c.anchors[0].id in sel.anchors)):
            return {'CANCELLED'}
        key = 'r' if self.rotation else 'w'
        rib.ribAnchorSet(P, sel.anchors, key, rib.ribAnchorPanel(P, sel.anchors)[key])
        ops_rib.reshape(P, [c])
        return select.commit(context, root, P)


class HAIRMESH_OT_focus_flat_tip(bpy.types.Operator):
    """把这束的收尖长度设为零，保留末端锚点原有的宽度和扭转"""
    bl_idname = 'hairmesh.focus_flat_tip'
    bl_label = '平切发梢'
    bl_options = {'UNDO', 'INTERNAL'}

    curve: IntProperty(default=-1, options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        root, P, c = _anchor_owner(context)
        if c is None or c.id != self.curve or not rib.ribPropValue(c, 'tip'):
            return {'CANCELLED'}
        rib.ribProp(c, 'tip', 0.0)
        ops_rib.reshape(P, [c])
        return select.commit(context, root, P)


def _point(layout, c, a, text, icon='NONE'):
    op = layout.operator('hairmesh.focus_lock_point', text=text, icon=icon)
    op.curve = c.id
    op.anchor = a.id if a is not None else -1


def _first_editable(P, c):
    if not c.anchors:
        return None
    # Favour a middle point. On a two-point lock prefer a free root over
    # a tapered end, unless the root is controlled by other curves.
    i = (len(c.anchors) - 1) // 2
    if i == 0 and len(c.anchors) > 1 and rib.ribEnds(P, c):
        i += 1
    return c.anchors[i]


def _paint(layout, context, c, key, name):
    enum = ops_rib.ENUM_OF[key]
    on = brush.running('RIB') is not None and brush.props(context).brush_rib_kind == enum
    row = layout.row(align=True)
    row.operator_context = 'INVOKE_REGION_WIN'
    op = leave_panel(row, context, 'hairmesh.brush', text=('停止' if on else '涂抹') + name, icon='BRUSH_DATA', depress=on)
    op.kind = 'RIB'
    op.rib = enum
    if effects.ribClearActs(c, key):
        clear = row.operator('hairmesh.rib_clear', text='', icon='X')
        clear.kind = enum
        clear.curve = c.id
    if on:
        field(layout, context, 'brush_rib_intensity' if key == 'off' else 'brush_rib_strength',
              '笔刷强度', slider=True)
        if key == 'off':
            layout.label(text='Ctrl 外推 · Ctrl + Alt 擦除')
        else:
            layout.label(text='Ctrl 擦除 · Shift 平滑')


def _thickness(layout, context, P, c, sel):
    if rib.ribVolOf(P, c):
        return
    extruded = effects.ribExtruded(c)
    depth = rib.ribPropValue(c, 'extH')
    status = ('深度为零' if not depth else '已涂抹') if extruded else '先刷挤出'
    box = section(layout, context, P, sel, 'lock_depth', '厚度与边缘', status)
    if box is None:
        return
    if context.scene.hairmesh.subtool == 'DRAW':
        op = box.operator('hairmesh.set_subtool', text='结束绘制，切到选择', icon='RESTRICT_SELECT_OFF')
        op.subtool = 'SELECT'
        op.activate = True
        return
    if len(rib.ribCurvesSel(P, sel.items, sel.anchors)) > 1:
        _point(box, c, None, '仅选当前发束后涂抹')
        return
    _paint(box, context, c, 'ext', '挤出')
    if not extruded:
        box.label(text='刷出厚度后可调偏移和黏合')
        return
    field(box, context, 'rib_ext_h', '挤出深度', slider=True)
    if not depth:
        box.label(text='增大深度才能看到厚度', icon='INFO')
    field(box, context, 'rib_ext_inv', '反向挤出')
    field(box, context, 'rib_ext_fade', '挤出渐弱长度', slider=True)
    box.separator()
    _paint(box, context, c, 'off', '偏移')
    if effects.ribOffFadeActs(c):
        field(box, context, 'rib_off_fade', '偏移渐弱长度', slider=True)
    else:
        box.label(text='刷动边缘后可调偏移渐弱')
    box.separator()
    _paint(box, context, c, 'glue', '黏合')


def draw_lock(layout, context, P, c, sel):
    a = _first_editable(P, c)
    if a is not None:
        _point(layout, c, a, f'调宽度和扭转 · 第 {c.anchors.index(a) + 1} 点', 'CURVE_BEZCURVE')
    field(layout, context, 'rib_tip', '收尖长度', slider=True)
    field(layout, context, 'rib_smooth', '截面平滑', slider=True)
    _thickness(layout, context, P, c, sel)


def _lock_points(layout, context, P, c, anchors, sel):
    data = context.window_manager.hairmesh_focus_lock
    tip = c.anchors[-1]
    root = c.anchors[0]
    ends = rib.ribEnds(P, c)
    bound = bool(ends and root in anchors)
    pointed = tip in anchors and rib.ribPropValue(c, 'tip') > 0
    single = len(anchors) == 1
    end_only = single and tip in anchors
    # Keep both arrows under the same mouse positions at the root and tip.
    row = layout.row(align=True)
    if single:
        i = c.anchors.index(anchors[0])
        prev = row.row(align=True)
        prev.enabled = i > 0
        _point(prev, c, c.anchors[max(0, i - 1)], '前一点', 'TRIA_LEFT')
        nxt = row.row(align=True)
        nxt.enabled = i + 1 < len(c.anchors)
        _point(nxt, c, c.anchors[min(i + 1, len(c.anchors) - 1)], '后一点', 'TRIA_RIGHT')
    else:
        a = next((a for a in reversed(anchors) if not (a is root and bound)), anchors[-1])
        _point(row, c, a, f'仅选第 {c.anchors.index(a) + 1} 点')
    _point(row, c, None, '选整束')
    if end_only:
        layout.prop(data, 'tip', text='收尖长度', slider=True)
        if pointed:
            layout.label(text='尖端宽度为零，宽度影响前段', icon='INFO')
            op = layout.operator('hairmesh.focus_flat_tip', text='平切发梢')
            op.curve = c.id
    if bound:
        layout.label(text=f'发根由 {len(ends)} 个起点控制', icon='LOCKED')
        if not single:
            layout.label(text='调整宽度和扭转前请排除发根')
    else:
        controls = layout
        if not single:
            vals = rib.ribAnchorVals(P, c)
            chosen = set(sel.anchors)
            indices = [i for i, a in enumerate(c.anchors) if a.id in chosen]
            mixed = [label for key, label in [('w', '宽度'), ('r', '扭转')]
                     if len({vals[key][i] for i in indices}) > 1]
            status = '、'.join(mixed)+'不同' if mixed else '宽度和扭转'
            controls = section(layout, context, P, sel, 'lock_multi', f'统一设置 {len(anchors)} 点', status)
            if mixed and controls is not None:
                controls.label(text='以末选点为起始值，只统一修改的项')
                row = controls.row(align=True)
                for prop in mixed:
                    op = row.operator('hairmesh.focus_match_points', text=prop+'同末选')
                    op.rotation = prop == '扭转'
        if controls is not None:
            field(controls, context, props.measure(P, 'rib_anchor_w'),
                  '收尖前宽度' if pointed and single else '宽度')
            field(controls, context, 'rib_anchor_r', '扭转')
    layout.separator()
    summary = '截面平滑' if end_only else '收尖与平滑'
    body = section(layout, context, P, sel, 'lock_whole', '整束轮廓', summary)
    if body is not None:
        if not end_only:
            body.prop(data, 'tip', text='整束收尖长度', slider=True)
        body.prop(data, 'smooth', text='整束截面平滑', slider=True)


def draw_anchors(layout, context, P, anchors, sel):
    if not anchors:
        return
    c, has_lock = _scope(P, sel)
    if c is not None:
        _lock_points(layout, context, P, c, anchors, sel)
    elif has_lock:
        layout.label(text='跨曲线选点，请单选一束调宽度', icon='INFO')
    if has_lock:
        layout = section(layout, context, P, sel, 'lock_handle', '锚点与手柄', '平滑与连接')
        if layout is None:
            return
    if effects.smoothActs(P, anchors):
        if len({a.smooth for a in anchors}) > 1:
            layout.label(text='平滑度有多个值 · 修改会统一', icon='INFO')
        field(layout, context, 'anchor_smooth', '锚点平滑', slider=True)
    else:
        layout.label(text='交汇曲线自动控制平滑', icon='INFO')
    row = layout.row(align=True)
    if effects.recalcActs(P, anchors):
        row.operator('hairmesh.recalc_handles', text='重算手柄')
    row.menu('HAIRMESH_MT_anchor_more', text='连接与拆分')


CLASSES = (HairMeshFocusLockProps, HAIRMESH_OT_focus_lock_point, HAIRMESH_OT_focus_flat_tip,
           HAIRMESH_OT_focus_match_points)


def register_props():
    bpy.types.WindowManager.hairmesh_focus_lock = PointerProperty(type=HairMeshFocusLockProps)


def unregister_props():
    del bpy.types.WindowManager.hairmesh_focus_lock
