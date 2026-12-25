const form = document.getElementById("hair-profile-form");
const errorMsg = document.getElementById("error-msg");
const successMsg = document.getElementById("success-msg");

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorMsg.textContent = "";
  successMsg.textContent = "";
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

    if (res.status === 401) {
      window.location.href = "/signin";
      return;
    }

    const data = await res.json();
    if (!res.ok) {
      errorMsg.textContent = data.error || "Could not save. Please try again.";
    } else {
      successMsg.textContent = "Your hair profile has been updated.";
    }
  } catch (err) {
    console.error(err);
    errorMsg.textContent = "Network error. Please try again.";
  } finally {
    submitBtn.disabled = false;
  }
});