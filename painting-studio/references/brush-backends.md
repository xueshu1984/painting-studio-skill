# 本地真实画笔

| 软件 | 作画入口 | 力度与限制 |
|---|---|---|
| MyPaint | `mypaint_native.py` 由 MyPaint 自带的 Python 执行。用 `.myb` 预设、原生分块画布和笔刷引擎。 | 支持每点压力和采样间隔。混色发生在当前真实画布图层内。新笔刷先出小样。 |
| GIMP | `gimp_backend.py` 启动独立 GIMP 3 实例、临时配置，通过 Python 批处理调用真实笔刷并写完成回执。 | 已通过 40 个独立笔位。`paintbrush_default` 接收坐标对，当前不支持逐点压力。 |
| Krita | `krita_backend.py` 尝试在私有 Windows 桌面启动 `kritarunner` 并发送 Qt tablet 事件。 | 本轮两次没有生成回执，保持实验状态，不能算真实落笔已打通。 |

## 按图层作画

先用 `run.py init` 建作品并分析参考图，再用 `run.py board --workdir <目录>` 开画板。作画单至少三层。第 3 到 7 阶段依次为起草、铺大关系、铺色、笔触塑造、细节与验收。可以用下列结构表达起笔、行笔、收笔和不同速度。坐标以画布像素为单位。第三列是压力 `0–1`，第四列是距前一点的秒数，省略时采用 `0.012` 秒。

```json
{
  "backend": "mypaint",
  "background": "#FBF8F1",
  "layers": [
    {"name": "远山", "stage": 3, "strokes": [{"brush": "classic/brush", "size": 36, "color": "#59748D", "pts": [[12, 45, 0.35], [140, 62, 0.85, 0.03], [220, 70, 0.20]]}]},
    {"name": "海面", "stage": 5, "strokes": [{"brush": "classic/brush", "size": 24, "color": "#7DA8AC", "pts": [[12, 102], [218, 98]], "pressure": [0.85, 0.65]}]},
    {"name": "高光", "stage": 7, "strokes": [{"brush": "pencil", "size": 6, "color": "#F8E6C4", "pts": [[72, 106], [105, 108]], "pressure": [0.75, 0.20]}]}
  ]
}
```

```powershell
python scripts\run.py paint job.json --workdir <目录> --through 2
python scripts\run.py feedback --workdir <目录>
python scripts\run.py paint job.json --workdir <目录>
python scripts\run.py qa --workdir <目录>
```

`--through` 只画到指定层。下一次按当前作画单重画所选图层。`paint-runs/<运行编号>/` 包含透明层 PNG 和画板快照。完整执行写出 `artwork.svg`、`strokes.json` 和 `brush-preview.png`。SVG 保留画布层及颜色/透明度路径，单笔数据保存在 JSON。定稿前用浏览器渲染比对整图和局部。复杂纹理还要检查实际路径体量和放大质量。

单层诊断用 `python scripts\brush_backends.py --paint job.json`。这个入口的作画单用 `width`、`height`、`out`、`strokes`，`background: null` 代表透明。`--list` 输出本机笔刷名称建议，错误的笔刷名应在执行时反馈。

## 力度标定

`python scripts\force_calibration.py --out-dir <目录>` 一次执行 6 支笔、各 5 档压力。每笔清空画布，量 `alpha ≥ 8/255` 的笔迹中段宽度、覆盖率及平均不透明度。触边和空笔单列，保留每格 PNG 便于定点复核。

本机 `size=40` 实测中位宽度如下，单位为像素。

| 笔刷 | 0.15 | 0.35 | 0.55 | 0.75 | 0.95 |
|---|---:|---:|---:|---:|---:|
| charcoal | 75.5 | 71 | 77 | 56 | 48.5 |
| pencil | 6.5 | 25.5 | 35 | 38 | 41 |
| 2B_pencil | 15.5 | 29 | 40 | 50 | 56 |
| ink_blot | 20 | 37 | 35 | 46 | 54.5 |
| marker_fat | 12 | 12 | 12 | 12 | 12 |
| marker_small | 14 | 14 | 14 | 14 | 14 |

单调变化取决于笔刷的压力映射，炭笔轻压下的淡晕和笔芯是不同视觉特征。上色前用当前尺寸、背景和笔刷实际试画。调整速度时还应对照同一条路径的原尺寸笔锋。

## 公平测速

使用 `python scripts\bench_brushes.py --out-dir <目录> --n 40`。按墙钟时间、后端回执和独立着墨笔位判断成功。比较重复输出时读解码像素。2026-12-21 本机实测如下。

| 后端 | 40 笔墙钟 | 笔/秒 | 独立笔位 | 像素复现 |
|---|---:|---:|---:|---|
| MyPaint 原生画布 | 0.423 秒 | 94.64 | 40/40，越界 0 | 通过，pixel diff 0 |
| GIMP 独立实例 | 18.876 秒 | 2.12 | 40/40，越界 0 | 通过，pixel diff 0 |

墙钟包含进程启动和 PNG 导出。它衡量本地执行成本，不等于模型 token 用量。
