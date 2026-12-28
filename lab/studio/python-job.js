/* Disposable module worker. The guest has three in-memory descriptors, no preopens.
   No browser object, JS/Python bridge, reference signal or case ID enters Python. */
import { WASI, File, OpenFile, ConsoleStdout, wasi } from "./WASI_SHIM";

// The shim's read-only file still supports allocation and resizing. Standard
// input must remain exactly the length of the source and voltage payload.
class FixedInput extends OpenFile {
    fd_allocate() {
        return wasi.ERRNO_BADF;
    }
    fd_filestat_set_size() {
        return wasi.ERRNO_BADF;
    }
}

const program = STUDIO_GUEST;
const samples = 8001;
self.onmessage = async ({ data: { module, code, voltage } }) => {
    try {
        const check = voltage === undefined;
        if (
            !(module instanceof WebAssembly.Module) ||
            !(code instanceof ArrayBuffer) ||
            !code.byteLength ||
            code.byteLength > 65536 ||
            (!check &&
                (!(voltage instanceof Float64Array) ||
                    voltage.length !== samples))
        )
            throw Error("Invalid interpreter input");
        const bytes = new Uint8Array(
            4 + code.byteLength + (check ? 0 : samples * 8),
        );
        const view = new DataView(bytes.buffer);
        view.setUint32(0, code.byteLength, true);
        bytes.set(new Uint8Array(code), 4);
        if (!check)
            voltage.forEach((v, i) =>
                view.setFloat64(4 + code.byteLength + 8 * i, v, true),
            );
        const stdout = new Uint8Array(check ? 0 : samples * 8);
        const stderr = new Uint8Array(4096);
        let count = 0,
            diagnostic = 0;
        const wasi = new WASI(
            ["python", "-I", "-S", "-c", program, check ? "check" : "run"],
            [],
            [
                new FixedInput(new File(bytes, { readonly: true })),
                new ConsoleStdout((chunk) => {
                    if (chunk.length + count > stdout.length)
                        throw Error("Unexpected output length");
                    stdout.set(chunk, count);
                    count += chunk.length;
                }),
                new ConsoleStdout((chunk) => {
                    if (chunk.length + diagnostic > stderr.length)
                        throw Error("Excessive diagnostic output");
                    stderr.set(chunk, diagnostic);
                    diagnostic += chunk.length;
                }),
            ],
            { debug: false },
        );
        const instance = await WebAssembly.instantiate(module, {
            wasi_snapshot_preview1: wasi.wasiImport,
        });
        if (wasi.start(instance) !== 0)
            throw Error(
                new TextDecoder()
                    .decode(stderr.subarray(0, diagnostic))
                    .slice(-500) || "Interpreter stopped",
            );
        if (check) {
            self.postMessage({ ready: true });
            return;
        }
        if (count !== stdout.length) throw Error("Incomplete Python trace");
        const output = new DataView(stdout.buffer);
        const hz = Float64Array.from({ length: samples }, (_, i) =>
            output.getFloat64(i * 8, true),
        );
        if (hz.some((v) => Math.abs(v) > 1e6))
            throw Error("Invalid Python frequency");
        self.postMessage({ hz }, [hz.buffer]);
    } catch (error) {
        self.postMessage({ error: String(error).slice(-520) });
    }
};
