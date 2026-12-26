# SPDX-License-Identifier: GPL-3.0-or-later
"""One selection inspector, drawn unchanged in the viewport's D popover and N sidebar."""
import bpy

from ..core import edit
from ..core.selection import Selection
from . import (focus_common as common, focus_lock, focus_wall, focus_output,
               focus_drag, focus_popup, native_groups, owner, select, session, tool)
from .focus_common import field, section


class HAIRMESH_OT_focus_pair(bpy.types.Operator):
    """重新选中刚才的两条曲线，不扩大到整个发束"""
    bl_idname = 'hairmesh.focus_pair'
    bl_label = '回到两条边'
    bl_options = {'INTERNAL', 'UNDO'}

    def execute(self, context):
        root, P, sel = select.current(context)
        pair = common.source_pair(context, P, sel) if P else ()
        if not pair:
            return {'CANCELLED'}
        select.store(context.scene.hairmesh, Selection(list(pair), []))
        select.redraw(context)
        return {'FINISHED'}


class HAIRMESH_MT_focus_project(bpy.types.Menu):
    bl_label = '项目与头模'

    def draw(self, context):
        root = session.find_root(context)
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        if root is not None:
            head = session.head_object(root)
            layout.operator('hairmesh.set_head', text='头模 · ' + (head.name if head else '指定头模'), icon='MESH_DATA')
            layout.operator('hairmesh.migrate_project', text='迁移头发…', icon='MOD_MESHDEFORM')
            layout.separator()
            layout.operator('hairmesh.save_project', text='保存 .hairmesh', icon='FILE_TICK')
            layout.operator('hairmesh.export_project', text='另存 .hairmesh…', icon='EXPORT')
        layout.operator('hairmesh.import_project', text='导入 .hairmesh…', icon='IMPORT')
        layout.operator('hairmesh.new_project', text='新建项目…', icon='ADD')


class HAIRMESH_PT_focus_output(bpy.types.Panel):
    """Output is a separate operation with an explicit collection scope."""
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'HEADER'
    bl_label = 'HairMesh · 生成网格'
    bl_ui_units_x = 18

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and session.find_root(context) is not None

    def draw(self, context):
        root, P, sel = select.current(context)
        if P is not None:
            focus_output.draw_output(self.layout, context, P, sel)


def output_button(row):
    op = common.leave_panel(row, bpy.context, 'wm.call_panel', text='生成…', icon='MESH_DATA')
    op.name = 'HAIRMESH_PT_focus_output'
    op.keep_open = True


def _tools(layout, context, active, token):
    hm = context.scene.hairmesh
    row = layout.row(align=True)
    op = common.leave_panel(row, context, 'hairmesh.set_subtool', text='选择', icon='RESTRICT_SELECT_OFF',
                            depress=active and hm.subtool == 'SELECT')
    op.subtool = 'SELECT'
    op.activate = True
    common.leave_panel(row, context, 'hairmesh.draw_lock', text='画发束', icon='GREASEPENCIL',
                       depress=active and hm.subtool == 'DRAW' and hm.draw_mode == 'LOCK')
    row.menu('HAIRMESH_MT_workflow_tools', text='', icon='DOWNARROW_HLT')
    if token:
        op = row.operator('hairmesh.focus_page', text='返回' if focus_popup.is_output(token) else '生成…',
                          icon='BACK' if focus_popup.is_output(token) else 'MESH_DATA')
        op.token = token
    else:
        output_button(row)


