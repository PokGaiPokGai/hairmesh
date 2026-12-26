"""Native collection operations must not be undone by HairMesh's cached JSON."""
import json
import unittest

try:
    import bpy
except ImportError:
    bpy = None


@unittest.skipUnless(bpy, 'needs Blender')
class TestNativeGroups(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import hairmesh
        from hairmesh.blender import native_groups, ops_groups, session
        from hairmesh.core import edit, groups
        cls.addon = hairmesh
        cls.native, cls.ops, cls.session = native_groups, ops_groups, session
        cls.edit, cls.groups = edit, groups
        bpy.ops.wm.read_factory_settings(use_empty=True)
        hairmesh.register()

    @classmethod
    def tearDownClass(cls):
        cls.addon.unregister()

    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.session.forget()
        bpy.ops.hairmesh.new_project(name='native')
        self.root = bpy.data.objects['HairMesh native']
        self.top = self.native.root_collection(self.root)

    def model(self):
        return self.session.get_project(self.root)

    def group(self, name, parent=-2):
        bpy.ops.hairmesh.add_group(name=name, parent=parent)
        return next(g for g in self.model().groups() if g.name == name)

    def collection(self, gid):
        return self.native.collections(self.root)[gid][0]

    def test_deleted_collection_is_removed_on_read_and_never_recreated(self):
        g = self.group('Delete me')
        bpy.ops.hairmesh.draw_curve(group=g.id, points_json='[[0,0,0],[0,1,0],[0,2,0]]')
        original = self.session._text_of(self.root)
        bpy.data.collections.remove(self.collection(g.id))
        P = self.model()
        self.assertNotIn(g.id, P.items)
        self.assertFalse(P.curves())
        self.assertNotIn(g.id, P.settings.convChecked)
        self.assertEqual(self.session._text_of(self.root), original, 'reading must not create an extra undo change')
        self.group('Keep me')
        self.assertNotIn('Delete me', bpy.data.collections)
        self.assertNotIn(g.id, self.model().items)

    def test_native_name_and_parent_survive_a_hairmesh_edit(self):
        a, b = self.group('A'), self.group('B')
        col = self.collection(a.id)
        col.name = 'Fringe'
        self.top.children.unlink(col)
        self.collection(b.id).children.link(col)
        P = self.model()
        self.assertEqual((P.items[a.id].name, P.items[a.id].parent), ('Fringe', b.id))
        self.session.save_project(self.root, P)
        self.assertIn(col.name, self.collection(b.id).children)
        self.assertNotIn(col.name, self.top.children)

    def test_native_duplicate_keeps_independent_source_and_output_references(self):
        g = self.group('Original')
        bpy.ops.hairmesh.draw_curve(group=g.id, points_json='[[0,0,0],[0,1,0],[0,2,0]]',
            lock_json=json.dumps({'anchors': [], 'width': 20, 'pixel': .001, 'view': [0,0,1]}))
        bpy.ops.hairmesh.convert(scope='ACTIVE')
        bpy.ops.hairmesh.confirm_conversion()
        before = self.session._text_of(self.root)
        original = self.collection(g.id)
        copied = original.copy()
        copied.name = 'Copied'
        self.top.children.link(copied)
        # Native Duplicate Collection copies objects, preserving material slots.
        for ob in list(copied.objects):
            copied.objects.unlink(ob)
            new = ob.copy()
            if new.data is not None:
                new.data = ob.data.copy()
            copied.objects.link(new)
        P = self.model()
        ng = next(x for x in P.groups() if x.name == 'Copied')
        self.assertNotEqual(ng.id, g.id)
        cs = [c for c in P.curves() if c.parent == ng.id]
        self.assertEqual(len(cs), 1)
        self.assertEqual(len(P.curves()), 2)
        nm = next(m for m in P.of_type('mesh') if m.parent == ng.id)
        self.assertEqual(nm.srcProcedural, [cs[0].id])
        self.assertEqual(self.session._text_of(self.root), before)
        self.session.save_project(self.root, P)
        self.assertEqual(copied['hairmesh_id'], ng.id)
        self.assertEqual(original['hairmesh_id'], g.id)
        self.assertEqual(len(self.model().groups()), 2)
        self.assertEqual(len(self.model().curves()), 2)
        copied_mesh = next(o for o in copied.objects if o.get('hairmesh_type') == 'mesh')
        self.assertEqual(copied_mesh['hairmesh_id'], nm.id)

    def test_nested_native_duplicate_is_cloned_once(self):
        a = self.group('Parent')
        b = self.group('Child', a.id)
        bpy.ops.hairmesh.draw_curve(group=b.id, points_json='[[0,0,0],[0,1,0],[0,2,0]]')
        ac, bc = self.collection(a.id), self.collection(b.id)
        copy_a, copy_b = ac.copy(), bc.copy()
        copy_a.name, copy_b.name = 'Parent copy', 'Child copy'
        copy_a.children.unlink(bc)
        copy_a.children.link(copy_b)
        self.top.children.link(copy_a)
        P = self.model()
        self.assertEqual(len(P.groups()), 4)
        self.assertEqual(len(P.curves()), 2)
        child = next(g for g in P.groups() if g.name == 'Child copy')
        parent = next(g for g in P.groups() if g.name == 'Parent copy')
        self.assertEqual(child.parent, parent.id)
        self.session.save_project(self.root, P)
        self.assertEqual(copy_a['hairmesh_id'], parent.id)
        self.assertEqual(copy_b['hairmesh_id'], child.id)

    def test_root_owns_project_text_without_permanent_fake_user(self):
        text = self.session._text(self.root, 'hairmesh_text')
        self.assertFalse(text.use_fake_user)
        self.assertGreater(text.users, 0)
        bpy.data.objects.remove(self.root, do_unlink=True)
        self.assertEqual(text.users, 0)

    def test_ordinary_native_folder_is_not_flattened_by_sync(self):
        g = self.group('Fringe')
        col = self.collection(g.id)
        folder = bpy.data.collections.new('Native folder')
        self.top.children.link(folder)
        self.top.children.unlink(col)
        folder.children.link(col)
        self.session.save_project(self.root, self.model())
        self.assertIn(col.name, folder.children)
        self.assertNotIn(col.name, self.top.children)

    def test_moving_collection_outside_project_folder_is_not_deletion(self):
        g = self.group('Outside')
        bpy.ops.hairmesh.draw_curve(group=g.id, points_json='[[0,0,0],[0,1,0]]',
            lock_json=json.dumps({'anchors': [], 'width': 20, 'pixel': .001, 'view': [0,0,1]}))
        col = self.collection(g.id)
        bpy.context.scene.collection.children.link(col)
        self.top.children.unlink(col)
        P = self.model()
        self.assertIn(g.id, P.items)
        self.assertEqual(len(P.curves()), 1)
        self.session.save_project(self.root, P)
        self.assertIn(col.name, bpy.context.scene.collection.children)
        self.assertNotIn(col.name, self.top.children)
        self.assertEqual(len([c for c in bpy.data.collections if c.get('hairmesh_id') == g.id]), 1)
        self.native.activate(bpy.context, self.root, g.id)
        self.assertEqual(bpy.ops.hairmesh.convert(scope='ACTIVE'), {'FINISHED'})
        self.assertTrue(any(ob.get('hairmesh_type') == 'mesh' for ob in col.objects))

    def test_surviving_child_collection_is_reparented_before_parent_removal(self):
        parent = self.group('Parent')
        child = self.group('Child', parent.id)
        col = self.collection(child.id)
        self.top.children.link(col)
        bpy.data.collections.remove(self.collection(parent.id))
        P = self.model()
        self.assertNotIn(parent.id, P.items)
        self.assertIn(child.id, P.items)
        self.assertIsNone(P.items[child.id].parent)

    def test_monitor_eye_and_exclusion_hide_guides_without_persisting_layer_flags(self):
        g = self.group('Visible')
        bpy.ops.hairmesh.draw_curve(group=g.id, points_json='[[0,0,0],[0,1,0]]')
        col = self.collection(g.id)
        bpy.context.view_layer.update()
        layer = bpy.context.view_layer.layer_collection.children[self.top.name].children[col.name]
        original = self.session._text_of(self.root)
        for owner, field in ((col, 'hide_viewport'), (layer, 'hide_viewport'), (layer, 'exclude')):
            setattr(owner, field, True)
            self.assertFalse(self.edit.isVisible(self.model(), self.model().curves()[0]), field)
            setattr(owner, field, False)
            self.assertTrue(self.edit.isVisible(self.model(), self.model().curves()[0]), field)
        self.assertEqual(self.session._text_of(self.root), original)

    def test_collection_restore_restores_model_without_an_extra_hairmesh_undo(self):
        g = self.group('Restore')
        bpy.ops.hairmesh.draw_curve(group=g.id, points_json='[[0,0,0],[0,1,0]]')
        bpy.data.collections.remove(self.collection(g.id))
        self.assertNotIn(g.id, self.model().items)
        restored = bpy.data.collections.new('Restore')
        restored['hairmesh_id'] = g.id
        self.top.children.link(restored)
        self.root[self.native.REFS_KEY][str(g.id)] = restored
        P = self.model()
        self.assertIn(g.id, P.items)
        self.assertEqual(len(P.curves()), 1)

    def test_native_delete_kept_mesh_is_not_deleted_by_next_plugin_edit(self):
        g = self.group('Source')
        mesh = bpy.data.meshes.new('Native kept mesh')
        ob = bpy.data.objects.new('Native kept mesh', mesh)
        self.top.objects.link(ob)
        ob.parent = self.root
        ob['hairmesh_type'] = 'live'
        ob['hairmesh_group_id'] = g.id
        ob['hairmesh_root'] = self.root.name
        bpy.data.collections.remove(self.collection(g.id))
        self.group('Next')
        self.assertIn(ob.name, bpy.data.objects)
        self.assertNotIn('hairmesh_type', ob)
        self.assertFalse(ob.hide_select)

    def test_first_stroke_creates_one_collection_and_the_next_stroke_reuses_it(self):
        self.assertFalse(self.model().groups())
        for _ in range(2):
            bpy.ops.hairmesh.draw_curve(create_collection=True, points_json='[[0,0,0],[0,1,0]]')
        P = self.model()
        self.assertEqual(len(P.groups()), 1)
        self.assertEqual({c.parent for c in P.curves()}, {P.groups()[0].id})
        self.assertEqual(self.native.active_group(bpy.context, self.root, P).id, P.groups()[0].id)

    def test_first_stroke_adopts_an_ordinary_native_folder_in_place(self):
        parent = self.group('Front')
        folder = bpy.data.collections.new('Fringe')
        self.collection(parent.id).children.link(folder)
        bpy.context.view_layer.update()
        layer = bpy.context.view_layer.layer_collection.children[self.top.name].children['Front'].children['Fringe']
        bpy.context.view_layer.active_layer_collection = layer
        before = folder.as_pointer()
        bpy.ops.hairmesh.draw_curve(create_collection=True, points_json='[[0,0,0],[0,1,0]]')
        P = self.model()
        group = next(g for g in P.groups() if g.name == 'Fringe')
        self.assertEqual(group.parent, parent.id)
        self.assertEqual(P.curves()[0].parent, group.id)
        self.assertEqual(self.collection(group.id).as_pointer(), before)
        self.assertEqual(len(P.groups()), 2)

    def test_renamed_root_does_not_delete_or_recreate_its_groups(self):
        group = self.group('Fringe')
        original = self.collection(group.id).as_pointer()
        self.root.name = 'Character Hair'
        self.assertIn(group.id, self.model().items)
        self.session.save_project(self.root, self.model())
        self.assertEqual(self.collection(group.id).as_pointer(), original)
        self.assertEqual(self.top['hairmesh_root'], self.root.name)

    def test_native_deletion_is_persisted_by_blend_save(self):
        import os
        import tempfile
        group = self.group('Removed')
        bpy.ops.hairmesh.draw_curve(group=group.id, points_json='[[0,0,0],[0,1,0]]')
        bpy.data.collections.remove(self.collection(group.id))
        path = os.path.join(tempfile.gettempdir(), 'hairmesh-native-collection-save.blend')
        self.assertEqual(bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, check_existing=False), {'FINISHED'})
        stored = json.loads(self.session._text_of(self.root))
        self.assertNotIn(group.id, [item['id'] for item in stored['items']])
        bpy.ops.wm.open_mainfile(filepath=path)
        self.root = bpy.data.objects['HairMesh native']
        self.top = self.native.root_collection(self.root)
        self.assertFalse(self.model().groups())
        self.assertFalse(self.model().curves())

    def test_outliner_collection_can_switch_projects_without_changing_active_object(self):
        first = self.group('First')
        first_root = self.root
        bpy.ops.hairmesh.new_project(name='second', use_head=False)
        second_root = bpy.data.objects['HairMesh second']
        bpy.ops.hairmesh.add_group(name='Second')
        second = self.session.get_project(second_root).groups()[0]
        self.assertEqual(self.session.find_root(bpy.context), second_root)
        self.native.activate(bpy.context, first_root, first.id)
        self.assertEqual(bpy.context.view_layer.objects.active, second_root)
        self.assertEqual(self.session.find_root(bpy.context), first_root)
        self.assertEqual(self.session.find_root(bpy.context), first_root, 'redraw must not switch back to the stale active object')
        bpy.ops.hairmesh.draw_curve(points_json='[[0,0,0],[0,1,0]]')
        self.assertEqual(len(self.session.get_project(first_root).curves()), 1)
        self.assertFalse(self.session.get_project(second_root).curves())
        self.native.activate(bpy.context, second_root, second.id)
        self.assertEqual(self.session.find_root(bpy.context), second_root)

    def test_selection_ids_do_not_leak_into_another_project(self):
        from hairmesh.blender import select
        self.group('First')
        bpy.ops.hairmesh.draw_curve(points_json='[[0,0,0],[0,1,0]]')
        first_root = self.root
        first_id = self.model().curves()[0].id
        bpy.ops.hairmesh.new_project(name='second', use_head=False)
        second_root = bpy.data.objects['HairMesh second']
        bpy.ops.hairmesh.add_group(name='Second')
        bpy.ops.hairmesh.draw_curve(points_json='[[0,0,0],[0,1,0]]')
        second_id = self.session.get_project(second_root).curves()[0].id
        self.assertEqual(first_id, second_id, 'fixture exercises IDs shared by different projects')
        self.assertEqual(select.current(bpy.context)[2].items, [second_id])
        self.native.activate(bpy.context, first_root, self.model().groups()[0].id)
        self.assertEqual(select.current(bpy.context)[2].items, [])
        self.assertFalse(select.has_any(bpy.context.scene.hairmesh))
