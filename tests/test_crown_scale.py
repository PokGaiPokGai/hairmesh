"""Crown fitting must follow head units, not the template's reference units."""
import unittest

from hairmesh.core import crown, crowntool, curves, edit
from hairmesh.core.headobj import obj_text
from hairmesh.core.raycast import Box3
from hairmesh.core.selection import Selection
from hairmesh.core.vec3 import V3
from tests.test_draw import CUBE_F, CUBE_V


def head_project(height, center=(0, 0, 0), width=None):
    size = (height * .72 if width is None else width, height, height * .8)
    vertices = [v * size[i % 3] / 2 + center[i % 3] for i, v in enumerate(CUBE_V)]
    P = edit.new_project()
    edit.set_head(P, 'head.obj', {'ext': 'obj', 'text': obj_text(vertices, CUBE_F)})
    return P


class TestCrownScale(unittest.TestCase):
    def test_scaled_and_translated_heads_keep_density(self):
        counts = {}
        for height in (.025, .25, 2.5, 25, 250):
            for offset in ((0, 0, 0), (2 * height, 6 * height, -3 * height)):
                for clicked in (False, True):
                    with self.subTest(height=height, offset=offset, clicked=clicked):
                        P = head_project(height, offset)
                        target = V3(offset[0], offset[1] + height / 2, offset[2]) if clicked else None
                        k, _ = crowntool.createCrown(P, Selection(), target, V3(0, 1, 0))
                        self.assertIsNotNone(k)
                        size = Box3().setFromPoints([a.pos for a in P.anchors.values()]).getSize(V3())
                        # Fail before meshing if the oversized-template regression returns.
                        self.assertLess(size.x, height)
                        self.assertGreater(size.x, height * .6)
                        curves.rebuild_dirty(P)
                        mesh = crown.crownData(P, k)
                        observed = (len(mesh.pos), len(mesh.faces), k.info['loops'], k.info['rings'])
                        # Clicked placement and automatic placement project onto different points.
                        # Each must keep its own density when the head's units or location change.
                        counts.setdefault(clicked, observed)
                        self.assertEqual(observed, counts[clicked])
                        self.assertLess(len(mesh.faces), 1000)

    def test_requested_step_and_rings_are_preserved(self):
        P = head_project(.25)
        P.settings.step = .004
        k, _ = crowntool.createCrown(P, Selection())
        self.assertEqual(P.items[k.parent].conv['step'], .004)
        curves.rebuild_dirty(P)
        k.p['rings'] = 16
        mesh = crown.crownData(P, k)
        self.assertEqual(k.info['rings'], 16)
        self.assertEqual(crown.crownStep(P, k), .004)
        self.assertGreater(len(mesh.faces), 316)

    def test_failed_fit_creates_no_items_or_selection_changes(self):
        cases = (edit.new_project(), head_project(.02, width=.18), head_project(.25))
        cases[2].head.visible = False
        for P in cases:
            with self.subTest(head=P.head):
                group = edit.addItem(P, 'group', None)
                sel = Selection(items=[group.id])
                before = (P.uid, P.gen, list(P.items), list(P.roots), list(P.settings.convChecked))
                k, message = crowntool.createCrown(P, sel)
                self.assertIsNone(k)
                self.assertEqual(message, crowntool.CROWN_FIT_FAILED)
                self.assertEqual((P.uid, P.gen, list(P.items), list(P.roots), list(P.settings.convChecked)), before)
                self.assertEqual(sel.items, [group.id])
                self.assertEqual(P.anchors, {})

    def test_script_runner_records_failed_creation(self):
        from tests.helpers.script import run_crown_op
        P = edit.new_project()
        keys = {'crowns': {}, 'crownRecs': []}
        run_crown_op(P, 0, {'op': 'createCrown', 'key': 'new'}, None, keys, Selection(), None, [None])
        self.assertEqual(keys['crowns'], {})
        self.assertIsNone(keys['crownRecs'][0]['crown'])
        self.assertEqual(keys['crownRecs'][0]['toast'], crowntool.CROWN_FIT_FAILED)


if __name__ == '__main__':
    unittest.main()
