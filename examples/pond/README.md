# Pond case study — 同一张参考图，三种看法

Reference: `reference.webp` — 1155 × 1536, SHA-256 `67ad55c0bf650d2b218a2dab123431c206a1d96ff73cef30d1584af9767c146b`.

| File | Route | Output SHA-256 | changed_fraction | QA |
|---|---|---|---:|---|
| [`painting-3.4-reference-faithful.png`](painting-3.4-reference-faithful.png) | 3.4 reference-faithful（锁定 underpainting + 方向性数字油画笔触 + 局部色高） | `4a7743583bff0315bb49f013521db5ddb1c688dc134a8a4a7574f05db6abe312` | 0.031764 | TECHNICAL_PASS / USER_REVIEW_PENDING |
| [`painting-3.5-reference-25d.png`](painting-3.5-reference-25d.png) | 3.5 reference-25d（锁定 albedo + height → normals → grazing light → pigment grain） | `24b414ca23d152d2e3e07ef93798c43d950fec173589840dec276421b5f00d8f` | 0.374653 | TECHNICAL_PASS / USER_REVIEW_PENDING |

- 3.4 参数：seed 340507，fidelity 0.86，water_marks 3600，plant_marks 2200，flower_marks 260，clean_overlay False。
- 3.5：本地确定性 2.5D 材质 pass，`token_model_calls=0`。
- 两条路线均 `real_brush=false`：数字模拟，不是物理油画或原生笔刷。
- 3.4 运行时使用的输入是同像素的无损 WebP 转存（`source_sha256 f9be…`），因当时原始上传文件不在本机；3.5 使用的是原始文件 `reference.webp`（`67ad55…`）。两份像素完全相同。
- `height-3.5.png` 是 3.5 路线的高度图。
- 回执：`receipts/3.4-render-receipt.json`、`receipts/3.4-qa.json`、`receipts/3.5-render-receipt.json`、`receipts/3.5-qa.json`。
- 参考图由用户提供，仅用于展示该 skill 的效果。
