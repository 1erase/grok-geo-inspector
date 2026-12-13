# Grok Geo Inspector
A zero-dependency Python CLI combining **deterministic spatial geometry QA** with **xAI Grok (`grok-3` / `grok-4`) reasoning** to audit, diagnose, and query GeoJSON 3D building footprint datasets (such as outputs from Gaofen-7 stereo DSM extraction or CAD massing pipelines).
## Why Hybrid QA + Grok?
Pure LLMs hallucinate coordinates and areas; pure geometric scripts cannot synthesize root-cause diagnostics or engineering recommendations. `grok-geo-inspector` bridges both:
```
GeoJSON / 3D Building Footprints
  -> Deterministic Geometry Engine (Python stdlib, zero external deps)
       * Auto WGS84 vs. projected meter CRS detection
       * Exact Shoelace area, perimeter & isoperimetric compactness
       * Unclosed rings, tiny canopy noise, height-vs-floors conflicts
  -> Compact Spatial Audit Digest (JSON)
  -> xAI Grok API (https://api.x.ai/v1/chat/completions)
       * Root-cause QA diagnosis & prioritized remediation plan
       * Natural-language spatial Q&A grounded in verified metrics
```
## Ecosystem Fit
Built as the AI QA layer alongside:
- [`gf7-white-model`](https://github.com/1erase/gf7-white-model): GF-7 stereo DSM/DTM LOD1 building extraction
- [`cad-rapid-modeling`](https://github.com/1erase/cad-rapid-modeling): Parametric 3D CAD massing & watertight mesh QA
- [`geo3d-quick-viewer`](https://github.com/1erase/geo3d-quick-viewer): Browser-based 3D & GeoJSON visual inspection ([Live Demo](https://1erase.github.io/geo3d-quick-viewer/))
## Installation
Requires Python 3.10+ (zero third-party runtime dependencies):
```bash
git clone https://github.com/1erase/grok-geo-inspector.git
cd grok-geo-inspector
pip install -e .
```
## Usage
### 1. Configure your xAI API Key
Create an API key at [xAI Console](https://console.x.ai) and export it as an environment variable (never commit keys into Git):
```bash
# Linux / macOS
export XAI_API_KEY="xai-your-key-here"
# Windows PowerShell
$env:XAI_API_KEY="xai-your-key-here"
```
### 2. Audit a GeoJSON Dataset with Grok
```bash
# Full hybrid audit (deterministic geometry QA + xAI Grok diagnosis)
grok-geo audit examples/gf7_sample_tile.geojson --model grok-3-mini
# Structured JSON report for CI / pipeline automation
grok-geo audit examples/gf7_sample_tile.geojson --json -o qa_report.json
# Deterministic offline QA only (works without XAI_API_KEY)
grok-geo audit examples/gf7_sample_tile.geojson --offline
```
### 3. Natural-Language Spatial Q&A
```bash
grok-geo ask examples/gf7_sample_tile.geojson "Which features look like tree canopy false positives and what min-area threshold should I use?"
```
## Running Unit Tests
```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```
---
## 中文说明
零第三方依赖的Python命令行工具，将**确定性GeoJSON空间几何质检**与**xAI Grok API推理**结合，专门用于高分七号（GF-7）建筑白模提取结果和三维建筑轮廓数据集的自动化审查与自然语言问答。
- **本地确定性预检**：自动区分WGS84经纬度与米制投影坐标，计算面积、周长与形状紧凑度，自动抓出未闭合多边形、疑似树冠碎斑（`<25m²`）、楼高与层数矛盾及高度缺失。
- **对接xAI Grok推理**：通过`XAI_API_KEY`直连`https://api.x.ai/v1/chat/completions`（支持`grok-3-mini`/`grok-3`/`grok-4`），基于准确的空间摘要输出根因分析、优先级修复方案或回答自然语言空间问题；也支持`--offline`纯离线质检模式。
## License
Released under the [MIT License](LICENSE).
