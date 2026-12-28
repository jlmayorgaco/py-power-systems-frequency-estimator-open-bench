/* Shared by the static browser and optional workstation builds. */
async function openStudio() {
    if (registry || !build.studio) return;
    const info = build.studio;
    const response = await fetch(info.file);
    const bytes = await response.arrayBuffer();
    if (!response.ok || (await digest(bytes)) !== info.sha256)
        throw Error("Mismatched studio module");
    const { instance } = await WebAssembly.instantiate(bytes, {
        env: {
            sin: Math.sin,
            cos: Math.cos,
            exp: Math.exp,
            sqrt: Math.sqrt,
            sample() {
                throw Error("Use a worker for evaluation");
            },
        },
    });
    const core = instance.exports;
    const text = (index) =>
        new TextDecoder().decode(
            new Uint8Array(
                core.memory.buffer,
                core.view(index),
                core.length(index),
            ),
        );
    const host = document.createElement("div");
    // Only the pinned, distribution-owned template is markup. Drafts are values.
    host.innerHTML = text(0);
    get("add-method").before(host);
    const field = get("studio"),
        code = get("source"),
        select = get("language");
    const drafts = { rust: text(1), cpp: text(2), python: text(3) };
    const saved = { ...drafts };
    const extensions = { rust: "rs", cpp: "cpp", python: "py" };
    const status = (message) => (get("diagnostic").textContent = message);
    if (info.browser) {
        select.replaceChildren(
            new Option("Python", "python"),
            new Option("C++", "cpp"),
            new Option("Rust example (prebuilt)", "rust"),
        );
        get("method-cost").textContent =
            "Python 3.12 has a limited standard library (25 MiB download). Each Python guest has 256 MiB of memory, 30 seconds for the code check and 40 seconds per block. Freestanding C++17 uses Clang (71 MiB, no headers). Each downloads only when selected and prepared. The Rust example is read-only. Load your own compiled Wasm v1 file below. Drafts stay in this tab.";
    }
    let language = select.value,
        pending = false,
        current = null;
    const modes = {
        rust: "text/x-rustsrc",
        cpp: "text/x-c++src",
        python: "text/x-python",
    };
    const cm = CodeMirror.fromTextArea(code, {
        inputStyle: "contenteditable",
        lineNumbers: true,
        indentUnit: 4,
        tabSize: 4,
        screenReaderLabel: "Estimator source",
        matchBrackets: true,
        lineWrapping: true,
        extraKeys: { Tab: false, "Shift-Tab": false },
    });
    // CodeMirror replaces the labeled textarea with its own focusable input.
    // Keep the accessible name and instructions on that actual input too.
    cm.getInputField().setAttribute("aria-labelledby", "source-label");
    cm.getInputField().setAttribute("role", "textbox");
    cm.getInputField().setAttribute("aria-multiline", "true");
    cm.getInputField().setAttribute(
        "aria-describedby",
        "contract editor-keyboard-help",
    );
    document.getElementById("source-label").addEventListener("click", () => cm.focus());
    // CodeMirror 5 defers reading native edits for 80 ms. Commit those
    // changes before a fast prepare, download or navigation can read stale
    // source. Leave active IME composition alone until it has ended.
    function commitNativeEdit() {
        const input = cm.display.input;
        if (input.readDOMTimeout == null || (input.composing && !input.composing.done)) return;
        clearTimeout(input.readDOMTimeout);
        input.readDOMTimeout = null;
        input.composing = null;
        input.updateFromDOM();
    }
    cm.getInputField().addEventListener("input", commitNativeEdit);
    cm.getInputField().addEventListener("compositionend", commitNativeEdit);
    const docs = Object.fromEntries(
        Object.entries(drafts).map(([key, source]) => [
            key,
            new CodeMirror.Doc(source, modes[key]),
        ]),
    );
    function lock(value) {
        field.disabled = value;
        cm.getInputField().setAttribute(
            "aria-readonly",
            String(value || (!!info.browser && language === "rust")),
        );
        cm.setOption(
            "readOnly",
            value || (!!info.browser && language === "rust"),
        );
    }
    function reset(attached) {
        current = null;
        pending = attached;
        if (attached) get("custom").value = "";
        get("custom").disabled = get("remove-custom").disabled = attached;
        status(
            attached
                ? "Draft changed. Prepare it before running."
                : "Example only · 16 controls selected",
        );
        configure();
    }
    function choose() {
        language = select.value;
        cm.swapDoc(docs[language]);
        lock(false);
    }
    choose();
    status("Example only · 16 controls selected");
    select.onchange = () => {
        choose();
        reset(true);
    };
    cm.on("change", () => {
        if (!pending || current) reset(true);
        else status("Draft changed. Prepare it before running.");
    });
    const downloaded = {};
    function requestSourceDownload(key) {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(
            new Blob([docs[key].getValue()], { type: "text/plain" }),
        );
        a.download = "method." + extensions[key];
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
        downloaded[key] = docs[key].getValue();
    }
    function saveSource() {
        requestSourceDownload(language);
        status("Source download requested. Check the file before leaving.");
    }
    get("save-code").onclick = saveSource;

    // Keep navigation in this tab private: drafts live only in this page's
    // memory. Offer an explicit file download, discard, or cancel before an
    // internal link leaves the page. Reloads and cross-document navigation
    // keep the browser’s beforeunload protection.
    const leave = document.createElement("dialog");
    leave.className = "studio-leave";
    leave.setAttribute("aria-labelledby", "studio-leave-title");
    leave.innerHTML = `<h2 id="studio-leave-title">Unsaved source</h2>
        <p>Your edited source is only in this tab. Save a source file before leaving, discard the edits, or stay here.</p>
        <div class="studio-tools" data-save-drafts></div>
        <div class="studio-tools"><button type="button" data-leave="discard">Discard and leave</button>
        <button type="button" data-leave="cancel">Cancel</button></div>`;
    document.body.append(leave);
    let pendingNavigation = null;
    let pendingTraversalKey = null;
    const isDirty = () => Object.entries(docs).some(
        ([key, doc]) => doc.getValue() !== saved[key],
    );
    function navigate(href) {
        Object.entries(docs).forEach(([key, doc]) => {
            saved[key] = doc.getValue();
        });
        pendingNavigation = null;
        if (pendingTraversalKey !== null && window.navigation) {
            const key = pendingTraversalKey;
            pendingTraversalKey = null;
            window.navigation.traverseTo(key);
        } else if (href === location.href) location.reload();
        else location.assign(href);
    }
    function showLeave(href) {
        pendingNavigation = href;
        const saveButtons = leave.querySelector("[data-save-drafts]");
        saveButtons.replaceChildren();
        let allRequested = true;
        Object.entries(docs).forEach(([key, doc]) => {
            if (doc.getValue() === saved[key]) return;
            if (downloaded[key] !== doc.getValue()) allRequested = false;
            const button = document.createElement("button");
            button.type = "button";
            button.dataset.leave = "save:" + key;
            button.textContent = "Download " + ({ cpp: "C++", python: "Python", rust: "Rust" }[key]) + " source";
            saveButtons.append(button);
        });
        const confirm = document.createElement("button");
        confirm.type = "button";
        confirm.dataset.leave = "continue";
        confirm.textContent = "I saved the files. Leave studio";
        confirm.disabled = !allRequested;
        saveButtons.append(confirm);
        if (!leave.open) leave.showModal();
        leave.querySelector('[data-leave="cancel"]').focus();
    }
    leave.addEventListener("click", (event) => {
        const action = event.target.closest("[data-leave]")?.dataset.leave;
        if (action?.startsWith("save:")) {
            const key = action.slice(5);
            requestSourceDownload(key);
            showLeave(pendingNavigation);
        } else if (action === "continue" || action === "discard") {
            const href = pendingNavigation;
            if (href) navigate(href);
        } else if (action === "cancel") {
            pendingNavigation = null;
            pendingTraversalKey = null;
            leave.close();
        }
    });
    document.addEventListener("click", (event) => {
        const link = event.target instanceof Element
            ? event.target.closest("a[href]") : null;
        if (!link || event.defaultPrevented || event.button !== 0 ||
            event.metaKey || event.ctrlKey || event.shiftKey || event.altKey ||
            link.target || link.hasAttribute("download")) return;
        const next = new URL(link.href, location.href);
        if (next.origin !== location.origin || !isDirty()) return;
        event.preventDefault();
        showLeave(next.href);
    });
    let guardedURL = location.href;
    if (window.navigation)
        window.navigation.addEventListener("navigate", (event) => {
            if (event.navigationType !== "traverse" || !event.canIntercept || !isDirty()) return;
            event.preventDefault();
            pendingTraversalKey = event.destination.key;
            showLeave(event.destination.url);
        });
    window.__ofbStudioHashChange = () => {
        const destination = location.href;
        if (isDirty()) {
            history.replaceState(history.state, "", guardedURL);
            pendingNavigation = destination;
            showLeave(destination);
            return true;
        }
        guardedURL = destination;
        return false;
    };
    leave.addEventListener("cancel", () => {
        pendingNavigation = null;
        pendingTraversalKey = null;
    });
    window.addEventListener("beforeunload", (event) => {
        if (!isDirty()) return;
        event.preventDefault();
        event.returnValue = "";
    });
    get("detach").onclick = () => reset(false);
    get("prepare").onclick = async () => {
        const restoreFocus = document.activeElement === get("prepare");
        reset(true);
        lock(true);
        status("Preparing on this computer…");
        try {
            const source = new TextEncoder().encode(cm.getValue());
            if (!cm.getValue().trim() || source.length > 65536)
                throw Error("Use 1 to 65,536 bytes of source.");
            const data = info.browser
                ? await checkBrowserSource(source, info.browser, language)
                : await workstationSource(source, language, info);
            if (language !== "python" && !WebAssembly.validate(data))
                throw Error("Invalid compiled module");
            const label = language === "python" ? "Python-v1" : "Wasm-v1";
            current = {
                label,
                file: new File([data], "candidate"),
                identity: {
                    language,
                    source_sha256: await digest(source),
                    runtime_sha256: info.runtime,
                    studio_sha256: info.sha256,
                    review: "unverified",
                },
            };
            pending = false;
            status(
                "Prepared · " +
                    language +
                    " · " +
                    current.identity.source_sha256.slice(0, 12) +
                    " · Method 17",
            );
            await configure();
        } catch (error) {
            status(String(error));
        } finally {
            lock(running);
            if (restoreFocus && document.activeElement === document.body)
                get("prepare").focus({ preventScroll: true });
        }
    };
    const references = document.createElement("details");
    const title = document.createElement("summary");
    title.textContent = "Data sources and review limits";
    const details = document.createElement("p");
    details.textContent =
        "Paired study · " +
        cases.length +
        " conditions · " +
        controls.length +
        " controls · " +
        engine.slice(0, 12) +
        ". The separate estimator catalog contains " +
        build.catalog.methods.length +
        " methods and " +
        build.catalog.scenarios.length +
        " scenarios. The " +
        info.screen_edition +
        " screening module (" +
        info.screen_sha256.slice(0, 12) +
        ") uses a different reporting grid. It is not applied to this study.";
    references.append(title, details);
    field.after(references);
    const review = document.createElement("button");
    review.type = "button";
    review.id = "save-review";
    review.hidden = true;
    review.textContent = "Save review file";
    get("download").after(review);
    const reviewNote = document.createElement("p");
    reviewNote.hidden = true;
    reviewNote.textContent =
        "The review file contains method and input identifiers, scores, coverage and failures. It excludes source code and traces. It stays unverified until independent review.";
    get("notice").after(reviewNote);
    review.onclick = () => {
        if (!plan.studio || running || restoring || results.size !== total())
            return;
        const records = visibleRows().map((row) => {
            const { case: id, block, input_sha256, failures, scores } = row;
            const window = (key, size) => ({
                shared_samples: Math.round(scores[key + "_shared"][0] * size),
                rmse_mhz: scores[key],
            });
            return {
                case: id,
                block,
                input_sha256,
                failures,
                onset: window("onset", 200),
                post: window("post", 5000),
                late: window("late", 2000),
            };
        });
        const content = JSON.stringify({
            schema: "ofb-studio-review-v1",
            plan,
            records,
        });
        const link = document.createElement("a");
        link.href = URL.createObjectURL(
            new Blob([content], { type: "application/json" }),
        );
        link.download = "ofb-review-" + plan.candidate.slice(0, 12) + ".json";
        link.click();
        setTimeout(() => URL.revokeObjectURL(link.href), 1000);
    };
    return {
        allowReview(ready) {
            review.hidden = reviewNote.hidden = !ready;
        },
        get current() {
            return current;
        },
        get pending() {
            return pending;
        },
        lock(value) {
            lock(value);
            get("custom").disabled = get("remove-custom").disabled =
                value || !!current || pending;
        },
        evaluations: core.evaluations,
        // This single-threaded instance is used only by the page controller.
        queue: info.browser ? core : null,
    };
}

