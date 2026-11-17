# SPDX-License-Identifier: GPL-3.0-or-later
"""Collections own the lifetime, names and hierarchy of HairMesh source groups.

Reading a project projects native collection changes into the in-memory model. It
never writes Blender data, so Outliner operations retain their own undo steps.
HairMesh operators persist that projection alongside their normal edits.
"""
import json

import bpy

from ..core import edit

BOUND_KEY = 'hairmesh_native_groups'
REFS_KEY = 'hairmesh_collection_refs'
undo_restore = False


def root_collection(root):
    names = {root.name, root.get('hairmesh_self')}
    return next((c for c in bpy.data.collections if c.get('hairmesh_root') in names - {None}), None)


def collection_rows(root):
    """Native tree order, including duplicate tags produced by Duplicate Collection."""
    top = root_collection(root)
    result = []
    seen = set()

    def walk(col, parent):
        if col.as_pointer() in seen:
            return
        seen.add(col.as_pointer())
        gid = col.get('hairmesh_id')
        if gid is not None:
            result.append((col, parent))
            parent = col
        for child in col.children:
            walk(child, parent)

    if top is not None:
        for col in top.children:
            walk(col, None)
    # Moving a source collection out of the project's folder is organization,
    # not deletion. Its binding still owns the source graph while it is linked
    # to this scene. An unlinked/deleted collection is absent from this set.
    in_scene = set(bpy.context.scene.collection.children_recursive)
    refs = root.get(REFS_KEY)
    if refs is not None:
        held = {col for col in refs.values() if col is not None and col in in_scene}
        nested = {c for col in held for c in col.children_recursive if c in held}
        for col in held - nested:
            walk(col, None)
    return result


def collections(root):
    """Persisted bindings only; a copied collection never takes over its original."""
    refs = root.get(REFS_KEY)
    result = {}
    for col, parent in collection_rows(root):
        gid = col['hairmesh_id']
        if (refs is None or str(gid) not in refs or refs[str(gid)] == col) and gid not in result:
            result[gid] = (col, parent.get('hairmesh_id') if parent else None)
    return result


def layer_visibility():
    """Native eye, monitor and view-layer exclusion; no mutation of saved group flags."""
    result = {}

    def walk(layer, shown):
        shown = shown and not (layer.exclude or layer.hide_viewport or layer.collection.hide_viewport)
        key = layer.collection.as_pointer()
        result[key] = result.get(key, False) or shown
        for child in layer.children:
            walk(child, shown)

    # undo_post runs before Blender refreshes the view layer. Only datablocks are
    # safe there; the next viewport read adds the eye/exclusion state again.
    if undo_restore:
        return {c.as_pointer(): not c.hide_viewport for c in bpy.data.collections}
    layer = bpy.context.view_layer
    if layer is not None:
        walk(layer.layer_collection, True)
    return result


def signature(root):
    shown = layer_visibility()
    top = root_collection(root)
    return (root.get(BOUND_KEY), shown.get(top.as_pointer(), False) if top else False, tuple(
        (col.get('hairmesh_id'), col.as_pointer(), col.name, parent.as_pointer() if parent else None,
         col.hide_viewport, shown.get(col.as_pointer(), False))
        for col, parent in collection_rows(root)))


def project(root, P):
    """Apply native edits to a freshly parsed core model, without touching bpy.data."""
    cols = collections(root)
    canonical = {col.as_pointer(): gid for gid, (col, _parent) in cols.items()}
    remapped = {}
    retags = []
    # Blender copies collection tags, while the shared-anchor graph lives in the
    # project text. Read that copy without writing outside the native undo step.
    from ..core.duplicate import duplicateSelection
    for col, parent in collection_rows(root):
        ptr = col.as_pointer()
        old = col['hairmesh_id']
        if ptr in canonical:
            continue
        parent_ptr = parent.as_pointer() if parent else None
        if parent_ptr in remapped and old in remapped[parent_ptr]:
            mapping = remapped[parent_ptr]
            gid = mapping[old]
        elif old in P.items and P.items[old].type == 'group':
            mapping = {}
            made, _, _ = duplicateSelection(P, [old], [], id_map=mapping)
            gid = made[0].id
        else:
            continue
        remapped[ptr] = mapping
        canonical[ptr] = gid
        cols[gid] = (col, canonical.get(parent_ptr))
        retags.append((col.name, gid, mapping))
    P._native_collections = {gid: (col.name, parent) for gid, (col, parent) in cols.items()}
    P._native_retags = retags
    # Older files already have tagged collections. New projects explicitly start
    # with an empty binding until their collections have been built.
    bound = set(json.loads(root[BOUND_KEY])) if BOUND_KEY in root else {g.id for g in P.groups()}
    shown = layer_visibility()
    changed = bool(retags)
    top = root_collection(root)
    P._native_root_hidden = top is not None and not shown.get(top.as_pointer(), False)
    for gid, (col, parent) in cols.items():
        g = P.items.get(gid)
        if g is None or g.type != 'group':
            continue
        if g.parent != parent:
            P.childrenOf(g.parent).remove(gid)
            P.childrenOf(parent).append(gid)
            g.parent = parent
            changed = True
        changed = changed or g.name != col.name
        g.name = col.name
        if BOUND_KEY in root:
            changed = changed or g.visible == col.hide_viewport
            g.visible = not col.hide_viewport
        g._native_visible = g.visible
        g._native_hidden = not shown.get(col.as_pointer(), False)
    removed = bound - cols.keys()
    for gid in removed:
        edit.deleteItem(P, gid)
    if removed:
        edit.dropOrphanServiceCurves(P)
    P._native_removed_groups = removed
    P._native_changed = changed or bool(removed)
    return P


