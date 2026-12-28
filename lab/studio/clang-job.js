/* This isolated compiler accepts one text file. No compiler flags or URLs come from the draft. */
// Import the compiler only after installing the verifier. The bundle captures fetch on load.
const expected = CLANG_ASSETS;
const fetchArtifact = globalThis.fetch.bind(globalThis);
globalThis.fetch = async (resource) => {
    const url = new URL(resource, self.location.href);
    const name = url.pathname.split("/").pop();
    if (
        !Object.hasOwn(expected, name) ||
        url.href !== new URL(name, self.location.href).href
    )
        throw Error("Unexpected compiler asset");
    const result = await fetchArtifact(url, { redirect: "error" });
    const bytes = await result.arrayBuffer();
    const actual = Array.from(
        new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)),
        (b) => b.toString(16).padStart(2, "0"),
    ).join("");
    if (!result.ok || actual !== expected[name])
        throw Error("Invalid compiler artifact");
    return new Response(bytes, {
        headers: { "Content-Type": "application/wasm" },
    });
};
self.onmessage = async ({ data }) => {
    let message = "";
    try {
        if (
            !(data instanceof Uint8Array) ||
            !data.length ||
            data.length > 65536
        )
            throw Error("Invalid C++ source");
        const { runClang } = await import("./CLANG_BUNDLE");
        const files = await runClang(
            [
                "clang++",
                "--target=wasm32-unknown-unknown",
                "-std=c++17",
                "-O2",
                "-nostdlib",
                "-nostdinc",
                "-fno-exceptions",
                "-fno-rtti",
                "-fno-fast-math",
                "-ffp-contract=off",
                "candidate.cpp",
                "-o",
                "candidate.wasm",
                "-Wl,--no-entry,--export=version,--export=reset,--export=step,--export-memory,--initial-memory=131072,--max-memory=131072,--strip-all",
            ],
            { "candidate.cpp": data },
            {
                stderr: (chunk) => {
                    if (chunk && message.length < 2000)
                        message += new TextDecoder().decode(
                            chunk.subarray(0, 2000),
                        );
                },
                stdout: () => {},
                decodeASCII: false,
            },
        );
        const wasm = files["candidate.wasm"];
        if (!(wasm instanceof Uint8Array) || wasm.length > 65536)
            throw Error("Expected an import-free Wasm v1 module up to 64 KiB");
        const module = await WebAssembly.compile(wasm);
        if (WebAssembly.Module.imports(module).length)
            throw Error("Unresolved imports");
        self.postMessage({ wasm }, [wasm.buffer]);
    } catch (error) {
        self.postMessage({ error: (message || String(error)).slice(0, 1800) });
    }
};
