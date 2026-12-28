/* Focused contract checks for the production saved-row validator. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const source = fs.readFileSync("web/panel/studies.js", "utf8");
const start = source.indexOf("function valid(row, job) {");
const end = source.indexOf("\nfunction openDB()", start);
assert(
    start >= 0 && end > start,
    "could not locate production valid() function",
);
const validate = new Function(
    "registry",
    "plan",
    "same",
    `return (${source.slice(start, end).trim()});`,
);
const keys = [
    "pre_shared",
    "pre_coverage",
    "pre",
    "onset_shared",
    "onset_coverage",
    "onset",
    "early_shared",
    "early",
    "recovery_shared",
    "recovery",
    "late_shared",
    "late",
    "post_shared",
    "post_coverage",
    "post",
    "startup_shared",
    "startup_coverage",
    "startup_mhz",
    "peak_mhz",
    "bias_mhz",
    "exposure_ms",
    "recovery_ms",
    "acquisition_ms",
];
const methods = Array.from({ length: 16 }, (_, i) => `m${i}`);
const plan = { methods, subspace: undefined };
const row = () => {
    const scores = Object.fromEntries(
        keys.map((key) => [key, Array(16).fill(1)]),
    );
    for (const key of [
        "pre_shared",
        "onset_shared",
        "early_shared",
        "recovery_shared",
        "late_shared",
        "post_shared",
        "startup_shared",
    ])
        scores[key].fill(1);
    for (const key of [
        "pre_coverage",
        "onset_coverage",
        "post_coverage",
        "startup_coverage",
    ])
        scores[key].fill(1);
    scores.bias_mhz.fill(-0.2);
    scores.acquisition_ms.fill(0);
    scores.recovery_ms.fill(null); // A supported window need not contain a confirmed dwell.
    return {
        case: "F01",
        block: 0,
        subspace: undefined,
        methods,
        input_sha256: "a".repeat(64),
        failures: [],
        scores,
    };
};
const check = (value) =>
    validate(
        false,
        plan,
        (a, b) => JSON.stringify(a) === JSON.stringify(b),
    )(value, { id: "F01", block: 0 });
assert.equal(
    check(row()),
    true,
    "legitimate signed bias and missing recovery are accepted",
);
for (const mutate of [
    (r) => {
        r.scores.post.pop();
    },
    (r) => {
        r.scores.pre_shared[0] = null;
    },
    (r) => {
        r.scores.post_shared.fill(0.94);
    },
    (r) => {
        r.scores.post[0] = -1;
    },
    (r) => {
        r.scores.bias_mhz[0] = Infinity;
    },
    (r) => {
        r.scores.post_coverage[0] = 0.9;
    },
    (r) => {
        delete r.scores.post[0];
    },
    (r) => {
        r.scores.acquisition_ms[0] = -0.1;
    },
    (r) => {
        r.scores.acquisition_ms[0] = 700;
    },
    (r) => {
        r.failures = ["m0", "m0"];
    },
    (r) => {
        r.failures = ["m0"];
    },
]) {
    const candidate = row();
    mutate(candidate);
    assert.equal(check(candidate), false, "malformed row was accepted");
}
const failed = row();
failed.failures = ["m0"];
for (const key of [
    "pre_shared",
    "onset_shared",
    "early_shared",
    "recovery_shared",
    "late_shared",
    "post_shared",
    "startup_shared",
])
    failed.scores[key].fill(0);
for (const key of [
    "pre_coverage",
    "onset_coverage",
    "post_coverage",
    "startup_coverage",
])
    failed.scores[key][0] = 0;
for (const key of keys)
    if (
        ![
            "pre_shared",
            "onset_shared",
            "early_shared",
            "recovery_shared",
            "late_shared",
            "post_shared",
            "startup_shared",
            "pre_coverage",
            "onset_coverage",
            "post_coverage",
            "startup_coverage",
        ].includes(key)
    )
        failed.scores[key][0] = null;
// Failure means all methods lack shared support, so score columns are withheld.
for (const key of [
    "pre",
    "onset",
    "early",
    "recovery",
    "late",
    "post",
    "startup_mhz",
    "peak_mhz",
    "bias_mhz",
    "exposure_ms",
    "recovery_ms",
])
    failed.scores[key].fill(null);
assert.equal(check(failed), true, "real method failure shape was rejected");
const methods17 = [...methods, "Wasm-v1"];
const plan17 = { methods: methods17, subspace: undefined };
const delayed = row();
delayed.scores.startup_coverage[0] = 0;
delayed.scores.startup_shared.fill(0);
delayed.scores.startup_mhz.fill(null);
delayed.scores.acquisition_ms[0] = 250;
assert.equal(check(delayed), true, "acquisition between startup and pre-event");
delayed.scores.acquisition_ms[0] = 199.9;
assert.equal(check(delayed), false, "acquisition contradicts missing startup");
const row17 = row();
row17.methods = methods17;
for (const key of keys) row17.scores[key].push(row17.scores[key][0]);
row17.scores.recovery_ms[16] = 480.1;
const check17 = (value) =>
    validate(
        false,
        plan17,
        (a, b) => JSON.stringify(a) === JSON.stringify(b),
    )(value, { id: "F01", block: 0 });
assert.equal(
    check17(row17),
    true,
    "17-method row and latest valid recovery are accepted",
);
const exactThreshold = structuredClone(row17);
exactThreshold.scores.onset_shared.fill(0.95);
exactThreshold.scores.early_shared.fill(0.95);
exactThreshold.scores.recovery_shared.fill(0.95);
exactThreshold.scores.late_shared.fill(0.95);
exactThreshold.scores.post_shared.fill(0.95);
exactThreshold.scores.onset_coverage[16] = 0.95;
exactThreshold.scores.post_coverage[16] = 0.95;
assert.equal(
    check17(exactThreshold),
    true,
    "exact 4,750/5,000 support is eligible",
);
const belowThreshold = structuredClone(row17);
belowThreshold.scores.onset_shared.fill(190 / 200);
belowThreshold.scores.early_shared.fill(760 / 800);
belowThreshold.scores.recovery_shared.fill(1899 / 2000);
belowThreshold.scores.late_shared.fill(1900 / 2000);
belowThreshold.scores.post_shared.fill(4749 / 5000);
belowThreshold.scores.recovery.fill(null);
belowThreshold.scores.recovery_ms.fill(null);
belowThreshold.scores.onset_coverage[16] = 0.95;
belowThreshold.scores.post_coverage[16] = 4749 / 5000;
belowThreshold.scores.post.fill(null);
belowThreshold.scores.peak_mhz.fill(null);
belowThreshold.scores.bias_mhz.fill(null);
belowThreshold.scores.exposure_ms.fill(null);
belowThreshold.scores.recovery_ms.fill(null);
assert.equal(check17(belowThreshold), true, "4,749/5,000 support is withheld");
console.log("Saved study row contract checks passed.");
