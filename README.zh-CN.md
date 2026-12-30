<div align="center">

<img src="assets/banner.zh-CN.svg" width="100%" alt="banddoctor · 光谱很宽，缺口也可能很深。">

[English](README.md) · **简体中文** · [CI](https://github.com/llwwx/banddoctor/actions/workflows/ci.yml) · [许可](LICENSE)

**重采样前检查波长单位和光谱缺口，查看屏蔽源波段会让哪些传感器波段失去覆盖。**

</div>

**1 分钟上手 · 屏蔽 10 个波段会影响 Sentinel-2A 的覆盖率吗？** 在项目根目录用 Python 3.10+ 对比原有掩码与额外屏蔽后的结果。

```bash
python -m pip install .
banddoctor audit examples/healthy/full_range_nm.hdr --bad-bands 1-10 --show-impact
```

```text
mask impact: 10 newly masked, 2 targets changed
  B1: PASS 100.00% -> FAIL 0.00%
  B2: PASS 100.00% -> FAIL 46.00%
```

屏蔽后审计失败，命令按约定返回 `1`。索引从 1 开始，前后均保留文件中的原始 BBL。只有启用 `--show-impact` 时，`--json` 才增加 `mask_impact`。元数据无法用于计算时标记 `comparable: false`。仅列出判定变化或覆盖率变化超过 `1e-12` 的目标波段。工具只读取元数据，不改动影像像元。离线打开[演示页](space/index.html)，选择 **Healthy**，输入 `1-10`，勾选 **Compare with original mask** 即可复现。

[下载演示视频 · 33.2 秒 · 1080p · 4.7 MB](https://github.com/llwwx/banddoctor/releases/download/showcase-20261230/banddoctor-demo.mp4) · [双语字幕](https://github.com/llwwx/banddoctor/releases/download/showcase-20261230/banddoctor-demo.vtt) · [实测导出 `banddoctor_report.json`](https://github.com/llwwx/banddoctor/releases/download/showcase-20261230/banddoctor_report.json) · [发布页](https://github.com/llwwx/banddoctor/releases/tag/showcase-20261230)

<a href="https://github.com/llwwx/banddoctor/releases/tag/showcase-20261230"><img src="assets/preview.webp" alt="额外屏蔽十个波段，哪些目标波段会受影响？" width="100%"></a>

解压仓库后，双击 [assets/watch.html](assets/watch.html) 可按章节播放，也可选取已下载的 MP4 离线观看。

<div align="center">

[为什么需要 banddoctor？](#为什么需要-banddoctor) · [快速上手](#快速上手) · [解读结果](#解读结果) · [输入、输出与退出码](#输入输出与退出码) · [发布前验证](#发布前验证)

</div>

## 为什么需要 banddoctor？

头文件可能把微米数值标成纳米，坏波段掩码也可能短于波长列表。即使两者都正确，删去的吸收区间仍会留下覆盖缺口。[实验报告](docs/experiment_report.md) · [离线演示](space/index.html)

<p align="center">
  <img src="assets/concept.zh-CN.svg" width="960" alt="波长范围足够宽，仍可能漏掉整个 B10">
</p>

## 快速上手

```bash
git clone https://github.com/llwwx/banddoctor.git
cd banddoctor
python -m pip install .
```
```bash
banddoctor audit examples/healthy/full_range_nm.hdr --sensor sentinel2a
banddoctor audit examples/broken/water_gap_edge_truncation.hdr --sensor sentinel2a
```

```text
summary: 13 PASS, 0 WARN, 0 FAIL -> PASS
summary: 10 PASS, 1 WARN, 2 FAIL -> FAIL
```

实际运行结果如上。第二个命令故意返回退出码 1，定位覆盖不足的 B1 与 B10。

![SRF coverage diagnostic](assets/figures/fig1_diagnostic_mechanism.png)

<p align="center">
  <img src="assets/demo.zh-CN.svg" width="960" alt="Sentinel-2A · 有效覆盖范围">
</p>

## 解读结果

空窗完整覆盖 B10，短波端截断使 B1 失败，长波端的 B12 保留了部分响应，触发警告。跨传感器汇总之前先逐波段检查。

```python
from banddoctor import audit, load_sensor, load_source

meta, issues = load_source("examples/broken/water_gap_edge_truncation.hdr")
name, bands = load_sensor("sentinel2a")
report = audit(meta, name, bands, parse_issues=issues)
b10 = next(b for b in report.bands if b.name == "B10")
assert b10.coverage == 0 and b10.verdict == "FAIL"
```

安装后可将这条命令加入 CI，检查示例是否通过。

```bash
banddoctor audit examples/healthy/full_range_nm.hdr --sensor sentinel2a --json
```

## 输入、输出与退出码

| 项目 | 约束 |
| --- | --- |
| `wavelength` / `units` | 波段中心波长需递增，明确给出 nm 或 µm 单位。 |
| `fwhm` / `bbl` | 若提供宽度或掩码，长度要与波段数相同。命令行坏波段索引从 1 开始。 |
| `--json` / `--svg` | 打印结构化报告或写出叠加图。SVG 路径须与输入及 SRF 文件区分开。 |

`0` 通过或警告 · `1` 审计失败 · `2` 参数、解析或文件错误。

示例报告中的部分字段

```json
{"sensor": "Sentinel-2A MSI", "units": "nm", "n_bands": 181, "n_valid": 149}
```

## CLI 与 Python 接口

对 ENVI 头文件、CSV 或 JSON 元数据执行针对内置目标传感器（`sentinel2a`、`sentinel2b`、`landsat8`、`landsat9`、`enmap`）的审计：

```bash
banddoctor audit examples/broken/water_gap_edge_truncation.hdr --sensor sentinel2a
```

```text
banddoctor  examples\broken\water_gap_edge_truncation.hdr  ->  Sentinel-2A MSI
source: 181 bands (149 valid), units nm, support from fwhm, 3 interval(s)
support: 445.0-1335.0, 1465.0-1785.0, 1975.0-2255.0 nm
band  center_nm  width_nm  coverage  shift_nm  gaps_nm (lost)    verdict
----  ---------  --------  --------  --------  ----------------  -------
B1        442.7      20.7     38.9%     +6.59  427-445 (61%)     FAIL
B2        492.4      65.1    100.0%     +0.00  443-445 (<1%)     PASS
B3        559.8      35.5    100.0%     +0.00  -                 PASS
B4        664.6      30.6    100.0%     +0.00  -                 PASS
B5        704.1      14.8    100.0%     +0.00  -                 PASS
B6        740.5      14.8    100.0%     +0.00  -                 PASS
B7        782.8      19.7    100.0%     +0.00  -                 PASS
B8        832.8     104.5    100.0%     +0.00  -                 PASS
B8A       864.7      20.7    100.0%     +0.00  -                 PASS
B9        945.1      19.7    100.0%     +0.00  -                 PASS
B10      1373.5      30.6      0.0%         -  1350-1397 (100%)  FAIL
B11      1613.7      89.7    100.0%     +0.00  -                 PASS
B12      2202.4     172.6     80.3%    -17.96  2255-2331 (20%)   WARN
summary: 10 PASS, 1 WARN, 2 FAIL -> FAIL
```

### 常用命令行用法

```bash
# 输出 JSON 报告与单文件 SVG 叠置诊断图
banddoctor audit cube.hdr --sensor sentinel2a --json --svg diagnostic.svg

# 命令行直接传入波长网格与额外坏波段（1-based 区间）
banddoctor audit --wavelengths 0.4:2.5:0.01 --units um --bad-bands 95-108,140-158 --sensor landsat8

# 加载官方实测 SRF 表格（CSV: wavelength_nm, B1, ... 或 JSON）
banddoctor audit cube.hdr --srf official_s2a_srf.csv

# 列出内置目标传感器
banddoctor sensors
```

退出码可直接接入 CI：`0` = 无 `FAIL`，`1` = 存在 `FAIL`，`2` = 参数或解析错误。

### Python 接口

```python
from banddoctor import audit, load_sensor, load_source

meta, parse_issues = load_source("examples/broken/water_gap_edge_truncation.hdr")
sensor_name, bands = load_sensor("sentinel2a")
report = audit(meta, sensor_name, bands, parse_issues=parse_issues)

print(report.verdict, report.mode)
for b in report.bands:
    if b.verdict != "PASS":
        print(b.name, b.coverage, b.shift, b.verdict)
```

## 核心机制：三项正交模块

1. **M1 — 头文件与单位硬约束（`check_header`）：** 拒绝按数值猜测缺失或未知单位（`UNITS_MISSING`、`UNITS_UNKNOWN`），拦截 nm/µm 量级冲突（`UNITS_MAGNITUDE`）、`bands` 与数组长度失步（`LEN_*`）、非有限数（`NONFINITE`）、非正 FWHM（`FWHM_NONPOSITIVE`）、非法 BBL（`BBL_VALUE`）、重复波长（`DUPLICATE_WAVELENGTH`）与双探测器拼接波长倒置（`ORDER_INVERSION`）。阻断级错误在数值积分前立即中止审计并报告根因。
2. **M2 — 成对缺口感知有效支撑（`build_support`）：** 由有效波段半高宽区间（声明 FWHM 时取 FWHM，否则取稳健局部采样步长中位数）构造有效谱段，仅当两有效波段 $A < C$ 满足 $C_{\text{lo}} - A_{\text{hi}} \le \text{tol} \cdot \min(w_A, w_C)$（`tol = 0.5`）时桥接其间隙。既避免窄 FWHM 正常谱段产生虚警，又绝不跨水汽窗口或删段缺口桥接，且严格保持子集单调性。
3. **M3 — 解析 SRF 叠置与分级判定（`measure`、`decide`）：** 利用相对首采样点的缓存前缀矩闭式求解覆盖率与等效中心偏移。覆盖率单向把控 `PASS` 准入门槛（$\ge 98\%$）；未达标时，由低覆盖率（$< 60\%$）或过大相对中心偏移（$|\text{shift}| / \text{width} > 20\%$）将 `WARN` 升级为 `FAIL`。

## 实验验证结果

![全因子与替换消融结果](assets/figures/fig2_ablation_factorial.png)

| 配置 | 波段召回率 % | 波段虚警率 % | 留出 FAIL 精确率 % | 留出 FAIL F1 % | 头文件检出 % | 根因诊断 % | 静默失真波段 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline | 33.2 ± 2.5 | 0.4 ± 0.0 | 89.9 ± 2.4 | 46.2 ± 3.7 | 44.7 ± 5.5 | 0.0 ± 0.0 | 460.4 |
| +M1 | 33.2 ± 2.5 | 0.4 ± 0.0 | 89.9 ± 2.4 | 46.2 ± 3.7 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 |
| +M2 | 100.0 ± 0.0 | 1.4 ± 0.2 | 94.2 ± 1.0 | 94.6 ± 0.6 | 47.7 ± 5.2 | 0.0 ± 0.0 | 452.6 |
| **Full (M1+M2+M3)** | **100.0 ± 0.0** | **1.4 ± 0.2** | **93.7 ± 1.0** | **95.1 ± 0.7** | **100.0 ± 0.0** | **100.0 ± 0.0** | **0.0** |
| M2 → 跨缺口桥接 | 33.2 ± 2.5 | 0.4 ± 0.0 | 89.5 ± 2.4 | 46.1 ± 3.7 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 |
| M2 → 无缺口容差 | 100.0 ± 0.0 | 19.5 ± 0.2 | 93.6 ± 1.1 | 95.1 ± 0.7 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 |
| M3 → v1 OR 规则 | 100.0 ± 0.0 | 1.5 ± 0.2 | 88.7 ± 0.8 | 93.8 ± 0.6 | 100.0 ± 0.0 | 100.0 ± 0.0 | 0.0 |

![重构提速、精度、体积与单调性证明](assets/figures/fig4_refactor_proof.png)

完整实验设置、分故障切片热力图及单调性反例证明见 [docs/experiment_report.md](docs/experiment_report.md)。

## 静态网页端（`space/`）

`space/` 为零构建、纯前端离线网页应用（数据全程本地解析，不上传任何文件）：

```bash
python -m http.server 8000 -d space
```

亦可直接双击打开 `space/index.html`，实时体验 11 个内置样例、拖入本地 `.hdr` / `.csv` / `.json` 文件、上传自定义 SRF 表格，并一键导出 SVG 诊断图与 JSON 报告。

## 复现实验、图表与测试

```bash
pytest                                   # 单元、CLI、Hypothesis 属性、新旧等价、Python-JS 等价与仓库规则测试
ruff check .                             # 代码规范检查
python benchmarks/run_ablation.py        # 5 种子全因子与替换消融（88,440 波段行）
python benchmarks/run_perf.py            # 相对冻结基线的速度、内存与精确有理数积分误差基准
python scripts/sync_space.py             # 同步 sensors.json 与 examples 至 space/data.js
python scripts/make_figures.py           # 导出 800 dpi PNG 与矢量 EPS 至 assets/figures/
```

## 边界与排查

审计依据元数据支持的 SRF 覆盖，不是地物反射率或传感器定标验证；合成实验结果仅适用于报告记录的扰动与种子。单位缺失时须核实并显式声明；阈值必须满足 0 ≤ fail ≤ pass ≤ 1，SVG 写入失败返回 2。

## 贡献

反馈问题时附最小头文件或 SRF。安装开发依赖 `python -m pip install ".[dev]"`，执行上节测试；核心修改同步 Python 与 JS 等价测试。

[提交问题](https://github.com/llwwx/banddoctor/issues) · [MIT 许可证](LICENSE)

## 发布前验证

<img src="assets/badges.zh-CN.svg" alt="banddoctor 0.2.0 · Python · 标准库 · Ruff">

在独立环境中，从干净的仓库根目录运行。完整平台组合见 [CI 配置](.github/workflows/ci.yml)。

浏览器逻辑一致性测试还需要 Node.js。

```bash
python -m pip install ".[dev]" build "ruff==0.17.8"
ruff check .
ruff format --check .
python -m pytest -v
python -m build
python tools/check_release.py dist
```

## 开源许可

[MIT](LICENSE)
