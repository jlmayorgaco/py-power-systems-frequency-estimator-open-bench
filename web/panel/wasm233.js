/* Independent, distributor-built C++ kernels. No candidate bytes reach this loader. */
"use strict";
globalThis.createPanel233 = async function (bytes) {
    const { instance } = await WebAssembly.instantiate(bytes, {});
    const api = instance.exports;
    api._initialize();
    if (api.ofb_panel233_version() !== 1) throw Error("Incompatible block ABI");
    const start = (api.__heap_base.value + 7) & ~7;
    const memory = new Float64Array(api.memory.buffer, start);
    const config = 8001,
        output = config + 2002;
    if (memory.length < output + 8001)
        throw Error("Insufficient kernel memory");
    return function run(method, voltage, weights) {
        if (
            !(voltage instanceof Float64Array) ||
            voltage.length > 8001 ||
            !(weights instanceof Float64Array) ||
            ![1, 2].includes(method) ||
            weights.length !== (method === 1 ? 2002 : 1334)
        ) {
            throw Error("Unexpected block geometry");
        }
        memory.set(voltage, 0);
        memory.set(weights, config);
        const code = api.ofb_panel233_run(
            method,
            start,
            voltage.length,
            start + 8 * config,
            weights.length,
            start + 8 * output,
            voltage.length,
        );
        if (code !== 0)
            throw Error("Panel kernel rejected data (" + code + ")");
        return memory.slice(output, output + voltage.length);
    };
};
