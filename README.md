# Grok Geo Inspector
A zero-dependency Python CLI combining **deterministic spatial geometry QA** with **xAI Grok (`grok-3` / `grok-4`) reasoning** to audit, diagnose, and query GeoJSON 3D building footprint datasets (such as outputs from satellite stereo DSM extraction or parametric CAD massing pipelines).
## Try a building audit without an API key

[Inspect the synthetic demo in 3D](https://1erase.github.io/geo3d-quick-viewer/). The orange building in Block A has 42 m of height but only three declared floors. That implies 14 m per floor. Check the input attributes before changing the model.

After installation, run the independent four-building calibration case from the repository root.

~~~sh
grok-geo audit examples/synthetic-dsm.geojson --offline --json
grok-geo ask examples/synthetic-dsm.geojson "Check B0001" --feature-id B0001 --preview
~~~

The fixture comes from the synthetic DSM/DTM benchmark in [gf7-white-model](https://github.com/1erase/gf7-white-model) with the optional 36.5 m building. Expected results are four footprints, 1,416 m² total area, 23.36 m mean height and zero warnings. The viewer includes this fixture under **DSM benchmark**.

### Height and privacy

- Positive relative heights take precedence in this order: `height_m`, `building_height`, `height`, `HEIGHT`, `Height`, `h`. Absolute elevation is excluded. Estimated floors are labeled and never used as independent evidence of a height conflict.
- Offline reports include properties and the input filename. Review them before sharing. Online requests omit the filename and raw GeoJSON `properties`, sending only whitelisted computed metrics, diagnostics, feature IDs, and any question to xAI. Pass `--anonymize` to pseudonymize feature IDs (`ANON_0001`...), and use `--preview` (digest JSON) or `--dry-run` (redacted HTTP request envelope) to inspect outbound payloads locally without network calls.
- The default digest includes up to 40 feature records and 80 issues. Use `--feature-id` to scope to one unique ID before truncation (natural-language `ask` queries also auto-prioritize mentioned dataset IDs beyond the first 40 features). Counts still cover the full dataset.
- The demo uses local rules. API tests simulate responses. A live request requires separate credentials and may incur charges.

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
- [`gf7-white-model`](https://github.com/1erase/gf7-white-model): Satellite stereo DSM/DTM LOD1 3D building extraction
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
## License
Released under the [MIT License](LICENSE).
