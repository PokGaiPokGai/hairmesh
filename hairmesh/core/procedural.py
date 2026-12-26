# SPDX-License-Identifier: GPL-3.0-or-later
"""Evaluate drawn Locks and Profile sweeps without replacing their editable sources.

The existing ribbon/profile conversion and quad meshing algorithms run on a private
project copy. Only their final mesh is returned to the authored project.
"""
import copy
import json


def sources(P, gid, checked):
    from .convert import collect
    tubes = collect(P, gid, checked, ['tube'])
    swept = {t.src for t in tubes}
    locks = [c for c in collect(P, gid, checked, ['curve']) if c.rib and c.id not in swept]
    return [*tubes, *locks]


def build(P, mesh, crown_data):
    from . import convert, rib, scene, tube
    from .rows import buildRowTables

    Q = copy.deepcopy(P)
    scene.settle(Q)
    before = {s.id for s in Q.surfaces()}
    for iid in mesh.srcProcedural:
        item = Q.items.get(iid)
        if item is None:                                           # its authored source was deleted after generation
            continue
        made, message = tube.convertTube(Q, item) if item.type == 'tube' else rib.ribConvert(Q, item)
        if not made:
            raise ValueError(f'{item.name}: {message}')
    scene.settle(Q)
    derived = copy.copy(mesh)
    derived.srcProcedural = []
    derived.srcSurfs = [*mesh.srcSurfs, *(s.id for s in Q.surfaces() if s.id not in before)]
    convert.buildConvMesh(Q, derived, buildRowTables(Q).T, crown_data=crown_data)
    mesh.data, mesh.symBaked = derived.data, derived.symBaked
    return mesh


def signature(P, mesh):
    """Authored geometry and parameters only: selection, output objects and visibility do not rebuild a mesh."""
    from .hairmesh_io import snapshot
    from .rowbase import settings_conv

    source = snapshot(P, mesh_data=False)
    mesh_ids = {it.id for it in P.items.values() if it.type == 'mesh'}
    items = []
    for item in source['items']:
        if item['type'] == 'mesh':
            continue
        for key in ('name', 'expanded', 'color', 'guides'):
            item.pop(key, None)
        if item['type'] in {'group', 'curve', 'surface', 'tube', 'guide', 'crown'}:
            item.pop('visible', None)                             # source display; Extras/Topology visibility changes the geometry
        if item['type'] == 'group':
            item['children'] = [iid for iid in item['children'] if iid not in mesh_ids]
        items.append(item)
    return json.dumps([mesh.srcSurfs, mesh.srcCrowns, mesh.srcProcedural, items, source['anchors'],
                       settings_conv(P), P.S.scale, P.S.headH, P.S.center.toArray()], separators=(',', ':'), sort_keys=True)
