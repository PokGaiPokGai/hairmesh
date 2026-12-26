# SPDX-License-Identifier: GPL-3.0-or-later
"""Compact controls for a wall, its two edges or ordinary curves."""
from copy import deepcopy
from dataclasses import replace
from math import isfinite

import bpy

from ..core import curves as CM, edit, effects, scissors, walls
from ..core.surfaces import hasTwin, wallCrownRoot
from . import ops_walls, owner, select
from .focus_common import field, section


def _segments(sf, key='segs'):
    return max(0, int(sf.p.get(key) or 1) - 1)


def _editable(context, P, sf):
    return (P is not None and not P.conv and context.mode == 'OBJECT'
            and owner.visible(context) and sf is not None and edit.isVisible(P, sf))


class HAIRMESH_OT_focus_wall_bulge(bpy.types.Operator):
    """把横向分段设为 1。保留已有隆起，原值为零时设为 15%"""
    bl_idname = 'hairmesh.focus_wall_bulge'
    bl_label = '加中线并隆起'
    bl_options = {'INTERNAL', 'UNDO'}

    def execute(self, context):
        root, P, sel = select.current(context)
        sf = select.last_wall(P, sel) if P else None
        if (not _editable(context, P, sf) or len(sel.items) != 1 or sel.anchors
                or _segments(sf) or None in walls.wallCurves(P, sf)):
            self.report({'INFO'}, '请单选一张横向分段为 0 的发片')
            return {'CANCELLED'}
        walls.setWallProp(P, sf, 'segs', 2)
        if not sf.p.get('bulge'):
            walls.setWallProp(P, sf, 'bulge', .15)
        return select.commit(context, root, P)


def _pair_wall(P, curves):
    if len(curves) != 2 or curves[0] is curves[1]:
        return None
    ids = {c.id for c in curves}
    found = [s for s in P.surfaces() if {s.a, s.b} == ids]
    return found[0] if len(found) == 1 else None


def _blocked(P, sf, pair):
    """insertKeepShape splits *all* curves on a welded segment. Require independent edges."""
    a, b = pair
    if a is None or b is None or a is b:
        return '缺少独立的两条边界曲线'
    if len(a.anchors) == len(b.anchors):
        return '两边点数已相同'
    if not all(edit.isVisible(P, it) for it in (sf, a, b)):
        return '请先显示发片和两边'
    if any(s is not sf for s in walls.wallsOfCurves(P, pair)):
        return '边界与其他发片共用，请手动补点'
    users = P.anchor_curves()
    for c in pair:
        if (len(c.anchors) < 2 or c.rib is not None or c.closed or c.para
                or c.ring is not None or c.conn or c.junc or c.path or c.mirOf):
            return '自动补点仅适用于普通开放曲线'
        if (len({p.id for p in c.anchors}) != len(c.anchors)
                or any(users.get(p.id) != [c] or p.att or p.pass_ or p.sec is not None
                       for p in c.anchors)):
            return '有共享或受约束的锚点，请手动补点'
    ids = {a.id, b.id}
    points = {p.id for c in pair for p in c.anchors}
    if (any(t.src in ids for t in P.tubes())
            or any(h.get('c') in ids for g in P.guides() for h in g.hits)
            or any(p.att and p.att.c in ids for p in P.anchors.values())
            or any((c.mirOf and c.mirOf[0] in ids)
                   or any(seg[0] in ids for seg in c.path or ())
                   or points.intersection((c.rib or {}).get('ends') or ())
                   for c in P.curves())):
        return '其他造型引用了边界，请手动补点'
    return ''


def _add_points(P, edge, count):
    # Stage ONLY this independent curve. The native split adds anchors and writes
    # handle overrides. Keep the original Anchor instances and copy the overrides.
    work = replace(edge, anchors=edge.anchors.copy(), ovr=deepcopy(edge.ovr), fair_cache=None)
    stage = replace(P, items={work.id: work}, anchors={p.id: p for p in work.anchors}, _memo={})
    added = []
    for _ in range(count):
        samples = CM.sampleCurve(stage, work, per=12)
        lengths = [0.] * (len(work.anchors) - 1)
        for p, q in zip(samples, samples[1:]):
            lengths[p.seg] += p.p.distanceTo(q.p)
        if not all(isfinite(d) and d > 0 for d in lengths) or stage.uid in P.anchors:
            return False
        index = max(range(len(lengths)), key=lengths.__getitem__)
        added.append(scissors.insertKeepShape(stage, work, index, .5))
    if len(work.anchors) != len(edge.anchors) + count:
        return False
    edge.anchors, edge.ovr, edge.fair_cache = work.anchors, work.ovr, None
    P.anchors.update((p.id, p) for p in added)
    P.uid, P.gen, P.rev = stage.uid, stage.gen, stage.rev
    CM.markAnchorsDirty(P, added)
    return True


