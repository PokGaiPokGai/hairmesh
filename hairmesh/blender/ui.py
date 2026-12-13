# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 Riel
"""Quick actions on D and editing controls in Properties > Modifiers > HairMesh."""
import bpy
from bpy.props import BoolProperty, EnumProperty, IntProperty, StringProperty
import json

from ..core import effects
from ..core.hairmesh_io import ProjectFormatError
from . import fit, icons, ops_groups, ops_rib, owner, props, select, session, tool
from .ops_draw import HAIRMESH_MT_draw_target


def room(context, sub=True):
    """the units the rows of a panel get: the sidebar's width less its margins, scroll bar and tabs (a sub-panel a
    little less); the pop-up's width without a region (-b). Part 2b of the lot ux7: the rows wrap and stack by it."""
    region = getattr(context, 'region', None)
    if region is None or region.width <= 0:
        return tool.ROOM
    from .ops_outliner import SIDEBAR_PAD
    padding = 3.4 if context.area and context.area.type == 'PROPERTIES' else SIDEBAR_PAD
    return max(6.0, region.width / (fit.UNIT_PX * fit.scale()) - padding - (0.6 if sub else 0.0))


def _rows(layout, context, rows, sub=True):
    tool.draw_rows(layout, context.scene.hairmesh, rows, room(context, sub))


def show_properties(context, report=None):
    """Open HairMesh in an existing Properties editor on this screen."""
    area = next((a for a in context.screen.areas if a.type == 'PROPERTIES'), None) if context.screen else None
    if area is None:
        if report is not None:
            report({'INFO'}, 'Open a Properties editor, then choose Modifiers > HairMesh')
        return {'CANCELLED'}
    area.spaces.active.context = 'MODIFIER'
    area.tag_redraw()
    return {'FINISHED'}


def show_sidebar(context):
    area = context.area
    area.spaces.active.show_region_ui = True
    area.tag_redraw()
    region = next(r for r in area.regions if r.type == 'UI')
    try:
        region.active_panel_category = 'HairMesh'
    except (AttributeError, TypeError):
        area_id = area.as_pointer()

        def select_category():
            for window in bpy.context.window_manager.windows:
                for current in window.screen.areas:
                    if current.as_pointer() == area_id and current.type == 'VIEW_3D':
                        if current.spaces.active.show_region_ui:
                            next(r for r in current.regions if r.type == 'UI').active_panel_category = 'HairMesh'
                            current.tag_redraw()
                        return None
            return None

        bpy.app.timers.register(select_category, first_interval=0.1)
    return {'FINISHED'}


class HAIRMESH_OT_open_sidebar(bpy.types.Operator):
    """Open the drawing tools in the HairMesh sidebar of the 3D View"""
    bl_idname = 'hairmesh.open_sidebar'
    bl_label = 'HairMesh Drawing Tools'
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and context.screen is not None and any(a.type == 'VIEW_3D' for a in context.screen.areas)

    def execute(self, context):
        return tool._in_view3d(context, show_sidebar)


# These actions use viewport coordinates, modal handlers, or a view-dependent camera.
VIEWPORT_ACTIONS = {
    'hairmesh.brush', 'hairmesh.profile_editor', 'hairmesh.rib_convert',
    'hairmesh.grab_anchors', 'hairmesh.rotate_anchors', 'hairmesh.scale_anchors',
    'hairmesh.extrude_anchor', 'hairmesh.extrude_wall',
    'hairmesh.smooth_drag', 'hairmesh.add_extra', 'hairmesh.add_tips',
    'hairmesh.add_evens', 'hairmesh.add_shells',
    'hairmesh.split_ends',
}


