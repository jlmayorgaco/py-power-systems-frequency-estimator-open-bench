# Research and citation

How quickly can an estimator track a grid disturbance, and how large are its errors during recovery? OpenFreqBench lets researchers give each method the same voltage samples, keep the reference frequency hidden until scoring, and share the predictions so another lab can check the result.

## The SGSMA 2026 benchmark

[**Benchmarking Dynamic Frequency Estimators for Low-Inertia IBR Grids: A Latency–Robustness Trade-off Analysis**][doi]

Jorge Luis Mayorga Taborda, Yessica Africano Rodriguez and Fernando Jimenez<br>
Department of Electrical and Electronics Engineering, Universidad de los Andes, Bogotá, Colombia

[Read the manuscript (PDF)][paper] · [Conference program, session 1, paper 191][program]

The authors tested **16 estimators across 34 simulated scenarios**. They grouped scenarios into 10 families to see how estimator rankings changed from isolated ramps and steps to overlapping disturbances in grids with inverter-based resources (IBRs).

Each method received the same 10 kHz input. For each estimator and scenario, the authors ran 100 tuning trials followed by 60 Monte Carlo evaluations, yielding 32,640 evaluation records. They averaged results across trials first, then gave each scenario equal weight within its family.

In the composite IBR event, PLL had the lowest root mean square error (**173.5 mHz** on average). IpDFT had the shortest total time with absolute error above 0.5 Hz (**43.9 ms** on average). Choosing by overall error alone would miss the method that spent the least time beyond the threshold. The authors used that duration as a proxy for trip risk. See [Table II and Section IV.B][paper].

## Extend the comparison

The [local experiment](getting-started.md) compares `EKF_Freq` and `ZeroCrossing` on two trials of one 60 Hz fault. The coverage matrix spans [40 estimators × 28 scenarios](catalog.md). One trial per pair shows which of the 1,120 combinations produced usable results. Neither exercise reproduces the paper’s tuned comparison.

To test your own estimator, [export the same inputs and return predictions](dev/scenarios.md#exchange-predictions). Freeze settings before evaluation, use fresh seeds for [paired comparisons](paired-effects.md) and [record exclusions](dev/repro.md) for every scoring window.

## Cite the paper

Use the [IEEE paper][doi] for the protocol and findings.

```bibtex
@inproceedings{mayorga2026benchmarking,
  author    = {Jorge Luis Mayorga Taborda and Yessica Africano Rodriguez
               and Fernando Jimenez},
  title     = {Benchmarking Dynamic Frequency Estimators for Low-Inertia
               {IBR} Grids: A Latency--Robustness Trade-off Analysis},
  booktitle = {2026 5th International Conference on Smart Grid
               Synchronized Measurements and Analytics (SGSMA)},
  publisher = {IEEE},
  year      = {2026},
  pages     = {1--6},
  doi       = {10.1109/SGSMA65955.2026.11618772},
  url       = {https://doi.org/10.1109/SGSMA65955.2026.11618772}
}
```

## Cite the software

Use the `CITATION.cff` from the version you ran. This example covers [OpenFreqBench 0.3.0][cff]. For a source checkout, include the exact commit with your recipe and seeds.

```bibtex
@misc{openfreqbench030,
  author = {{OpenFreqBench Contributors}},
  title  = {{OpenFreqBench}: Reproducible benchmarks for power-system
            frequency estimation},
  year   = {2026},
  note   = {Software, version 0.3.0},
  url    = {https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases/tag/v0.3.0}
}
```

[doi]: https://doi.org/10.1109/SGSMA65955.2026.11618772
[paper]: https://github.com/jlmayorgaco/paper-P03-sgsma-frequency-estimators-benchmark/blob/09235d213af96e319c5d5048b967ecb4507a4961/2026149998.pdf
[program]: https://sgsma2026.cl/paper-sessions
[cff]: https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/blob/v0.3.0/CITATION.cff