class HAIRMESH_OT_focus_match_edges(bpy.types.Operator):
    """只在点少的一边逐次拆分最长曲线段。保留原有锚点，锁定分割处手柄。Ctrl Z 整次撤销"""
    bl_idname = 'hairmesh.focus_match_edges'
    bl_label = '配平两边点数'
    bl_options = {'INTERNAL', 'UNDO'}

    def execute(self, context):
        root, P, sel = select.current(context)
        sf = None
        if P and not sel.anchors:
            if len(sel.items) == 1:
                sf = select.last_wall(P, sel)
            elif len(sel.items) == 2:
                sf = _pair_wall(P, select.curves_of(P, sel))
        if not _editable(context, P, sf):
            self.report({'INFO'}, '请单选一张可见发片或它的两条边')
            return {'CANCELLED'}
        pair = walls.wallCurves(P, sf)
        why = _blocked(P, sf, pair)
        if why:
            self.report({'INFO'}, why)
            return {'CANCELLED'}
        short, long = sorted(pair, key=lambda c: len(c.anchors))
        count = len(long.anchors) - len(short.anchors)
        if not _add_points(P, short, count):
            self.report({'WARNING'}, '曲线段异常，未补点')
            return {'CANCELLED'}
        return select.commit(context, root, P, touch=[short.id], report=self.report,
                             msg=f'{short.name} 已补 {count} 点，两边各 {len(long.anchors)} 点')


CLASSES = (HAIRMESH_OT_focus_wall_bulge, HAIRMESH_OT_focus_match_edges)


def _point_counts(pair):
    return ' · '.join(f'{side} {len(c.anchors)} 点' for side, c in zip('AB', pair))


def _match(layout, P, sf, pair):
    if len(pair[0].anchors) == len(pair[1].anchors):
        return
    why = _blocked(P, sf, pair)
    if why:
        layout.label(text=why, icon='INFO')
        return
    a, b = (len(c.anchors) for c in pair)
    side = 'A' if a < b else 'B'
    layout.operator('hairmesh.focus_match_edges', text=f'{side} 边补 {abs(a-b)} 点，配平至 {max(a,b)} 点')


def _positions(layout, context, P, sf, sel):
    n = _segments(sf)
    offset = sf.p.get('segOff') or 0
    spread = sf.p.get('segSpread') or 0
    status = '未分段' if not n else '居中'
    if n and offset:
        status = ('偏向 A ' if offset < 0 else '偏向 B ') + f'{abs(offset):.0%}'
    if n > 1 and spread:
        direction = '向外展开' if spread > 0 else '向中间收拢'
        status = f'{status} · {direction}' if offset else f'{direction} {abs(spread):.0%}'
    box = section(layout, context, P, sel, 'wall_pos', '分段位置', status)
    if box is None:
        return
    if not n:
        box.label(text='横向分段设为 1 可调偏移', icon='INFO')
        return
    field(box, context, 'wall_seg_off', '偏移 A / B', slider=True)
    if n > 1:
        field(box, context, 'wall_seg_spread', '向两侧展开', slider=True)
    else:
        box.label(text='横向分段至少为 2 才能展开', icon='INFO')


def _bulge_row(layout, context, attr, label, flip, value):
    split = layout.split(factor=.80, align=True)
    field(split, context, attr, label, slider=True)
    toggle = split.row(align=True)
    toggle.enabled = bool(value)
    toggle.prop(context.scene.hairmesh, flip, text='反向')


def _back(layout, context, P, sf, sel):
    status = '已开启' if hasTwin(sf) else '关闭'
    if not sf.p.get('bulge'):
        status = '暂停' if sf.p.get('b2on') else '需隆起'
    box = section(layout, context, P, sel, 'wall_back', '背面', status)
    if box is None:
        return
    if not sf.p.get('bulge'):
        box.label(text='先将正面隆起调到非零', icon='INFO')
        return
    hm = context.scene.hairmesh
    box.prop(hm, 'wall_b2on', text='生成背面')
    if hasTwin(sf):
        field(box, context, 'wall_b2segs', '横向分段')
        if _segments(sf, 'b2segs'):
            _bulge_row(box, context, 'wall_b2bulge', '背面隆起', 'wall_b2flip',
                       sf.p.get('b2bulge', sf.p.get('bulge')))
        else:
            box.label(text='背面分段设为 1 可调隆起', icon='INFO')


