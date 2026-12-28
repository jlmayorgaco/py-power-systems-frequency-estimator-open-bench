/* This code runs in a fresh, disposable worker. No references or scores cross this boundary. */
importScripts("CANDIDATE_LIBRARY");
const studioInfo = STUDIO_INFO;
async function execute(voltage, code, python) {
    const buffer = await (await fetch(studioInfo.file)).arrayBuffer();
    const digest = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", buffer)),
        (b) => b.toString(16).padStart(2, "0"),
    ).join("");
    if (digest !== studioInfo.sha256) throw Error("Studio digest mismatch");
    const hz = new Float64Array(8001);
    let estimator;
    if (python) {
        const raw = new DataView(new ArrayBuffer(voltage.byteLength));
        voltage.forEach((v, i) => raw.setFloat64(8 * i, v, true));
        const response = await fetch("/evaluate/python", {
            method: "POST",
            redirect: "error",
            headers: {
                "X-OFB-Studio": studioInfo.runtime,
                "Content-Type": "application/octet-stream",
            },
            body: new Blob([code, raw.buffer]),
            signal: AbortSignal.timeout(35000),
        });
        if (!response.ok) throw Error((await response.text()).slice(-300));
        const result = new DataView(await response.arrayBuffer());
        if (result.byteLength !== hz.byteLength)
            throw Error("Invalid Python result");
        for (let i = 0; i < hz.length; ++i)
            hz[i] = result.getFloat64(i * 8, true);
    } else {
        estimator = await createCandidate(code);
        estimator.reset();
    }
    const { instance } = await WebAssembly.instantiate(buffer, {
        env: {
            sin: Math.sin,
            cos: Math.cos,
            exp: Math.exp,
            sqrt: Math.sqrt,
            sample(i, t) {
                if (estimator) hz[i] = estimator.step(voltage[i], t);
                return hz[i];
            },
        },
    });
    if (instance.exports.evaluate() < 0)
        throw Error("Invalid candidate output");
    return hz;
}
self.onmessage = async ({ data: { voltage, code, python } }) => {
    try {
        if (
            !(voltage instanceof Float64Array) ||
            voltage.length !== 8001 ||
            !(code instanceof ArrayBuffer) ||
            code.byteLength > 65536
        )
            throw Error("Invalid studio inputs");
        const hz = await execute(voltage, code, python);
        self.postMessage({ hz }, [hz.buffer]);
    } catch (error) {
        self.postMessage({ error: String(error).slice(-300) });
    }
};
