# 本地工具手册（本机实测路径与用法）

只写这台机器上**确认存在**的工具与命令。路径全部实测过；没装的明确标注「未装」。

## 一、绘画软件

| 工具 | 版本 | 路径 | 能做什么 | 不能做什么 |
|---|---|---|---|---|
| Krita | 5.3.5 | `H:\Apps\Krita\bin\krita.exe` | 分层 `.ora` 原稿、真实笔刷试笔、4 个自带笔刷包 | 不产出 SVG |
| MyPaint | — | `H:\Apps\MyPaint\mypaint.exe` 与发行版 Python | 196 个 `.myb` 笔刷、原生画布、逐点压力和采样间隔 | 软件本身不产出 SVG，由本技能转换分层画布 |
| GIMP | 3.2.6 | `H:\Apps\GIMP3\bin\gimp-console-3.2.exe`（批处理）<br>`H:\Apps\GIMP3\bin\gimp-3.2.exe`（GUI） | 独立实例真实笔刷批处理、XCF 分层、索引色量化、通道分离 | 当前后端不支持逐点压力 |
| ImageMagick | 7.1.2-38 | `H:\Apps\ImageMagick\magick.exe` | 拼版、对比图、差异图、量化、色彩统计 | 不画 |
| Blender | 5.2 | `H:\Apps\Blender5.2\blender.exe` | 高度图打光实验、3D 参考 | 不做 2D 笔触 |
| BeeRef | 0.3.3 | `H:\Apps\BeeRef\BeeRef-0.3.3.exe` | 参考图板（并排摆参考） | 不画 |
| OpenPencil | — | `H:\Apps\OpenPencil\OpenPencil.exe` | 矢量/原型（有 cli、mcp） | 非绘画主力 |

**关键认知**：真实软件负责落笔和分层画布，`paint_pipeline.py` 将已验收的分层像素转成纯 SVG。`brush_engine.py` 只用于矢量辅助和旧作品回放。

## 二、MyPaint 笔刷参数（可直接读）

```
H:\Apps\MyPaint\mingw64\share\mypaint-data\2.0\brushes\     ← 196 个 .myb（JSON 格式）
```

`.myb` 是纯 JSON，实际字段在 `settings.<名字>.base_value` 下（实测结构）：

| 字段（`settings.*` 的 base_value） | 含义 | 对引擎的意义 |
|---|---|---|
| `radius_logarithmic` | 笔半径（对数） | → `taper(width)` |
| `opaque` | 不透明度基数 | → `opacity` |
| `hardness` | 边缘硬度 | → 边缘是否要 `feGaussianBlur` |
| `smudge` | 涂抹强度 | → 湿边/厚涂混合 |
| `dabs_per_actual_radius` | 每半径点数 | → 笔触采样密度 |
| `speed1_slowness` | 速度影响 | → 抖动幅度 |

读法：
```powershell
python scripts\local_tools.py brushes     # 统计 196 个笔刷 + 抽样参数
Get-Content "H:\Apps\MyPaint\mingw64\share\mypaint-data\2.0\brushes\classic\charcoal.myb" -Raw | ConvertFrom-Json
```

## 三、Krita 笔刷包

```
H:\Apps\Krita\share\krita\bundles\  （或安装目录下 .bundle）
```

已确认 4 个：`Krita_3_Default_Resources.bundle`、`Krita_4_Default_Resources.bundle`、
`Krita_Artists_SeExpr_examples.bundle`、`RGBA_brushes.bundle`。
`.bundle` 是 zip，可用 `Expand-Archive` 解开看 `paintoppresets/*.kpp`。

## 四、Chrome（权威渲染器）

```
C:\Program Files\Google\Chrome\Application\chrome.exe
```

为什么是权威：SVG 滤镜（`feSpecularLighting`/`feDisplacementMap`）在不同渲染器差异很大，
Chrome 是用户实际看到的那个。CairoSVG 与本机 `svglib` 只作兜底。

渲染命令（走 vector-draw）：
```powershell
python <SKILLS_DIR>ector-draw\scripts\render.py a.svg --out a.png
```

## 五、ffmpeg（回放视频）

```
C:\ffmpeg\bin\ffmpeg.exe
```

把逐笔回放导出成 MP4（可选）：
```powershell
# 先用画板导出帧序列，再编码
ffmpeg -framerate 24 -i frame_%05d.png -c:v libx264 -pix_fmt yuv420p replay.mp4
```

