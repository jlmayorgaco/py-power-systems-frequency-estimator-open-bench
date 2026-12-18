/* Portable candidate ABI v1. Load only in a disposable, time-limited worker. */
(function (root) {
  "use strict";
  const MAX_BYTES = 1024 * 1024;
  const MAX_PAGES = 256; // 16 MiB, 64 KiB pages

  function inspect(bytes) {
    let p = 8;
    const fail = () => { throw new Error("Unsupported candidate Wasm"); };
    if (bytes.length < 8 || bytes.length > MAX_BYTES ||
        ![0,97,115,109,1,0,0,0].every((v,i) => bytes[i] === v)) fail();
    function u32(end) {
      let value = 0;
      for (let shift = 0; shift < 35; shift += 7) {
        if (p >= end) fail();
        const b = bytes[p++];
        if (shift === 28 && (b & 0xf0)) fail();
        value += (b & 127) * 2 ** shift;
        if (!(b & 128)) return value;
      }
      fail();
    }
    function byte(end) { if (p >= end) fail(); return bytes[p++]; }
    function name(end) {
      const n = u32(end);
      if (p+n > end) fail();
      const s = new TextDecoder("utf-8", {fatal:true}).decode(bytes.subarray(p,p+n));
      p += n;
      return s;
    }
    const types = [], funcs = [], exports = new Map();
    while (p < bytes.length) {
      const id = byte(bytes.length), n = u32(bytes.length), end = p+n;
      if (end > bytes.length) fail();
      if (id === 1) {
        const count = u32(end);
        for (let i=0; i<count; i++) {
          if (byte(end) !== 0x60) fail();
          const args = [], results = [];
          let k = u32(end);
          while (k--) args.push(byte(end));
          k = u32(end);
          while (k--) results.push(byte(end));
          types.push([args,results]);
        }
      } else if (id === 2 || id === 4 || id === 8 || id === 9 || id === 13) {
        // No imports, tables, start functions, elements or tags.
        if (id === 8 || u32(end) !== 0) fail();
      } else if (id === 3) {
        let count = u32(end);
        while (count--) funcs.push(u32(end));
      } else if (id === 5) {
        const count = u32(end);
        if (count > 1) fail();
        if (count) {
          if (u32(end) !== 1) fail(); // maximum required, no shared or memory64
          const min = u32(end), max = u32(end);
          if (min !== max || max > MAX_PAGES) fail();
        }
      } else if (id === 7) {
        let count = u32(end);
        while (count--) {
          const key = name(end), kind = byte(end), index = u32(end);
          if (exports.has(key)) fail();
          exports.set(key,[kind,index]);
        }
      } else {
        // Code, globals and data are validated by the Wasm engine.
        if (![0,6,10,11,12].includes(id)) fail();
        p = end;
      }
      if (p !== end) fail();
    }
    const expected = {version:[[],[0x7f]], reset:[[],[]], step:[[0x7c,0x7c],[0x7c]]};
    for (const [key, sig] of Object.entries(expected)) {
      const exp = exports.get(key);
      if (!exp || exp[0] !== 0 || JSON.stringify(types[funcs[exp[1]]]) !== JSON.stringify(sig)) fail();
    }
    for (const [key,[kind]] of exports) {
      if (!Object.hasOwn(expected, key) && !(key === "memory" && kind === 2)) fail();
    }
  }

  async function createCandidate(input) {
    const bytes = input instanceof Uint8Array ? new Uint8Array(input) : new Uint8Array(input);
    inspect(bytes);
    const module = await WebAssembly.compile(bytes);
    if (WebAssembly.Module.imports(module).length) throw new Error("Imports forbidden");
    const instance = await WebAssembly.instantiate(module, {});
    const e = instance.exports;
    if (e.version() !== 1) throw new Error("Unsupported candidate ABI");
    e.reset();
    let last = null;
    const reset = () => { e.reset(); last = null; };
    const step = (v,t) => {
      if (typeof v !== "number" || typeof t !== "number" ||
          !Number.isFinite(v) || !Number.isFinite(t) || (last !== null && t <= last)) {
        reset();
        return NaN;
      }
      last = t;
      const value = e.step(v,t);
      if (!Number.isFinite(value) && !Number.isNaN(value)) throw new Error("Infinite candidate output");
      return value;
    };
    return Object.freeze({version:1, reset, step});
  }
  root.createCandidate = createCandidate;
})(globalThis);
