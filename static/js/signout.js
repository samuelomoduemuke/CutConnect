document.getElementById("signOutBtn").addEventListener("click", async () => {
  const csrfRes = await fetch("/api/csrf", { credentials: "same-origin" });
  const { csrfToken } = await csrfRes.json();

  const res = await fetch("/api/session/logout", {
    method: "POST",
    credentials: "same-origin",
    headers: { "X-CSRF-Token": csrfToken }
  });

  if (res.ok) window.location.href = "/signin";
});