## 六、Python 环境（实测可用）

| 包 | 版本 | 用途 |
|---|---|---|
| Pillow | 12.2.0 | 图像读写、量化、色板 |
| NumPy | 2.3.5 | 全部数值计算 |
| SciPy | 1.17.1 | 滤波、距离变换 |
| OpenCV | 4.10.0 | Canny、Sobel、方向直方图 |
| Playwright | 1.61.0 | 真浏览器 E2E（用本机 Chrome，不下载 Chromium） |
| lxml | 6.1.1 | SVG 解析（备用） |
| shapely | 2.2.0 | 几何运算（备用） |
| matplotlib | 3.11.0 | 数据可视化（备用） |
| fontTools | 4.63.0 | 字体度量（备用） |
| CairoSVG | 2.9.0 | SVG 渲染兜底（import 名不可用，走 CLI） |

**不装新包**。以上都已在 `C:\Program Files\Python311` 下可用。

## 七、复用 vector-draw（不重造）

| 脚本 | 用途 | 调用方式 |
|---|---|---|
| `vector-draw/scripts/render.py` | SVG → PNG（Chrome） | `python render.py a.svg --out a.png` |
| `vector-draw/scripts/svg_qa.py` | 结构合规（viewBox/假矢量/越界/对比度） | `python svg_qa.py a.svg --type trace --json` |
| `vector-draw/scripts/sidebyside.py` | 并排对比图 | `python sidebyside.py a.png b.svg --out cmp.png` |
| `vector-draw/scripts/preview.py` | 离线审阅页 | `python preview.py --item "作品:art.svg"` |

**为什么 `--type trace`**：绘画不是 UI。WCAG 对比度、锚点预算对画不适用
（天空与雾同色是审美，不是缺陷）。`trace` 类型会跳过这两项。

## 八、项目结构约定

作品放 `<PROJECTS>\<英文小写-中划线>\`：

```
my-art/
├── artwork.svg            最终成品（纯矢量，分层，带时间戳）
├── artwork.json           画布元数据
├── strokes.json           全量笔触（画板回放数据源）
├── state.json             当前阶段/闸门/状态（画板数据源）
├── feedback.json          Ryan 的批注
├── reference.jpg          参考图（可选；自设蓝本可无）
├── reference-analysis.json / .md / -annotated.png
├── palette.json / anchors.json
├── style-card.md          风格卡（随作品走一份）
└── qa/
    ├── report.json / report.html
    ├── render.png
    └── e2e-*.png + e2e-report.json
```

## 九、命令速查

```powershell
$S = "<SKILL_DIR>\scripts"

python $S\run.py selftest                          # 技能自检
python $S\run.py doctor [--json]                   # 本地软件体检（版本/路径/笔刷数）
python $S\run.py init my-art --title "作品名" --size 1200x820 --media gouache --ref 参考图.jpg
python $S\run.py init my-art --title "作品名" --size 1200x820 --media oil --assume "主体=…；光=…"
python $S\run.py analyze 参考图.jpg --workdir <PROJECTS>\my-art
python $S\run.py board --workdir <PROJECTS>\my-art          # 开画板（自动开 Chrome）
python $S\run.py gate --workdir <PROJECTS>\my-art --approve 1 --note "构图确认"   # 记录闸门
python $S\run.py feedback --workdir <PROJECTS>\my-art       # 读批注
python $S\run.py qa --workdir <PROJECTS>\my-art             # 验收
python $S\run.py style --workdir <PROJECTS>\my-art --update # 风格卡
python $S\run.py status --workdir <PROJECTS>\my-art         # 一句话进度
python $S\run.py demo --workdir $env:TEMP\painting-demo      # 端到端试点
python $S\e2e_board.py --workdir <PROJECTS>\my-art          # 画板 E2E

# 本地软件的真实调用（local_tools.py）
python $S\local_tools.py sheet --out refs\board.jpg a.jpg b.jpg c.jpg   # ImageMagick 参考拼版
python $S\local_tools.py diff a.png b.png --out qa\diff.png             # ImageMagick RMSE 差异图
python $S\local_tools.py ora <PROJECTS>\x\final.ora                    # .ora 分层原稿层列表
python $S\local_tools.py brushes                                       # MyPaint 196 笔刷统计+抽样参数
```
