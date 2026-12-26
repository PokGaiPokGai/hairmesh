# SPDX-License-Identifier: GPL-3.0-or-later
"""Snapshot the actual Blender meshes before the enclosing UNDO operator confirms a preview."""
import bpy

from . import meshes, session


COLLECTION_NAME = 'HairMesh 旧网格备份'
_BUCKET = '_hm_mesh_archive_v1'


class BackupError(RuntimeError):
    """No preview may be confirmed when its backup could not be completed."""


class _Batch:
    def __init__(self):
        self.collection = None
        self.objects = []
        self._created_collection = False
        self._data = []
        self._materials = {}

    def __len__(self):
        return len(self.objects)

    def discard(self):
        """For cancellation *before* conversion starts. Do not discard after a partial overwrite."""
        for obj in reversed(self.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        self.objects.clear()
        for data in self._data:
            if not data.users:
                bpy.data.meshes.remove(data)
        self._data.clear()
        for mat in self._materials.values():
            if not mat.users:
                bpy.data.materials.remove(mat)
        self._materials.clear()
        col = self.collection
        if self._created_collection and col and not col.objects and not col.children:
            bpy.data.collections.remove(col)
        self.collection = None

    def destination(self, scene):
        # Never repurpose a user's collection, including a same-named one, or
        # put backups into a source tree or a collection shared across scenes.
        for col in scene.collection.children:
            if (col.get(_BUCKET) == 1 and col.users == 1 and col.library is None
                    and col.override_library is None and not any(k.startswith('hairmesh_') for k in col.keys())):
                self.collection = col
                return
        self.collection = col = bpy.data.collections.new(COLLECTION_NAME)
        self._created_collection = True
        col[_BUCKET] = 1
        scene.collection.children.link(col)

    @staticmethod
    def _detach(block):
        block.use_fake_user = False
        for key in list(block.keys()):
            if key.startswith('hairmesh_'):
                del block[key]

    def _material(self, mat):
        if mat is None:
            return None
        if mat not in self._materials:
            copy = mat.copy()
            self._materials[mat] = copy
            self._detach(copy)
            copy.name = '备份 · ' + mat.name
        return self._materials[mat]

    def copy(self, old):
        # No operators, selection changes or save_project here. Strip source
        # stamps BEFORE linking so a sync can never adopt this as the output.
        # A hidden object's evaluated matrix can be stale after a reload.
        # Keep constraints on the copy, so preserve the unconstrained transform
        # for ordinary object parenting instead of applying constraints twice.
        world = old.matrix_basis.copy()
        if old.parent is not None:
            if old.parent_type == 'OBJECT':
                world = old.parent.matrix_world @ old.matrix_parent_inverse @ world
            else:
                world = old.matrix_world.copy()
        obj = old.copy()
        self.objects.append(obj)
        self._detach(obj)
        obj.name = '备份 · ' + old.name.removesuffix(' (replaced)')
        obj.parent = None
        obj.matrix_parent_inverse.identity()
        obj.matrix_world = world
        if any(abs(x-y) > 1e-5 * max(1, abs(y))
               for a, b in zip(obj.matrix_basis, world) for x, y in zip(a, b)):
            raise BackupError(f'{old.name} 脱离父级后无法保留变换')
        obj.hide_select = False
        obj.hide_viewport = True
        obj.hide_render = True

        data = old.data.copy()
        self._data.append(data)
        self._detach(data)
        data.name = obj.name
        obj.data = data
        keys = old.data.shape_keys
        if keys is not None:
            clone = data.shape_keys
            if clone is None or clone == keys or len(clone.key_blocks) != len(keys.key_blocks):
                raise BackupError(f'{old.name} 的形态键无法独立复制')
            self._detach(clone)
        for i, mat in enumerate(old.data.materials):
            if mat is not None:
                data.materials[i] = self._material(mat)
        for i, slot in enumerate(old.material_slots):
            if slot.link == 'OBJECT':
                obj.material_slots[i].link = 'OBJECT'
                obj.material_slots[i].material = self._material(slot.material)
        self.collection.objects.link(obj)


def _targets(context, root, P):
    if (root is None or P is None or not P.conv or not P.conv.get('entries')
            or session.find_root(context) != root or session.get_project(root) is not P):
        raise BackupError('预览已改变，请重新检查')
    # adoptions() is only a subset. Other replaced meshes are deleted by sync.
    ids = list(dict.fromkeys(P.conv.get('replaced') or ()))
    if not ids:
        return []
    existing = meshes.mesh_objects(root, clean=False)
    targets = []
    pending = set(P.conv['entries'])
    if pending.intersection(ids):
        raise BackupError('预览和旧网格编号冲突')
    wanted = pending.union(ids)
    for candidate in bpy.data.objects:
        iid = candidate.get('hairmesh_id')
        if (candidate.get('hairmesh_type') == 'mesh' and 'hairmesh_token' in candidate
                and (candidate.parent == root or candidate.get('hairmesh_root') == root.name)
                and iid in wanted and existing.get(iid) != candidate):
            # Match mesh_objects() when its original-name tie-break is unique.
            # If the original was renamed, never let object iteration order pick.
            original = existing[iid]
            if original.name != original.get('hairmesh_obname') or candidate.name == candidate.get('hairmesh_obname'):
                raise BackupError('存在来源相同的多个输出，请先核对重复对象')
    for i in [*ids, *pending]:
        m, obj = P.items.get(i), existing.get(i)
        if (m is None or m.type != 'mesh' or m.pending != (i in pending)
                or obj is None or obj.type != 'MESH' or context.scene.objects.get(obj.name) != obj
                or obj.get('hairmesh_token') != m.token or bool(obj.get('hairmesh_pending')) != (i in pending)):
            raise BackupError('旧网格或预览已改变，请取消并重新生成')
        if obj.mode != 'OBJECT' or obj.library or obj.override_library or obj.data.library or obj.data.override_library:
            raise BackupError(f'{obj.name} 需要处于物体模式且可在本地编辑')
        if i not in pending:
            # An Alt+D sibling would also be overwritten by clear_geometry().
            if obj.data.users > 1 and any(o != obj and o.data == obj.data for o in bpy.data.objects):
                raise BackupError(f'{obj.name} 与其他物体共用网格，请先独立化数据')
            targets.append(obj)
    return targets


def create(context, root, P):
    """Called once after approval, before confirm_conversion. Returns the new copies only.

    Neither a model token nor the generated coordinates identify user edits. Do not
    collapse backups across different confirmations even if those tokens match.
    """
    batch = _Batch()
    try:
        old = _targets(context, root, P)
        if old:
            batch.destination(context.scene)
            for obj in old:
                batch.copy(obj)
        return batch
    except Exception as error:
        try:
            batch.discard()
        except Exception as cleanup:
            raise BackupError(f'备份未完成，请检查本次副本。{cleanup}') from error
        if isinstance(error, BackupError):
            raise
        raise BackupError(f'无法备份旧网格。{error}') from error
