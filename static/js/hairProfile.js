const form = document.getElementById("hair-profile-form");
const errorMsg = document.getElementById("error-msg");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorMsg.textContent = "";
  const submitBtn = form.querySelector('button[type="submit"]');
  submitBtn.disabled = true;

  try {
    const csrfRes = await fetch("/api/csrf", { credentials: "same-origin" });
    const { csrfToken } = await csrfRes.json();

    const res = await fetch("/api/hairprofile", {
      method: "POST",
      credentials: "same-origin",
      headers: {
        "Content-Type": "application/json",
        "X-CSRF-Token": csrfToken
      },
      body: JSON.stringify({
        hair_type: document.getElementById("hair-type").value,
        hair_thickness: document.getElementById("hair-thickness").value,
        hair_density: document.getElementById("hair-density").value,
        head_shape: document.getElementById("head-shape").value
      })
    });

    const data = await res.json();

    if (res.status === 401) {
      window.location.href = "/signin";
      return;
    }    

    if (!res.ok) {
      errorMsg.textContent = data.error || "Could not save. Please try again.";
      submitBtn.disabled = false;
      return;
    }
    window.location.href = data.nextPage;
  } catch (err) {
    console.error(err);
    errorMsg.textContent = "Network error. Please try again.";
    submitBtn.disabled = false;
  }
});

// signout button
const signOutBtn = document.getElementById("sign-out-btn");

signOutBtn.addEventListener("click", async () => {
  signOutBtn.disabled = true;
  errorMsg.textContent = "";
  try {
    const csrfRes = await fetch("/api/csrf", { credentials: "same-origin" });
    const { csrfToken } = await csrfRes.json();

    const res = await fetch("/api/session/logout", {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRF-Token": csrfToken }
    });
    if (!res.ok) throw new Error("Logout failed");

    window.location.href = "/signin";
  } catch (err) {
    console.error(err);
    errorMsg.textContent = "Could not sign out. Please try again.";
    signOutBtn.disabled = false;
  }
});