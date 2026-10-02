# Matrix/vector multiplication with HPX

The matrix–vector example separates two choices: how many independent block multiplications to create, and how many workers to provide. Increasing either count does not necessarily reduce elapsed time.

[**Block decomposition and parallel performance**](Experiments.md) examines those choices through block-size sweeps and scaling measurements, distinguishing observed performance from explanations that require further evidence.

[Measurement details](Reproduce.md) · [Results](data/summary.csv)
