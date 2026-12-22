const form = document.getElementById("hair-profile-form");
const errorMsg = document.getElementById("error-msg");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorMsg.textContent = "";
  const submitBtn = form.querySelector('button[type="submit"]');
  submitBtn.disabled = true;

  try {
    // Gets the CSRF token (and makes sure the CSRF cookie is set)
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