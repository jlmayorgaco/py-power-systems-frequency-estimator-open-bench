# Matrix support audit

Run `ofb matrix support VERIFIED_DIRECTORY` to verify the evidence and print JSON.
The command reads existing files and leaves the original scores untouched. A
verification failure exits with status 1. A valid matrix with withheld effects
still exits successfully.

Each scenario lists every planned seed group, statuses, marginal sample counts,
scored-method intersection and strict intersection. The matrix records the
intersection among scored methods. If any planned method lacks a score, strict
support is zero. Empty overlap includes groups with no scored methods. Partial
overlap means fewer than all input samples, including acquisition losses.
Repeated input hashes are listed with their seeds within each scenario. The
descriptive effect is the mean of per-group common RMSE differences against the
first alphabetically sorted planned method, in Hz. A single planned method, any unsupported group or
repeated input withholds this effect for the scenario. Marginal counts remain
available. The stored summaries cannot reconstruct individual masks or assess
independence beyond identical input hashes.

## Impulse control

A fresh run of the 16-method, 60-seed control starting at 73410 reproduced all
960 historical rows exactly. Seven Hilbert_IF rows were invalid at seeds 73421,
73423, 73427, 73443, 73444, 73446 and 73451. Six further groups had empty
scored-method intersection at 73429, 73434, 73439, 73450, 73454 and 73456.
The remaining 47 groups supported all methods. The scenario effect is withheld.
The control is diagnostic. Register fresh seeds before evaluating changes.

## Hilbert_IF checks

The default causal analytic bandpass uses a 640-sample FIR and ten phase
increments. Acquisition requires 650 samples, with estimates held for 16 samples.
The frame is normalized by its peak. The solver rejects any analytic magnitude
below 0.1, and the caller rejects frequencies outside 40–80 Hz. A large isolated
impulse can dominate the peak normalization and depress the analytic magnitude
elsewhere. Rejection can persist until the impulse leaves the frame. A rejected
solve holds invalid status until the next solve. This quality check is distinct
from startup and from a numerical exception.

At 10 kHz a 60 Hz sinusoid and its polarity reversal each returned 60.0007 Hz
with minimum analytic magnitude 0.99414. A zero frame returned invalid. Adding
one impulse of amplitude 20 to the sinusoid produced minimum magnitude 0.04527
and rejection, although the unguarded phase average was about 59.1 Hz. These
checks establish one rejection mechanism, and cannot attribute every rejected
historical frame to that mechanism. No parameters were tuned.
