# Block decomposition and parallel performance

Different rows of a matrix–vector product can be computed independently. That establishes available parallelism; it does not establish that executing those rows concurrently will reduce elapsed time. The latter depends on the amount of computation assigned to each task, the cost of executing that task, and the resources shared by the workers.

These experiments use the row-major `matrix_vector_product` example on an Apple M1 Pro with HPX 2.0.0. Each plotted point summarizes three runs; shading shows their range. The measured executable uses a private random-number generator per block during initialization to avoid the example's shared-generator race. Multiplication and timing are unchanged. See [measurement details](Reproduce.md).

## 1. Dividing the multiplication into tasks

For an N × N matrix A and vector x, each output element is

$$
b_i = \sum_{j=0}^{N-1} A_{ij}x_j.
$$

The program divides A into K blocks of consecutive rows. Each block computes a separate portion of b, using the same input vector x. With equal-sized blocks, each block contains N/K rows; these experiments choose K to divide N exactly.

HPX components hold the data. Actions retrieve block data through futures, and `hpx::dataflow` makes each multiplication eligible to execute when its inputs are ready. Readiness does not require immediate execution. A continuation copies the result into the output block. The inner arithmetic loop is sequential.

Two counts matter here: **K independent block multiplications** and **p HPX workers**. K is not the total number of tasks created by the runtime; fetching data, running continuations, and traversing the blocks can require additional work. In particular, K = 1 permits only one block multiplication at a time, regardless of p.

The decomposition therefore presents a tradeoff:

- **Small blocks** provide many tasks, but each carries scheduling, future-management, allocation, and copying costs.
- **Large blocks** amortize those costs, but may leave too few independent multiplications for the available workers.

![Schematic worker timelines for small tasks, substantial tasks, and too few tasks](images/05-worker-schematic.png)

These are illustrative timelines, not execution traces. They show the tradeoff to investigate; their segment lengths are not measured overhead fractions.

## 2. Choosing a block size

Hold the matrix at **4096 × 4096 doubles (128 MiB)** and vary rows per block from 1 to 4096. The number of blocks is `4096 / rows_per_block`. Repeat with 1, 2, 4, 8, and 10 HPX workers.

![Runtime, effective bandwidth, and process CPU usage versus rows per block](images/01-granularity.png)

The eight-worker results exhibit both ends of that tradeoff:

| Rows per block | Number of blocks | Median iteration time |
|---:|---:|---:|
| 1 | 4096 | 11.71 ms |
| 512 | 8 | **2.42 ms** |
| 4096 | 1 | 16.41 ms |

At p = 8, reducing K from 4096 to 8 reduces elapsed time. Reducing K further to 1 increases it. The first comparison is consistent with amortizing per-block costs; the second removes concurrency between block multiplications. These are distinct effects, even though both appear on the same curve. At p = 1, large blocks do not impose that loss of concurrency, and the curve is nearly flat.

The lowest sampled median occurs at K = p for p = 2, 4, and 8, but at K = 32 for p = 10. “Lowest sampled median” is not “optimal decomposition”: only powers-of-two block counts were tested, with three trials per point. At p = 8, K = 8, the trial averages range from 2.334 to 3.096 ms.

The middle panel reports **effective bandwidth**: nominal input/output bytes divided by elapsed time. It reaches 55.48 GB/s at p = 8, K = 8. The numerator does not count actual cache or DRAM transfers. Since it is constant throughout this sweep, this panel is an inverse transformation of runtime, not independent evidence of memory-bandwidth saturation.

The bottom panel measures CPU time over the entire process, including initialization and runtime work. That measurement has a different scope from the iteration timer. High process CPU consumption can therefore coexist with slow multiplication; it does not establish high utilization of the arithmetic kernel. HPX's optional idle-rate counter was unavailable, so the measurements also do not establish how long workers lacked runnable tasks.

### Seeing both parameters together

![Iteration-time heatmap over worker count and block size](images/04-heatmap.png)

The heatmap shows the same measurements. Stars mark the fastest sampled block size for each worker count. To the right of the dashed boundary, there are fewer blocks than workers.

For these measurements, increasing p is not a substitute for choosing K. The fastest region depends on both.

## 3. Strong and weak scaling

### Strong scaling: solve the same problem faster

Keep the matrix size and decomposition fixed, then increase the worker count p. Speedup and efficiency are

$$
S(p)=T(1)/T(p), \qquad E(p)=S(p)/p.
$$

