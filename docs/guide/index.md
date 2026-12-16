# Compare frequency estimators on the same waveform

OpenFreqBench generates a voltage trace once per seed, feeds each method the same samples and scores the predictions against a separate reference. Reuse the evidence to change an evaluation window without running the estimator again.

[OpenFreqBench v0.2.0](https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/releases/tag/v0.2.0) · [Run a local study](getting-started.md) · [Integrate an estimator](dev/estimators.md) · [Read the figures](reports.md)

For a reproduction tied to the release, read the [guide for the signed tag][archive].

[archive]: https://jlmayorgaco.github.io/py-power-systems-frequency-estimator-open-bench/v0.2.0/

The initial paired experiment uses a 60 Hz nominal frequency, 10 kHz sampling and a single voltage channel. It measures algorithm behaviour on specified test signals. A physical PMU also has acquisition, synchronization and delivery requirements outside this study.

Use the search field or press `/` to search. The [Python reference](api.md) lists the main interfaces.