async function workstationSource(source, language, info) {
    const response = await fetch("/prepare/" + language, {
        method: "POST",
        redirect: "error",
        headers: {
            "Content-Type": "application/octet-stream",
            "X-OFB-Studio": info.runtime,
        },
        body: source,
        signal: AbortSignal.timeout(35000),
    });
    if (!response.ok) throw Error((await response.text()).slice(0, 1200));
    return language === "python" ? source : await response.arrayBuffer();
}
async function checkBrowserSource(source, browser, language) {
    if (language === "rust") {
        const info = browser.example;
        if ((await digest(source)) !== info.source_sha256)
            throw Error(
                "Only the bundled Rust example is precompiled. Load another Wasm v1 file below.",
            );
        const response = await fetch(info.file, { redirect: "error" });
        const bytes = await response.arrayBuffer();
        if (!response.ok || (await digest(bytes)) !== info.sha256)
            throw Error("Rust example integrity check failed");
        return bytes;
    }
    if (language === "cpp") {
        const worker = new Worker(browser.compiler, { type: "module" });
        let timer;
        try {
            return await new Promise((resolve, reject) => {
                timer = setTimeout(
                    () => reject(Error("C++ compilation timed out")),
                    120000,
                );
                worker.onmessage = ({ data }) =>
                    data.wasm ? resolve(data.wasm) : reject(Error(data.error));
                worker.onerror = () =>
                    reject(Error("C++ compiler unavailable"));
                worker.postMessage(source);
            });
        } finally {
            clearTimeout(timer);
            worker.terminate();
        }
    }
    const response = await fetch(browser.python.file, { redirect: "error" });
    const bytes = await response.arrayBuffer();
    if (!response.ok || (await digest(bytes)) !== browser.python.sha256)
        throw Error("Interpreter integrity check failed");
    const module = await WebAssembly.compile(bytes);
    const worker = new Worker(browser.job, { type: "module" });
    let timer;
    try {
        await new Promise((resolve, reject) => {
            timer = setTimeout(
                () => reject(Error("Python check timed out")),
                30000,
            );
            worker.onmessage = ({ data }) =>
                data.ready ? resolve() : reject(Error(data.error));
            worker.onerror = () => reject(Error("Python worker unavailable"));
            worker.postMessage({ module, code: source.buffer });
        });
    } finally {
        clearTimeout(timer);
        worker.terminate();
    }
    return source;
}