Here each matrix is divided into **128 blocks**, regardless of worker count. The reference is the same HPX program on one worker, not a separate optimized serial implementation.

![Strong-scaling runtime, speedup, and efficiency for three matrix sizes](images/02-strong-scaling.png)

| Matrix dimension | 1 worker | 8 workers | Speedup at 8 | 10 workers |
|---:|---:|---:|---:|---:|
| 256 | 0.340 ms | 0.461 ms | 0.74× | 0.683 ms |
| 1024 | 1.241 ms | 0.671 ms | 1.85× | 1.784 ms |
| 4096 | 15.972 ms | 3.361 ms | 4.75× | 4.563 ms |

At N = 256, adding workers makes this decomposition slower. At N = 4096, eight workers provide a 4.75× speedup. Thus, available block-level parallelism alone does not predict speedup: both cases have K = 128. The larger case assigns more arithmetic to each block, although the change in N also changes the memory footprint.

For N = 4096, eight workers take 3.36 ms here rather than the 2.42 ms seen in the block-size sweep. The difference is the decomposition: **128 blocks versus 8 blocks**. Adding workers and choosing task size are separate optimization decisions.

### Weak scaling: grow the problem with the worker count

For approximately constant arithmetic work per worker, grow the square matrix dimension as

$$
N(p) \approx 2048\sqrt{p}.
$$

Use 32 blocks per worker and round N so every block has an equal number of rows. This keeps elements per worker within −2.34% to +3.32% of the baseline.

![Weak-scaling normalized runtime and efficiency](images/03-weak-scaling.png)

Ideal weak scaling has constant runtime. Its efficiency is

$$
E_{\mathrm{weak}}(p)=T(1,N(1))/T(p,N(p)).
$$

| Workers | Matrix dimension | Median iteration | Weak efficiency |
|---:|---:|---:|---:|
| 1 | 2048 | 3.920 ms | 100.0% |
| 2 | 2880 | 4.600 ms | 85.2% |
| 4 | 4096 | 5.867 ms | 66.8% |
| 6 | 4992 | 6.497 ms | 60.3% |
| 8 | 5888 | 7.323 ms | 53.5% |
| 10 | 6400 | 10.257 ms | 38.2% |

Here “work per worker” means approximately N²/p matrix elements, not measured CPU time or memory traffic. Runtime rises from 3.92 to 10.26 ms while that element count remains approximately constant. The experiment therefore shows a loss of weak-scaling efficiency. It does not identify a unique cause: workers share runtime and memory resources, while increasing N changes row length and block height.

## 4. What limits further speedup?

Insufficient block-level concurrency can be identified directly from the decomposition: when K < p, at most K workers can execute block multiplications simultaneously. Scheduler overhead, memory stalls, and placement on different core types require different evidence. Elapsed time alone does not separate them.

Ten workers were slower and more variable than eight in these measurements. This M1 Pro has eight performance cores and two efficiency cores, but placement was controlled by the operating system; the worker count does not specify which cores executed the work. Attributing the regression to efficiency cores alone would therefore be unwarranted. The same applies to attributing it to memory bandwidth. The large strong-scaling case continues to improve substantially between four and eight workers.

### Data reuse: matrix–vector versus matrix–matrix

A matrix–vector product performs roughly two floating-point operations per matrix element, with little reuse of that element. For doubles, its arithmetic intensity approaches **0.25 FLOP per byte** under a simple input/output traffic model.

Matrix–matrix multiplication offers much more reuse: each input element contributes to many output elements. With ideal reuse, its intensity grows approximately as **N/12 FLOP per byte**. Achieving that potential requires suitable loop ordering, blocking, and use of the cache hierarchy.

![Analytical data-reuse potential and a dimensionless roofline](images/06-reuse-and-roofline.png)

These curves are analytical, not matrix–matrix measurements or a measured roofline for this machine. The roofline illustrates two ceilings: available memory bandwidth at low arithmetic intensity, and arithmetic throughput at high intensity. The simple matrix–matrix example does not automatically achieve the ideal reuse model.

For this example, block count and worker count should be varied independently. A speedup comparison then needs a fixed problem size, a stated decomposition, and the same timed region. If the purpose is to explain a performance limit rather than merely observe it, the next measurement must distinguish the proposed causes—for example, kernel-scoped memory traffic for a bandwidth claim, or an execution trace for a scheduling claim.

[Measurement details and reproduction](Reproduce.md) · [Results table](data/summary.csv) · [Raw runs](data/trials.jsonl)
