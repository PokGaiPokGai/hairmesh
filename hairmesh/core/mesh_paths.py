# SPDX-License-Identifier: GPL-3.0-or-later
"""Read native mesh selections as ordered paths. No Blender state or projection."""
from collections import defaultdict
from types import SimpleNamespace

from . import edges, edit


def _edge(a, b):
    return (a, b) if a < b else (b, a)


def _pair(face, across):
    """Follow the two rails to an opposite edge or their shared triangular tip."""
    if len(face) == 3:
        tip = next(v for v in face if v not in across)
        return tip, tip
    a, b = across
    k = face.index(a)
    step = 1 if face[(k + 1) % 4] == b else -1
    return face[(k - step) % 4], face[(k + 2 * step) % 4]


def _strip(faces, vertices):
    """One quad wide, with a possible triangular tip at either or both ends."""
    msg = '请选择一条顶点线、边链或单排四边面，复杂区域请只选需要的边线'
    across = defaultdict(list)
    for i, f in enumerate(faces):
        if len(f) not in (3, 4):
            raise ValueError(msg)
        for a, b in zip(f, f[1:] + f[:1]):
            across[_edge(a, b)].append(i)
    adjacent = [[] for _ in faces]
    for e, ids in across.items():
        if len(ids) > 2:
            raise ValueError(msg)
        if len(ids) == 2:
            i, j = ids
            adjacent[i].append((j, e))
            adjacent[j].append((i, e))
    if len(faces) == 1:
        f = faces[0]
        if len(f) != 4:
            raise ValueError('单个三角面没有明确走向，请选择要转换的顶点或边')
        n = [vertices[a].distanceTo(vertices[b]) for a, b in zip(f, f[1:] + f[:1])]
        if abs(n[0] + n[2] - n[1] - n[3]) <= 0.01 * sum(n):
            raise ValueError('这个面没有明确长边，请直接选两条边')
        ends = [f[:2] if n[0] + n[2] < n[1] + n[3] else f[1:3]]
        ends.append(_pair(f, ends[0]))
    else:
        starts = [i for i, adj in enumerate(adjacent) if len(adj) == 1]
        if len(starts) != 2 or any(len(adj) not in (1, 2) for adj in adjacent):
            raise ValueError(msg)
        start = next((i for i in starts if len(faces[i]) == 4), None)
        if start is None:
            # Two tips have no wide end to identify the root. Use the same
            # cross-edge regardless of the order or winding of the faces.
            if len(faces) == 2:
                raise ValueError('只有两个三角面，无法确定发片走向，请直接选择两侧边线')
            start = min(starts, key=lambda i: adjacent[i][0][1])
        prev, joint = adjacent[start][0]
        ends = [_pair(faces[start], joint), joint]
        seen = {start}
        last, i = start, prev
        while i not in seen:
            seen.add(i)
            f = faces[i]
            step = [p for p in adjacent[i] if p[0] != last]
            if len(f) == 3 and step:
                raise ValueError('三角面只能在单排面的两端，中段有三角面时请直接选择两侧边线')
            ends.append(_pair(f, ends[-1]))
            if not step:
                break
            if _edge(*ends[-1]) != step[0][1]:
                raise ValueError(msg)
            last, i = i, step[0][0]
        if len(seen) != len(faces):
            raise ValueError(msg)
    if len({v for row in ends for v in row}) != sum(len(set(row)) for row in ends):
        raise ValueError(msg)
    if ends[-1][0] != ends[-1][1]:
        def width(pair):
            return vertices[pair[0]].distanceTo(vertices[pair[1]])
        if width(ends[0]) < width(ends[-1]):
            ends.reverse()
    return [(list(side), False) for side in zip(*ends)]


def paths(vertices, pairs, history=(), faces=(), face_mode=False):
    """IDs are local to a single mesh. History breaks ties but never scrambles connected topology."""
    if len(vertices) < 2:
        raise ValueError('至少选两个顶点，或选择一条边链')
    order = list(dict.fromkeys(i for i in history if i in vertices))
    if faces and (face_mode or len(faces) > 1):
        if {v for f in faces for v in f} != set(vertices):
            raise ValueError('请分开转换面带和散点，或直接选择边线')
        result = _strip(faces, vertices)
    else:
        links = defaultdict(list)
        for k, (a, b) in enumerate(pairs):
            links[a].append(k)
            links[b].append(k)
        if len(links) != len(vertices):
            if len(order) == len(vertices):
                result = [(order, False)]
            elif len(vertices) == 2:
                result = [(list(vertices), False)]
            else:
                raise ValueError('散点缺少点击顺序，请按住 Shift 从根到梢逐点选，或选择相连的边')
        else:
            T = SimpleNamespace(ea=[a for a, b in pairs], eb=[b for a, b in pairs], vE=links)
            rank = {v: i for i, v in enumerate(order)}
            result = []
            for ch in edges.edgeChains(T, range(len(pairs))):
                ids, closed = ch['verts'], ch['closed']
                if ids[0] == ids[-1]:
                    ids, closed = ids[:-1], True
                if closed and rank:
                    first = min(range(len(ids)), key=lambda i: rank.get(ids[i], len(order)))
                    ids = ids[first:] + ids[:first]
                    if rank.get(ids[-1], len(order)) < rank.get(ids[1], len(order)):
                        ids = [ids[0]] + ids[1:][::-1]
                elif not closed:
                    first, last = rank.get(ids[0]), rank.get(ids[-1])
                    # A lone active endpoint is the last pick. With both endpoints
                    # in the history, orient the strand from the earlier one.
                    if first is not None and (last is None or first > last):
                        ids.reverse()
                result.append((ids, closed))
            # A pair of box-selected chains should be ready for F, even on meshes
            # whose edge indices or winding run in opposite directions.
            if len(result) == 2 and not any(closed for _, closed in result):
                a, b = [p for p, _ in result]
                if not set(a).intersection(b):
                    d = lambda i, j: vertices[i].distanceTo(vertices[j])
                    if d(a[0], b[0]) + d(a[-1], b[-1]) > d(a[0], b[-1]) + d(a[-1], b[0]):
                        b.reverse()
    for ids, closed in result:
        check = ids[1:] + (ids[:1] if closed else [])
        if any(vertices[i].distanceTo(vertices[j]) < 1e-9 for i, j in zip(ids, check)):
            raise ValueError('相邻选点重合，请去掉重复点')
    return result


def make_curves(P, gid, vertices, ordered):
    """One editable anchor per source point. Only share vertices inside this conversion."""
    anchors = {}
    made = []
    for ids, closed in ordered:
        curve = edit.newCurveLook(edit.makeCurve(P, gid))
        curve.closed = closed
        for v in ids:
            if v not in anchors:
                anchors[v] = edit.newAnchor(P, vertices[v])
            curve.anchors.append(anchors[v])
        made.append(curve)
    return made
