// Chart.js helpers for the dashboard and reports.
window.CT = window.CT || {};
CT.data = function (id) {
    var el = document.getElementById(id);
    return el ? JSON.parse(el.textContent) : null;
};
CT.palette = {
    status: ["#6c7a96", "#0d6efd", "#0aa2c0", "#198754", "#dc3545", "#343a40", "#20c997"],
    series: ["#2f5fd0", "#20a36b", "#e0a100", "#dc3545", "#7b5cd6", "#0aa2c0", "#d9468f", "#6c7a96"],
};
CT.base = function () {
    return {
        responsive: true,
        maintainAspectRatio: false,
        plugins: { legend: { position: "bottom", labels: { boxWidth: 12, usePointStyle: true } } },
    };
};
CT.empty = function (canvas, data, values) {
    if (!data || !values || !values.some(function (v) { return v > 0; })) {
        canvas.parentElement.innerHTML = '<div class="ct-empty"><i class="bi bi-bar-chart"></i><div>No data yet</div></div>';
        return true;
    }
    return false;
};
CT.charts = {
    status: function (id, data) {
        var canvas = document.getElementById(id);
        if (!canvas || CT.empty(canvas, data, data && data.values)) return;
        new Chart(canvas, {
            type: "doughnut",
            data: { labels: data.labels, datasets: [{ data: data.values, backgroundColor: CT.palette.status, borderWidth: 2 }] },
            options: Object.assign(CT.base(), { cutout: "62%" }),
        });
    },
    bar: function (id, data, label) {
        var canvas = document.getElementById(id);
        if (!canvas || CT.empty(canvas, data, data && data.values)) return;
        new Chart(canvas, {
            type: "bar",
            data: { labels: data.labels, datasets: [{ label: label, data: data.values, backgroundColor: CT.palette.series, borderRadius: 6 }] },
            options: Object.assign(CT.base(), {
                indexAxis: "y",
                plugins: { legend: { display: false } },
                scales: { x: { beginAtZero: true, ticks: { precision: 0 } } },
            }),
        });
    },
    trend: function (id, data) {
        var canvas = document.getElementById(id);
        if (!canvas || CT.empty(canvas, data, data && data.due.concat(data.completed))) return;
        new Chart(canvas, {
            type: "bar",
            data: {
                labels: data.labels,
                datasets: [
                    { type: "line", label: "Completed", data: data.completed, borderColor: "#20a36b", backgroundColor: "#20a36b", tension: .3, fill: false },
                    { type: "bar", label: "Due", data: data.due, backgroundColor: "rgba(47,95,208,.25)", borderRadius: 6 },
                ],
            },
            options: Object.assign(CT.base(), { scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } }),
        });
    },
    analyst: function (id, data) {
        var canvas = document.getElementById(id);
        if (!canvas || !data || !data.labels.length) {
            if (canvas) canvas.parentElement.innerHTML = '<div class="ct-empty"><i class="bi bi-people"></i><div>No analysts yet</div></div>';
            return;
        }
        new Chart(canvas, {
            type: "bar",
            data: {
                labels: data.labels,
                datasets: [
                    { label: "Open", data: data.open, backgroundColor: "#2f5fd0", borderRadius: 4 },
                    { label: "Overdue", data: data.overdue, backgroundColor: "#dc3545", borderRadius: 4 },
                    { label: "Completed", data: data.completed, backgroundColor: "#20a36b", borderRadius: 4 },
                ],
            },
            options: Object.assign(CT.base(), {
                scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true, ticks: { precision: 0 } } },
            }),
        });
    },
};
