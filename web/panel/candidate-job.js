/* Each method sees one voltage sample and its elapsed timestamp at a time. */
importScripts("CANDIDATE_LIBRARY");
self.onmessage = async ({ data: { voltage, code } }) => {
    try {
        if (
            !(voltage instanceof Float64Array) ||
            voltage.length !== 8001 ||
            code.byteLength > 65536
        )
            throw Error("Invalid module or input");
        const estimator = await createCandidate(code);
        estimator.reset();
        const hz = new Float64Array(voltage.length);
        for (let i = 0; i < voltage.length; i++) {
            hz[i] = estimator.step(voltage[i], i / 10000);
            if (
                !Number.isNaN(hz[i]) &&
                (!Number.isFinite(hz[i]) || Math.abs(hz[i]) > 1e6)
            )
                throw Error("Invalid candidate output");
        }
        self.postMessage({ hz }, [hz.buffer]);
    } catch (err) {
        self.postMessage({ error: String(err).slice(0, 160) });
    }
};