def bind(root, P):
    """Called only by a data-writing operator after its collections exist."""
    root[BOUND_KEY] = json.dumps([g.id for g in P.groups()], separators=(',', ':'))
    cols = collections(root)
    root[REFS_KEY] = {str(gid): col for gid, (col, _parent) in cols.items()}
    P._native_collections = {gid: (col.name, parent) for gid, (col, parent) in cols.items()}
    P._native_changed = False


def bind_duplicates(root, P):
    """Adopt native duplicate objects before ordinary output synchronization."""
    originals = collections(root)
    for name, gid, mapping in getattr(P, '_native_retags', ()):
        col = bpy.data.collections[name]
        original = originals.get(col.get('hairmesh_id'))
        original_objects = set(original[0].objects) if original else set()
        col['hairmesh_id'] = gid
        for ob in col.objects:
            if ob in original_objects:
                continue
            if ob.get('hairmesh_id') in mapping:
                ob['hairmesh_id'] = mapping[ob['hairmesh_id']]
            if ob.get('hairmesh_group_id') in mapping:
                ob['hairmesh_group_id'] = mapping[ob['hairmesh_group_id']]
            if ob.get('hairmesh_type') == 'mesh':
                ob['hairmesh_obname'] = ob.name
                if ob.data.users > 1:
                    ob.data = ob.data.copy()
    P._native_retags = []


def detach_preserved_objects(root, P):
    """A native Delete Collection may keep its objects; those become ordinary meshes.

Delete Hierarchy removes them itself. Never delete an object Blender intentionally
kept, or regenerate the removed source collection to hold it again.
"""
    removed = getattr(P, '_native_removed_groups', ())
    if not removed:
        return
    for ob in bpy.data.objects:
        if (ob.parent == root or ob.get('hairmesh_root') == root.name) and ob.get('hairmesh_group_id') in removed:
            for key in list(ob.keys()):
                if key.startswith('hairmesh_'):
                    del ob[key]
            ob.hide_select = False
    P._native_removed_groups = set()


def active_group(context, root, P):
    """The native active collection supplies the drawing destination and group settings."""
    active = context.view_layer.active_layer_collection.collection
    cols = getattr(P, '_native_collections', {})
    return next((P.items[gid] for gid, (name, _parent) in cols.items()
                 if name == active.name and gid in P.items), None)


def finish_destination(context, root, P, curve):
    """First completed stroke adopts a native folder or creates its source collection.

Nothing is created just for entering Draw or cancelling a one-point stroke.
"""
    if curve.parent is not None:
        return
    from ..core import groups
    active = context.view_layer.active_layer_collection.collection
    top = root_collection(root)
    folders = {c for c in top.children_recursive}
    target = active if active in folders else None
    group = groups.createGroup(P, None, target.name if target is not None else 'Hair')
    P.roots.remove(curve.id)
    group.children.append(curve.id)
    curve.parent = group.id
    if target is not None:
        target['hairmesh_id'] = group.id
        # An ordinary folder nested in another source collection keeps its parent.
        group_parent = collections(root)[group.id][1]
        if group_parent is not None:
            P.roots.remove(group.id)
            P.items[group_parent].children.append(group.id)
            group.parent = group_parent


def activate(context, root, gid):
    target = root_collection(root) if gid is None else collections(root)[gid][0]

    def find(layer):
        if layer.collection == target:
            return layer
        for child in layer.children:
            got = find(child)
            if got is not None:
                return got
        return None

    context.view_layer.update()
    layer = find(context.view_layer.layer_collection)
    if layer is not None:
        context.view_layer.active_layer_collection = layer
