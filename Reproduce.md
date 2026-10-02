# Measurement details

## Setup

| Item | Configuration |
|---|---|
| Machine | Apple M1 Pro: 8 performance + 2 efficiency cores, 16 GiB RAM |
| System | macOS 27.0.1; OS-controlled thread placement |
| Software | HPX 2.0.0 (`0449708b5c`), Release build, C++20; application compiled with AppleClang 21 |
| Application | Row-major `matrix_vector_product`, commit `05976401a988bc222416a2407a76d0ea37f1a02c`, with the initialization change below |
| Execution | One locality; 3 process trials per configuration, 9 iterations per trial |

**Source difference:** the measured executable adds a private random-number generator inside each block's initialization callback, avoiding concurrent access to the original shared generator. Multiplication and the timed region are unchanged. The results are from this modified copy, not the untouched executable. The exact change is in [benchmark-only.patch](data/benchmark-only.patch).

A trial is one process invocation; an iteration is one multiplication within that invocation. The measurements cover 89 configurations with three trials each, for 267 runs. Trials ran serially in randomized order. A 32 × 32 case with eight blocks passed the program's numerical checks at 1, 4, and 10 workers before collection. Those checks exercise the measured code path; they do not verify every large timing run, which omitted verification output.

## Experiment grid

| Experiment | Square matrix dimension N | Blocks | Workers |
|---|---|---|---|
| Block size | 4096 | 4096 / rows-per-block; rows-per-block = 1, 2, 4, …, 4096 | 1, 2, 4, 8, 10 |
| Strong scaling | 256, 1024, 4096 | 128 | 1, 2, 4, 6, 8, 10 |
| Weak scaling | Approximately 2048√p | 32p | 1, 2, 4, 6, 8, 10 |

For weak scaling, `N = 32*p*round(2048*sqrt(p)/(32*p))`. The resulting dimensions are 2048, 2880, 4096, 4992, 5888, and 6400. All rows are included; rounding changes elements per worker by −2.34% to +3.32% relative to the baseline. Weak efficiency uses the measured times without a rounding correction.

## Timing and interpretation

- Each process reports the average of iterations 1–8, excluding iteration zero. Plots show the median of three process averages; shading is their full range, not a confidence interval. No trials were discarded.
- Timing includes task dispatch, futures, multiplication, intermediate allocation, result copying, and the final barrier. It excludes initialization, startup/shutdown, and the result-zeroing traversal before the timer.
- Scaling curves use the median one-worker time as a fixed reference, including when calculating shaded ranges.
- Effective bandwidth is `8*(N²+2N)/average_time`, converted to decimal GB/s. It is not measured memory traffic. The program's printed rate instead uses the fastest iteration.
- Process CPU usage is user+system CPU time divided by whole-process wall time. It includes initialization and runtime threads; it is not kernel occupancy. HPX idle rate was unavailable because `HPX_WITH_THREAD_IDLE_RATES=OFF`.
- Thread affinity, frequency, thermal state, and background activity were not controlled. The three-trial ranges describe variation within this collection, not variation across independent machine sessions. Small differences between configurations should not be treated as established rankings.

Only the row-major vector example was timed. The worker timelines are schematics; the data-reuse and roofline curves are analytical.

## Reproduction

The following commands use the scripts accompanying this dataset. Run them from the parent repository root. Collection requires an existing HPX installation and a compatible compiler; hardware discovery uses macOS tools.

**Before collecting again, archive `MatrixVectorMultiplicationHPX.wiki/data/`.** Preparation refreshes build metadata, and collection refuses to overwrite `trials.jsonl`.

```sh
python3 MatrixVectorMultiplicationHPX.wiki/experiments/prepare.py \
  --hpx-prefix /path/to/hpx/install
python3 MatrixVectorMultiplicationHPX.wiki/experiments/collect.py
```

The generated executable is in `.build/`. Collection explicitly sets `--rows` and `--columns`: the row-major example does not use its legacy `--matrix_size` option.

To redraw the figures from saved data without collecting again:

```sh
python3 -m venv MatrixVectorMultiplicationHPX.wiki/.venv
MatrixVectorMultiplicationHPX.wiki/.venv/bin/python -m pip install \
  -r MatrixVectorMultiplicationHPX.wiki/experiments/requirements.txt
MatrixVectorMultiplicationHPX.wiki/.venv/bin/python \
  MatrixVectorMultiplicationHPX.wiki/experiments/plot.py
```

The pinned plotting dependencies were tested with Python 3.14 on macOS arm64. A new collection also requires updating the tables and observations in the article.

## Data

- [Summary CSV](data/summary.csv)
- [Raw commands, outputs, and timings](data/trials.jsonl)
- [Hardware, build configuration, and source hashes](data/environment.json)
- [Trial order](data/plan.json)
- [Numerical checks](data/verification.json)
