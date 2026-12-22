# 3.5 2.5D 参考材质路线（reference-25d / paint-25d）

> 适用：参考图构图已对，只想给画面加一层克制的「材质起伏」，不改任何对象布局。
> 输入 = 参考图（**锁定 albedo**）。纯本地确定性渲染，**0 次图像模型调用**。

## 一句话

参考图像素是唯一底稿；只跑一次本地 2.5D 材质 pass：`height → normals → subtle grazing light → pigment grain`。`real_brush=false`，不是物理油画，也不是原生笔刷。

## 锁死（一个都不能动）

- 原图尺寸、裁切、比例、负空间、色域
- 睡莲、荷叶、花朵、倒影、文字、水印的数量与位置
- 不新增、不删除、不重画、不设计新构图

## 材质模型（只此四步，只跑一次）

1. `height`：多尺度亮度起伏 + 原微纹理（+ 极小噪声）
2. `normal`：由 height 求导
3. `grazing light`：很轻的方向光（-0.35, -0.55, 0.76）
4. `pigment grain`：多尺度、色相中性的细颗粒

最后与源图保守混合（26% 材质 + 74% 原图），保证 fidelity。

## 命令

```powershell
$S = "<SKILL_DIR>\scripts"

python $S\reference_25d_run.py paint "参考图.webp" <PROJECTS>\my-pond\out
python $S\reference_25d_run.py qa <PROJECTS>\my-pond\out
python $S\reference_25d_run.py selftest
```

底层就是 `scripts\render_25d_oil.py`：它按 CWD 读 `examples\reference.webp`、写 `painting.png` / `height.png` / `render-receipt.json`。`reference_25d_run.py paint` 会替你建好 `OUT\examples\reference.webp` 并运行。

## 产物

`painting.png`、`height.png`（8-bit L）、`render-receipt.json`、`qa.json`

## 验收（技术）

- 尺寸 == 参考尺寸（示例 1155×1536）
- `receipt.source_sha256 == sha(参考图)`；`receipt.output_sha256 == sha(painting.png)`
- 统计门：`mean_abs_rgb ≤ 3.0`，`p95 ≤ 8.0`，`max ≤ 20`，`corr ≥ 0.995`，`lowpass_corr ≥ 0.999`
- `changed_fraction_over_2_levels` 在 0.05–0.60（示例 ≈0.3747）
- `real_brush=false`，`token_model_calls=0`
- 目视：参考一眼可辨；100% 有细微起伏、无 glossy CGI 伪影；水印保留
- **技术通过 ≠ 用户审美批准** → `artistic_status: USER_REVIEW_PENDING`

若视觉验收失败：**只允许调材质强度一次**（改 0.74/0.26 的混合比例或 relief 强度），不得改变对象布局。

## 预算

一次分析 + 一次本地渲染 + 一次 QA；不调用图像模型、不盲目重试；本地渲染不消耗模型 token。宿主无回执时 `actual_token_usage = unknown`。
