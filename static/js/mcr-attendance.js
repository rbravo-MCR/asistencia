const attendanceErrors = document.querySelector('[data-attendance-errors]');
attendanceErrors?.focus();

for (const form of document.querySelectorAll('[data-onsite-punch]')) {
  const status = form.querySelector('[data-location-status]');
  const submit = form.querySelector('button[type="submit"]');

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (!window.isSecureContext || !navigator.geolocation) {
      status.textContent = 'Abre el portal por HTTPS para compartir tu ubicación.';
      return;
    }
    if (!form.elements.center.value) {
      status.textContent = 'Selecciona tu centro de trabajo.';
      form.elements.center.focus();
      return;
    }
    if (submit.disabled) return;
    submit.disabled = true;
    status.textContent = 'Obteniendo tu ubicación…';
    navigator.geolocation.getCurrentPosition(({ coords }) => {
      form.elements.latitude.value = coords.latitude;
      form.elements.longitude.value = coords.longitude;
      form.elements.accuracy.value = coords.accuracy;
      form.submit();
    }, ({ code }) => {
      status.textContent = code === 1
        ? 'Permite el acceso a tu ubicación en el navegador y vuelve a marcar.'
        : 'No se pudo obtener tu ubicación. Vuelve a intentarlo.';
      submit.disabled = false;
    }, { enableHighAccuracy: true, maximumAge: 0, timeout: 15000 });
  });
}
