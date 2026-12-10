document.addEventListener("DOMContentLoaded", () => {
    const container = document.getElementById("toast-container");

    if (!container) return;

    const dismissToast = (toast) => {
        if (!toast || !toast.isConnected) return;
        toast.remove();
    };

    const initializeToast = (toast) => {
        const closeButton = toast.querySelector("[data-toast-close]");

        closeButton?.addEventListener("click", () => {
            dismissToast(toast);
        });

        const isCritical =
            toast.classList.contains("toast-danger") ||
            toast.classList.contains("toast-error");

        // Los errores permanecen hasta que el usuario los cierre.
        if (!isCritical) {
            window.setTimeout(() => {
                dismissToast(toast);
            }, 5000);
        }
    };

    container.querySelectorAll("[data-toast]").forEach(initializeToast);
});
