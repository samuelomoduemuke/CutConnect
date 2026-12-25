const form = document.getElementById("edit-form");
const { bookingId, shopId, barberId, serviceId } = form.dataset;

const dateInput = document.getElementById("booking-date");
const slotsBox = document.getElementById("slots");
const errorMsg = document.getElementById("error-msg");
const saveBtn = document.getElementById("save-btn");
const sumWhen = document.getElementById("sum-when");

let selectedTime = "";
let slotRequestId = 0;   // ignores slow replies that arrive after a newer request

function showMessage(text) {
  slotsBox.innerHTML = "";
  const p = document.createElement("p");
  p.className = "empty";
  p.textContent = text;
  slotsBox.appendChild(p);
}

function formatDate(isoDate) {
  const [y, m, d] = isoDate.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-GB", {
    weekday: "short", day: "numeric", month: "short", year: "numeric"
  });
}

function updateSummary() {
  sumWhen.textContent = dateInput.value && selectedTime
    ? formatDate(dateInput.value) + " at " + selectedTime
    : "-";
  saveBtn.disabled = !(dateInput.value && selectedTime);
}

async function loadSlots() {
  errorMsg.textContent = "";
  selectedTime = "";
  updateSummary();

  if (!dateInput.value) {
    showMessage("Choose a date to see free times.");
    return;
  }
  if (!dateInput.checkValidity()) {
    showMessage("Please choose a date between " + dateInput.min + " and " + dateInput.max + ".");
    return;
  }

  const myRequest = ++slotRequestId;
  showMessage("Loading free times...");

  try {
    const params = new URLSearchParams({
      shop_id: shopId,
      barber_id: barberId,
      service_id: serviceId,
      date: dateInput.value,
      booking_id: bookingId       // so this booking's own time counts as free
    });
    const res = await fetch("/api/slots?" + params, { credentials: "same-origin" });

    if (res.status === 401) { window.location.href = "/signin"; return; }
    if (!res.ok) throw new Error("Could not load times");
    const data = await res.json();

    if (myRequest !== slotRequestId) return;

    if (!data.slots.length) {
      showMessage("No free times on this date. Try another day.");
      return;
    }

    slotsBox.innerHTML = "";
    data.slots.forEach((time) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "slot-btn";
      btn.textContent = time;
      btn.setAttribute("aria-pressed", "false");
      btn.addEventListener("click", () => {
        slotsBox.querySelectorAll(".slot-btn").forEach((b) => {
          b.classList.remove("selected");
          b.setAttribute("aria-pressed", "false");
        });
        btn.classList.add("selected");
        btn.setAttribute("aria-pressed", "true");
        selectedTime = time;
        updateSummary();
      });
      slotsBox.appendChild(btn);
    });
  } catch (err) {
    console.error(err);
    if (myRequest === slotRequestId) showMessage("Could not load free times. Please try again.");
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorMsg.textContent = "";
  if (!(dateInput.value && selectedTime)) {
    errorMsg.textContent = "Please choose a date and time.";
    return;
  }

  saveBtn.disabled = true;

  try {
    const csrfRes = await fetch("/api/csrf", { credentials: "same-origin" });
    const { csrfToken } = await csrfRes.json();

    const res = await fetch(`/api/bookings/${bookingId}/reschedule`, {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
      body: JSON.stringify({ date: dateInput.value, time: selectedTime })
    });

    if (res.status === 401) { window.location.href = "/signin"; return; }

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      errorMsg.textContent = data.error || "Could not save your changes. Please try again.";
      await loadSlots();      // refresh in case the slot was taken
      return;
    }

    window.location.href = data.nextPage;
  } catch (err) {
    console.error(err);
    errorMsg.textContent = "Network error. Please try again.";
    updateSummary();
  }
});

dateInput.addEventListener("change", loadSlots);
updateSummary();