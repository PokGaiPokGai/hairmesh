"""Crown creation and preview gating through Blender's background API."""
import unittest
from unittest.mock import patch

try:
    import bpy
except ImportError:
    bpy = None

CUBE_V = [-1, -1, -1, 1, -1, -1, 1, 1, -1, -1, 1, -1, -1, -1, 1, 1, -1, 1, 1, 1, 1, -1, 1, 1]
CUBE_F = [[4, 5, 6, 7], [1, 0, 3, 2], [5, 1, 2, 6], [0, 4, 7, 3], [7, 6, 2, 3], [0, 1, 5, 4]]


@unittest.skipUnless(bpy, 'needs Blender')
class TestCrownOperators(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import hairmesh
        from hairmesh.blender import live, pick, session
        from hairmesh.core import crown
        cls.hairmesh, cls.live, cls.pick, cls.session, cls.crown = hairmesh, live, pick, session, crown
        bpy.ops.wm.read_factory_settings(use_empty=True)
        hairmesh.register()

    @classmethod
    def tearDownClass(cls):
        cls.hairmesh.unregister()

    def setUp(self):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.session.forget()

    def project(self, shape='cube', height=.25, width=.18):
        head = None
        if shape == 'sphere':
            bpy.ops.mesh.primitive_uv_sphere_add(segments=24, ring_count=16, radius=1)
            head = bpy.context.active_object
            head.scale = (width / 2, .2 / 2, height / 2)
            bpy.context.view_layer.update()
        elif shape == 'cube':
            mesh = bpy.data.meshes.new('Head')
            size = (width, .2, height)
            vertices = [tuple(CUBE_V[i + j] * size[j] / 2 for j in range(3)) for i in range(0, len(CUBE_V), 3)]
            mesh.from_pydata(vertices, [], CUBE_F)
            head = bpy.data.objects.new('Head', mesh)
            bpy.context.collection.objects.link(head)
            head.select_set(True)
            bpy.context.view_layer.objects.active = head
        bpy.ops.hairmesh.new_project(name='crown', use_head=head is not None)
        return bpy.data.objects['HairMesh crown'], head

    def assert_live_crown(self, root):
        P = self.session.get_project(root)
        self.assertEqual(len(P.crowns()), 1)
        k = P.crowns()[0]
        points = [a.pos for a in P.anchors.values()]
        self.assertLess(max(p.x for p in points) - min(p.x for p in points), .25)
        mesh = self.live.live_objects(root)[k.parent].data
        self.assertGreater(len(mesh.polygons), 0)
        self.assertLess(len(mesh.polygons), 1000)

    def test_panel_creation(self):
        root, _ = self.project()
        self.assertEqual(bpy.ops.hairmesh.crown_create(), {'FINISHED'})
        self.assert_live_crown(root)

    def test_clicked_creation(self):
        root, _ = self.project()
        self.assertEqual(bpy.ops.hairmesh.crown_tool(point=(0, .125, 0)), {'FINISHED'})
        self.assert_live_crown(root)

    def test_curved_head_creation(self):
        root, _ = self.project(shape='sphere')
        self.assertEqual(bpy.ops.hairmesh.crown_create(), {'FINISHED'})
        self.assert_live_crown(root)

    def test_failed_fit_leaves_project_unchanged(self):
        for case in ('missing', 'hidden', 'flat'):
            with self.subTest(case=case):
                self.setUp()
                root, head = self.project(shape='none' if case == 'missing' else 'cube', height=.02 if case == 'flat' else .25)
                if case == 'hidden':
                    head.hide_set(True)
                data = bpy.data.texts[root['hairmesh_text']]
                before = (data.as_string(), set(bpy.data.objects.keys()))
                self.assertEqual(bpy.ops.hairmesh.crown_create(), {'CANCELLED'})
                self.assertEqual(bpy.ops.hairmesh.crown_tool(point=(0, .125, 0)), {'CANCELLED'})
                self.assertEqual((data.as_string(), set(bpy.data.objects.keys())), before)
                self.assertEqual(self.session.get_project(root).crowns(), [])

    def test_preview_off_skips_creation_mesh_and_picking(self):
        root, _ = self.project()
        bpy.context.scene.hairmesh.live_preview = False
        with patch('hairmesh.core.crown.crownData', side_effect=AssertionError('hidden preview generated')):
            self.assertEqual(bpy.ops.hairmesh.crown_create(), {'FINISHED'})
            P = self.session.get_project(root)
            self.assertEqual(self.live.crown_previews(root, P), {})
            self.assertIsNone(self.pick.crown_hits(root, P, (0, 1, 0), (0, -1, 0)))
            occluder = self.pick.Occluder(bpy.context, root, P, lambda p: None)
            self.assertEqual(occluder.surfs, [], 'brush occlusion must not build the hidden preview either')
        self.assertEqual(self.live.live_objects(root), {})
        with patch('hairmesh.core.crown.crownData', wraps=self.crown.crownData) as build:
            bpy.context.scene.hairmesh.live_preview = True
            self.assert_live_crown(root)
            self.live.crown_previews(root, self.session.get_project(root))
            self.assertEqual(build.call_count, 1, 'showing builds once, unchanged previews use the cache')

    def test_hidden_crown_or_parent_is_not_meshed(self):
        root, _ = self.project()
        bpy.ops.hairmesh.crown_create()
        P = self.session.get_project(root)
        k = P.crowns()[0]
        for item in (k, P.items[k.parent]):
            with self.subTest(item=item.type):
                item.visible = False
                self.session.state(root, P)['crown_prev'] = {}
                with patch('hairmesh.core.crown.crownData', side_effect=AssertionError('hidden crown generated')):
                    self.live.rebuild(bpy.context, root, P)
                    self.assertEqual(self.live.crown_previews(root, P), {})
                    self.assertIsNone(self.pick.crown_hits(root, P, (0, 1, 0), (0, -1, 0)))
                    occluder = self.pick.Occluder(bpy.context, root, P, lambda p: None)
                    self.assertEqual(occluder.surfs, [])
                item.visible = True
                with patch('hairmesh.core.crown.crownData', wraps=self.crown.crownData) as build:
                    self.live.rebuild(bpy.context, root, P)
                    self.assert_live_crown(root)
                    self.live.crown_previews(root, P)
                    self.assertEqual(build.call_count, 1)


if __name__ == '__main__':
    unittest.main()