def _draw_pen(layout, context, root, P, sel):
    hm = context.scene.hairmesh
    g = native_groups.active_group(context, root, P)
    target = g.name if g else '新建头发集合'
    layout.menu('HAIRMESH_MT_draw_target', text='下一笔 · ' + target, icon='OUTLINER_COLLECTION')
    row = layout.row(align=True)
    for key, text in (('LOCK', '发束'), ('FREEHAND', '自由画'), ('ANCHORS', '逐点')):
        row.prop_enum(hm, 'draw_mode', key, text=text)
    if hm.draw_mode == 'LOCK':
        from .ops_draw import lock_start_text
        field(layout, context, 'lock_width', '画笔宽度')
        if sel.anchors:
            layout.label(text=lock_start_text(P, sel), icon='INFO')
    elif hm.draw_mode == 'FREEHAND':
        from .ops_draw import head_shown
        if head_shown(root, P):
            row = layout.row(align=True)
            row.prop_enum(hm, 'draw_project', 'SURFACE', text='最近表面')
            row.prop_enum(hm, 'draw_project', 'HEAD', text='仅头模')
        else:
            layout.label(text='未显示头模 · 投到最近表面', icon='INFO')
        field(layout, context, 'draw_distance', '离表面距离')
        layout.separator(factor=.55)
        row = layout.row(align=True)
        row.prop_enum(hm, 'draw_simplify_mode', 'TOLERANCE', text='按误差取点')
        row.prop_enum(hm, 'draw_simplify_mode', 'COUNT', text='按数量取点')
        if hm.draw_simplify_mode == 'COUNT':
            field(layout, context, 'draw_count', '每笔点数')
        else:
            field(layout, context, 'draw_simplify', '简化程度', slider=True)
    body = layout if hm.draw_mode == 'ANCHORS' else section(
        layout, context, P, sel, 'pen_point', '新锚点', '圆滑' if hm.draw_anchors == 'SMOOTH' else '尖角')
    if body is not None:
        row = body.row(align=True)
        row.prop_enum(hm, 'draw_anchors', 'SMOOTH', text='圆滑')
        row.prop_enum(hm, 'draw_anchors', 'SHARP', text='尖角')


def _anchors(layout, context, P, sel, anchors):
    from .ops_guides import selected_ring, ring_rows
    from . import ui
    ring = selected_ring(P, sel)
    if ring is not None:
        ui._rows(layout, context, ring_rows(context, P, ring, ui.room(context)))
        return
    c = None
    if len(anchors) == 1:
        owners = list(edit.curvesWith(P, anchors[0]))
        if len(owners) == 1:
            c = owners[0]
    title = f'选中 {len(anchors)} 个锚点'
    if c is not None:
        i = c.anchors.index(anchors[0])
        where = ('发梢' if i == len(c.anchors)-1 else '发根' if not i else '锚点') if c.rib else '锚点'
        title = f'{c.name} · {where} {i+1}/{len(c.anchors)}'
    elif len(anchors) == 1 and len(owners) > 1:
        title = f'共享锚点 · 关联 {len(owners)} 条曲线'
    row = layout.row(align=True)
    row.menu('HAIRMESH_MT_source_items', text=title, icon='DECORATE_KEYFRAME')
    if common.source_pair(context, P, sel):
        row.operator('hairmesh.focus_pair', text='回两边', icon='LOOP_BACK')
    elif c is not None and not c.rib:
        row.operator('hairmesh.select', text='选线', icon='LOOP_BACK').curve = c.id
    focus_lock.draw_anchors(layout, context, P, anchors, sel)


