# SPDX-License-Identifier: GPL-3.0-or-later
"""Direct shaping for one selected wall or one lock. No replacement of Blender's object transforms."""
from copy import deepcopy
import math

import bpy

from ..core import edit, rib, walls
from . import deferred, focus_lock, keymaps, live, ops_rib, owner, select, session, tool
from .coords import f32


def _target(P, sel):
    if P is None or P.conv:
        return None, ()
    if sel.anchors:
        c = focus_lock._scope(P, sel)[0]
        if c is not None and edit.isVisible(P, c):
            pts = select.anchors_of(P, sel)
            if not (rib.ribEnds(P, c) and c.anchors[0] in pts):
                return c, pts
    elif len(sel.items) == 1:
        it = select.last_item(P, sel)
        if it is not None and edit.isVisible(P, it):
            if it.type == 'surface' and None not in walls.wallCurves(P, it):
                return it, ()
            if it.type == 'curve' and it.rib and len(it.anchors) >= 2:
                return it, it.anchors[1:] if rib.ribEnds(P, it) else it.anchors[:]
    return None, ()


def hint(context, P, sel):
    item, points = _target(P, sel)
    if item is None:
        return ''
    km = context.window_manager.keyconfigs.user.keymaps.get(keymaps.TOOL_KM)
    key = next((k.to_string() for k in km.keymap_items
                if k.idname == 'hairmesh.focus_drag' and k.active), None) if km else None
    if not key:
        return ''
    if points:
        return f'{key} 调宽 · T 切换扭转'
    return f'{key} 调隆起 · 滚轮分段'


class Edit:
    """Store the original shape until confirmation. Adapt every selected width proportionally."""
    def __init__(self, P, item, pts):
        self.P, self.item, self.points = P, item, pts
        self.wall = item.type == 'surface'
        self.orig = deepcopy(item.p if self.wall else item.rib)
        self.pixels, self.degrees, self.turn = 0., 0., False
        if self.wall:
            self.lines = max(0, int(item.p.get('segs') or 1)-1)
            self.base = item.p.get('bulge') or 0.
        else:
            # The slider's per-drag budget should not carry into a fresh modal tool.
            ops_rib._COST.pop((item.id, len(item.samples or ())), None)
            vals = rib.ribAnchorVals(P, item)
            indexes = {a.id: i for i, a in enumerate(item.anchors)}
            self.start = [(a, vals['w'][indexes[a.id]], vals['r'][indexes[a.id]]) for a in pts]
            if len(pts) == len(item.anchors):
                # For a proportional edit, newly inserted anchors still interpolate.
                keyed = [s for s in self.start if item.rib['k'].get(rib._key(s[0]))]
                self.start = keyed or self.start
            self.minimum = min(0., -180. - min(r for _, _, r in self.start))
            self.maximum = max(0., 180. - max(r for _, _, r in self.start))
        self.dirty = False

    def move(self, dx=0., lines=0):
        if not dx and not lines:
            return
        if self.wall:
            if not self.lines and dx:
                self.lines = 1
            self.lines = min(11, max(0, self.lines + lines))
            self.pixels = max(-1., min(1., self.base+self.pixels/240+dx/240))*240-self.base*240
            value = f32(self.base+self.pixels/240)
            walls.setWallProp(self.P, self.item, 'segs', self.lines+1)
            walls.setWallProp(self.P, self.item, 'bulge', value)
        else:
            if self.turn:
                self.degrees = min(self.maximum, max(self.minimum, self.degrees + dx*.6))
            else:
                self.pixels = min(720., max(-720., self.pixels + dx))
            if not self.pixels and not self.degrees:
                self.restore()
                return
            for a, w0, r0 in self.start:
                width = w0 * math.pow(2., self.pixels/130)
                if not w0:
                    width = max(0., self.pixels/130) * self.P.S.scale*.02
                k = self.item.rib['k'].setdefault(rib._key(a), {})
                k.update(w=f32(width) if self.pixels else w0,
                         r=f32(r0 + self.degrees) if self.degrees else r0)
            self.item.ribDirty = True
            ops_rib.reshape(self.P, [self.item])
        self.dirty = True

    def restore(self):
        if self.wall:
            self.item.p = deepcopy(self.orig)
            self.item.dirty = True
            self.P.rev += 1
        else:
            self.item.rib = deepcopy(self.orig)
            self.item.ribDirty = True
            ops_rib.reshape(self.P, [self.item])
        self.dirty = False

    def text(self):
        if self.wall:
            depth = f"隆起 {self.item.p.get('bulge', 0):.2f}" if self.lines else '移动鼠标自动加线'
            return f'{depth}   滚轮分段 {self.lines}'
        suffix = ' · 尖端保持为零' if self.item.anchors[-1] in self.points and rib.ribPropValue(self.item, 'tip') else ''
        value = f'扭转 {self.degrees:+.1f}°' if self.turn else f'宽度 ×{2**(self.pixels/130):.2f}'
        return f'{value} · {len(self.points)} 点{suffix}   T 切换宽度 / 扭转'


