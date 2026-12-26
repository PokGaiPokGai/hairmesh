# SPDX-License-Identifier: GPL-3.0-or-later
"""Create native HairMesh source curves without leaving Blender Mesh Edit Mode."""
import math

import bmesh
import bpy

from ..core import curves, edit, mesh_paths
from ..core.selection import Selection
from ..core.vec3 import V3
from . import coords, draw, native_groups, owner, pick, select, session, tool

_DESTINATION = 'hairmesh_from_selection'
_preview = {}
_handle = None


def _selection(ob, inverse, face_mode):
    bm = bmesh.from_edit_mesh(ob.data)
    ids = {v: i for i, v in enumerate(bm.verts) if v.select and not v.hide}
    if not ids:
        return None
    if ob.get('hairmesh_type') == 'live':
        raise ValueError('请选原网格，HairMesh 实时预览会自动重建')
    # Work on copies in project space. No mesh operators, normals, head snapping or temporary objects.
    matrix = inverse @ ob.matrix_world
    vertices = {i: V3(*coords.from_blender(*(matrix @ v.co))) for v, i in ids.items()}
    if not all(math.isfinite(x) for p in vertices.values() for x in (p.x, p.y, p.z)):
        raise ValueError('选点坐标无效')
    pairs = []
    faces = []
    for v, i in ids.items():
        for e in v.link_edges:
            if e.select and not e.hide:
                j = ids.get(e.other_vert(v))
                if j is not None and i < j:
                    pairs.append((i, j))
        for f in v.link_faces:
            if f.select and not f.hide and f.verts[0] == v and all(w in ids for w in f.verts):
                faces.append([ids[w] for w in f.verts])
    history = [ids[v] for v in bm.select_history if isinstance(v, bmesh.types.BMVert) and v in ids]
    return vertices, mesh_paths.paths(vertices, pairs, history, faces, face_mode)


def _destination(root, P):
    for gid, (col, _) in native_groups.collections(root).items():
        if not col.get(_DESTINATION):
            continue
        group = P.items.get(gid)
        if group is not None and group.type == 'group':
            if not edit.isVisible(P, group):
                raise ValueError(f'目标集合「{group.name}」已隐藏，请先显示该集合')
            return group
    return None


def _same(c, vertices, path):
    ids, closed = path
    if c.type != 'curve' or c.closed != closed or len(c.anchors) != len(ids):
        return False
    return any(all(a.pos.distanceTo(vertices[i]) < 1e-8 for a, i in zip(c.anchors, order))
               for order in (ids, ids[::-1]))


class HAIRMESH_OT_mesh_to_curve(bpy.types.Operator):
    """在选点原位生成可编辑曲线。沿选中边排序，散点按 Shift 点选顺序连接，单排面取两侧。保留网格和编辑模式"""
    bl_idname = 'hairmesh.mesh_to_curve'
    bl_label = '选中点转 HairMesh 曲线'
    bl_options = {'UNDO'}

    @classmethod
    def poll(cls, context):
        return (context.mode == 'EDIT_MESH' and context.edit_object is not None
                and owner.visible(context) and context.area is not None and context.area.type == 'VIEW_3D')

    def execute(self, context):
        from mathutils import Matrix
        from .scene_build import make_root
        try:
            root, P, sel = select.current(context)
            if root is None and session.roots_in(context.scene):
                raise ValueError('请先在大纲视图激活目标 HairMesh 项目的集合')
            if root is not None:
                if P is None or not root.is_editable:
                    raise ValueError('当前 HairMesh 项目无法编辑')
                if not root.visible_get() or getattr(P, '_native_root_hidden', False):
                    raise ValueError('请先显示对应的 HairMesh 项目')
                if P.iso is not None:
                    raise ValueError('请先退出 HairMesh 隔离显示')
                if abs(root.matrix_world.to_3x3().determinant()) < 1e-18:
                    raise ValueError('HairMesh 根物体的缩放为零')
            inverse = root.matrix_world.inverted() if root else Matrix.Identity(4)
            face_mode = bool(context.tool_settings.mesh_select_mode[2])
            work = []
            for ob in context.objects_in_mode_unique_data:
                if ob.type == 'MESH' and ob.data.total_vert_sel:
                    data = _selection(ob, inverse, face_mode)
                    if data:
                        work.append(data)
            if not work:
                selected = [ob for ob in context.selected_objects
                            if ob.type == 'MESH' and not ob.data.is_editmode]
                if len(selected) == 1:
                    raise ValueError(f'正在编辑「{context.edit_object.name}」，请进入「{selected[0].name}」的编辑模式再选点、边或面')
                raise ValueError('没有选中网格元素，请选至少两个顶点、一条边链或单排面')
            group = _destination(root, P) if root else None
        except ValueError as exc:
            self.report({'WARNING'}, str(exc))
            return {'CANCELLED'}

        if root is None:
            P = edit.new_project('hair-project.hairmesh')
            root, _ = make_root(context, 'hair-project', P)
        if group is None:
            # Do not put reference curves into an unrelated previously active lock.
            group = edit.addItem(P, 'group', None, {'name': '选点曲线'})
            P.settings.convChecked.append(group.id)
        targets = [(vertices, path) for vertices, paths in work for path in paths]
        previous = [P.items[i] for i in sel.items if i in P.items and P.items[i].parent == group.id]
        if len(previous) == len(targets) and all(_same(c, v, path) for c, (v, path) in zip(previous, targets)):
            self.report({'INFO'}, '这些曲线刚刚已生成，未重复创建')
            return {'CANCELLED'}

        made = []
        for vertices, paths in work:
            made.extend(mesh_paths.make_curves(P, group.id, vertices, paths))
        # A free curve has no output mesh. Sample just the new curves without
        # rebuilding existing live meshes while the source is in edit mode.
        for c in made:
            curves.rebuildCurve(P, c)
        session.save_project(root, P)
        col = native_groups.collections(root)[group.id][0]
        col[_DESTINATION] = True
        chosen = [c.id for c in made]
        select.store(context.scene.hairmesh, Selection(chosen, []))
        _remember(context, root, chosen)
        select.redraw(context)
        self.report({'INFO'}, f'「{col.name}」新增 {len(made)} 条 HairMesh 曲线，可继续选点')
        return {'FINISHED'}