def _selection(layout, context, P, sel):
    from . import ui
    anchors = select.anchors_of(P, sel)
    if anchors:
        _anchors(layout, context, P, sel, anchors)
        return
    it = select.last_item(P, sel)
    if it is None:
        layout.menu('HAIRMESH_MT_source_items', text='选择头发元素', icon='RESTRICT_SELECT_OFF')
        layout.label(text='选点调局部 · 选两条线按 F 建片')
        return
    tube = select.profile_tube(P, sel)
    kind = {'curve': '曲线', 'surface': '发片', 'mesh': '网格', 'group': '集合',
            'crown': '发旋', 'guide': '引导线', 'tube': '截面'}.get(it.type, '效果')
    if it.type == 'curve' and it.rib:
        kind = '发束'
    elif tube:
        kind = '截面'
    icon = {'curve': 'CURVE_DATA', 'surface': 'MOD_LATTICE', 'group': 'OUTLINER_COLLECTION',
            'mesh': 'MESH_DATA'}.get(it.type, 'MODIFIER')
    label = f'{kind} · {it.name}'
    curves = select.curves_of(P, sel)
    if len(sel.items) > 1:
        label += f'  (共 {len(sel.items)})'
    if len(sel.items) == len(curves) == 2 and not any(c.rib for c in curves):
        pair = focus_wall._pair_wall(P, curves)
        label = f'{pair.name} · 两条边' if pair else f'{curves[0].name} ＋ {curves[1].name}'
    layout.menu('HAIRMESH_MT_source_items', text=label, icon=icon)
    if it.type == 'surface':
        focus_wall.draw_wall(layout, context, P, it, sel)
    elif it.type == 'curve' and len(curves) > 1 and not it.rib:
        focus_wall.draw_curves(layout, context, P, curves, sel)
    elif tube is not None:
        if len(sel.items) > 1:
            layout.label(text='半径只改当前截面', icon='INFO')
        focus_output.draw_profile(layout, context, P, tube, sel)
    elif it.type == 'curve' and it.rib:
        if len(sel.items) > 1:
            layout.label(text='轮廓只改当前发束', icon='INFO')
        focus_lock.draw_lock(layout, context, P, it, sel)
    elif it.type == 'curve':
        focus_wall.draw_curves(layout, context, P, curves, sel)
        if len(sel.items) == 1 and not it.ring and not it.closed and len(it.samples or ()) >= 2:
            body = section(layout, context, P, sel, 'curve_profile', '添加截面', '沿曲线生成')
            if body is not None:
                body.prop(context.scene.hairmesh_profile, 'mod_preset', text='形状')
                body.operator('hairmesh.apply_modifier', text='沿这条曲线生成截面', icon='ADD')
    elif it.type == 'group':
        common.leave_panel(layout, context, 'hairmesh.draw_in_collection', text='在这个集合画发束', icon='GREASEPENCIL').group = it.id
        layout.label(text='生成范围按大纲活动集合或批量勾选', icon='INFO')
    elif it.type == 'mesh':
        focus_output.draw_output(layout, context, P, sel)
    else:
        if it.type == 'xmod' and it.tube in P.items:
            layout.operator('hairmesh.select', text='回到截面 · ' + P.items[it.tube].name, icon='BACK').item = it.tube
        ui._rows(layout, context, tool._selection_rows(context, ui.room(context)))


def draw(layout, context):
    from . import ui
    root, P, sel = select.current(context)
    layout.operator_context = 'INVOKE_REGION_WIN'
    layout.use_property_decorate = False
    if P is None:
        if root is not None or session.find_root(context) is not None:
            layout.label(text='无法读取 HairMesh 项目', icon='ERROR')
        else:
            layout.operator('hairmesh.new_project', text='从选中的头模开始', icon='ADD')
            layout.operator('hairmesh.import_project', text='导入 .hairmesh', icon='IMPORT')
        return
    if P.conv:
        focus_output.draw_output(layout, context, P, sel)
        return
    if context.mode != 'OBJECT':
        layout.label(text='回到物体模式编辑头发', icon='INFO')
        return
    active = tool.is_active(context)
    hm = context.scene.hairmesh
    mode = hm.subtool if active else 'SELECT'
    token = focus_popup.popup_token(context)
    _tools(layout, context, active, token)
    layout.separator(factor=.4)
    if focus_popup.is_output(token):
        focus_output.draw_output(layout, context, P, sel)
        return
    if mode == 'DRAW':
        _draw_pen(layout, context, root, P, sel)
    elif mode == 'SELECT':
        with common.fixed_sections(layout.column(align=True)) as shape:
            _selection(shape, context, P, sel)
            if active and sel:
                if not hm.live_preview:
                    shape.prop(hm, 'live_preview', text='开启实时预览')
                if tool.viewport_state(context)[1]:
                    shape.prop(hm, 'drag_on_head', text='拖动时贴合头模')
    else:
        ui._rows(layout, context, tool.selection_rows(context, ui.room(context, sub=False), tool_only=True), sub=False)
        if mode in {'GUIDES', 'CROWN'} and sel:
            item = select.last_item(P, sel)
            if (item and item.type in {'guide','crown'}) or sel.anchors:
                _selection(layout, context, P, sel)
    if active and mode == 'SELECT' and sel:
        quick = focus_drag.hint(context, P, sel)
        if quick:
            layout.label(text=quick, icon='MOUSE_MOVE')


CLASSES = (*focus_popup.CLASSES, *focus_wall.CLASSES, *focus_lock.CLASSES, *focus_output.CLASSES,
           *focus_drag.CLASSES, HAIRMESH_OT_focus_pair, HAIRMESH_MT_focus_project, HAIRMESH_PT_focus_output)


def register():
    common.register()
    for cls in CLASSES:
        bpy.utils.register_class(cls)
    focus_lock.register_props()


def unregister():
    focus_lock.unregister_props()
    for cls in reversed(CLASSES):
        bpy.utils.unregister_class(cls)
    common.unregister()
