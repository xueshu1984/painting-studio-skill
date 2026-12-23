
## Maintenance — 2026-12-23

- 修复 3.5 QA 的固定尺寸假设，并让 3.5 selftest 实际执行 QA。
- 新增 `run.py selftest-all`，统一执行核心、3.4、3.5 自测。
- 让 3.4 selftest 复用正式 `cmd_qa()` 发布门槛，避免宽松自测假通过。
- 3.5 渲染器支持可选 JSON 材质参数覆盖，并将实际参数写入 `render-receipt.json`；默认参数保持不变。
- 新增媒介任务路由：线稿、水彩水墨、油画水粉、印花循环、扁平插画、reference-faithful 与 reference-25d 分别加载不同技能契约和 QA。
- 路由器对同时命中多个契约的任务返回 `ambiguous=true`，要求显式选择，防止生产敏感任务被静默误分流。
- QA 渲染回退会发现 Inkscape 或系统 Chromium/Chrome/Edge；缺少可用渲染器时仍明确返回 `NO_RENDER`，不伪造通过。
# Changelog

## Repo polish — 2026-12-22

- 新增品牌资产：`assets/logo.svg`、`assets/logo.png`、`assets/banner.png`、`assets/social-preview.png`。
- 新增案例：`examples/pond/`（原图 + 3.4 / 3.5 生成图 + 回执）。
- README 增加 banner、badges、案例展示与 100% 细节图。

## v3.5 — 2026-12-22

- 新增 3.5 `reference-25d` 2.5D 参考材质路线：锁定 albedo → height → normals → subtle grazing light → pigment grain。
- 新增 `references/reference-25d.md`、`scripts/render_25d_oil.py`、`scripts/reference_25d_run.py`。
- `scripts/run.py` 增加 `reference-25d` 转接子命令；核心 `selftest` 仅检查路线文件清单，完整路线执行请使用 `selftest-all`。
- 保留 v3.4 快照：`versions/3.4/`。

## v3.4 — 2026-12-22

- 新增 3.4 `reference-faithful` 参考忠实路线：用户参考图作为锁定 underpainting，叠加受控方向性数字油画笔触与局部色高。
- 新增 `references/reference-faithful.md`、`scripts/reference_faithful.py`、`scripts/reference_faithful_run.py`。
- 明确 `real_brush=false` 的诚实边界；水印默认保留（`clean_overlay=False`）。
- 保留 v3.3 快照：`versions/3.3/`。

## v3.3 — 基线

- painting-studio 原主路线：真实笔刷后端 + 分层 SVG + 实时画板 + 七阶段流程 + QA。
- canvas-design：Anthropic canvas-design skill（Apache-2.0）与随附 OFL 字体。
