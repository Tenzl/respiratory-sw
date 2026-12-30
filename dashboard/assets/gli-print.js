const gliReviewPrefix = "spirometry-gli-review.";
let gliReviewBatch;

window.gliSetReviewBatch = batch => {
    if (gliReviewBatch === batch) return;
    gliReviewBatch = batch;
    try {
        for (const key of Object.keys(sessionStorage)) {
            if (key.startsWith(gliReviewPrefix) || key.startsWith("_dash_persistence.gli-")) {
                sessionStorage.removeItem(key);
            }
        }
    } catch {}
};

function gliBuildFields() {
    const host = document.querySelector(".gli-fields");
    const key = host?.dataset.reviewKey;
    const fields = host?.dataset.fields;
    if (!fields || key !== window.gliSelectedReview || host.gliFields === fields) return;
    host.gliFields = fields;
    const storageKey = gliReviewPrefix + key;
    const values = JSON.parse(sessionStorage.getItem(storageKey) || "{}");
    const element = (tag, text) => {
        const node = document.createElement(tag);
        if (text !== undefined) node.textContent = text;
        return node;
    };
    const controls = JSON.parse(fields).map(field => {
        const id = "gli-field-" + key + "-" + field.key;
        const group = element(field.choices ? "fieldset" : "div");
        const save = value => {
            if (!host.isConnected || key !== window.gliSelectedReview || host.gliFields !== fields) return;
            values[field.key] = value;
            sessionStorage.setItem(storageKey, JSON.stringify(values));
        };
        if (field.choices) {
            group.className = "gli-" + field.key;
            group.append(element("legend", field.label));
            for (const [value, text] of field.choices) {
                const input = element("input");
                input.type = field.kind;
                input.name = id;
                input.value = value;
                input.checked = field.kind === "radio" ? values[field.key] === value
                    : (values[field.key] || []).includes(value);
                input.addEventListener("change", () => save(field.kind === "radio" ? value
                    : Array.from(group.querySelectorAll("input:checked"), item => item.value)));
                const label = element("label");
                label.append(input, document.createTextNode(" " + text));
                group.append(label);
            }
        } else {
            const label = element("label", field.label);
            label.htmlFor = id;
            const input = element(field.kind === "textarea" ? "textarea" : "input");
            input.id = id;
            input.className = "gli-" + field.key;
            if (field.kind === "text") input.type = "text";
            input.autocomplete = "off";
            input.value = values[field.key] || "";
            input.addEventListener("input", () => save(input.value));
            group.append(label, input);
        }
        return group;
    });
    host.replaceChildren(...controls);
}

if (typeof MutationObserver !== "undefined") {
    new MutationObserver(gliBuildFields).observe(document.documentElement, {
        childList: true, subtree: true, attributes: true, attributeFilter: ["data-fields", "data-review-key"],
    });
}

function gliPrintReady() {
    const selected = window.gliSelectedReview ?? document.getElementById("gli-selection")?.dataset.reviewKey;
    if (!selected || selected !== document.getElementById("gli-review-identity")?.dataset.reviewKey) return false;
    const fields = document.querySelector?.(".gli-fields");
    if (fields && (fields.dataset.reviewKey !== selected || fields.gliFields !== fields.dataset.fields)) return false;
    const chartIds = ["fv-graph", "vt-graph"];
    if (!document.getElementById("svc-card")?.hidden) chartIds.push("svc-graph");
    return chartIds.every(id =>
        document.getElementById(id)?.querySelector(".js-plotly-plot")?.layout?.meta?.reviewKey === selected
    );
}

window.addEventListener("beforeprint", () => {
    const ready = gliPrintReady();
    document.body.toggleAttribute("data-gli-print-blocked", !ready);
    document.getElementById("gli-page-header")?.remove();
    if (!ready) return;
    const header = document.querySelector(".gli-print-patient")?.textContent || "";
    const escaped = Array.from(header, char => "\\" + char.codePointAt(0).toString(16) + " ").join("");
    const style = document.createElement("style");
    style.id = "gli-page-header";
    style.textContent = '@page { @top-left { content: "' + escaped + '"; font-size: 10pt; } }';
    document.head.append(style);
    const output = document.getElementById("gli-print-review");
    if (!output) return;

    const fields = output.parentElement.querySelector(".gli-edit");
    const review = document.createElement("dl");
    function append(label, value) {
        const term = document.createElement("dt");
        term.textContent = label;
        const detail = document.createElement("dd");
        detail.textContent = value || output.dataset.empty;
        review.append(term, detail);
    }
    for (const field of fields.querySelectorAll("fieldset")) {
        const choices = Array.from(field.querySelectorAll("input:checked"), input =>
            input.closest("label").textContent.trim()
        );
        append(field.querySelector("legend").textContent, choices.join(", "));
    }
    for (const label of fields.querySelectorAll("label[for]")) {
        append(label.textContent, document.getElementById(label.htmlFor)?.value);
    }
    output.replaceChildren(review);

    for (const chart of document.querySelectorAll("#charts-section .chart-body")) {
        chart.querySelector(".gli-print-chart")?.remove();
        if (chart.closest(".chart-tile:is(.is-empty, [hidden])")) continue;
        const layers = chart.querySelectorAll(".svg-container > svg.main-svg");
        if (!layers.length) continue;
        const width = Number(layers[0].getAttribute("width"));
        const height = Number(layers[0].getAttribute("height"));
        if (!width || !height) continue;

        const graphic = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        graphic.setAttribute("class", "gli-print-chart");
        graphic.setAttribute("viewBox", `0 0 ${width} ${height}`);
        for (const layer of layers) {
            const copy = layer.cloneNode(true);
            copy.style.position = "static";
            graphic.append(copy);
        }
        chart.append(graphic);
    }
});

window.addEventListener("afterprint", () => {
    document.body.removeAttribute("data-gli-print-blocked");
    document.getElementById("gli-page-header")?.remove();
});

document.addEventListener("click", event => {
    if (event.target.id !== "gli-print") return;
    if (!gliPrintReady()) {
        window.alert?.(event.target.dataset?.wait);
        return;
    }
    window.print();
});

document.addEventListener("click", event => {
    const button = event.target.closest?.(".gli-legend-item");
    if (!button) return;
    const {chart, kind, series} = button.dataset;
    const plot = document.getElementById(chart)?.querySelector(".js-plotly-plot");
    if (!plot || !window.Plotly) return;
    const visible = button.getAttribute("aria-pressed") === "false";
    if (kind === "trace") {
        const indices = plot.data.flatMap((trace, index) => trace.name === series ? [index] : []);
        window.Plotly.restyle(plot, {visible}, indices);
    } else {
        const index = plot.layout.shapes.findIndex(shape => shape.name === series);
        if (index >= 0) window.Plotly.relayout(plot, {[`shapes[${index}].visible`]: visible});
    }
    button.setAttribute("aria-pressed", String(visible));
});
