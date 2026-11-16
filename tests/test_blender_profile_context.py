"""Profile controls follow the active curve's existing modifier without changing the viewport selection."""
import json
import unittest

try:
    import bpy
except ImportError:
    bpy = None


@unittest.skipUnless(bpy, 'needs Blender')
class TestProfileContext(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import hairmesh
        from hairmesh.blender import ops_profile, select, session, tool
        cls.addon = hairmesh
        cls.profile, cls.select, cls.session, cls.tool = ops_profile, select, session, tool
        bpy.ops.wm.read_factory_settings(use_empty=True)
        hairmesh.register()

    @classmethod
    def tearDownClass(cls):
        cls.addon.unregister()

    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.session.forget()
        self.profile.CLIP[0] = None
        bpy.ops.hairmesh.new_project(name='profile-context', use_head=False)
        bpy.context.scene.hairmesh.live_preview = False

    @property
    def root(self):
        return bpy.data.objects['HairMesh profile-context']

    @property
    def P(self):
        return self.session.get_project(self.root)

    @property
    def controls(self):
        return bpy.context.window_manager.hairmesh_tube

    def curve(self, x=0.0):
        bpy.ops.hairmesh.draw_curve(points_json=json.dumps([[x, 0, 0], [x+.01, .04, 0], [x+.02, .08, 0]]))
        return self.select.current(bpy.context)[2].items[-1]

    def lock(self, x=0.0, preset='Half circle'):
        cid = self.curve(x)
        bpy.context.scene.hairmesh_profile.mod_preset = preset
        self.assertEqual(bpy.ops.hairmesh.apply_modifier(), {'FINISHED'})
        return cid, self.select.current(bpy.context)[2].items[-1]

    def selected(self):
        return self.select.current(bpy.context)[2].items

    def assert_sheet(self, tid):
        tube = self.profile.selected_tube(bpy.context)[2]
        self.assertIsNotNone(tube)
        self.assertEqual(tube.id, tid)
        self.assertIn('tube_r0', repr(self.tool.modifiers_rows(bpy.context)))

    def test_source_curve_reopens_saved_controls_and_edits_same_modifier(self):
        cid, tid = self.lock()
        self.controls.tube_r0 = .007
        self.controls.tube_r1 = .009
        self.controls.tube_rot2 = 23
        saved_profile = self.P.items[tid].profile
        bpy.ops.hairmesh.select(curve=cid)
        for _ in range(3):
            self.tool.popup_tabs(bpy.context)
            self.assert_sheet(tid)
        self.assertEqual(self.selected(), [cid], 'drawing the panel must not change selection')
        self.assertAlmostEqual(self.controls.tube_r0, .007)
        self.assertAlmostEqual(self.controls.tube_r1, .009)
        self.assertEqual(self.controls.tube_rot2, 23)
        self.controls.tube_r0 = .011
        self.session.forget()
        self.assert_sheet(tid)
        self.assertAlmostEqual(self.P.items[tid].p['r0'], .011)
        self.assertEqual(self.P.items[tid].profile, saved_profile)
        self.assertEqual(len(self.P.tubes()), 1, 'reopening must not reapply the profile')

    def test_switching_curves_and_mixed_selection_uses_the_active_item(self):
        a, ta = self.lock()
        self.controls.tube_r0 = .007
        b, tb = self.lock(.1, 'Quad')
        self.controls.tube_r0 = .014
        bpy.ops.hairmesh.select(curve=a)
        self.assert_sheet(ta)
        self.assertAlmostEqual(self.controls.tube_r0, .007)
        bpy.ops.hairmesh.select(curve=b)
        self.assert_sheet(tb)
        self.assertAlmostEqual(self.controls.tube_r0, .014)
        bpy.ops.hairmesh.select(item=ta)
        bpy.ops.hairmesh.select(curve=b, extend=True)
        self.assert_sheet(tb)
        self.controls.tube_r0 = .018
        self.assertAlmostEqual(self.P.items[ta].p['r0'], .007)
        self.assertAlmostEqual(self.P.items[tb].p['r0'], .018)
        bpy.ops.hairmesh.select(item=ta, extend=True)  # Shift-click removes an existing selection.
        self.assert_sheet(tb)
        bpy.ops.hairmesh.select(item=ta, extend=True)
        self.assert_sheet(ta)

    def test_unmodified_curve_or_empty_selection_cannot_edit_previous_modifier(self):
        cid, tid = self.lock()
        bare = self.curve(.2)
        bpy.ops.hairmesh.select(item=tid)
        bpy.ops.hairmesh.select(curve=bare, extend=True)
        self.assertIsNone(self.profile.selected_tube(bpy.context)[2])
        self.assertNotIn('tube_r0', repr(self.tool.modifiers_rows(bpy.context)))
        self.assertFalse(bpy.ops.hairmesh.copy_modifier.poll())
        self.assertFalse(bpy.ops.hairmesh.delete_tube.poll())
        radius = self.P.items[tid].p['r0']
        self.controls.tube_r0 = .2
        self.assertEqual(self.P.items[tid].p['r0'], radius)
        bpy.ops.hairmesh.select(deselect_all=True)
        self.assertIsNone(self.profile.selected_tube(bpy.context)[2])
        self.assertNotIn('tube_r0', repr(self.tool.modifiers_rows(bpy.context)))

    def test_delete_button_removes_only_displayed_modifier_and_its_extras(self):
        from hairmesh.core import tube
        a, ta = self.lock()
        b, tb = self.lock(.1)
        extras, _msg = tube.addExtra(self.P, [ta], 'twist')
        self.session.save_project(self.root, self.P)
        bpy.ops.hairmesh.select(curve=b)
        bpy.ops.hairmesh.select(curve=a, extend=True)
        self.assertIn('hairmesh.delete_tube', repr(self.tool.modifiers_rows(bpy.context)))
        self.assertEqual(bpy.ops.hairmesh.delete_tube(), {'FINISHED'})
        self.assertIn(a, self.P.items)
        self.assertIn(b, self.P.items)
        self.assertIn(tb, self.P.items)
        self.assertNotIn(ta, self.P.items)
        for x in extras:
            self.assertNotIn(x.id, self.P.items)
        self.assertEqual(self.selected(), [b, a])
        self.assertNotIn('tube_r0', repr(self.tool.modifiers_rows(bpy.context)))

    def test_delete_selected_modifier_selects_its_curve_and_undo_restores_sheet(self):
        cid, tid = self.lock()
        bpy.ops.ed.undo_push(message='profile exists')
        self.assertEqual(bpy.ops.hairmesh.delete_tube(), {'FINISHED'})
        bpy.ops.ed.undo_push(message='profile removed')
        self.assertEqual(self.selected(), [cid])
        self.assertIn(cid, self.P.items)
        self.assertNotIn(tid, self.P.items)
        bpy.ops.ed.undo()
        self.assert_sheet(tid)
        bpy.ops.ed.redo()
        self.assertIn(cid, self.P.items)
        self.assertNotIn(tid, self.P.items)
        self.assertNotIn('tube_r0', repr(self.tool.modifiers_rows(bpy.context)))

    def test_modifier_actions_resolve_source_curve(self):
        cid, tid = self.lock()
        bpy.ops.hairmesh.select(curve=cid)
        self.assertEqual(bpy.ops.hairmesh.copy_modifier(), {'FINISHED'})
        self.assertIsNotNone(self.profile.CLIP[0])
        self.controls.tube_r0 = .08
        self.assertEqual(bpy.ops.hairmesh.tube_auto_radius(), {'FINISHED'})
        self.assertLess(self.P.items[tid].p['r0'], .08)
        self.P.items[tid].profs[1][0][0] += .25
        self.assertEqual(bpy.ops.hairmesh.tube_same_profile(k=1), {'FINISHED'})
        self.assertEqual(self.P.items[tid].profs[0], self.P.items[tid].profs[1])
        self.assertEqual(self.selected(), [cid])
        self.assertEqual(bpy.ops.hairmesh.convert_tube(), {'FINISHED'})
        self.assertNotIn(tid, self.P.items)
        self.assertNotIn(cid, self.P.items)
        self.assertTrue(self.P.surfaces())

    def test_radius_undo_redo_keeps_source_curve_context(self):
        cid, tid = self.lock()
        bpy.ops.hairmesh.select(curve=cid)
        radius = self.P.items[tid].p['r0']
        bpy.ops.ed.undo_push(message='before radius')
        self.controls.tube_r0 = .012
        bpy.ops.ed.undo_push(message='after radius')
        bpy.ops.ed.undo()
        self.assertEqual(self.selected(), [cid])
        self.assert_sheet(tid)
        self.assertAlmostEqual(self.controls.tube_r0, radius)
        bpy.ops.ed.redo()
        self.assertEqual(self.selected(), [cid])
        self.assert_sheet(tid)
        self.assertAlmostEqual(self.controls.tube_r0, .012)
