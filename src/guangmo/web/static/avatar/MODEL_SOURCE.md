# 数字人模型来源与授权说明

## 当前使用

- 文件：`models/shino.vrm`
- 模型：Sendagaya Shino（VRoid Studio 0.8.1 导出，VRM 0.x）
- 来源：第三方 GitHub 镜像
  `https://raw.githubusercontent.com/madjin/vrm-samples/master/vroid/beta/`
  中的 `Sendagaya_Shino.vrm`
- 取得日期：2026-11-29；接入本项目的日期：2026-12-07
- 规格：15,074,328 B，SHA-256
  `1e177c1a7b14f783a9c48395831db8616260d3bddd4154cb2784b779adca49b5`；
  153 个节点、3 个网格、17 个材质（`KHR_materials_unlit`）、
  15 组 VRM 表情（a/i/u/e/o、blink、blink_l/r、joy 等）、
  VRoid `J_Bip_*` 骨骼，T-pose，无动画片段。
- 授权：模型内嵌 `licenseName=CC0`、`allowedUserName=Everyone`、
  `commercialUssageName=Allow`。来源是第三方镜像，正式对外商用前仍应向
  原始发布页核对；CC0 不等于可以转售原始模型文件或暗示作者背书。
  本项目仅在知识库内部讲解页面中使用，不单独分发模型文件。

## 本项目所做修改

- 模型整体绕 Y 轴旋转 180°，使其面向书案与相机（原 VRM 0.x 面向 -Z）；
- 保留模型自带的黑长直发型与藏青制服，不做换装；
- 将上臂在父空间中下放（±1.12 rad），形成双臂自然下垂的讲解员站姿；
- 用 VRM 自带的 `blendShapeGroups` 驱动 a/i/u/e/o 口型、眨眼与浅笑，
  不额外叠加几何口型；
- 用 VRoid 骨骼驱动欠身、抬手、摊手、点头、呼吸、环顾与轻微重心起伏；
- 材质关闭 ACES 色调映射（`toneMapped=false`），保持肤色与制服原色；
- 骨骼、网格与材质的来源和修改均在运行时完成，不改写 `.vrm` 文件本身。

## 备选模型

同目录下的 `scribe.glb`（1DesignTool Scribe，低模书吏）与
`forest_monk.glb` 仍作为可替换的备选形象保留，但页面当前不再加载它们。
如切回书吏，需要把 `avatar.js` 中的 `VRM_MODEL` 接入逻辑换回 GLB 适配层，
并在 `server.py` 的 `AVATAR_TYPES` 中保留 `.glb` 映射（现已保留）。
