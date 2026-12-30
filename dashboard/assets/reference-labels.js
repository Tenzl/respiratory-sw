(() => {
    const selector = "#fv-graph .js-plotly-plot, #vt-graph .js-plotly-plot, #svc-graph .js-plotly-plot";
    const observed = new WeakSet();

    function fitLabels(plot) {
        const background = plot.querySelector(".draglayer .nsewdrag");
        if (!background) return;
        const bounds = background.getBoundingClientRect();
        if (!bounds.width || !bounds.height) return;
        const labels = [...plot.querySelectorAll(".infolayer .annotation")].filter(label => {
            const index = Number(label.dataset.index);
            return plot.layout?.annotations?.[index]?.name === "gli-reference";
        });
        for (const label of labels) label.style.removeProperty("translate");
        const positions = labels.map(label => label.getBoundingClientRect());
        labels.forEach((label, index) => {
            const box = positions[index];
            const x = Math.max(bounds.left + 1 - box.left, Math.min(0, bounds.right - 1 - box.right));
            const y = Math.max(bounds.top + 1 - box.top, Math.min(0, bounds.bottom - 1 - box.bottom));
            if (x || y) label.style.translate = `${x}px ${y}px`;
        });
    }

    let frame;
    const resize = new ResizeObserver(schedule);
    function schedule() {
        if (frame !== undefined) return;
        frame = requestAnimationFrame(() => {
            frame = undefined;
            for (const plot of document.querySelectorAll(selector)) {
                if (!observed.has(plot) && typeof plot.on === "function") {
                    observed.add(plot);
                    resize.observe(plot);
                    plot.on("plotly_afterplot", schedule);
                }
                fitLabels(plot);
            }
        });
    }

    new MutationObserver(schedule).observe(document.documentElement, {childList: true, subtree: true});
    document.fonts.ready.then(schedule);
    schedule();
})();
