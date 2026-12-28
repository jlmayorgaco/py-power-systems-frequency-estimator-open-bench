/* This bridge is only included in a local Studio build. */
async function openStudio() {
    if (registry || !build.studio) return;
    const info = build.studio;
    const response = await fetch(info.file);
    const bytes = await response.arrayBuffer();
    if (!response.ok || (await digest(bytes)) !== info.sha256)
        throw Error("Mismatched studio module");
    const { instance } = await WebAssembly.instantiate(bytes, {
        env: {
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
    const extensions = { rust: "rs", cpp: "cpp", python: "py" };
    const status = (message) => (get("diagnostic").textContent = message);
    let language = select.value,
        pending = false,
        current = null;
    const modes = {
        rust: "text/x-rustsrc",
        cpp: "text/x-c++src",
        python: "text/x-python",
    };
    const cm = CodeMirror.fromTextArea(code, {
        lineNumbers: true,
        indentUnit: 4,
        tabSize: 4,
        screenReaderLabel: "Estimator source",
        matchBrackets: true,
        lineWrapping: true,
        extraKeys: { Tab: false, "Shift-Tab": false },
    });
    const docs = Object.fromEntries(
        Object.entries(drafts).map(([key, source]) => [
            key,
            new CodeMirror.Doc(source, modes[key]),
        ]),
    );
    function lock(value) {
        field.disabled = value;
        cm.setOption("readOnly", value);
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
    get("save-code").onclick = () => {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(
            new Blob([cm.getValue()], { type: "text/plain" }),
        );
        a.download = "method." + extensions[language];
        a.click();
        setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    };
    get("detach").onclick = () => reset(false);
    get("prepare").onclick = async () => {
        reset(true);
        lock(true);
        status("Preparing on this computer…");
        try {
            const source = new TextEncoder().encode(cm.getValue());
            if (!cm.getValue().trim() || source.length > 65536)
                throw Error("Use 1 to 65,536 bytes of source.");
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
            if (!response.ok)
                throw Error((await response.text()).slice(0, 1200));
            const data =
                language === "python" ? source : await response.arrayBuffer();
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
    };
}
