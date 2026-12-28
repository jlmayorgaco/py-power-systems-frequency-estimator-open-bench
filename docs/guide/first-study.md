# First browser study with F34

Compare two frequency estimates during the same synthetic fault, then save a result you can inspect offline. The browser runs all 16 estimators on your device.

## Run one block

1. Open the [paired study](https://jlmayorgaco.github.io/py-power-systems-frequency-estimator-open-bench/laboratory/studies.html) in a fresh browser profile. Use HTTPS or localhost with JavaScript, WebAssembly, Web Crypto and workers enabled. A fresh profile avoids restoring a previous run. IndexedDB is optional.
2. Wait for **Ready**. Select **F34 · Composite fault**, **1** block and **1** worker. Leave **Use accelerated kernels** unchecked. Check the plan reads **1 condition × 1 block × 16 methods · 16 evaluations**.
3. Press **Run study**. The first run downloads the Python runtime and estimator assets. The size shown on screen is an upper bound for the build. Keep the tab open until the status reads **Finished · 1 / 1**.
4. Find `ekf` and `zcd` under **Post (mHz)**. Which has lower root mean square error on the shared samples? Use **Display method** to switch between their traces. Check **Failures** and the shared sample count before interpreting the difference.
5. Select **Export JSON ↓**. Save `panel-web-v1.json` and check that `complete` is true, `conditions` contains only `F34` and `records` contains one entry. Block 1 in the interface has index 0 in the file.

The JSON records the plan, engine and runtime identities, input hash, scores, failures and a reduced plot. It cannot establish who ran the experiment. Keep it separately from the browser cache.

## Interpret the result

F34 combines a +45° phase jump, a sag to 0.75 pu, a decaying DC offset and a −2 Hz/s ramp. The phase-A voltage is sampled at 10 kHz with 300 ms of history and 500 ms after the event. The analytical frequency reference falls from 60 to 59 Hz and excludes the phase-jump impulse.

**Valid samples** shows individual post-event coverage. The shared support rule applies separately to each scoring window. Below 95% common support, the corresponding score is withheld (a dash on screen and `null` in JSON). A held estimate can be finite. Plots use fewer points for display while scores use the original grid.

One block represents one realization. It cannot establish a general ranking, field accuracy or device conformity. For repeated trials, see the [full paired study](panel.md).
