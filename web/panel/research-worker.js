/* Dedicated worker. Only distributor-pinned Python packages may be unpacked. */
/* BLOCK_WRAPPER */
/* SUBSPACE_WRAPPER */
const engines = RESEARCH_MODULES;
const accelerator = PANEL_ACCELERATOR;
const subspace = SUBSPACE_ACCELERATOR;
const root = new URL("pyodide-PYODIDE_VERSION/", self.location.href).href;
let python, mode, kernelId;
async function verified(source) {
    const response = await fetch(source.file);
    if (!response.ok) throw Error("Study package unavailable");
    const bytes = await response.arrayBuffer();
    const actual = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
        (v) => v.toString(16).padStart(2, "0"),
    ).join("");
    if (actual !== source.sha256) throw Error("Mismatched study package");
    return bytes;
}
async function setup(kind, requested) {
    if (!Object.hasOwn(engines, kind)) throw Error("Unknown protocol");
    if (
        requested &&
        (kind !== "panel" || !accelerator || requested !== accelerator.sha256)
    )
        throw Error("Unexpected kernel identity");
    const bytes = await verified(engines[kind]);
    importScripts(root + "pyodide.js");
    python = await loadPyodide({ indexURL: root });
    await python.loadPackage("numpy");
    python.unpackArchive(bytes, "zip");
    python.runPython(
        kind === "panel"
            ? "import runtime, json"
            : "import registry_runtime, json",
    );
    if (requested) {
        const run = await createPanel233(await verified(accelerator));
        python.globals.set("block_kernel", (method, voltage, config) =>
            run(method, voltage.toJs(), config.toJs()),
        );
        python.runPython("filters=runtime.compiled_filters(block_kernel)");
    } else {
        python.runPython("filters=None");
    }
    if (requested && subspace) {
        const run = await createSubspace338(await verified(subspace));
        python.globals.set("subspace_kernel", (method, voltage) =>
            run(method, voltage.toJs()),
        );
    } else {
        python.runPython("subspace_kernel=None");
    }
    kernelId = requested;
    mode = kind;
}
async function custom(file, expected, language, record) {
    if (!file || file.size < 8 || file.size > 65536)
        throw Error("Choose a Wasm v1 module up to 64 KiB");
    const code = await file.arrayBuffer();
    const sha = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", code)),
        (b) => b.toString(16).padStart(2, "0"),
    ).join("");
    if (sha !== expected) throw Error("Candidate changed");
    let voltage;
    if (record) {
        voltage = record.voltage.slice();
    } else {
        const inputs = python.runPython(
            "runtime.observations(case_id,block_id)",
        );
        try {
            voltage = Float64Array.from(inputs.toJs());
        } finally {
            inputs.destroy();
        }
    }
    const localJob = LOCAL_JOB;
    const isPython = language === "python";
    const wasmPython = record && isPython;
    if (
        language &&
        !localJob &&
        !wasmPython &&
        !(record && ["cpp", "rust"].includes(language))
    )
        throw Error("Local studio unavailable");
    const module = wasmPython ? await pythonModule() : null;
    const w = wasmPython
        ? new Worker(simulator.browser.job, { type: "module" })
        : new Worker(language && localJob ? localJob : "CANDIDATE_JOB");
    let timer;
    try {
        return await new Promise((resolve, reject) => {
            timer = setTimeout(
                () =>
                    reject(
                        Error(
                            isPython
                                ? "Python timed out"
                                : "Candidate timed out after five seconds",
                        ),
                    ),
                isPython ? 40000 : 5000,
            );
            w.onerror = () => reject(Error("Candidate worker failed"));
            w.onmessage = ({ data }) => {
                if (data.error) return reject(Error(data.error));
                if (
                    !(data.hz instanceof Float64Array) ||
                    data.hz.length !== 8001
                )
                    return reject(Error("Invalid candidate result"));
                resolve(JSON.stringify(Array.from(data.hz)));
            };
            w.postMessage({ voltage, code, python: isPython, module }, [
                voltage.buffer,
                code,
            ]);
        });
    } finally {
        clearTimeout(timer);
        w.terminate();
    }
}
self.onmessage = async ({ data }) => {
    try {
        const { kind, id, block, methods, plot } = data;
        if (data.subspace !== (data.kernel ? subspace?.sha256 : undefined))
            throw Error("Unexpected subspace kernel identity");
        if (!python) await setup(kind, data.kernel);
        if (mode !== kind || data.kernel !== kernelId)
            throw Error("Protocol changed");
        for (const [key, path, max] of [
            ["playback", "/tmp/case7.csv", 45_000_000],
            ["weights", "/tmp/pi-gru.npz", 1_000_000],
        ]) {
            if (data[key] && !python.FS.analyzePath(path).exists) {
                if (data[key].size > max || data[key].size === 0)
                    throw Error("Check local file size");
                python.FS.writeFile(
                    path,
                    new Uint8Array(await data[key].arrayBuffer()),
                );
            }
        }
        python.globals.set(
            "playback_path",
            data.playback ? "/tmp/case7.csv" : null,
        );
        python.globals.set("case_id", id);
        python.globals.set("block_id", block);
        python.globals.set("show_plot", !!plot);
        python.globals.set("selected_json", JSON.stringify(methods));
        python.globals.set("progress", (method) =>
            self.postMessage({ progress: method }),
        );
        if (kind === "panel") {
            const record = data.rust ? await generateRecord(id, block) : null;
            python.globals.set("simulation", record ?? undefined);
            const values = data.candidate
                ? await custom(
                      data.source,
                      data.candidate,
                      data.language,
                      record,
                  )
                : "null";
            python.globals.set("custom_json", values);
        }
        const raw = python.runPython(
            kind === "panel"
                ? "runtime.run(case_id, block_id, progress, show_plot, json.loads(custom_json), filters, subspace_kernel, simulation)"
                : "registry_runtime.run(case_id, block_id, json.loads(selected_json), playback_path)",
        );
        const result = JSON.parse(raw);
        if (data.language === "python" && data.candidate) {
            for (const key of ["methods", "failures"])
                result[key] = result[key].map((name) =>
                    name === "Wasm-v1" ? "Python-v1" : name,
                );
        }
        if (kernelId && subspace) result.subspace = subspace.sha256;
        self.postMessage({ result });
    } catch (error) {
        self.postMessage({ error: String(error).slice(-420) });
    }
};
