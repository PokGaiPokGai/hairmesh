"""Draw -> mesh keeps the authored curve, widths and profiles editable."""
import copy
import json
import unittest

try:
    import bpy
except ImportError:
    bpy = None


@unittest.skipUnless(bpy, 'needs Blender')
class TestProceduralOutput(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import hairmesh
        from hairmesh.blender import meshes, session
        from hairmesh.core import conversion
        cls.addon, cls.session, cls.meshes, cls.conv = hairmesh, session, meshes, conversion
        bpy.ops.wm.read_factory_settings(use_empty=True)
        hairmesh.register()

    @classmethod
    def tearDownClass(cls):
        cls.addon.unregister()

    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.session.forget()
        bpy.ops.hairmesh.new_project(name='procedural')
        self.root = bpy.data.objects['HairMesh procedural']
        bpy.ops.hairmesh.add_group(name='Fringe')
        self.gid = self.P().groups()[0].id

    def P(self):
        return self.session.get_project(self.root)

    def lock(self):
        result = bpy.ops.hairmesh.draw_curve(points_json='[[0,0,0],[0.15,0.5,0],[0.1,1,0.1]]',
                   lock_json='{"width":20,"pixel":0.01,"view":[0,0,-1]}')
        self.assertEqual(result, {'FINISHED'})
        return self.P().curves()[-1]

    def generate(self, scope='ACTIVE'):
        self.assertEqual(bpy.ops.hairmesh.convert(scope=scope), {'FINISHED'})
        return self.P().items[self.P().conv['entries'][0]]

    def test_lock_generates_without_deleting_its_centerline_or_parameters(self):
        curve = self.lock()
        rib = copy.deepcopy(curve.rib)
        anchors = [a.pos.toArray() for a in curve.anchors]
        ids = set(self.P().items)
        mesh = self.generate()
        self.assertGreater(len(mesh.data.faces), 0)
        self.assertEqual(mesh.srcProcedural, [curve.id])
        self.assertEqual(set(self.P().items), ids | {mesh.id}, 'temporary edges and walls must not leak into the scene')
        self.assertEqual(self.P().items[curve.id].rib, rib)
        self.assertEqual([a.pos.toArray() for a in self.P().items[curve.id].anchors], anchors)
        self.assertEqual(bpy.ops.hairmesh.confirm_conversion(), {'FINISHED'})
        self.assertIsNotNone(self.P().items[curve.id].rib)
        self.assertFalse(self.P().surfaces())

    def test_cancel_restores_source_and_leaves_no_derived_geometry(self):
        curve = self.lock()
        before = set(self.P().items)
        self.generate()
        self.assertFalse(self.P().items[curve.id].visible)
        bpy.ops.hairmesh.cancel_conversion()
        self.assertEqual(set(self.P().items), before)
        self.assertTrue(self.P().items[curve.id].visible)
        self.assertFalse(self.meshes.mesh_objects(self.root))

    def test_profile_generates_and_keeps_profile_radius_and_source(self):
        bpy.ops.hairmesh.draw_curve(points_json='[[0,0,0],[0.2,0.5,0],[0.1,1,0.1]]')
        bpy.context.scene.hairmesh_profile.mod_preset = 'Half circle'
        self.assertEqual(bpy.ops.hairmesh.apply_modifier(), {'FINISHED'})
        tube = self.P().tubes()[0]
        params = copy.deepcopy(tube.p)
        mesh = self.generate()
        self.assertGreater(len(mesh.data.faces), 0)
        self.assertEqual(mesh.srcProcedural, [tube.id])
        self.assertIn(tube.src, self.P().items)
        self.assertEqual(self.P().items[tube.id].p, params)
        self.assertFalse(self.P().items[tube.id].visible)
        bpy.ops.hairmesh.cancel_conversion()
        self.assertTrue(self.P().items[tube.id].visible)

    def test_regeneration_reuses_native_object_and_its_material(self):
        self.lock()
        mesh = self.generate()
        bpy.ops.hairmesh.confirm_conversion()
        ob = self.meshes.mesh_objects(self.root)[mesh.id]
        mat = bpy.data.materials.new('User material')
        ob.data.materials.clear()
        ob.data.materials.append(mat)
        pointer = ob.as_pointer()
        next_mesh = self.generate()
        bpy.ops.hairmesh.confirm_conversion()
        self.assertEqual(len(self.meshes.mesh_objects(self.root)), 1)
        kept = self.meshes.mesh_objects(self.root)[next_mesh.id]
        self.assertEqual(kept.as_pointer(), pointer)
        self.assertIn(mat, kept.data.materials.values())

    def test_active_scope_keeps_batch_inclusion_flags(self):
        first = self.lock()
        bpy.ops.hairmesh.add_group(name='Back', parent=-2)
        second = self.lock()
        marked = list(self.P().settings.convChecked)
        mesh = self.generate()
        self.assertEqual(mesh.srcProcedural, [second.id])
        self.assertNotIn(first.id, mesh.srcProcedural)
        self.assertEqual(self.P().settings.convChecked, marked)

    def test_native_visibility_and_selection_do_not_invalidate_geometry(self):
        curve = self.lock()
        mesh = self.generate()
        signature = self.conv.meshSignature(self.P(), mesh, {})
        bpy.ops.hairmesh.confirm_conversion()
        bpy.ops.hairmesh.select(curve=curve.id)
        self.assertEqual(self.conv.meshSignature(self.P(), self.P().items[mesh.id], {}), signature)

    def test_procedural_sources_survive_text_round_trip(self):
        curve = self.lock()
        mesh = self.generate()
        self.session.forget(self.root.name)
        restored = self.P()
        self.assertEqual(restored.items[mesh.id].srcProcedural, [curve.id])
        self.assertIsNotNone(restored.items[curve.id].rib)
        self.assertGreater(len(restored.items[mesh.id].data.faces), 0)

    @staticmethod
    def geometry(mesh):
        return [p.toArray() for p in mesh.data.pos], [list(f) for f in mesh.data.faces]

    def test_direct_lock_matches_the_existing_manual_conversion_geometry(self):
        curve = self.lock()
        direct = self.geometry(self.generate())
        bpy.ops.hairmesh.cancel_conversion()
        self.assertEqual(bpy.ops.hairmesh.rib_convert(curve=curve.id), {'FINISHED'})
        manual = self.geometry(self.generate())
        self.assertEqual(direct, manual)

    def test_direct_profile_with_noise_matches_manual_conversion(self):
        bpy.ops.hairmesh.draw_curve(points_json='[[0,0,0],[0.2,0.5,0],[0.1,1,0.1]]')
        bpy.context.scene.hairmesh_profile.mod_preset = 'Half circle'
        bpy.ops.hairmesh.apply_modifier()
        tube = self.P().tubes()[0]
        bpy.ops.hairmesh.add_extra(kind='NOISE')
        direct = self.geometry(self.generate())
        bpy.ops.hairmesh.cancel_conversion()
        bpy.ops.hairmesh.select(item=tube.id)
        self.assertEqual(bpy.ops.hairmesh.convert_tube(), {'FINISHED'})
        manual = self.geometry(self.generate())
        self.assertEqual(direct, manual)

    def test_disabling_an_extra_invalidates_and_updates_pending_output(self):
        bpy.ops.hairmesh.draw_curve(points_json='[[0,0,0],[0.2,0.5,0],[0.1,1,0.1]]')
        bpy.ops.hairmesh.apply_modifier()
        bpy.ops.hairmesh.add_extra(kind='NOISE')
        extra = self.P().of_type('xmod')[0]
        mesh = self.generate()
        signature = self.conv.meshSignature(self.P(), mesh, {})
        before = self.geometry(mesh)
        bpy.ops.hairmesh.toggle_visible(item=extra.id)
        P = self.P()
        self.assertNotEqual(self.conv.meshSignature(P, P.items[mesh.id], {}), signature)
        self.assertNotEqual(self.geometry(P.items[mesh.id]), before)

    def test_group_guide_enable_is_a_geometry_input(self):
        self.lock()
        mesh = self.generate()
        signature = self.conv.meshSignature(self.P(), mesh, {})
        P = self.P()
        P.items[self.gid].guidesOff = True
        self.assertNotEqual(self.conv.meshSignature(P, mesh, {}), signature)
