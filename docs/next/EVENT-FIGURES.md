# Export an event figure and the values behind it

Use `ofb event-figure` from a checkout containing this command. The figure shows one trace, with independent vertical limits for the full record and the event detail. The voltage, frequency and signed error share a time axis in each column. The dotted line marks the event.

## From a paired panel report

```bash
ofb event-figure campaign/report/trace.csv --case F34 --method EKF --event-s 0 --zoom-ms 40 -o figures/F34-EKF
ofb event-figure campaign/report/trace.csv --case F35 --method Prony --event-s 0 --zoom-ms 80 -o figures/F35-Prony
```

Use the exact estimator header. Quote names with spaces. This adapter reads the original F34 and F35 block 0 grids from the paired panel. It checks the 5,201 timestamps per case at 0.1 ms intervals and preserves empty estimates. The panel clock runs from −20 to +500 ms relative to the event. The requested 80 ms window therefore shows −20 through +40 ms. The manifest stores the actual bounds in seconds.

The paired panel defines reference frequency from the regular phase derivative. Its synthetic phase step has no finite impulse term in the frequency column. A single block can illustrate a transient. Use the paired analysis across blocks to compare estimators.

## From another local experiment

Save a UTF-8 CSV with these four columns in this order. An empty signal cell means unavailable. Keep rows for gaps so a line breaks at the missing value.

```csv
time_s,voltage_pu,reference_hz,estimate_hz
0.0000,0.10,60.0000,60.0010
0.0001,0.14,60.0000,
0.0002,0.18,,60.0015
0.0003,0.21,60.0000,60.0020
```

```bash
ofb event-figure record.csv --event-s 0.0001 --zoom-ms 0.2 -o figures/record
```

Use increasing finite times in seconds. Preserve the source clock and align all channels before export. The exporter does not infer missing timestamps, estimate instrument delay or qualify a field reference. A blank reference leaves the signed error blank. Non-finite literals are rejected. Each valid error equals 1,000 times the estimate minus the reference in Hz, with the subtraction performed before scaling.

## Review the bundle

The output directory must be new. It contains vector PDF and SVG files, `source_values.csv` with signed errors in mHz, `caption.txt` and `manifest.json`. The manifest records the source byte digest, selection, event, version, gap counts, units and hashes of all four files. For panel input the source digest covers the entire unmodified trace file. Keep the source and its study configuration separately.

Compare each exported row with its input before interpreting a figure. Matplotlib and font versions can affect the vector bytes. Preserve the environment for byte comparisons. Check permissions before distributing local measurements, as the exported table contains the signal values.
