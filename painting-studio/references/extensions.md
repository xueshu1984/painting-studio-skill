# 扩展与底层接口

## 本机已装资源（2026-12-21 盘点）

| 软件 | 自带扩展/资源 | 入口 | 用途 |
|---|---|---|---|
| Krita 5.3.5 | 20 个 Python 插件目录、4 个资源包（约 217 个笔刷、254 个预设） | `share/krita/pykrita`、`share/krita/bundles` | 分层、滤镜、导出、脚本、笔刷预设 |
| GIMP 3.2.6 | 132 个插件目录、56 个笔刷、GEGL 滤镜 | `lib/gimp/3.0/plug-ins`、`lib/gegl-0.4` | 真实笔刷、滤镜、批处理、导出 |
| MyPaint | 196 个 `.myb` 笔刷、7 个笔刷目录 | `mingw64/share/mypaint-data/2.0/brushes` | 原生画布、压力/速度/混色 |

## 已接入绘画流程的底层接口

- **MyPaint**：`mypaint_native.py` 直接调用原生 `MyPaintSurface`、`BrushInfo`、`Brush.stroke_to`；支持逐点压力、采样间隔、笔刷参数和透明图层。
- **GIMP**：`gimp_backend.py` 通过独立实例调用 `Gimp.paintbrush_default`、`Gimp.context_set_brush`、`Gimp.context_set_brush_size`、`Gimp.context_set_opacity`；当前不支持逐点压力。
- **Krita**：`krita_backend.py` 保留私有桌面实验入口；尚未通过真实落笔回执验证，不作为默认主链。

## 扩展安装原则

- 优先使用软件自带扩展和官方资源包；不重复安装已有组件。
- 第三方插件必须来自可信来源、可回滚、不覆盖用户现有资源；安装前记录版本和来源。
- 安装后必须做真实入口验证；只有文件存在不算可用。
- 不修改 `H:\Apps` 下第三方软件；用户级资源放在 `%APPDATA%` 对应目录。
