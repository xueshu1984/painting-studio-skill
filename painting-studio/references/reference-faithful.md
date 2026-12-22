# 3.4 参考忠实绘画（reference-faithful）

> 适用：用户明确要求「严格忠实参考图 / 锁定构图 / 只加笔触」，或此前的程序化重绘已经偏离用户参考图。
> 用户已授权：这条路线可以把**用户提供的参考图**当作锁定 underpainting。旧规则「参考像素不能进入渲染底稿」在 3.4 路线不再适用（只限本路线）。

## 一句话

参考图的像素、对象位置和数量原样保留，只在已有结构上叠加**受控方向性数字油画笔触**与**局部模拟色高**；输出 PNG + 高度图，**不宣称真实笔刷或物理油画**。

## 必须保持（锁死）

- 画布尺寸与比例（示例：1155×1536）
- 顶部窄条密集睡莲
- 上方中央偏右群落
- 右中浅色反光群
- 中央大面积蓝灰紫开放水面
- 下半部三朵粉橙花
- 原有荷叶数量、位置和负空间

## 只允许 / 禁止

| 只允许 | 禁止 |
|---|---|
| 方向性数字油画笔触 | 规则横向睡莲带 |
| 局部模拟色高（height） | 均匀圆形荷叶 |
| 在已有颜色域内取色（水/绿/暖色分别采样） | 随机新增花朵 |
| 保留原图水印（默认 `clean_overlay=False`） | 重新设计构图 / 程序化重画 |
| 经单独确认的覆盖层后处理 | 未确认的水印修补 |

- 默认**保留原图右下角水印**，不做未经确认的水印修补。
- `real_brush=false` 必须如实写进回执；不能宣称「真实物理油画」或「原生笔刷」。
- 颜色、笔触和高度共享同一局部足迹；fidelity 控制强度，避免把已正确的原图改坏。

## 命令

```powershell
$S = "<SKILL_DIR>\scripts"

# 1) 分析上下文（1 次 admission；只产精简执行包，不读旧 3.1–3.3 规则）
python $S\reference_faithful_run.py context <PROJECTS>\my-pond\context --source "H:\path\参考图.webp"

# 2) baseline（1 次；默认 seed=340507, fidelity=0.86, water=3600, plant=2200, flower=260）
python $S\reference_faithful_run.py paint "H:\path\参考图.webp" <PROJECTS>\my-pond\out 340507 0.86

# 3) 技术 QA
python $S\reference_faithful_run.py qa <PROJECTS>\my-pond\out --expect 1155x1536

# 4) 技能自测（小图，不占任务预算）
python $S\reference_faithful_run.py selftest
```

`paint` 可调：`--water 3600 --plant 2200 --flower 260`，`--clean-overlay` 默认关（水印保留）。
`context` 可加 `--final <已有 final 目录>` 把已有回执摘要带入执行包（只读）。

## 产物

`painting.png`、`source-reference.png`、`reference-underpainting.png`、`height.png`、`paint-delta.png`、`render-receipt.json`、`qa.json`
（另有 `removed-overlay-mask.png`、`preview.png`）。

- `source-reference.png` = 参考原图解码像素（1155×1536）
- `reference-underpainting.png` = 锁定底稿，必须与 `source-reference.png` **逐像素相等**
- `height.png` = 16-bit 高度图
- `paint-delta.png` = |painting − underpainting| 的放大可视化

## 验收门（技术）

`qa` 脚本的硬断言（与 Create Studio 3.4 的 `qa.py` 同口径）：

- 尺寸 == 参考尺寸（示例 1155×1536），`base == src == painting` 形状一致
- `source-reference == reference-underpainting`（底稿逐像素相等）
- `sha(painting.png) == receipt.output_sha256`；`sha(height.png) == receipt.height_sha256`
- 全局 `changed_fraction < 0.12`，`mean_abs_rgb < 8.0`
- 四区 `mean_abs_rgb < 10.0`：`top` / `right_middle` / `open_water` / `foreground`
- `real_brush=false`，`reference_pixels_used_as_underpainting=true`，`removed_overlay_pixels=0`

**技术通过 ≠ 用户审美批准**：`artistic_status` 固定 `USER_REVIEW_PENDING`，必须让用户看完整预览 + 四区 100% 裁片。

四区裁片（以 1155×1536 为例）：
`top (0,0,1155,230)`、`right_middle (500,300,1155,850)`、`open_water (100,430,820,1030)`、`foreground (0,1000,1155,1536)`。

## 预算（3.4 专用）

- 最多 1 次分析 admission + 1 次 baseline
- 0 次盲目 A/B、0 次无证据重试
- QA 失败：只修一个有明确证据的问题，最多 1 次
- 宿主无回执时 `actual_token_usage = unknown`；字节数/调用上限只能当代理，不能报成实测 Token

## 已知限制（如实说）

- 这是**数字模拟笔触 + 数值高度**，不是物理颜料、不是流体模拟、不是原生笔刷。
- 参考图像素作为底稿（用户授权）；不要与「真实笔刷 + 矢量 SVG」主路线混用同一套验收口径。
- 参考图的原水印/社交覆盖层默认保留；不清除就不许声称已清理。
- 参考原件若缺失，可用同内容的解码 PNG 无损转 WebP 作为执行输入；要在报告里写明实际 `source_sha256` 与原始上传哈希的差异（不能伪造）。
