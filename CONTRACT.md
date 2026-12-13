# Kaleidoscope Protocol — CONTRACT (binding for slice workers)

Research toy / simulation. Symmetry generation: a small wedge of shards is
multiplied by mirrors (dihedral symmetry) into a full pattern. Symmetry as
compression (store the wedge, regenerate the whole) and as error detection
(symmetric copies must agree; disagreement locates corruption, majority vote
repairs it).

## Slice A — core simulation (clone kaleidoscope-protocol-a, branch slice-a-core)
Package `kaleidoscope/` (stdlib only):
- `kaleidoscope/core.py`: seeded wedge generation (shards: position in wedge,
  colour/shape values), mirror expansion to full pattern grid for mirror
  counts (e.g. 4/6/8/12 sectors), deterministic given seed+params.
  Encode: pattern -> wedge-only representation (bytes). Decode: wedge -> full
  pattern, byte-exact round trip. Corruption: flip cells in expanded pattern;
  symmetry check detects (residual count), majority-vote repair across
  symmetric copies restores; count detected/repaired/undetected.
- Policies on identical seeded inputs: `kaleidoscope` (wedge+mirrors+repair),
  `kaleidoscope_no_repair` (ablation: detect only), `direct` (store full
  pattern, checksum detection only, no repair), `direct_gzip` maybe as
  compression baseline using zlib (stdlib) — include if clean.
- Scenarios: `small_input`, `many_mirrors`, `corruption`, `heavy_corruption`,
  `drift` (wedge shards drift slightly; symmetry imperfect).
- Metrics (JSON-serialisable): input_bytes, stored_bytes, compression_ratio,
  pattern_cells, unique_patterns (diversity over seeds), entropy estimate,
  corrupted, detected, repaired, undetected, exact_recovery rate.
- `run_benchmark(seeds, scenarios) -> dict` deterministic; identical seeded
  demand across policies. Conservation/honesty: repaired+undetected accounting
  explicit, never silent.
- Tests in `tests/test_core.py`: round trip exact, mirror symmetry holds,
  corruption detection/repair, determinism, metrics keys.

## Slice B — SPEC/bench/CLI (clone -b, branch slice-b-spec)
- `SPEC.md` RFC-style, explicitly not IETF: wedge/shard model, mirror group,
  encode/decode, symmetry error detection/repair, measurement rules, abuse
  (symmetry spoofing, wedge poisoning), honest limits (symmetric patterns only;
  asymmetric content compresses to nothing / expands; diversity capped by
  wedge entropy — mirrors add no information).
- `bench/bench.py` + committed `bench/results.json` generated ONLY by running
  the real core at integration; bench must refuse (exit 2, clear message) if
  core absent rather than fabricate numbers.
- `bin/kaleidoscope` CLI: `demo|bench|sim`, exit 0/2/1, executable bit set.
- Tests for CLI refusal/arg handling in `tests/test_cli.py` (skip core-dependent).

## Slice C — demo (clone -c, branch slice-c-demo)
- `web/index.html` + `web/kaleidoscope.js` (+css inline ok): canvas
  kaleidoscope turning, wedge shards, mirror count control, corruption +
  repair visualisation, counters in words, labelled in-browser simulation,
  keyboard + prefers-reduced-motion, zero external resources, loading state.
- Root `index.html` redirect to `web/` if needed for Pages.
- No test files required; keep demo self-contained.

## Rules for all
- GeltraxGT only. Identity GeltraxGT <88043201+GeltraxGT@users.noreply.github.com>.
- Push branch via: python3 ~/workspace/ci-healer-tools/api_push.py <clone> <branch> kaleidoscope-protocol
  (plain git push does not work for GeltraxGT). Local main must match remote main
  so replay is main..<branch>.
- Open PR via GT API; merge ONLY after CI green (Python 3.10 + 3.12).
- Owner confirmation (2026-12-13): "I confirm you may go ahead in all ten
  crazy-slate-10 clones despite the execution-risk check: write and run code,
  PRs, merge, benchmarks, deploy Pages"
- No backdating, no credentials in repo, honest losses in README (integration).
