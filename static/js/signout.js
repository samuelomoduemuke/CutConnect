const signOutBtn = document.getElementById("sign-out-btn");

signOutBtn.addEventListener("click", async () => {
  signOutBtn.disabled = true;
  try {
    // get the CSRF token (the cookie is already set, so Flask returns the same value)
    const csrfRes = await fetch("/api/csrf", { credentials: "same-origin" });
    const { csrfToken } = await csrfRes.json();

    const res = await fetch("/api/session/logout", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRF-Token": csrfToken }
    });
    if (!res.ok) throw new Error("Logout failed");

    window.location.href = "/signin";
  } catch (error) {
    console.error(error.message);
    signOutBtn.disabled = false;
  }
});