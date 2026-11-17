# HairMesh

![HairMesh: stylized hair in Blender](docs/img/cover.png)

HairMesh is a port of [Stylized HairMesh Creator](https://catarackta.netlify.app/) by **catarackta** to Blender, made
with the author's permission. The method and the original application are theirs.

Stylized and anime hair for Blender. Draw curves over a head, stretch walls between them to form locks, and convert
everything to a clean quad mesh with evenly spread loops.

![Curves to mesh and Live/Baked](docs/img/overview.gif)

## What it does

- Draw curves on a head, point by point or freehand. Walls stretch between neighboring curves and form locks.
- Convert the locks to quad meshes. Keep editing the curves after the conversion and convert again: only the changed
  meshes are rebuilt. Switch the whole project between the curves (Live) and the meshes (Baked).
- Shape the hair with guides, crowns, junctions, symmetry and modifiers (tube, mask, thickness, twist, noise, curls,
  fill, density).
- Work inside Blender: the project lives in the `.blend` file, and `.hairmesh` files import directly.

Requires Blender 5.1 or later. Current version: 1.1.1.

What's new in 1.1: flat locks and volume branches, Extrude Curve, Split Ends, X junctions, Detect Fill Outline Here,
Detail Proxy, Merge Distance with Pick, and updates from Blender. In 1.1.1, group Symmetry shows the mirrored half
live, and Snap to Mirror Plane puts the center anchors on the plane. See the
[1.1.0 release](https://github.com/riel-gab/hairmesh/releases/tag/v1.1.0) and the [changelog](CHANGELOG.md).

## Install

1. Download `hairmesh-<version>.zip` from the [Releases](https://github.com/riel-gab/hairmesh/releases) page.
2. In Blender, open Edit > Preferences > Get Extensions, open the drop-down menu at the top right, choose
   **Install from Disk** and pick the zip. Dragging the zip into the Blender window and confirming does the same.

Blender does not update it by itself: to update, download the new zip and install it the same way.

## First steps

1. Select the head mesh. In Object Mode, press **Shift+Alt+H** to turn the tool on, then create a New Project: the
   active mesh becomes the head.
2. Press **D → Draw Lock**. Finish a stroke with Enter; the first completed stroke creates a source collection.
3. Edit the selected source in **Properties → Modifiers → HairMesh → Shape**. Drawing settings live in **N → HairMesh**.
4. Use Blender's **Outliner** for collection organization. The active collection supplies the drawing and output destination.
5. Choose **Generate Mesh → Keep Mesh** in Mesh Output. The editable Lock or Profile remains intact.

This branch uses the [native workflow guide / 原生工作流指南](docs/native-workflow.zh-CN.md).
The original two-curve wall workflow remains available for detailed topology work.

The [Getting started](docs/getting-started.md) page walks through it step by step.

To learn from a finished model, see [Try the example project](docs/getting-started.md#try-the-example-project). The
example does not ship with the add-on.

## Documentation

- [Getting started](docs/getting-started.md): from an empty scene to the first converted lock.
- [Workflow](docs/workflow.md): curves, walls, conversion, groups, guides, crowns, symmetry and modifiers.
- [Tools](docs/tools.md): every sub-tool, the menus and the pies.
- [Shortcuts](docs/shortcuts.md): every key, generated from the code.
- [Troubleshooting](docs/troubleshooting.md): common problems and how to report a bug.

Found a bug or have an idea? [Open an issue](https://github.com/riel-gab/hairmesh/issues).

## Credits

- Original application and method: catarackta, <https://catarackta.netlify.app/>.
- Port to Blender: Riel.

See [CREDITS.md](CREDITS.md).

## License

GPL-3.0-or-later ([LICENSE](LICENSE)), with the written permission of the original author. Icons: CC0-1.0.

HairMesh is free. If it helps you, you can leave a tip on [Ko-fi](https://ko-fi.com/rielart).
