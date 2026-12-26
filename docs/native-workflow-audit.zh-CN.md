# HairMesh：架构与交互判断

本轮基于合并上游后的 1.1.1，独立分支 `codex/hairmesh-native-workflow`。
对原有 113 个 Python 模块建立了源码索引，重点追踪数据所有权、选择、绘制、生成、缓存／撤销、界面六条链路。

## 它真正擅长什么

```mermaid
flowchart LR
    A((共享锚点)) --> B[多根 Bézier 曲线]
    B --> C[Lock：中心线＋宽度／旋转]
    B --> D[Profile：截面沿曲线扫掠]
    B --> E[Wall：相邻曲线之间的曲面]
    C & D & E --> F[统一环线位置]
    G[Guides / Crown / 分叉连接] --> F
    F --> H[接缝与共享主干焊接]
    H --> I[Blender Mesh]
```

锚点可以被多根曲线共享，曲线手柄会读取邻接曲线和分叉规则。环线求解器让相邻发片的行数与接缝对齐。
这些关系是 HairMesh 的核心价值。普通 Blender Curve 的单独样条和 Bevel 不会自动提供同一套依赖关系。

源码落点：`core/model.py`、`curves.py`、`rib.py`、`tube.py`、`rows.py`、`surfaces.py`、`convert.py`、`crown.py`。

这里的源曲线仍是 HairMesh 内部可编辑数据。Outliner 管原生集合和输出对象；Shape 的源元素选择器负责那些没有独立 Blender 对象的建模元素。界面整合没有把源曲线变成普通 Blender Curve。

## 数据怎样流动

```mermaid
flowchart TB
    N[绘图手势 / Properties 控件] --> O[Blender Operator]
    O --> P[纯 Python 源图]
    P --> R[曲线与环线缓存]
    R --> V[GPU 辅助线 / 发片预览]
    R --> M[Blender Mesh 输出]
    P <-->|保存 / 加载 / 撤销恢复| T[项目 Text 数据块]
    C[原生 Collections] -->|名称、层级、可见性、生命周期| P
    S[选中的源元素] --> X[Shape 编辑目标]
    C --> Y[绘制目标与输出范围]
```

`session.py`负责保存与缓存；`live.py`负责预览更新；`deferred.py`合并滑块的一次交互与一次撤销；
`coords.py`承担坐标转换；`pick.py`与`draw.py`负责视图拾取和显示。`.hairmesh`导入／导出继续保留。

## 哪些重复设计造成了问题

```mermaid
flowchart LR
    J[旧 JSON Group] -->|重新生成| C[Blender Collection]
    U[在 Outliner 删除] --> C
    J --> W[插件自己的 Work Group / Outliner]
    C -. 删除没有反馈 .-> J
```

原来的 Collection 是可重建的显示层，Group 才是存储主体。因此删除 Collection 后，插件仍有 Group，后续同步还能把 Collection 建回来。
这是移植架构留下的所有权冲突。它有历史原因，但不符合 Blender 用户对集合的预期。

```mermaid
flowchart TB
    S[旧内部 Selection] --> A[正在调谁的参数]
    S --> B[下一笔画进哪个组]
    S --> C[哪些辅助线显示]
    S --> D[部分组命令作用于谁]
    A & B & C & D --> E[点一下选择，多个状态同时变化]
```

大 D 浮窗又把工具、参数、输出、项目和列表塞在一起；关闭浮窗、选组和开始绘制不是一个完整动作。
自制排版器会测量文字、拆行和重排控件，甚至把复选框文字与勾选框拆开。窄面板实测重现了这个问题。

## 分组本身仍然有用

```mermaid
flowchart LR
    C[一个原生 Collection] --> M[输出一块或几块网格]
    C --> L[环线密度与参数继承]
    C --> S[镜像]
    C --> B[批量输出的勾选]
```

因此保留 Group 的建模语义，并让它绑定原生 Collection。独立的第二套集合列表、删除入口和工作组选择规则退出主界面。
项目里已有的空集合仍保留；空集合也可能是用户准备好的组织结构。

## 考虑过的方向

```mermaid
flowchart TD
    Q[如何简化] --> A[全部放 N 侧栏]
    A --> A1[入口集中；参数与工具仍争夺窄空间]
    Q --> B[只搬到 Properties]
    B --> B1[参数常驻；数据所有权冲突仍在]
    Q --> C[重写为原生曲线 / Geometry Nodes]
    C --> C1[需重做共享锚点、分叉、环线与旧文件兼容]
    Q --> D[保留求解器，接回 Blender 工作流]
    D --> D1[本轮实施：原生集合＋常驻参数＋完整快捷动作]
```

