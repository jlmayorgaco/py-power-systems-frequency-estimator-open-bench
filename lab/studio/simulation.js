/* Only loaded for the versioned browser Studio. Keep one Rust instance per worker. */
const simulator = SIMULATION_BUILD;
const scoreKeys = [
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
let rust, draws, interpreter;
async function generateRecord(id, block) {
    if (
        !/^F(0[1-9]|[1-3]\d|40)$/.test(id) ||
        !Number.isInteger(block) ||
        block < 0 ||
        block >= 60
    )
        throw Error("Invalid paired record");
    if (!rust) {
        const { instance } = await WebAssembly.instantiate(
            await verified(simulator),
            {
                env: {
                    sin: Math.sin,
                    cos: Math.cos,
                    exp: Math.exp,
                    sqrt: Math.sqrt,
                    sample() {
                        throw Error("Unexpected guest call");
                    },
                },
            },
        );
        draws = new Float64Array(await verified(simulator.browser.draws));
        if (draws.length !== 60 * 8002) throw Error("Wrong excitation data");
        rust = instance.exports;
    }
    const n = 8001,
        base = block * (n + 1);
    const frame = new Float64Array(
        rust.memory.buffer,
        rust.signal_buffer(),
        3 * n,
    );
    frame.set(draws.subarray(base + 1, base + 1 + n));
    if (rust.signal_generate(Number(id.slice(1)), draws[base]) !== 1)
        throw Error("Generation failed");
    const voltage = frame.slice(n, 2 * n),
        reference = frame.slice(2 * n);
    return {
        voltage,
        reference,
        // Only the fixed P03 control is evaluated here. User methods use a separate worker.
        zcd(nominal, dt) {
            const input = new Float64Array(
                rust.memory.buffer,
                rust.zcd_buffer(),
                2 * n,
            );
            input.set(voltage);
            if (rust.zcd_estimate(nominal, dt) !== 1)
                throw Error("Invalid ZCD trace");
            return input.slice(n);
        },
        score(predictions) {
            const y = predictions.toJs();
            const methods = y.length / n;
            if (!(y instanceof Float64Array) || ![16, 17].includes(methods))
                throw Error("Invalid control matrix");
            const input = new Float64Array(
                rust.memory.buffer,
                rust.score_buffer(),
                18 * n,
            );
            input.set(reference);
            input.set(y, n);
            if (rust.score_compute(methods) !== 1) throw Error("Score failed");
            const output = new Float64Array(
                rust.memory.buffer,
                rust.score_output(),
                scoreKeys.length * 17,
            );
            return JSON.stringify(
                Object.fromEntries(
                    scoreKeys.map((key, i) => [
                        key,
                        Array.from(output.subarray(i * 17, i * 17 + methods)),
                    ]),
                ),
            );
        },
    };
}
async function pythonModule() {
    if (!interpreter)
        interpreter = await WebAssembly.compile(
            await verified(simulator.browser.python),
        );
    return interpreter;
}