def draw_wall(layout, context, P, sf, sel):
    hm = context.scene.hairmesh
    pair = walls.wallCurves(P, sf)
    if None in pair:
        layout.label(text='边界曲线缺失', icon='ERROR')
        return
    single = len(sel.items) == 1 and not sel.anchors
    if not single:
        layout.label(text='除整理布线外，只改末选发片', icon='INFO')
    field(layout, context, 'wall_segs', '横向分段')
    if _segments(sf):
        _bulge_row(layout, context, 'wall_bulge', '隆起', 'wall_flip', sf.p.get('bulge'))
    elif single:
        layout.operator('hairmesh.focus_wall_bulge', text='加中线并隆起', icon='ADD')
    else:
        layout.label(text='横向分段设为 1 可调隆起', icon='INFO')
    if wallCrownRoot(P, sf):
        field(layout, context, 'wall_bfade', '发根过渡', slider=True)
    if sf.p.get('jfade') is not None and effects.fadeActs(P, sf, 'jfade'):
        field(layout, context, 'wall_jfade', '交接处过渡', slider=True)
    layout.separator()
    _positions(layout, context, P, sf, sel)
    _back(layout, context, P, sf, sel)
    box = section(layout, context, P, sel, 'wall_edges', '边界曲线', _point_counts(pair))
    if box is not None:
        box.operator('hairmesh.select_wall_curves', text='选中两边').which = 'BOTH'
        row = box.row(align=True)
        for side, c in zip('AB', pair):
            row.operator('hairmesh.select_wall_curves', text=f'{side} · {c.name}').which = side
        if single:
            _match(box, P, sf, pair)
    count = len(select.walls_of(P, sel))
    scope = f'所选 {count} 片' if count > 1 else '当前发片'
    box = section(layout, context, P, sel, 'wall_topology', '布线', scope)
    if box is not None:
        box.prop(hm, 'wall_clean', text=f'整理布线（{scope}）')
        box.label(text='相邻发片的环线也可能倾斜')


def draw_curves(layout, context, P, curves, sel):
    if not curves:
        return
    two = len(sel.items) == len(curves) == 2 and not sel.anchors and curves[0] is not curves[1]
    sf = _pair_wall(P, curves) if two else None
    linked = walls.wallsOfCurves(P, curves)
    if sf:
        row = layout.row(align=True)
        row.operator_context = 'EXEC_DEFAULT'
        row.operator('hairmesh.select_wall', text='回到发片', icon='BACK').wall = sf.id
        pair = walls.wallCurves(P, sf)
        layout.label(text=_point_counts(pair))
        _match(layout, P, sf, pair)
        layout.separator()
    elif (two and all(len(c.anchors) >= 2 and edit.isVisible(P, c)
                      and not (c.ring or c.rib or c.closed or c.junc or c.conn or c.path or c.para)
                      for c in curves)
          and not any({w.a, w.b} == set(sel.items) for w in linked)):
        choice = ops_walls.wall_key_choice(context, False)
        if choice in ('walls', 'exact'):
            layout.operator('hairmesh.wall_key', text='创建发片  ·  F', icon='ADD')
        elif choice == 'pie':
            layout.label(text='交叉曲线请在视口按 F 选择接法', icon='INFO')
    if linked and not (sf and len(linked) == 1):
        box = section(layout, context, P, sel, 'curve_walls', '关联发片', f'{len(linked)} 片')
        if box is not None:
            box.operator_context = 'EXEC_DEFAULT'
            for wall in linked:
                box.operator('hairmesh.select_wall', text=wall.name).wall = wall.id
    if len(curves) > 1:
        mixed = [label for key, label in (('round','圆润'),('fair','平滑'),('asm','平顺'))
                 if len({getattr(c, key, None) or 0. for c in curves}) > 1]
        layout.operator('hairmesh.select', text='只调末选 · ' + curves[-1].name).curve = curves[-1].id
        status = '多个值' if mixed else '同时修改'
        layout = section(layout, context, P, sel, 'curve_multi', f'调整 {len(curves)} 条曲线', status)
        if layout is None:
            return
        if mixed:
            layout.label(text='、'.join(mixed)+'不同 · 显示末选值')
            layout.label(text='只统一修改的项')
    shaped = effects.curveActs(P, curves, 'round')
    even = effects.curveActs(P, curves, 'asm')
    if shaped:
        field(layout, context, 'curve_round', '圆润度', slider=True)
        field(layout, context, 'curve_fair', '平滑度', slider=True)
    elif all(len(c.anchors) < 3 and not (c.closed or c.junc or c.ring) for c in curves):
        layout.label(text='曲线上右键补到 3 点可调弯曲', icon='INFO')
    else:
        layout.label(text='圆润和平滑需至少 3 点的开放曲线', icon='INFO')
    if even:
        field(layout, context, 'curve_even', '平顺锚点', slider=True)
    elif shaped:
        layout.label(text='共享或附着的内点不能平顺', icon='INFO')
    if any(c.ovr for c in curves):
        layout.label(text='固定手柄不跟随圆润度和平滑度', icon='INFO')
