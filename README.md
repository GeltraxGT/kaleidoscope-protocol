# Kaleidoscope Protocol

**Store the wedge. Mirror the rest.**

Symmetry generation as a protocol shape: a small wedge of shards is multiplied
by mirrors (dihedral symmetry) into a full pattern. That symmetry is
compression — store only the wedge, regenerate the whole — and it is also
error detection: every symmetric copy must agree, so a copy that disagrees
stands out, and a majority vote across copies repairs it.

Research toy / simulation. Python standard library only. See
[SPEC.md](SPEC.md) for the full model, measurement rules, abuse cases and
honest limits.

**Live demo:** https://geltraxgt.github.io/kaleidoscope-protocol/

![Demo](docs/screenshots/demo.png)
![Kaleidoscope turning](docs/screenshots/kaleidoscope.gif)

## How it works

- A wedge is a grid of shards (colour + shape, nibble-packed per cell),
  seeded and deterministic.
- Mirror expansion reflects the wedge into 4/6/8/12 sectors; each wedge cell
  has exactly `mirrors` symmetric copies (its orbit).
- `encode` stores wedge-only bytes (header + CRC32 + wedge cells) and
  **refuses asymmetric patterns** rather than silently losing information.
  `decode` regenerates the full pattern byte-exactly.
- Corruption flips copies in the expanded pattern. Symmetry checking locates
  disagreeing orbits; majority vote repairs them. Detected / repaired /
  undetected / miscorrected are all counted — never silent.

## Benchmark (real run, `bench/results.json`, 20 seeds per scenario)

Compression ratio / corrupted → repaired / exact recovery:

| scenario | kaleidoscope | direct_gzip | direct |
|---|---:|---:|---:|
| small_input (4 mirrors) | **1.85×**, 20/20, exact 1.00 | 1.27× | 0.92× |
| many_mirrors (12) | **9.29×**, 240/240, exact 1.00 | 5.51× | 0.99× |
| corruption (8, 5% flips) | **6.19×**, 380/380, exact 1.00 | 3.67×, exact 0 | exact 0 |
| heavy_corruption (35%) | 6.19×, 2565/2680, exact **0.30** | 3.67×, exact 0 | exact 0 |
| drift (8% per-copy) | 6.19×, 590/599, exact 0.90 | 3.67×, exact 0 | exact 0 |

Diversity: 20/20 unique patterns in every scenario — but that diversity is
the wedge's (≈4.44 bits/cell entropy). Mirrors multiply appearance, not
information.

## Honest reading

- **The compression is real but conditional.** It works because the content
  is symmetric by construction. Asymmetric content does not compress at all —
  `encode` refuses it. Gzip is a genuine baseline on repetitive patterns
  (5.51× at 12 mirrors) and needs no symmetry assumption.
- **Small inputs barely win.** At 4 mirrors the header eats most of the
  saving: 1.85× vs gzip's 1.27×.
- **Repair has a cliff.** At 5% corruption every flip is found and fixed;
  at 35%, majorities themselves are corrupted — 45 cells miscorrected and
  exact recovery falls to 0.30. A unanimously corrupted orbit is
  undetectable in principle.
- **Detection without repair** (the ablation) locates everything and fixes
  nothing: exact recovery 0.00, same as direct storage. The vote is the
  mechanism.
- Direct storage's checksum flags that *something* broke and locates zero
  cells.

## Run it

```sh
./bin/kaleidoscope demo     # one wedge, mirrored, corrupted, repaired
./bin/kaleidoscope bench    # regenerate bench/results.json from the real core
./bin/kaleidoscope sim      # simulation summary
python3 -m unittest discover -s tests
```

## Limits

Simulation with chosen constants; grid-flattened dihedral action, not optics;
no real image/codec data measured; demo mirrors the rules in miniature and
the benchmark numbers are authoritative. Future work: wedge entropy coding,
soft (weighted) majority, asymmetric residual layer, second implementation
against SPEC.md.

MIT licensed.
