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

    def curve(self, x=0.0, length=.08):
        bpy.ops.hairmesh.draw_curve(points_json=json.dumps([[x, 0, 0], [x+.01, length/2, 0], [x+.02, length, 0]]))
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

    def assert_creation_defaults_are_restored(self, controls, edits):
        for name, edited in edits.items():
            with self.subTest(field=name):
                initial = getattr(controls, name)
                self.assertNotAlmostEqual(edited, initial)
                setattr(controls, name, edited)
                self.assertAlmostEqual(getattr(controls, name), edited)
                # The native reset reads this default and passes it to the setter.
                setattr(controls, name, controls.bl_rna.properties[name].default)
                self.assertAlmostEqual(getattr(controls, name), initial)

    def test_reset_uses_profile_defaults_from_the_active_curve(self):
        a, ta = self.lock()
        bpy.ops.hairmesh.select(curve=a)
        a_radius = self.controls.tube_r0
        self.assert_creation_defaults_are_restored(self.controls, {
            'tube_r0': .02, 'tube_r1': .03, 'tube_r2': .04, 'tube_tip_len': .5, 'tube_collapse': False,
        })
        self.controls.tube_r0 = 0.0
        self.assertEqual(self.controls.tube_r0, 0.0)
        self.assertAlmostEqual(self.P.items[ta].p['r1'], a_radius)
        b = self.curve(.1, length=.25)
        self.assertEqual(bpy.ops.hairmesh.apply_modifier(), {'FINISHED'})
        bpy.ops.hairmesh.select(curve=b)
        self.assertNotAlmostEqual(self.controls.tube_r0, a_radius)
        self.assert_creation_defaults_are_restored(self.controls, {'tube_r0': .009})
        self.assertEqual(self.P.items[ta].p['r0'], 0.0)

    def test_displayed_radius_resets_after_unit_scaling(self):
        curve, _ = self.lock()
        bpy.ops.hairmesh.select(curve=curve)
        self.root.scale = (2.0, 2.0, 2.0)
        bpy.context.view_layer.update()
        expected = 2.0 * self.controls.tube_r0
        self.assertAlmostEqual(self.controls.tube_r0_unit, expected)
        self.assert_creation_defaults_are_restored(self.controls, {'tube_r0_unit': .025})
        rows = self.tool._modifier_reset_rows(bpy.context, self.tool.modifiers_rows(bpy.context))
        item = next(i for i in self.tool.flat_items(rows) if i[:2] == ('prop', 'tube_r0_unit'))
        self.assertTrue(item[3]['modifier_reset'])

    def test_extra_defaults_match_new_modifiers(self):
        a, _ta = self.lock()
        controls = bpy.context.window_manager.hairmesh_xmod
        for kind, edits in (
            ('TWIST', {'x_deg': 45}),
            ('NOISE', {'x_amp': .035, 'x_freq': 6.0, 'x_sx': .4, 'x_sy': .6, 'x_seed': 12}),
            ('CURL', {'x_r0': .033, 'x_r1': .04, 'x_r2': .05, 'x_r3': .06,
                      'x_d0': .5, 'x_d1': .4, 'x_d2': .3, 'x_d3': .2, 'x_thick': 1.6}),
        ):
            bpy.ops.hairmesh.select(curve=a)
            self.assertEqual(bpy.ops.hairmesh.add_extra(kind=kind), {'FINISHED'})
            self.assert_creation_defaults_are_restored(controls, edits)

    def test_topology_defaults_match_new_modifiers(self):
        self.assertEqual(bpy.ops.hairmesh.add_group(name='Reset'), {'FINISHED'})
        group = self.selected()[0]
        self.assertEqual(bpy.ops.hairmesh.add_caps(), {'FINISHED'})
        controls = bpy.context.window_manager.hairmesh_topo
        self.assert_creation_defaults_are_restored(controls, {
            'cap_start': False, 'cap_end': False, 'cap_segs': 5, 'cap_round': .4,
        })
        bpy.ops.hairmesh.select(item=group)
        self.assertEqual(bpy.ops.hairmesh.add_tips(), {'FINISHED'})
        self.assert_creation_defaults_are_restored(controls, {'tip_dens': 2.0})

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
