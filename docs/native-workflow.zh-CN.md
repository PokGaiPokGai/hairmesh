# 原生工作流优化版

适用于 `codex/hairmesh-native-workflow`，基于合并上游后的 1.1.1。原版安装包身份保持不变。

```mermaid
flowchart LR
    A[Draw Lock · 绘制发片] --> B[Shape · 调整形状]
    B --> C[Generate Mesh · 生成网格]
    C --> D[Keep Mesh · 保留结果]
    D -->|Edit Source · 编辑源| B
    A -. 首次完成笔画时自动建集合 .-> E[Blender Outliner]
    E -. 选择绘制和输出位置 .-> A
    E -. 当前集合 .-> C
```

## 控件放在哪里

```mermaid
flowchart TB
    D[D 快捷菜单] --> D1[开始绘制 / 换集合并绘制 / 生成网格]
    N[N → HairMesh] --> N1[当前工具与笔画设置]
    P[Properties · 属性编辑器] --> M[Modifiers · 扳手：Shape 和 Mesh Output]
    P --> C[Collection · 集合：输出勾选、镜像、密度]
    P --> S[Scene · 场景：项目、头模、文件]
    O[Blender Outliner] --> O1[集合创建、改名、移动、复制、隐藏、删除]
```

## 第一根发片

1. **Object Mode（物体模式）**，选头模，`N → HairMesh → Start Hair on Selected Head`。
2. `D → Draw Lock`。视图上方显示 **Draw Lock** 和目标集合。点击放锚点，`Enter` 完成。第一次完成笔画会自动建 `Hair` 集合；取消单点笔画不会留下空集合。
3. `Properties → Modifiers（扳手）→ HairMesh → Shape`。用 **Edit Width / Rotation（编辑宽度／旋转）**选中这根 Lock 的锚点，再调数值。也可以在视图中直接选单个锚点。
4. **Mesh Output → Generate Mesh（生成网格）→ Keep Mesh（保留网格）**。橙色结果是待确认预览。**Cancel（取消）**只放弃这次预览。

Lock 和 Profile 可以直接生成网格。生成后仍保留原始中心线、宽度、旋转及 Profile 参数。**Convert to Editable Walls（转换为可编辑曲面）**保留在高级选项，仅在需要直接编辑两侧边界时使用。

要用 Blender 的物体／编辑模式直接处理输出 Mesh，先切回 **Select Box（框选）**等原生工具，再选择输出对象；HairMesh 工具中的选择和变换针对源线与锚点。

## 集合与选择

- **选发片**决定 Shape 编辑谁。**选原生 Collection（集合）**决定下一笔画到哪里，以及 Current Collection 输出哪一组。这两种选择分开保存。
- `D → Draw Locks In…（在指定集合绘制）`选择集合后会关闭菜单并直接进入 Draw Lock；此时看视图顶部的状态即可开始画。
- 删除集合会同步移除其 HairMesh 源数据，不再自动重建。Blender 的 **Delete（删除集合）**可能保留对象；**Delete Hierarchy（删除层级）**会删除其内容，沿用 Blender 自身行为。
- 源集合可以改名、嵌套、拖出项目顶层文件夹；插件不会把它搬回原处。项目内 **Duplicate Collection（复制集合）**会复制独立的源元素与锚点编号。
- **Shape 的源元素下拉框**用于选择没有独立可点击几何体的 Profile、Extra、Topology 等元素；它不承担集合管理。
- **Include in Batch（参与批量输出）**用于 `Enabled Collections` 批量输出。默认 `Current Collection` 只输出当前集合。

## 保留的核心能力

共享锚点、分叉／焊接、Wall 曲面、Profile 截面、Guides 环线约束、Crown 发旋、Extra 和 Topology 均保留。源图仍由 HairMesh 求解；生成结果是 Blender Mesh。

普通 Blender 曲线不能直接表达这套共享锚点、服务边界与拓扑依赖。这版没有把它们伪装成普通曲线，也没有重写为 Geometry Nodes。

## 验证边界

后台测试、隔离 Blender 的真实控件事件与用户工程副本分别记录。源集合的复制已经覆盖；**整个 HairMesh 项目根的原生复制、跨项目搬运、关联库和覆盖库**尚未完成兼容改造，不能据此推断它们已受支持。整项目副本仍使用导出／导入 `.hairmesh`。

在 Properties 中使用原生 **Ctrl+Z / Ctrl+Shift+Z**。数值右键 **Reset to Default Value（恢复默认值）**继续调用先前已修复的真实默认值逻辑。
