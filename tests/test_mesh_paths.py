# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests for the native Mesh Edit Mode selection-to-HairMesh command."""
import unittest

from hairmesh.core import edit, mesh_paths
from hairmesh.core.vec3 import V3


class MeshPaths(unittest.TestCase):
    def setUp(self):
        self.points = {i: V3(i // 2, i % 2, 0) for i in range(8)}

    def test_follow_edges_or_pick_order(self):
        v = {i: self.points[i] for i in [2, 0, 6, 4]}
        edges = [(2, 4), (6, 4), (0, 2)]
        path = [([6, 4, 2, 0], False)]
        self.assertEqual(mesh_paths.paths(v, edges, [6, 0]), path)
        self.assertEqual(mesh_paths.paths(v, edges, [0]), path)
        self.assertEqual(mesh_paths.paths(v, [], [4, 6, 2, 0]), [([4, 6, 2, 0], False)])
        with self.assertRaises(ValueError):
            mesh_paths.paths(v, [], [4])

    def test_ready_for_wall(self):
        paths = mesh_paths.paths(self.points, [(0, 2), (7, 5), (2, 4), (5, 3), (6, 4), (1, 3)])
        self.assertEqual(paths, [([0, 2, 4, 6], False), ([1, 3, 5, 7], False)])

    def test_shared_fork(self):
        p = edit.new_project('test.hairmesh')
        v = {i: self.points[i] for i in range(4)}
        paths = mesh_paths.paths(v, [(1, 2), (0, 1), (1, 3)])
        made = mesh_paths.make_curves(p, None, v, paths)
        self.assertEqual(len(made), 3)
        self.assertEqual(len(p.anchors), 4)

    def test_tip_one_anchor_no_crossbars(self):
        v = {i: self.points[i] for i in range(7)}
        fs = [[3, 5, 4, 2], [4, 5, 6], [0, 1, 3, 2]]
        paths = mesh_paths.paths(v, [], faces=fs, face_mode=True)
        self.assertEqual(paths, [([0, 2, 4, 6], False), ([1, 3, 5, 6], False)])
        p = edit.new_project('test.hairmesh')
        a, b = mesh_paths.make_curves(p, None, v, paths)
        self.assertIs(a.anchors[-1], b.anchors[-1])

    def test_triangle_at_each_end(self):
        # Two tipped rails with a pair of quads between the tips.
        v = {i: V3(i // 2, i % 2, 0) for i in range(6)}
        v.update({6: V3(-1, .5, 0), 7: V3(3, .5, 0)})
        faces = [[4, 7, 5], [0, 6, 1], [3, 5, 4, 2], [0, 1, 3, 2]]
        for fs in (faces, [f[::-1] for f in reversed(faces)]):
            paths = mesh_paths.paths(v, [], faces=fs, face_mode=True)
            self.assertEqual(paths, [([6, 0, 2, 4, 7], False), ([6, 1, 3, 5, 7], False)])
            p = edit.new_project('test.hairmesh')
            a, b = mesh_paths.make_curves(p, None, v, paths)
            self.assertEqual(len(p.anchors), 8)
            self.assertIs(a.anchors[0], b.anchors[0])
            self.assertIs(a.anchors[-1], b.anchors[-1])

    def test_reject_interior_triangle_and_ambiguous_pair(self):
        for fs in ([[0, 1, 2], [1, 0, 3]],
                   [[0, 1, 3, 2], [2, 3, 4], [3, 4, 5, 6]]):
            vertices = {i: self.points[i] for f in fs for i in f}
            with self.assertRaises(ValueError):
                mesh_paths.paths(vertices, [], faces=fs, face_mode=True)

    def test_reject_ambiguous_input(self):
        v = {i: V3(i % 3, i // 3, 0) for i in range(9)}
        with self.assertRaises(ValueError):
            mesh_paths.paths(v, [], faces=[[0, 1, 4, 3], [1, 2, 5, 4], [3, 4, 7, 6], [4, 5, 8, 7]])
        with self.assertRaises(ValueError):
            mesh_paths.paths({0: v[0], 1: v[0]}, [(0, 1)])
        with self.assertRaises(ValueError):
            mesh_paths.paths({0: v[0]}, [])


if __name__ == '__main__':
    unittest.main()
