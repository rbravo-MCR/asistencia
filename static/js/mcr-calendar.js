(() => {
    const calendar = document.querySelector("[data-calendar]");
    if (!calendar) return;
    const people = [...calendar.querySelectorAll("[data-person]")];
    const status = calendar.querySelector("[data-status]");
    let selected = null;
    let target = null;
    function selectPerson(person) {
        selected?.setAttribute("aria-pressed", "false");
        selected = person;
        person.setAttribute("aria-pressed", "true");
        status.textContent = person.dataset.name + " seleccionado.";
    }
    function highlight(slot) {
        target?.classList.remove("is-target");
        target = slot;
        slot?.classList.add("is-target");
    }
    function assign(form) {
        if (!selected) {
            status.textContent = "Selecciona primero un empleado.";
            people[0]?.focus();
            return false;
        }
        const slot = form.closest("[data-slot]");
        const old = [...slot.closest("[data-date]").querySelectorAll("[data-assigned]")]
            .find(link => link.dataset.assigned === selected.dataset.person)?.closest("[data-slot]");
        if (old && old !== slot && !window.confirm(
            `¿Mover a ${selected.dataset.name} de ${old.querySelector("h3").textContent} a ${slot.querySelector("h3").textContent}?`
        )) return false;
        form.elements.employee.value = selected.dataset.person;
        form.elements.previous.value = old?.dataset.slot || "";
        return true;
    }
    calendar.addEventListener("click", event => {
        const person = event.target.closest("[data-person]");
        if (person) selectPerson(person);
    });
    calendar.addEventListener("submit", event => {
        if (event.target.closest("[data-slot]") && !assign(event.target)) event.preventDefault();
    });
    let dragging = false;
    calendar.addEventListener("dragstart", event => {
        const person = event.target.closest("[data-person]");
        if (!person) return;
        selectPerson(person);
        dragging = true;
        event.dataTransfer.effectAllowed = "copyMove";
        event.dataTransfer.setData("text/plain", person.dataset.person);
    });
    calendar.addEventListener("dragover", event => {
        if (!dragging) return;
        const slot = event.target.closest("[data-slot]");
        highlight(slot);
        if (slot) event.preventDefault();
    });
    calendar.addEventListener("drop", event => {
        const slot = event.target.closest("[data-slot]");
        if (!dragging || !slot) return;
        event.preventDefault();
        highlight(null);
        slot.querySelector("form").requestSubmit();
    });
    calendar.addEventListener("dragend", () => { dragging = false; highlight(null); });

    // A handle leaves the rest of the employee card available for normal touch scrolling.
    let pointer = null;
    calendar.addEventListener("pointerdown", event => {
        const grip = event.target.closest(".cal-grip");
        if (!grip || event.pointerType === "mouse") return;
        selectPerson(grip.closest("[data-person]"));
        pointer = event.pointerId;
        grip.setPointerCapture(pointer);
    });
    function touchedSlot(event) {
        return document.elementFromPoint(event.clientX, event.clientY)?.closest("[data-slot]");
    }
    calendar.addEventListener("pointermove", event => {
        if (event.pointerId !== pointer) return;
        if (event.clientY > innerHeight - 65) window.scrollBy(0, 30);
        if (event.clientY < 65) window.scrollBy(0, -30);
        highlight(touchedSlot(event));
    });
    calendar.addEventListener("pointerup", event => {
        if (event.pointerId !== pointer) return;
        pointer = null;
        highlight(null);
        touchedSlot(event)?.querySelector("form").requestSubmit();
    });
    calendar.addEventListener("pointercancel", () => { pointer = null; highlight(null); });
    const search = calendar.querySelector("#employee-search");
    search?.addEventListener("input", () => {
        const query = search.value.trim().toLocaleLowerCase();
        for (const person of people) {
            person.closest("li").hidden = !person.textContent.toLocaleLowerCase().includes(query);
        }
        calendar.querySelector("#empty-search").hidden = people.some(person => !person.closest("li").hidden);
    });
})();
