const form = document.getElementById("booking-form");
const shopId = form.dataset.shopId;

const barberRadios = form.querySelectorAll('input[name="barber_id"]');
const serviceSelect = document.getElementById("service-select");
const dateInput = document.getElementById("booking-date");
const slotsBox = document.getElementById("slots");
const startTimeInput = document.getElementById("start-time");
const errorMsg = document.getElementById("error-msg");
const confirmBtn = document.getElementById("confirm-btn");

const sumBarber = document.getElementById("sum-barber");
const sumService = document.getElementById("sum-service");
const sumPrice = document.getElementById("sum-price");
const sumWhen = document.getElementById("sum-when");

let selectedTime = "";
let slotRequestId = 0;   // ignores slow replies that arrive after a newer request

const selectedBarber = () => form.querySelector('input[name="barber_id"]:checked');
const selectedServiceOption = () => serviceSelect.options[serviceSelect.selectedIndex];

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
  const barber = selectedBarber();
  sumBarber.textContent = barber
    ? barber.closest(".barber-card").querySelector("strong").textContent
    : "-";

  if (serviceSelect.value) {
    const opt = selectedServiceOption();
    sumService.textContent = opt.textContent.split(" - £")[0].trim();
    sumPrice.textContent = "£" + Number(opt.dataset.price).toFixed(2);
  } else {
    sumService.textContent = "-";
    sumPrice.textContent = "-";
  }

  sumWhen.textContent = dateInput.value && selectedTime
    ? formatDate(dateInput.value) + " at " + selectedTime
    : "-";

  confirmBtn.disabled = !(selectedBarber() && serviceSelect.value && dateInput.value && selectedTime);
}

function clearSelectedTime() {
  selectedTime = "";
  startTimeInput.value = "";
}

function onBarberChange() {
  const barberId = selectedBarber().value;

  serviceSelect.disabled = false;
  serviceSelect.value = "";
  serviceSelect.options[0].textContent = "Choose a service";

  [...serviceSelect.options].forEach((opt, i) => {
    if (i === 0) return;
    const ids = (opt.dataset.barberIds || "").split(",");
    const offered = ids.includes(barberId);
    opt.hidden = !offered;
    opt.disabled = !offered;
  });

  dateInput.disabled = true;
  dateInput.value = "";
  clearSelectedTime();
  showMessage("Choose a service and date to see free times.");
  updateSummary();
}

function onServiceChange() {
  dateInput.disabled = !serviceSelect.value;
  if (!serviceSelect.value) dateInput.value = "";
  clearSelectedTime();
  loadSlots();
  updateSummary();
}

function onDateChange() {
  clearSelectedTime();
  loadSlots();
  updateSummary();
}

async function loadSlots() {
  errorMsg.textContent = "";
  const barber = selectedBarber();

  if (!barber || !serviceSelect.value || !dateInput.value) {
    showMessage("Choose a barber, service and date to see free times.");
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
      barber_id: barber.value,
      service_id: serviceSelect.value,
      date: dateInput.value
    });
    const res = await fetch("/api/slots?" + params, { credentials: "same-origin" });

    if (res.status === 401) { window.location.href = "/signin"; return; }
    if (!res.ok) throw new Error("Could not load times");
    const data = await res.json();

    if (myRequest !== slotRequestId) return;   // a newer request replaced this one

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
      btn.addEventListener("click", () => selectSlot(btn, time));
      slotsBox.appendChild(btn);
    });
  } catch (err) {
    console.error(err);
    if (myRequest === slotRequestId) showMessage("Could not load free times. Please try again.");
  }
}

function selectSlot(button, time) {
  slotsBox.querySelectorAll(".slot-btn").forEach((b) => {
    b.classList.remove("selected");
    b.setAttribute("aria-pressed", "false");
  });
  button.classList.add("selected");
  button.setAttribute("aria-pressed", "true");
  selectedTime = time;
  startTimeInput.value = time;
  updateSummary();
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  errorMsg.textContent = "";

  if (!(selectedBarber() && serviceSelect.value && dateInput.value && selectedTime)) {
    errorMsg.textContent = "Please complete every step.";
    return;
  }

  confirmBtn.disabled = true;

  try {
    const csrfRes = await fetch("/api/csrf", { credentials: "same-origin" });
    const { csrfToken } = await csrfRes.json();

    const res = await fetch("/api/bookings", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
      body: JSON.stringify({
        shop_id: shopId,
        barber_id: selectedBarber().value,
        service_id: serviceSelect.value,
        date: dateInput.value,
        time: selectedTime
      })
    });

    if (res.status === 401) { window.location.href = "/signin"; return; }

    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      errorMsg.textContent = data.error || "Could not save your booking. Please try again.";
      clearSelectedTime();
      await loadSlots();      // refresh in case the slot was taken
      updateSummary();
      return;
    }

    window.location.href = data.nextPage;
  } catch (err) {
    console.error(err);
    errorMsg.textContent = "Network error. Please try again.";
    updateSummary();
  }
});

barberRadios.forEach((r) => r.addEventListener("change", onBarberChange));
serviceSelect.addEventListener("change", onServiceChange);
dateInput.addEventListener("change", onDateChange);
updateSummary();