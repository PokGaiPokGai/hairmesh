# HairMesh

**HairMesh 原生工作流定制版 1.2.0 · 中文教程**

[快速指南](docs/native-workflow.zh-CN.md) · [入门教程](docs/getting-started.zh-CN.md) · [工作流程](docs/workflow.zh-CN.md) · [工具说明](docs/tools.zh-CN.md) · [快捷键](docs/shortcuts.zh-CN.md) · [问题排查](docs/troubleshooting.zh-CN.md)

保留定制功能时，请使用此分支构建的扩展 ZIP。上游发行包使用相同的插件标识，直接安装可能覆盖定制版。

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

Requires Blender 5.1 or later. Current version: 1.2.0.

What's new in 1.2: attach a curve's end anywhere along another curve, Draw curves whose ends weld or attach as you
click, F to make walls and E to give a flat lock its thickness, Box and Circle Select only take what you can see, A goes
round anchors, curves and walls, R and S turn about the median point, and Apply Symmetry keeps attached ends attached.
Some keys changed: see the [changelog](CHANGELOG.md).

## Install

For this native-workflow build, install the ZIP built from this branch. The Releases link and online updates below install the upstream edition and can replace this build.

1. Download `hairmesh-<version>.zip` from the [Releases](https://github.com/riel-gab/hairmesh/releases) page.
2. In Blender, open Edit > Preferences > Get Extensions, open the drop-down menu at the top right, choose
   **Install from Disk** and pick the zip. Dragging the zip into the Blender window and confirming does the same.

Blender does not update it by itself: to update, download the new zip and install it the same way, or turn on
updates once (see [Install](docs/getting-started.md#1-install)).

Updates add the HairMesh repository to Blender, and uninstalling HairMesh leaves it there. To remove it, open
Edit > Preferences > Get Extensions > Repositories (top right), select HairMesh, click **–** and choose
**Remove Repository**.

## First steps

1. In Object Mode, select your head mesh. Press **Shift+Alt+H**, then **D → 从选中的头模开始**.
2. Choose **D → 画发束**. Click along the centerline, then press **Enter**.
3. Press **1** and pick a lock or one of its anchors. Press **Shift+W** to change width, then **T** to switch to twist. Click to accept or press **Esc** to restore.
4. Select two plain curves and press **F** to create a wall. **Shift+W** adjusts its bulge. Scroll to adjust the number of segments.
5. Use **D** for the current selection or **N → HairMesh** for the same controls in the sidebar. Press **6** for the complete settings.
6. Choose **D → 生成…**. Confirm the collection and preview the mesh. Replacing a previous output offers to back up the old objects in the scene.

This branch uses the [native workflow guide / 原生工作流指南](docs/native-workflow.zh-CN.md).
The original two-curve wall workflow remains available for detailed topology work.

The [Getting started](docs/getting-started.md) page walks through it step by step.

The head is a child of the project's root: deleting the root after moving it makes the head jump back, as Blender does
with any child of a deleted object.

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

## Name, logo and documentation

The GPL covers the code, not the HairMesh logo: a fork or a modified version uses another logo, and does not present
itself as the official version of HairMesh, nor as made or endorsed by Riel. The name comes from the original
application and will change in version 2.0. See [TRADEMARKS.md](TRADEMARKS.md).

The images, GIFs, videos and texts of the documentation are © Riel, all rights reserved, and separate from the code's
license; the exceptions are listed in [ASSETS-LICENSE.md](ASSETS-LICENSE.md).