def _menu(self, context):
    if HAIRMESH_OT_mesh_to_curve.poll(context):
        self.layout.separator()
        self.layout.operator(HAIRMESH_OT_mesh_to_curve.bl_idname, icon='CURVE_BEZCURVE')


def _remember(context, root, ids):
    token = (context.scene.session_uid, context.edit_object.session_uid, root.session_uid)
    if token != _preview.get('token'):
        _preview.clear()
    _preview.update(token=token, root=root.name)
    _preview.setdefault('ids', set()).update(ids)
    _preview.pop('key', None)


def _draw():
    """Temporary feedback in the mesh viewport only. No selectable proxy object."""
    if not _preview:
        return
    ctx = bpy.context
    if ctx.mode != 'EDIT_MESH' or ctx.edit_object is None:
        _preview.clear()
        return
    if not owner.visible(ctx) or not draw.overlays_on(ctx) or tool.is_active(ctx):
        return
    root = ctx.scene.objects.get(_preview['root'])
    if root is None or _preview['token'] != (ctx.scene.session_uid, ctx.edit_object.session_uid, root.session_uid):
        return
    if not root.visible_get() or ctx.region_data is None:
        return
    try:
        P = session.get_project(root)
    except (ReferenceError, ValueError, KeyError):
        return
    ids = tuple(i for i in _preview['ids'] if (c := P.items.get(i)) is not None
                and c.type == 'curve' and edit.isVisible(P, c))
    if not ids:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    key = (id(P), P.rev, ids)
    if key != _preview.get('key'):
        lines = []
        for i in ids:
            c = P.items[i]
            # A redo can restore the curve from text before its first cached sample.
            pts = [coords.to_blender(s.p) for s in (c.samples or curves.sampleCurve(P, c))]
            for a, b in zip(pts, pts[1:]):
                lines.extend((a, b))
        if not lines:
            return
        batch = batch_for_shader(draw._line_shader(), 'LINES',
                                 {'pos': lines, 'color': [(0.12, 0.83, 1., 1.)] * len(lines)})
        _preview.update(key=key, batch=batch)
    old_depth, old_blend = gpu.state.depth_test_get(), gpu.state.blend_get()
    gpu.matrix.push_projection()
    gpu.matrix.push()
    try:
        gpu.state.blend_set('ALPHA')
        gpu.state.depth_test_set('NONE' if pick.blender_xray(ctx) else 'LESS_EQUAL')
        gpu.matrix.multiply_matrix(root.matrix_world)
        proj = draw.offset_projection(gpu.matrix.get_projection_matrix(), ctx.region_data, draw.CURVE_OFFSET)
        gpu.matrix.load_projection_matrix(proj)
        draw._draw_curves({'lines': _preview['batch']}, None, ctx.region, 1.15 * pick.line_scale(ctx), 1.)
    finally:
        gpu.matrix.pop()
        gpu.matrix.pop_projection()
        gpu.state.depth_test_set(old_depth)
        gpu.state.blend_set(old_blend)


_MENUS = (bpy.types.VIEW3D_MT_edit_mesh_context_menu, bpy.types.VIEW3D_MT_edit_mesh_vertices,
          bpy.types.VIEW3D_MT_edit_mesh_edges)


def register():
    global _handle
    bpy.utils.register_class(HAIRMESH_OT_mesh_to_curve)
    for menu in _MENUS:
        menu.append(_menu)
    if not bpy.app.background:
        _handle = bpy.types.SpaceView3D.draw_handler_add(_draw, (), 'WINDOW', 'POST_VIEW')


def unregister():
    global _handle
    if _handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle, 'WINDOW')
        _handle = None
    _preview.clear()
    for menu in reversed(_MENUS):
        menu.remove(_menu)
    bpy.utils.unregister_class(HAIRMESH_OT_mesh_to_curve)
