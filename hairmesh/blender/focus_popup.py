# SPDX-License-Identifier: GPL-3.0-or-later
"""Place D once, beside the work. Never track mouse motion or refit on a fold."""
import bpy
from . import owner, pick, select
from ..core import edit

UNITS = 16
_output = {}


def _projected(context, root, P, sel):
    if root is None or P is None or context.region_data is None:
        return []
    region = context.region
    project = pick.region_projector(region, context.region_data, root.matrix_world)
    points = select.anchors_of(P, sel)
    curves = {}
    for a in points[-10:]:
        for c in edit.curvesWith(P, a):
            curves[c.id] = c
    if not points:
        for key in sel.items[-10:]:
            item = P.items.get(key)
            if not item:
                continue
            ids = ((item.a, item.b) if item.type == 'surface' else
                   (item.src,) if item.type == 'tube' else (item.id,))
            for i in ids:
                c = P.items.get(i)
                if c and c.type == 'curve':
                    curves[c.id] = c
    result = []
    def add(pos):
        p = project(pos)
        if p and 0 <= p[0] < region.width and 0 <= p[1] < region.height:
            result.append((region.x + p[0], region.y + p[1]))
    for c in curves.values():
        # Include the actual width of the ribbon, including painted thickness.
        rings = (c.ribRings or (c.ribX or {}).get('rings')) if c.rib else None
        if rings:
            for ring in rings[::max(1, len(rings)//24)]:
                for point in ring:
                    add(point)
        elif c.rib and c.ribF:
            for f in c.ribF[::max(1, len(c.ribF)//24)]:
                for side in (-f.w, f.w):
                    add(f.p.clone().addScaledVector(f.A, side))
        for a in c.anchors[::max(1, len(c.anchors)//24)]:
            add(a.pos)
        samples = c.samples or ()
        for s in samples[::max(1, len(samples)//24)]:
            add(s.p)
    for a in points[-32:]:
        add(a.pos)
    return result


def position(mx, my, rect, window, scale, points):
    """All coordinates are window-local pixels, with origin at bottom left."""
    x0, y0, x1, y1 = rect
    ww, _ = window
    width = (UNITS+1)*20*scale
    gap, pad = 46*scale, 12*scale
    # Leave expansion room below the header even if the press was near the bottom.
    height = min(430*scale, y1-y0-2*pad)
    top = min(y1-pad, max(y0+height+pad, my+76*scale))
    lo, hi = pad, max(pad, ww-width-pad)
    # Try next to the cursor and beyond the selection first. If room is tight,
    # prefer crossing an editor boundary to covering the point being edited.
    xs = [mx+gap, mx-gap-width, x1-width-pad, x0+pad, lo, hi]
    visible = [x for x, y in points if top-height-pad <= y <= top+pad]
    if visible:
        xs.extend((max(visible)+gap, min(visible)-width-gap))
    def cost(x):
        right = x+width
        cursor = max(0., min(mx-x+gap, right-mx+gap))
        outside = max(x0+pad-x, 0.) + max(right-x1+pad, 0.)
        hits = sum(x-gap*.65 < v < right+gap*.65 for v in visible)
        distance = max(0., x-mx, mx-right)
        return (cursor, hits, outside*1.7 + distance)
    left = min((min(hi, max(lo, x)) for x in xs), key=cost)
    return left, top


def _bounds(context):
    r = context.region
    x0, x1 = r.x, r.x+r.width
    y0, y1 = r.y, r.y+r.height
    for rail in context.area.regions:
        if rail.width < 3 or rail.height < 3:
            continue
        if rail.type == 'UI' and x0 < rail.x < x1:
            x1 = rail.x
        if rail.type == 'TOOLS' and x0 < rail.x+rail.width < x1:
            x0 = rail.x+rail.width
    return x0, y0, x1, y1


def popup_token(context):
    popup = getattr(context, 'region_popup', None)
    if popup is None and getattr(context.region, 'type', None) == 'TEMPORARY':
        popup = context.region
    if popup is not None:
        return str(popup.as_pointer())
    return ''


def is_output(token):
    return bool(token and _output.get(token))


class HAIRMESH_OT_focus_page(bpy.types.Operator):
    """在原位置查看生成范围或返回当前选择"""
    bl_idname = 'hairmesh.focus_page'
    bl_label = '切换生成设置'
    bl_options = {'INTERNAL'}
    token: bpy.props.StringProperty(options={'SKIP_SAVE', 'HIDDEN'})

    def execute(self, context):
        if not self.token:
            return {'CANCELLED'}
        state = not is_output(self.token)
        _output.clear()
        if state:
            _output[self.token] = True
        select.redraw(context)
        return {'FINISHED'}


class HAIRMESH_OT_show_focus(bpy.types.Operator):
    """在所选头发旁打开常用设置，Esc 收起"""
    bl_idname = 'hairmesh.show_focus'
    bl_label = 'HairMesh · 就近调整'
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and context.area is not None and context.area.type == 'VIEW_3D'

    def invoke(self, context, event):
        from . import tool
        _output.clear()
        win = context.window
        if not win or not context.region or context.region.type != 'WINDOW':
            return bpy.ops.wm.call_panel('INVOKE_DEFAULT', **tool.POPUP_PROPS)
        mx, my = event.mouse_x, event.mouse_y
        scale = pick.ui_scale(context)
        root, P, sel = select.current(context)
        points = _projected(context, root, P, sel)
        left, top = position(mx, my, _bounds(context), (win.width, win.height), scale, points)
        # The first selected button is the fixed top-left tool button. Panels
        # without a tool row use Blender's centred first-item anchor.
        offset = 90 if P is not None and not P.conv else (UNITS+1)*10
        x = int(left + offset*scale)
        y = int(top - 20*scale)
        try:
            win.cursor_warp(x, y)
            return bpy.ops.wm.call_panel('INVOKE_DEFAULT', **tool.POPUP_PROPS)
        finally:
            win.cursor_warp(mx, my)


CLASSES = (HAIRMESH_OT_focus_page, HAIRMESH_OT_show_focus)