class HAIRMESH_OT_viewport_action(bpy.types.Operator):
    """Run a HairMesh action in the 3D View on this screen"""
    bl_idname = 'hairmesh.viewport_action'
    bl_label = 'HairMesh Viewport Action'
    bl_options = {'INTERNAL'}

    action: EnumProperty(items=[(n, n, '') for n in sorted(VIEWPORT_ACTIONS)], options={'HIDDEN', 'SKIP_SAVE'})
    arguments: StringProperty(default='{}', options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and context.screen is not None and any(a.type == 'VIEW_3D' for a in context.screen.areas)

    def execute(self, context):
        operator = getattr(bpy.ops.hairmesh, self.action.split('.')[1])

        def run(view_context):
            if not operator.poll():
                self.report({'INFO'}, 'This action needs a compatible HairMesh selection')
                return {'CANCELLED'}
            return operator('INVOKE_DEFAULT', True, **json.loads(self.arguments))

        result = tool._in_view3d(context, run)
        return {'FINISHED'} if result == {'RUNNING_MODAL'} else result



def _view3d(context):
    return context.area is not None and context.area.type == 'VIEW_3D' and owner.visible(context)


class HAIRMESH_OT_open_properties(bpy.types.Operator):
    """Open HairMesh in Properties > Modifiers"""
    bl_idname = 'hairmesh.open_properties'
    bl_label = 'Open HairMesh Properties'
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return _view3d(context)

    def execute(self, context):
        return show_properties(context, self.report)


class HAIRMESH_OT_draw_lock(bpy.types.Operator):
    """Draw a Lock into the active Blender collection; the first stroke creates a collection when needed"""
    bl_idname = 'hairmesh.draw_lock'
    bl_label = 'Draw Lock'
    bl_options = {'INTERNAL'}

    @classmethod
    def poll(cls, context):
        return _view3d(context) and context.mode == 'OBJECT' and session.find_root(context) is not None

    def execute(self, context):
        context.scene.hairmesh.draw_mode = 'LOCK'
        return bpy.ops.hairmesh.set_subtool(subtool='DRAW', activate=True)


class HAIRMESH_OT_draw_in_collection(bpy.types.Operator):
    """Use this native collection and immediately enter Draw Lock"""
    bl_idname = 'hairmesh.draw_in_collection'
    bl_label = 'Draw Locks in Collection'
    bl_options = {'INTERNAL'}

    group: IntProperty(options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return HAIRMESH_OT_draw_lock.poll(context)

    def execute(self, context):
        from . import native_groups
        root, P, _sel = select.current(context)
        if self.group not in P.items or P.items[self.group].type != 'group':
            self.report({'ERROR'}, 'This source collection no longer exists')
            return {'CANCELLED'}
        bpy.ops.hairmesh.draw_lock()
        native_groups.activate(context, root, self.group)
        select.redraw(context)
        return {'FINISHED'}


class HAIRMESH_OT_edit_lock_profile(bpy.types.Operator):
    """Select this Lock's anchors to edit its Width and Rotation"""
    bl_idname = 'hairmesh.edit_lock_profile'
    bl_label = 'Edit Width / Rotation'
    bl_options = {'INTERNAL'}

    curve: IntProperty(options={'HIDDEN', 'SKIP_SAVE'})

    def execute(self, context):
        bpy.ops.hairmesh.set_subtool(subtool='SELECT', activate=True)
        return bpy.ops.hairmesh.select_curve_anchors(curve=self.curve)


class HAIRMESH_MT_workflow_tools(bpy.types.Menu):
    bl_idname = 'HAIRMESH_MT_workflow_tools'
    bl_label = 'More HairMesh Tools'

    def draw(self, context):
        for key, label, _description, icon, *_rest in props.ready_subtools():
            if key in {'SELECT', 'DRAW'}:
                continue
            op = self.layout.operator('hairmesh.set_subtool', text=label, icon=icon)
            op.subtool = key; op.activate = True


def source_items(context):
    """Selectable modeling elements, scoped by the native collection; no second group tree."""
    from . import native_groups
    root, P, _sel = select.current(context)
    if P is None:
        return []
    group = native_groups.active_group(context, root, P)
    out = []

    def walk(ids):
        for iid in ids:
            item = P.items[iid]
            if item.type == 'group':
                walk(item.children)
            elif item.type != 'mesh':
                out.append(item)

    walk(group.children if group is not None else P.roots)
    return out


class HAIRMESH_MT_source_items(bpy.types.Menu):
    bl_idname = 'HAIRMESH_MT_source_items'
    bl_label = 'Select Source'

    def draw(self, context):
        from ..core.outliner import ICONS
        items = source_items(context)
        if not items:
            self.layout.label(text='No sources in this collection')
        for item in items:
            self.layout.operator('hairmesh.select', text=item.name, icon=ICONS.get(item.type, 'DOT')).item = item.id


class HAIRMESH_OT_new_work_group(bpy.types.Operator):
    """Create and select a top-level group that can be used for drawing and mesh output"""
    bl_idname = 'hairmesh.new_work_group'
    bl_label = 'New Hair Collection'
    bl_options = {'REGISTER', 'UNDO'}

    name: StringProperty(name='Name', options={'SKIP_SAVE'})
    draw_lock: BoolProperty(default=False, options={'HIDDEN', 'SKIP_SAVE'})

    @classmethod
    def poll(cls, context):
        return owner.visible(context) and bpy.ops.hairmesh.add_group.poll()

    def invoke(self, context, event):
        title = 'New Collection and Draw' if self.draw_lock else 'New Hair Collection'
        return context.window_manager.invoke_props_dialog(self, title=title, confirm_text='Create')

    def draw(self, context):
        row = self.layout.row()
        row.activate_init = True
        row.prop(self, 'name')

    def execute(self, context):
        if self.draw_lock and not bpy.ops.hairmesh.draw_lock.poll():
            self.report({'WARNING'}, 'Switch to Object Mode to draw a lock')
            return {'CANCELLED'}
        if self.draw_lock:
            bpy.ops.hairmesh.draw_lock()
        result = bpy.ops.hairmesh.add_group(name=self.name, parent=-2)
        return result


def _selected_lock(P, sel):
    it = select.last_item(P, sel)
    return it if it is not None and it.type == 'curve' and it.rib and not sel.anchors else None


def draw_quick_actions(layout, context):
    layout.operator_context = 'INVOKE_REGION_WIN'
    hm = context.scene.hairmesh
    root, P, sel = select.current(context)
    if P is None:
        if root is not None or session.find_root(context) is not None:
            layout.label(text='Project text unreadable', icon='ERROR')
            return
        for action in ('new_project', 'import'):
            tool.draw_item(layout, hm, tool.act(action))
        return

    layout.label(text=tool.subtool_name(hm) if tool.is_active(context) else 'HairMesh', icon='TOOL_SETTINGS')
    layout.separator()
    if P.conv:
        tool.draw_item(layout, hm, tool.act('confirm', text='Confirm Mesh'))
        tool.draw_item(layout, hm, tool.act('cancel_conv', text='Cancel Preview'))
        return

    if tool.is_active(context) and hm.subtool == 'DRAW':
        op = layout.operator('hairmesh.set_subtool', text='Select / Edit', icon='RESTRICT_SELECT_OFF')
        op.subtool = 'SELECT'; op.activate = True
    else:
        layout.operator('hairmesh.draw_lock', icon='GREASEPENCIL')
    if P.groups():
        layout.menu(HAIRMESH_MT_draw_target.bl_idname, text='Draw Locks In...', icon='OUTLINER_COLLECTION')
    layout.operator('hairmesh.new_work_group', text='New Collection and Draw', icon='ADD').draw_lock = True
    layout.separator()
    layout.operator('hairmesh.convert', text='Generate Mesh', icon='MESH_DATA').scope = hm.output_scope
    if sel.items or sel.anchors:
        layout.operator('hairmesh.open_properties', text='Edit Shape', icon='MODIFIER')


class HAIRMESH_PT_current_tool(bpy.types.Panel):
    """Settings for the active HairMesh sub-tool."""
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'HairMesh'
    bl_label = 'HairMesh'
    bl_order = 1

    @classmethod
    def poll(cls, context):
        return owner.visible(context)

    def draw_header(self, context):
        if tool.is_active(context):
            self.layout.label(text=tool.subtool_name(context.scene.hairmesh))

    def draw(self, context):
        from . import brush, native_groups
        layout = self.layout
        hm = context.scene.hairmesh
        root, P, sel = select.current(context)
        if P is None:
            layout.operator('hairmesh.new_project', text='Start Hair on Selected Head', icon='ADD')
            layout.operator('hairmesh.import_project', text='Import .hairmesh', icon='IMPORT')
            return
        active = tool.is_active(context)
        row = layout.row(align=True)
        op = row.operator('hairmesh.set_subtool', text='Select', icon='RESTRICT_SELECT_OFF', depress=active and hm.subtool == 'SELECT')
        op.subtool = 'SELECT'; op.activate = True
        row.operator('hairmesh.draw_lock', icon='GREASEPENCIL', depress=active and hm.subtool == 'DRAW' and hm.draw_mode == 'LOCK')
        row.menu(HAIRMESH_MT_workflow_tools.bl_idname, text='', icon='DOWNARROW_HLT')
        if not active:
            return
        if hm.subtool == 'DRAW':
            layout.prop(hm, 'draw_mode', text='Stroke')
            g = native_groups.active_group(context, root, P)
            layout.menu(HAIRMESH_MT_draw_target.bl_idname, text=g.name if g else 'New Hair Collection', icon='OUTLINER_COLLECTION')
            if hm.draw_mode == 'LOCK':
                layout.prop(brush.props(context), 'lock_width', text='Width')
            elif hm.draw_mode == 'FREEHAND':
                layout.prop(hm, 'draw_project', text='Project On')
                layout.prop(hm, 'draw_simplify')
            else:
                layout.prop(hm, 'draw_anchors', text='Anchors')
            header, more = layout.panel('hairmesh_stroke_advanced', default_closed=True)
            header.label(text='Stroke Options')
            if more is not None:
                layout_props = more.column()
                layout_props.prop(hm, 'draw_anchors', text='Anchors')
                if hm.draw_mode == 'FREEHAND':
                    layout_props.prop(hm, 'draw_distance')
        elif hm.subtool != 'SELECT':
            _rows(layout, context, tool.selection_rows(context, room(context, sub=False), tool_only=True), sub=False)
        if sel.items or sel.anchors:
            layout.operator('hairmesh.open_properties', text='Edit Shape', icon='MODIFIER')


class HAIRMESH_PT_selection(bpy.types.Panel):
    """Show the active selection and its editing controls."""
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'modifier'
    bl_parent_id = 'HAIRMESH_PT_workspace'
    bl_label = 'Shape'
    bl_order = 2

    @classmethod
    def poll(cls, context):
        return session.find_root(context) is not None

    def draw(self, context):
        layout = self.layout
        root, P, sel = select.current(context)
        if P is None:
            layout.label(text='Project text unreadable', icon='ERROR')
            return
        anchors = select.anchors_of(P, sel)
        it = select.last_item(P, sel)
        if anchors:
            layout.menu(HAIRMESH_MT_source_items.bl_idname, text=f'{len(anchors)} anchors', icon='DECORATE_KEYFRAME')
            return
        if it is None:
            layout.menu(HAIRMESH_MT_source_items.bl_idname, text='Select Source', icon='RESTRICT_SELECT_OFF')
            return

        icon = {'curve': 'CURVE_DATA', 'surface': 'MOD_LATTICE', 'group': 'OUTLINER_COLLECTION'}.get(it.type, 'DOT')
        n = len(sel.items)
        layout.menu(HAIRMESH_MT_source_items.bl_idname, text=it.name + (f' (+{n - 1} more)' if n > 1 else ''), icon=icon)
        rows = []
        lock = _selected_lock(P, sel)
        if lock is not None:
            layout.operator_context = 'INVOKE_REGION_WIN'
            layout.operator('hairmesh.edit_lock_profile', icon='CURVE_BEZCURVE').curve = lock.id
            rows.append(ops_rib.curve_block(context, P, lock, compact=True))
        elif it.type in {'crown', 'guide'}:
            rows += tool._selection_rows(context, room(context, sub=False))
        elif it.type == 'mesh' and it.data is not None:
            rows.append([tool.text(f'{len(it.data.pos):,} vertices, {len(it.data.faces):,} faces', 'MESH_DATA')])
        _rows(layout, context, rows, sub=False)


class HAIRMESH_PT_anchors(bpy.types.Panel):
    """The anchor panel: shown while anchors are selected."""
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'modifier'
    bl_label = 'Anchors'
    bl_parent_id = 'HAIRMESH_PT_selection'

    @classmethod
    def poll(cls, context):
        _, P, sel = select.current(context)
        return P is not None and bool(select.anchors_of(P, sel))

    def draw(self, context):
        layout = self.layout
        root, P, sel = select.current(context)
        anchors = select.anchors_of(P, sel) if P is not None else []
        if not anchors:
            layout.label(text='The selected anchors are gone', icon='INFO')
            return
        from .ops_guides import ring_rows, selected_ring

        ring = selected_ring(P, sel)
        if ring is not None:
            _rows(layout, context, ring_rows(context, P, ring, room(context)))
            return
        rib = ops_rib.anchor_block(context, P, sel)
        rows = tool.anchor_rows(context, P, anchors, include_rib=False)
        if rib is not None:
            rows = [rib, tool.block('sidebar_anchor_details', 'Advanced', 'PREFERENCES', rows, False)]
        _rows(layout, context, rows)


def _last_is(context, type_):
    """the panels' poll: no anchors selected and the last selected item of this type (renderProps shows the last)"""
    hm = context.scene.hairmesh
    if hm.sel_anchors not in ('', '[]') or hm.sel_curves in ('', '[]') or session.find_root(context) is None:
        return False
    root, P, sel = select.current(context)
    it = select.last_item(P, sel) if P is not None else None
    return it is not None and it.type == type_


class HAIRMESH_PT_curve(bpy.types.Panel):
    """The curve panel: the last selected curve, while curves and no anchors are selected."""
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'modifier'
    bl_label = 'Curve Details'
    bl_parent_id = 'HAIRMESH_PT_selection'
    bl_options = {'DEFAULT_CLOSED'}
    bl_order = 2

    @classmethod
    def poll(cls, context):
        return _last_is(context, 'curve')

    def draw(self, context):
        layout = self.layout
        root, P, sel = select.current(context)
        cs = select.curves_of(P, sel) if P is not None else []
        if not cs:
            layout.label(text='The selected curves are gone', icon='INFO')
            return
        _rows(layout, context, tool.curve_rows(context, P, cs, room(context), include_rib=False))


class HAIRMESH_PT_wall(bpy.types.Panel):
    """The wall panel: the last selected wall, while no anchors are selected."""
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'modifier'
    bl_label = 'Wall'
    bl_parent_id = 'HAIRMESH_PT_selection'
    bl_order = 2

    @classmethod
    def poll(cls, context):
        return _last_is(context, 'surface')

    def draw(self, context):
        layout = self.layout
        root, P, sel = select.current(context)
        sf = select.last_wall(P, sel) if P is not None else None
        if sf is None:
            layout.label(text='The selected wall is gone', icon='INFO')
            return
        _rows(layout, context, tool.wall_rows(context, P, sf, room(context)))     # the same sheet as the HairMesh Menu


class HAIRMESH_PT_group(bpy.types.Panel):
    """The group panel of the selected group (the last selected item when it is a
    group, chosen in the HairMesh Outliner)."""
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'collection'
    bl_label = 'HairMesh Output'
    bl_order = -100

    @classmethod
    def poll(cls, context):
        from . import native_groups
        root, P, _sel = select.current(context)
        pinned = context.space_data.pin_id if context.area and context.area.type == 'PROPERTIES' else None
        active = context.view_layer.active_layer_collection.collection
        return (pinned is None or pinned == active) and P is not None and native_groups.active_group(context, root, P) is not None

    def draw(self, context):
        layout = self.layout
        root, P, sel = select.current(context)
        if P is None:
            layout.label(text='Project text unreadable', icon='ERROR')
            return
        hm = context.scene.hairmesh
        layout.use_property_split = False
        layout.use_property_decorate = False
        layout.prop(hm, 'group_ticked', text='Include in Batch')
        attribute = props.measure(P, 'group_step')
        layout.prop(props.data_of(context, attribute, hm), attribute, text='Loop Spacing')
        layout.prop(hm, 'group_sym_on', text='Mirror')
        if hm.group_sym_on:
            layout.prop(hm, 'group_sym_axis')
        header, more = layout.panel('hairmesh_collection_advanced', default_closed=True)
        header.label(text='Advanced')
        if more is not None:
            color_row = more.row(align=True)
            color_row.prop(hm, 'group_color', text='Group Color')
            color_row.operator('hairmesh.clear_group_color', text='', icon='X')
            more.prop(hm, 'group_guides', text='Guide Display')
            more.prop(hm, 'group_container', text='Separate Children')
            more.prop(hm, 'group_loose', text='Show Unconnected Curves')


class HAIRMESH_PT_modifiers(bpy.types.Panel):
    """Profile, Extra and Topology controls for the active item."""
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'modifier'
    bl_label = 'Modifiers'
    bl_parent_id = 'HAIRMESH_PT_selection'
    bl_order = 1

    @classmethod
    def poll(cls, context):
        _, P, sel = select.current(context)
        if P is None or sel.anchors:
            return False
        it = select.last_item(P, sel)
        return it is not None and not (it.type == 'curve' and it.rib) and it.type in {'curve', 'tube', 'xmod', 'cap', 'skin', 'tip', 'shell', 'even', 'surface'}

    def draw(self, context):
        from .ops_extra import extra_tab_rows, xmod_rows
        from .ops_profile import profile_tab_rows, tube_rows
        from .ops_topology import modifier_tool_rows, topo_sheet

        _, P, sel = select.current(context)
        it = select.last_item(P, sel)
        width = room(context)
        tube = select.profile_tube(P, sel)
        if tube is not None:
            draw_profile(self.layout, context, P, tube)
            rows = []
            rows.append(tool.block('sidebar_extras', 'Extras', 'MODIFIER', extra_tab_rows(context, width), False))
        elif it.type == 'xmod':
            rows = xmod_rows(context, P, it, width)
            rows.append(tool.block('sidebar_extras', 'Extras', 'MODIFIER', extra_tab_rows(context, width, sheet=rows), False))
        else:
            rows = topo_sheet(context, P, it, width)
            if rows is None:
                rows = profile_tab_rows(context, width, sheet=True)
        rows.append(tool.block('sidebar_topology', 'Topology', 'MOD_TRIANGULATE',
                               modifier_tool_rows(context, width, label=False), False))
        _rows(self.layout, context, rows)


def draw_profile(layout, context, P, tube):
    """Native property layout; geometry settings stay on their existing RNA owners."""
    hm = context.scene.hairmesh
    layout.use_property_decorate = False
    head = layout.row(align=True)
    head.label(text='Profile', icon='MOD_SCREW')
    head.operator('hairmesh.delete_tube', text='', icon='X')
    for k, label in enumerate(('Start', 'Middle', 'End')):
        header, body = layout.panel(f'hairmesh_profile_part_{k}', default_closed=k != 0)
        header.label(text=label)
        if body:
            radius = props.measure(P, f'tube_r{k}')
            body.prop(props.data_of(context, radius, hm), radius, text='Radius')
            body.prop(context.window_manager.hairmesh_tube, f'tube_rot{k}', text='Rotation')
            if k:
                op = body.operator('hairmesh.tube_same_profile', text=f'Use {"Start" if k == 1 else "Middle"} Profile', icon='LINKED')
                op.k = k
    layout.prop(context.window_manager.hairmesh_tube, 'tube_collapse', text='Taper Tip')
    if tube.p.get('collapse'):
        layout.prop(context.window_manager.hairmesh_tube, 'tube_tip_len', text='Tip Length')
    tool.draw_item(layout, hm, ('op', 'hairmesh.profile_editor', 'Edit Cross-section', 'CURVE_BEZCIRCLE', {'target': 'TUBE'}))
    header, body = layout.panel('hairmesh_profile_settings', default_closed=True)
    header.label(text='Profile Options')
    if body:
        step = props.measure(P, 'tube_step')
        body.prop(props.data_of(context, step, hm), step, text='Loop Spacing')
        body.operator('hairmesh.tube_auto_radius', text='Fit Radius to Curve')
        row = body.row(align=True)
        row.operator('hairmesh.copy_modifier', text='Copy')
        row.operator('hairmesh.paste_modifier', text='Paste')
        from .ops_profile import profile_tab_rows
        _rows(body, context, profile_tab_rows(context, room(context), sheet=True))
        body.operator('hairmesh.convert_tube', text='Convert to Editable Walls', icon='OUTLINER_OB_SURFACE')


class HAIRMESH_PT_conversion(bpy.types.Panel):
    """Preview and confirm the mesh output of the checked groups."""
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'modifier'
    bl_parent_id = 'HAIRMESH_PT_workspace'
    bl_label = 'Mesh Output'
    bl_order = 3

    @classmethod
    def poll(cls, context):
        return session.find_root(context) is not None

    def draw(self, context):
        from ..core import convert as CV
        from . import native_groups
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        hm = context.scene.hairmesh
        root, P, _sel = select.current(context)
        if P is None:
            layout.label(text='Project data unreadable', icon='ERROR')
            return
        group = native_groups.active_group(context, root, P)
        active = hm.output_scope == 'ACTIVE'
        targets = ([group.id] if group else []) if active else P.settings.convChecked
        scope = layout.row()
        scope.enabled = not P.conv
        scope.prop(hm, 'output_scope', text='Scope')
        if active:
            layout.label(text=group.name if group else 'Choose a source collection in Outliner', icon='OUTLINER_COLLECTION')
        prefix = 'group_' if active else 'conv_'
        if not active or group is not None:
            attr = props.measure(P, prefix + 'step')
            layout.prop(props.data_of(context, attr, hm), attr, text='Loop Spacing')
        if P.conv:
            meshes = [P.items[i] for i in P.conv['entries']]
            layout.label(text=f'{len(meshes)} mesh | {sum(len(m.data.faces) for m in meshes):,} faces', icon='MESH_DATA')
            row = layout.row(align=True)
            row.operator('hairmesh.confirm_conversion', text='Keep Mesh', icon='CHECKMARK')
            row.operator('hairmesh.cancel_conversion', text='Cancel', icon='X')
        else:
            row = layout.row()
            row.enabled = bool(CV.conversionPlan(P, targets))
            row.operator('hairmesh.convert', text='Generate Mesh', icon='MESH_DATA').scope = hm.output_scope
            if P.of_type('mesh'):
                actions = tool.convert_items(P)
                row = layout.row(align=True)
                tool.draw_item(row, hm, (*actions['live'][:2], 'Edit Source', *actions['live'][3:]))
                tool.draw_item(row, hm, (*actions['baked'][:2], 'Show Mesh', *actions['baked'][3:]))
        header, advanced = layout.panel('hairmesh_mesh_output_advanced', default_closed=True)
        header.label(text='Topology Options')
        if advanced is not None:
            advanced.enabled = not active or group is not None
            advanced.use_property_split = True
            advanced.use_property_decorate = False
            for key in ('dev', 'straighten', 'loop_orient', 'tip_mode', 'relax', 'merge_trunks', 'proxy'):
                attr = prefix + key
                advanced.prop(props.data_of(context, attr, hm), attr)


class HAIRMESH_PT_project(bpy.types.Panel):
    """The Project tab: the tool switch, the sub-tools, the project of the scene, its head and counts, export /
    import / new."""
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'scene'
    bl_label = 'HairMesh Project'
    bl_order = 4
    bl_options = {'DEFAULT_CLOSED'}

    def draw_header(self, context):
        self.layout.label(text='', **icons.icon_kw(tool.LOGO))     # the hair-in-a-ring logo

    def draw(self, context):
        layout = self.layout
        root = session.find_root(context)
        active = tool.is_active(context)
        row = layout.row()
        row.alignment = 'LEFT'                                      # (G12: the switch at the width of its text, the D's icon beside it)
        row.operator('hairmesh.toggle_tool', text='Tool: on' if active else 'Tool: off', icon='TOOL_SETTINGS', depress=active)
        if root is None:
            n = len(session.roots_in(context.scene))
            _rows(layout, context, [[tool.text('Select a project root' if n > 1 else 'No HairMesh project in this scene', 'INFO')]], sub=False)
            _rows(layout, context, tool.project_rows(context, None, None), sub=False)
            return
        try:
            P = session.get_project(root)
        except (ValueError, ProjectFormatError) as e:
            _rows(layout, context, [[tool.text(f'Project text unreadable: {e}', 'ERROR')]], sub=False)
            return
        rows = tool.project_rows(context, root, P)                  # (lot 1.2c, item 9.4.8: no "Loop step" line: the Conversion tab's Loop Step field says it)
        _rows(layout, context, rows, sub=False)


class HAIRMESH_PT_options(bpy.types.Panel):
    """The Viewport tab: the live preview, Drag on Head, the X-Ray, the guide lines' opacity."""
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'HairMesh'
    bl_parent_id = 'HAIRMESH_PT_current_tool'
    bl_label = 'Display'
    bl_order = 5
    bl_options = {'DEFAULT_CLOSED'}

    @classmethod
    def poll(cls, context):
        return session.find_root(context) is not None

    def draw(self, context):
        _rows(self.layout, context, tool.options_rows(context))


class HAIRMESH_PT_shortcuts(bpy.types.Panel):
    bl_space_type = 'PROPERTIES'
    bl_region_type = 'WINDOW'
    bl_context = 'modifier'
    bl_parent_id = 'HAIRMESH_PT_workspace'
    bl_label = 'Shortcuts'
    bl_order = 6
    bl_options = {'DEFAULT_CLOSED'}

    def draw(self, context):
        # (lot 1.2c, item 9.4.7, the owner's call: the list of keys was read-only, with "Edit them in the add-on
        # preferences" under it; the button opens the add-on's own page of the preferences, where they are edited)
        from . import prefs
        _rows(self.layout, context, [[tool.buttons(context, ('op', 'preferences.addon_show', 'Edit Shortcuts in Preferences...', 'PREFERENCES', {'module': prefs.PACKAGE}))]], sub=False)


_CLASSES = (
    HAIRMESH_OT_viewport_action, HAIRMESH_OT_open_properties, HAIRMESH_OT_open_sidebar, HAIRMESH_OT_draw_lock, HAIRMESH_OT_draw_in_collection, HAIRMESH_OT_edit_lock_profile,
    HAIRMESH_MT_workflow_tools, HAIRMESH_MT_source_items, HAIRMESH_OT_new_work_group,
    HAIRMESH_PT_current_tool, HAIRMESH_PT_selection, HAIRMESH_PT_anchors, HAIRMESH_PT_modifiers,
    HAIRMESH_PT_curve, HAIRMESH_PT_wall, HAIRMESH_PT_group, HAIRMESH_PT_conversion,
    HAIRMESH_PT_project, HAIRMESH_PT_options,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
