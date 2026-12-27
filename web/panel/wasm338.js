/* Trusted, versioned FP64 solver. The Wasm instance never sees a reference. */
"use strict";
globalThis.createSubspace338 = async function (bytes) {
    const { instance } = await WebAssembly.instantiate(bytes, {});
    const api = instance.exports;
    api._initialize();
    if (api.ofb_subspace_version() !== 1)
        throw Error("Unexpected subspace ABI");
    const base = (api.__heap_base.value + 7) & ~7;
    const inputs = new Float64Array(api.memory.buffer, base, 8001 + 332);
    const dest = base + inputs.byteLength;
    const output = new Float64Array(api.memory.buffer, dest, 8001);
    const mask = dest + output.byteLength;
    const flags = new Uint8Array(api.memory.buffer, mask, 8001);
    function stream(name) {
        const method = ["prony", "koopman", "esprit"].indexOf(name);
        if (method < 0) throw Error("Unknown subspace method");
        const history = new Float64Array([332, 249, 166][method]);
        let offset = 0,
            last = NaN;
        return function push(voltage) {
            if (
                !(voltage instanceof Float64Array) ||
                !voltage.length ||
                offset + voltage.length > 8001
            )
                throw Error("Invalid 10 kHz chunk");
            inputs.set(history);
            inputs.set(voltage, history.length);
            const count = voltage.length;
            const code = api.ofb_subspace_run(
                method,
                base,
                history.length + count,
                offset,
                last,
                dest,
                count,
                mask,
            );
            if (code) throw Error("Rejected subspace input (" + code + ")");
            history.set(inputs.subarray(count, count + history.length));
            offset += count;
            last = output[count - 1];
            return {
                values: output.slice(0, count),
                flags: flags.slice(0, count),
            };
        };
    }
    const run = (name, voltage) => stream(name)(voltage).values;
    run.stream = stream;
    return run;
};