也不增加新的专用编辑器：它会进一步增加用户需要切换和理解的工作环境。
绘图工具接管点击、拖动、确认／取消是必要的；长期编辑数值不应依赖一个持续占用输入的浮窗。
耗时参数的延迟提交仍保留，保证一次拖动只重建、保存并进入撤销一次。JS 数值兼容层保留用于与原算法对照。

原生物体选择与源锚点选择也不能直接合并：输出 Mesh 的顶点不是源图的锚点。HairMesh 工具启用时仍处理源图的拾取、变换与绘制；编辑最终 Mesh 的原生顶点时，应切回 Blender 的选择工具。这是当前表示方式的边界。

```mermaid
flowchart LR
    B[开或关] --> C[复选框：镜像 / 发梢渐细 / 参与批量]
    A[执行一个动作] --> D[按钮：生成 / 保留 / 取消]
    E[选择一个值] --> F[下拉框：笔画类型 / 输出范围]
    G[编辑某个来源] --> H[源元素选择器：只在 Shape 中]
```

折叠的是低频的高级参数，移除的是重复的主界面入口。原生 Outliner 不适合承担内部锚点或无对象修饰元素的选择，因此保留小范围的源元素选择器是必要的边界。

## 这版实际改变了什么

```mermaid
flowchart LR
    A[D：Draw Lock] --> B[N：当前工具与笔画]
    B --> C[Properties：Shape]
    C --> D[Generate Mesh]
    D --> E[Keep Mesh / Cancel]
    E -->|Edit Source| C
    O[原生 Outliner] -->|目标集合| B
    O -->|Current Collection| D
```

- 第一次完成笔画时自动创建集合；单点取消不产生空组。D 中选集合会直接进入 Draw Lock。
- 集合删除、改名、层级、隐藏跟随原生数据；读取阶段不写 Blender 数据，避免额外撤销步。
- 项目内集合复制会复制独立的源图编号；移动到顶层文件夹外也不被当作删除。
- Shape 只显示当前源元素。无可点击几何体的修饰元素通过源元素下拉框选取。Profile 常用参数改用原生控件排版。
- Lock / Profile 直接生成 Mesh；中间曲线和曲面在临时模型里求值，原始源图保留。
- 输出默认 Current Collection；Enabled Collections 是明确的批量范围。真假设置用复选框，执行动作用按钮。
- 项目文本由根对象的 ID 引用持有；取消永久 Fake User。删除根后遵守 Blender 孤立数据的生命周期，不在后台偷偷清除数据块。

对应新增边界：`blender/native_groups.py`处理原生组织变化，`core/procedural.py`处理保留源图的生成。
旧辅助函数与脚本调用没有因界面瘦身而全部删除，避免把界面调整扩大成无关的算法清理。
其余低频参数区域仍有旧行布局器，本轮没有把所有内部代码重写成原生面板；常用入口、集合属性和 Profile 主参数已经改造。

## 证据与范围

```mermaid
flowchart LR
    T[204 项仓库测试通过] --> D[数据与算法回归]
    I[隔离 Blender 的真实 UI 事件] --> U[原生撤销、重做、右键重置、D 操作、绘制]
    L[当前工程 MCP 验证] --> P[17 个对象、13 根曲线、锚点和材质通过比对]
```

直接 Lock 生成、Half Circle＋Noise 生成与原手动转换路径做了几何对照；关闭 Extra 也会正确使输出缓存失效。
在用户当前工程里完成了临时 Lock 与 Profile 生成／取消、原生改名／删除；临时内容已清理。
204 项是当前仓库可发现的测试套件，不代表所有造型组合都经过人工验收。测试运行于 Blender 5.3.0。

**尚未改造的范围：**整个项目根的原生复制、跨项目源图搬运、关联库／覆盖库。整项目副本仍用 `.hairmesh` 导出／导入。
旧版插件不认识新增的直接生成源关联；回退应使用原插件和改造前工程备份。

安装、运行日志、原工程备份与验证副本在 `E:\.Pokgai\hairmesh\.local\hairmesh-native-workflow`。
实现保存在独立优化分支，A/B 工作树与主分支保留；合并与推送另行处理。
