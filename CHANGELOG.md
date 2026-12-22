# Changelog

## Repo polish — 2026-12-22

- 新增品牌资产：`assets/logo.svg`、`assets/logo.png`、`assets/banner.png`、`assets/social-preview.png`。
- 新增案例：`examples/pond/`（原图 + 3.4 / 3.5 生成图 + 回执）。
- README 增加 banner、badges、案例展示与 100% 细节图。

## v3.5 — 2026-12-22

- 新增 3.5 `reference-25d` 2.5D 参考材质路线：锁定 albedo → height → normals → subtle grazing light → pigment grain。
- 新增 `references/reference-25d.md`、`scripts/render_25d_oil.py`、`scripts/reference_25d_run.py`。
- `scripts/run.py` 增加 `reference-25d` 转接子命令与 selftest 文件清单。
- 保留 v3.4 快照：`versions/3.4/`。

## v3.4 — 2026-12-22

- 新增 3.4 `reference-faithful` 参考忠实路线：用户参考图作为锁定 underpainting，叠加受控方向性数字油画笔触与局部色高。
- 新增 `references/reference-faithful.md`、`scripts/reference_faithful.py`、`scripts/reference_faithful_run.py`。
- 明确 `real_brush=false` 的诚实边界；水印默认保留（`clean_overlay=False`）。
- 保留 v3.3 快照：`versions/3.3/`。

## v3.3 — 基线

- painting-studio 原主路线：真实笔刷后端 + 分层 SVG + 实时画板 + 七阶段流程 + QA。
- canvas-design：Anthropic canvas-design skill（Apache-2.0）与随附 OFL 字体。
