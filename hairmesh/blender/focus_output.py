# SPDX-License-Identifier: GPL-3.0-or-later
"""Compact native controls for mesh output and an existing Profile."""
from typing import NamedTuple

import bpy

from ..core import conversion, convert, groups, tube as profile
from . import meshes, native_groups, owner, props, select, session
from .coords import f32, length_text, root_scale
from .focus_common import field, leave_panel, section


def _preview_items(P, key):
    return [P.items[i] for i in (P.conv or {}).get(key, ()) if i in P.items]


def _preview_key(root, P):
    # Approval only applies to the project and preview shown in the dialog.
    return (root.as_pointer(), tuple((m.id, m.token) for m in _preview_items(P, 'entries')),
            tuple(m.id for m in _preview_items(P, 'replaced')))


class HAIRMESH_OT_focus_keep_mesh(bpy.types.Operator):
    """保留本次预览。替换已有网格前会列出受影响的对象"""
    bl_idname = 'hairmesh.focus_keep_mesh'
    bl_label = '保留网格'
    bl_options = {'UNDO'}
    backup_previous: bpy.props.BoolProperty(name='备份旧网格', default=True, options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        if not owner.visible(context):
            return False
        _root, P, _sel = select.current(context)
        if P is None or not P.conv or not P.conv.get('entries'):
            cls.poll_message_set('请先生成网格预览')
            return False
        return True

    def invoke(self, context, event):
        root, P, _sel = select.current(context)
        if not _preview_items(P, 'replaced'):
            return self.execute(context)
        self._preview = _preview_key(root, P)
        return context.window_manager.invoke_props_dialog(
            self, width=400, title='替换已有网格？', confirm_text='确认替换')

    def draw(self, context):
        root, P, _sel = select.current(context)
        layout = self.layout
        if P is None or _preview_key(root, P) != self._preview:
            layout.label(text='预览已改变，请取消并重新检查。', icon='ERROR')
            return
        old = _preview_items(P, 'replaced')
        kept = set(conversion.adoptions(P).values())
        objects = meshes.mesh_objects(root, clean=False)
        layout.label(text=f'将替换 {len(old)} 个旧网格', icon='ERROR')
        for mesh in old[:8]:
            ob = objects.get(mesh.id)
            action = '重建几何' if mesh.id in kept else '移除旧输出'
            layout.label(text=f'{action}  ·  {ob.name if ob else mesh.name}')
        if len(old) > 8:
            layout.label(text=f'另有 {len(old) - 8} 个旧网格')
        layout.separator()
        layout.label(text='手改顶点、UV、权重和形态键可能丢失。')
        layout.prop(self, 'backup_previous', text='在当前场景备份旧网格')
        if self.backup_previous:
            layout.label(text='副本在「HairMesh 旧网格备份」，默认隐藏。')
        else:
            layout.label(text='本次不保留副本。', icon='ERROR')

    def execute(self, context):
        root, P, _sel = select.current(context)
        if P is None or not P.conv:
            return {'CANCELLED'}
        key = getattr(self, '_preview', None)
        if (key is not None or _preview_items(P, 'replaced')) and key != _preview_key(root, P):
            self.report({'WARNING'}, '请检查预览并确认要替换的网格')
            return {'CANCELLED'}
        return bpy.ops.hairmesh.confirm_conversion('EXEC_DEFAULT', backup_previous=self.backup_previous)


def _names(layout, context, P, sel, names):
    if len(names) == 1:
        layout.label(text=names[0], icon='OUTLINER_COLLECTION')
    elif names:
        body = section(layout, context, P, sel, 'fo_targets', f'{len(names)} 个输出集合', names[0] + ' 等')
        if body is not None:
            for name in names:
                body.label(text=name, icon='OUTLINER_COLLECTION')


def _spacings(P):
    # Use the actual write set, including descendants with no separate output.
    # convShown reads defaults without initializing the group's stored settings.
    return tuple((g.id, g.name, f32(groups.convShown(P, g)['step']))
                 for g in groups.convTargets(P))


def _range_text(P, steps):
    marked = set(P.settings.convChecked)
    via = sum(i not in marked for i, _, _ in steps)
    return f'{len(steps) - via} 个勾选组' + (f'及 {via} 个子组' if via else '')


def _step_labels(layout, context, root, steps, limit):
    buckets = {}
    for _, name, step in steps:
        buckets.setdefault(step, []).append(name)
    units = context.scene.unit_settings
    for value, names in list(buckets.items())[:limit]:
        label = length_text(value * root_scale(root), units.system, units.length_unit,
                            units.scale_length, units.use_separate, prec=6) if value else '自动'
        count = f' 等 {len(names)} 组' if len(names) > 1 else ''
        layout.label(text=f'{label}  ·  {names[0]}{count}')
    if len(buckets) > limit:
        layout.label(text=f'另有 {len(buckets) - limit} 种间距')


class _Batch(NamedTuple):
    project: int
    scale: float
    checked: tuple
    default_step: float | None
    steps: tuple


def _spacing_key(context, root, P):
    if P is None or P.conv or context.scene.hairmesh.output_scope != 'MARKED':
        return None
    return _Batch(root.session_uid, root_scale(root), tuple(P.settings.convChecked),
                  P.settings.step, _spacings(P))


class HAIRMESH_OT_focus_unify_spacing(bpy.types.Operator):
    """确认后统一所有勾选集合、它们的子集合和项目默认间距。取消则保留各组原值"""
    bl_idname = 'hairmesh.focus_unify_spacing'
    bl_label = '统一环线间距'
    bl_options = {'INTERNAL', 'UNDO'}

    spacing: bpy.props.FloatProperty(name='新间距', min=0, unit='LENGTH', precision=6,
                                     description='零表示自动间距', options={'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        if not owner.visible(context) or context.scene.hairmesh.output_scope != 'MARKED':
            return False
        _, P, _ = select.current(context)
        return P is not None and not P.conv and bool(P.settings.convChecked)

    def invoke(self, context, event):
        root, P, _ = select.current(context)
        self._batch = _spacing_key(context, root, P)
        if not self._batch or not self._batch.steps:
            return {'CANCELLED'}
        _, _, first_step = self._batch.steps[0]
        self.spacing = first_step * self._batch.scale
        return context.window_manager.invoke_props_dialog(
            self, width=330, title='统一环线间距', confirm_text='确认统一')

    def draw(self, context):
        root, P, _ = select.current(context)
        if self._batch != _spacing_key(context, root, P):
            self.layout.label(text='输出范围或间距已变化，请取消后重试', icon='ERROR')
            return
        steps = self._batch.steps
        self.layout.label(text='将同步' + _range_text(P, steps) + '和项目默认值')
        _step_labels(self.layout, context, root, steps, 6)
        self.layout.prop(self, 'spacing', text='统一为')

    def execute(self, context):
        root, P, _ = select.current(context)
        batch = getattr(self, '_batch', None)
        if not batch or batch != _spacing_key(context, root, P):
            self.report({'WARNING'}, '请重新检查要统一间距的集合')
            return {'CANCELLED'}
        # A deliberate confirmation may choose the first group's existing value.
        # The unit slider normally treats that as an unchanged display echo.
        groups.setConv(P, 'step', f32(self.spacing / batch.scale))
        return select.commit(context, root, P, touch=[c.id for c in P.curves()])


def draw_batch_spacing(layout, context, P):
    steps = _spacings(P)
    if not steps or P.conv:
        return
    if len({step for _, _, step in steps}) == 1:
        layout.label(text='同步' + _range_text(P, steps) + '和项目默认值', icon='INFO')
        field(layout, context, props.measure(P, 'conv_step'), '环线间距')
        return
    layout.label(text='各组环线间距不同', icon='INFO')
    _step_labels(layout, context, session.find_root(context), steps, 2)
    layout.label(text='统一会同步' + _range_text(P, steps))
    layout.label(text='项目默认间距也会更新')
    row = layout.row()
    row.operator_context = 'INVOKE_REGION_WIN'
    row.operator('hairmesh.focus_unify_spacing', text='统一环线间距…')


def _preview(layout, context, P, sel):
    # Native collection focus can change after Generate. Only entries own this preview.
    pending = _preview_items(P, 'entries')
    if not pending:
        layout.label(text='预览目标已丢失，请取消。', icon='ERROR')
        layout.operator('hairmesh.cancel_conversion', text='取消预览')
        return
    _names(layout, context, P, sel, [P.items[m.parent].name if m.parent in P.items else m.name for m in pending])
    faces = sum(len(m.data.faces) for m in pending if m.data is not None)
    layout.label(text=f'预览  ·  {len(pending)} 个网格  ·  {faces:,} 个面', icon='MESH_DATA')
    count = len(_preview_items(P, 'replaced'))
    if count:
        layout.label(text=f'将替换 {count} 个旧网格', icon='ERROR')
        layout.label(text='手改、UV、权重和形态键可能丢失')
    row = layout.row(align=True)
    row.operator('hairmesh.focus_keep_mesh', text='检查替换…' if count else '保留网格', icon='CHECKMARK')
    row.operator('hairmesh.cancel_conversion', text='取消预览', icon='X')


def draw_output(layout, context, P, sel):
    layout = layout.column()
    layout.use_property_decorate = False
    layout.operator_context = 'INVOKE_REGION_WIN'
    if P.conv:
        _preview(layout, context, P, sel)
        return
    hm = context.scene.hairmesh
    active = hm.output_scope == 'ACTIVE'
    group = native_groups.active_group(context, session.find_root(context), P)
    targets = ([group.id] if group else []) if active else list(P.settings.convChecked)
    plan = convert.conversionPlan(P, targets)
    row = layout.row(align=True)
    row.prop_enum(hm, 'output_scope', 'ACTIVE', text='当前集合')
    row.prop_enum(hm, 'output_scope', 'MARKED', text='批量生成')
    if active:
        if group:
            layout.label(text=group.name + '  ·  含子集合', icon='OUTLINER_COLLECTION')
        else:
            layout.label(text='请在大纲选择头发源集合', icon='INFO')
    elif targets:
        _names(layout, context, P, sel, [g.name for g, _, _ in plan])
        layout.label(text='未单独勾选的子组随父组输出')
    else:
        layout.label(text='请在集合属性中勾选批量输出', icon='INFO')
    if plan:
        if active:
            field(layout, context, props.measure(P, 'group_step'), '环线间距')
        else:
            draw_batch_spacing(layout, context, P)
    elif targets:
        layout.label(text='需要发束、截面、发片或发旋', icon='INFO')
    row = layout.row()
    row.enabled = bool(plan)
    leave_panel(row, context, 'hairmesh.convert', text='生成网格预览', icon='MESH_DATA').scope = hm.output_scope
    view = conversion.viewOf(P)
    if view is not None:
        layout.separator()
        layout.label(text='整个项目  ·  回改后请重新生成')
        row = layout.row(align=True)
        for mode, label in (('LIVE', '编辑源线'), ('BAKED', '查看上次网格')):
            row.operator('hairmesh.conversion_view', text=label, depress=view == mode.lower()).mode = mode


def draw_profile(layout, context, P, tube, sel):
    layout = layout.column()
    layout.use_property_decorate = False
    layout.operator_context = 'INVOKE_REGION_WIN'
    for i, part in enumerate(('发根', '中段', '发梢')):
        field(layout, context, props.measure(P, f'tube_r{i}'), part + '半径')
    body = section(layout, context, P, sel, 'fp_tip', '发梢收尖', '已开启' if tube.p.get('collapse') else '关闭')
    if body is not None:
        field(body, context, 'tube_collapse', '末端收为一点')
        if tube.p.get('collapse'):
            field(body, context, 'tube_tip_len', '收尖长度比例', slider=True)
    points = len(profile.tubeProfs(tube)[0])
    body = section(layout, context, P, sel, 'fp_shape', '截面形状与旋转', f'{points} 个轮廓点')
    if body is not None:
        leave_panel(body, context, 'hairmesh.profile_editor', text='编辑截面轮廓', icon='CURVE_BEZCIRCLE').target = 'TUBE'
        for i, part in enumerate(('发根', '中段', '发梢')):
            field(body, context, f'tube_rot{i}', part + '旋转角度')
        if tube.profs and len(tube.profs) == 3:
            for i, text in ((1, '中段沿用发根轮廓'), (2, '发梢沿用中段轮廓')):
                if tube.profs[i] != tube.profs[i - 1]:
                    body.operator('hairmesh.tube_same_profile', text=text, icon='LINKED').k = i
    extras = profile.extrasOf(P, tube)
    body = section(layout, context, P, sel, 'fp_extras', '附加效果', f'{len(extras)} 项')
    if body is not None:
        for x in extras:
            row = body.row(align=True)
            row.operator('hairmesh.select', text=x.name, icon='MODIFIER').item = x.id
            eye = 'HIDE_ON' if x.visible is False else 'HIDE_OFF'
            row.operator('hairmesh.toggle_visible', text='', icon=eye).item = x.id
        n = len(profile.modTubes(P, sel.items))
        body.label(text=f'添加到选中的 {n} 个截面' if n > 1 else '添加效果')
        for kinds in ((('MASK', '遮罩'), ('THICK', '厚度'), ('TWIST', '扭转')),
                      (('NOISE', '噪波'), ('CURL', '卷曲'))):
            row = body.row(align=True)
            for kind, label in kinds:
                row.operator('hairmesh.add_extra', text=label).kind = kind


CLASSES = (HAIRMESH_OT_focus_keep_mesh, HAIRMESH_OT_focus_unify_spacing)
