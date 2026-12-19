// ComplyTrack UI helpers (no framework)
document.addEventListener("DOMContentLoaded", function () {
    // Confirm dialogs: <form data-confirm="..."> or <button data-confirm="...">
    document.querySelectorAll("form[data-confirm]").forEach(function (form) {
        form.addEventListener("submit", function (e) {
            if (!window.confirm(form.dataset.confirm)) e.preventDefault();
        });
    });
    document.querySelectorAll("button[data-confirm], a[data-confirm]").forEach(function (el) {
        el.addEventListener("click", function (e) {
            if (!window.confirm(el.dataset.confirm)) e.preventDefault();
        });
    });

    // Progress form: show the completion date only when it is needed.
    var status = document.getElementById("id_status");
    var completion = document.getElementById("id_completion_date");
    if (status && completion) {
        var wrapper = completion.closest(".mb-3");
        var closed = ["completed", "approved"];
        var toggle = function () {
            var needs = closed.indexOf(status.value) !== -1;
            if (wrapper) wrapper.style.display = needs || completion.value ? "" : "none";
            if (needs && !completion.value) completion.value = new Date().toISOString().slice(0, 10);
        };
        status.addEventListener("change", toggle);
        toggle();
    }

    // Auto-hide success messages after a few seconds.
    document.querySelectorAll(".ct-messages .alert-success").forEach(function (alert) {
        setTimeout(function () {
            if (window.bootstrap) bootstrap.Alert.getOrCreateInstance(alert).close();
        }, 6000);
    });
});