class HAIRMESH_OT_focus_drag(bpy.types.Operator):
    """单选发片调隆起，滚轮改分段。选发束或其锚点调宽度，T 切换扭转。左键确认，Esc 还原"""
    bl_idname = 'hairmesh.focus_drag'
    bl_label = 'HairMesh · 直接调形'
    bl_options = {'UNDO', 'BLOCKING'}

    @classmethod
    def poll(cls, context):
        return (context.mode == 'OBJECT' and context.area is not None and context.area.type == 'VIEW_3D'
                and owner.visible(context) and tool.is_active(context)
                and context.scene.hairmesh.subtool == 'SELECT')

    def invoke(self, context, event):
        root, P, sel = select.current(context)
        item, pts = _target(P, sel)
        if not item:
            self.report({'INFO'}, '请单选一张发片、一束头发或该束可编辑的锚点')
            return {'CANCELLED'}
        if deferred.pending():
            self.report({'INFO'}, '请等上一次调整完成')
            return {'CANCELLED'}
        self.root = root
        self.op = Edit(P, item, pts)
        self.x = event.mouse_x
        self._header(context)
        context.window_manager.modal_handler_add(self)
        return {'RUNNING_MODAL'}

    def _header(self, context):
        warn = '' if context.scene.hairmesh.live_preview else '实时预览已关闭 · '
        live.header(context.area, 'HairMesh  ·  ' + warn + self.op.text() + '    左键确认    Esc 还原')
        context.area.tag_redraw()

    def cancel(self, context):
        try:
            live.cancel(self.root.name)
            self.op.restore()
            if session.get_project(self.root) is self.op.P:
                live.update(context, self.root, commit=False)
        except ReferenceError:
            pass
        finally:
            live.header(context.area, None)
            select.redraw(context)

    def modal(self, context, event):
        t, op = event.type, self.op
        try:
            if t == 'WINDOW_DEACTIVATE' or (t in {'RIGHTMOUSE', 'ESC'} and event.value == 'PRESS'):
                self.cancel(context)
                return {'CANCELLED'}
            if t in {'RET', 'NUMPAD_ENTER','LEFTMOUSE'} and event.value == 'PRESS':
                live.header(context.area, None)
                if (not op.dirty or session.find_root(context) != self.root
                        or session.get_project(self.root) is not op.P):
                    self.cancel(context)
                    return {'CANCELLED'}
                return select.commit(context, self.root, op.P)
            if t == 'T' and event.value == 'PRESS' and not op.wall and not event.is_repeat:
                op.turn = not op.turn
                self._header(context)
            elif t == 'MOUSEMOVE' or (op.wall and t in {'WHEELUPMOUSE','WHEELDOWNMOUSE'}):
                if t == 'MOUSEMOVE':
                    op.move((event.mouse_x - self.x) / max(1., context.preferences.system.ui_scale))
                    self.x = event.mouse_x
                else:
                    op.move(lines=1 if t == 'WHEELUPMOUSE' else -1)
                live.schedule(self.root.name, delay=.06)
                self._header(context)
            return {'RUNNING_MODAL'}
        except Exception:
            self.cancel(context)
            raise


CLASSES = (HAIRMESH_OT_focus_drag,)
