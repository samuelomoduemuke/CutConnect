const errorMsg = document.getElementById("bookings-error");

document.querySelectorAll(".cancel-btn").forEach((button) => {
  button.addEventListener("click", async () => {
    if (!window.confirm("Cancel this booking?")) return;

    errorMsg.textContent = "";
    button.disabled = true;

    try {
      const csrfRes = await fetch("/api/csrf", { credentials: "same-origin" });
      const { csrfToken } = await csrfRes.json();

      const res = await fetch(`/api/bookings/${button.dataset.bookingId}/cancel`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": csrfToken }
      });

      if (res.status === 401) { window.location.href = "/signin"; return; }

      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        errorMsg.textContent = data.error || "Could not cancel. Please try again.";
        button.disabled = false;
        return;
      }

      window.location.reload();   // the cancelled booking now shows with a red label
    } catch (err) {
      console.error(err);
      errorMsg.textContent = "Network error. Please try again.";
      button.disabled = false;
    }
  });
});