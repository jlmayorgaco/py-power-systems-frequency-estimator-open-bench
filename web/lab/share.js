/* This page holds no GitHub credentials. The last deliberate click opens GitHub. */
(() => {
    const el = (id) => document.getElementById(id);
    const form = el("share"),
        consent = el("consent"),
        submit = el("submit");
    let summary;
    function prepare() {
        consent.checked = false;
        submit.disabled = true;
        const index = el("report-method").selectedIndex;
        const candidate = summary.candidate || summary.spec;
        const report = {
            schema: "ofb-submission-v1",
            status: "unverified",
            protocol: summary.protocol,
            engine: summary.engine,
            scenario: summary.scenario,
            scope: "one-condition",
            unique_inputs: summary.uniqueInputs ?? null,
            conditions: summary.conditions,
            blocks_per_condition: summary.blocks,
            method: summary.methods[index],
            compared: summary.methods,
            eligible_blocks: summary.valid,
            withheld_blocks: summary.blocks - summary.valid,
            failed_evaluations: summary.failures,
            mean_block_rmse_hz: summary.scores[index],
            license: el("report-license").value,
            ...(candidate ? { candidate } : {}),
            ...(summary.protocol === "registry-web-v1"
                ? { minimum_shared_fraction: summary.minimumShared }
                : {}),
        };
        el("summary").textContent = JSON.stringify(report, null, 2);
        consent.disabled =
            report.method === "Baseline_Passthrough" ||
            !Number.isFinite(report.mean_block_rmse_hz) ||
            report.eligible_blocks < 1;
    }
    addEventListener("ofb-results", ({ detail }) => {
        form.hidden = true;
        form.open = false;
        consent.checked = false;
        submit.disabled = true;
        summary = detail;
        el("summary").textContent = "";
        if (!summary || !summary.valid || !summary.scores.some(Number.isFinite))
            return;
        el("report-method").replaceChildren(
            ...summary.methods.map((name) => new Option(name, name)),
        );
        el("report-method").selectedIndex = summary.scores.findLastIndex(
            Number.isFinite,
        );
        prepare();
        form.hidden = false;
    });
    el("report-method").onchange = el("report-license").onchange = prepare;
    consent.onchange = () => {
        submit.disabled = !consent.checked || consent.disabled;
    };
    submit.onclick = () => {
        if (form.hidden || !summary || !consent.checked || consent.disabled)
            return;
        const text = el("summary").textContent;
        const draft = new URL(
            "https://github.com/jlmayorgaco/py-power-systems-frequency-estimator-open-bench/issues/new",
        );
        draft.searchParams.set("template", "lab_result.md");
        draft.searchParams.set(
            "title",
            "[Unverified result] " +
                summary.protocol +
                " · " +
                summary.scenario +
                " · " +
                el("report-method").value,
        );
        draft.searchParams.set(
            "body",
            "Public summary for review (#243). Independent reproduction pending.\n\n```json\n" +
                text +
                "\n```",
        );
        if (draft.href.length > 7500)
            throw Error("Summary exceeds the sharing limit");
        window.open(draft.href, "_blank", "noopener,noreferrer");
        consent.checked = false;
        submit.disabled = true;
    };
})();
