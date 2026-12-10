function syncOrdinaryHours(form) {
    const ordinary = form.elements.modality.value === "ONSITE" && !form.elements.on_call?.checked;
    const explanation = form.querySelector("[data-ordinary-hours]");
    form.elements.slot.disabled = ordinary;
    form.elements.slot.hidden = ordinary;
    explanation.hidden = !ordinary;
    explanation.textContent = Number(form.dataset.weekday) < 5
        ? "08:00–17:00 · Presencial"
        : "El presencial ordinario es de lunes a viernes.";
}

document.addEventListener("change", (event) => {
    const form = event.target.closest(".shift-day");
    if (!form) return;
    const mode = form.elements.modality;
    const guard = form.elements.on_call;
    if (event.target === guard && guard.checked) mode.value = "HOME_OFFICE";
    if (event.target === mode && !mode.value) {
        form.elements.slot.value = "";
        if (guard) guard.checked = false;
    }
    syncOrdinaryHours(form);
    form.querySelector(".shift-feedback")?.remove();
});
document.querySelectorAll(".shift-day").forEach(syncOrdinaryHours);
document.addEventListener("htmx:load", (event) => {
    if (event.detail.elt.matches(".shift-day")) syncOrdinaryHours(event.detail.elt);
});
