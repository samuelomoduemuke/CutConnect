const cards = document.querySelectorAll("[data-shop-id]");

function showAll(text) {
  cards.forEach((card) => {
    const span = card.querySelector(".distance-value");
    if (span) span.textContent = text;
  });
}

async function loadDistances(lat, lng) {
  const ids = [...cards].map((c) => Number(c.dataset.shopId));

  const csrfRes = await fetch("/api/csrf", { credentials: "same-origin" });
  const { csrfToken } = await csrfRes.json();

  const res = await fetch("/api/distances", {
    method: "POST",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
    body: JSON.stringify({ lat, lng, shopIds: ids })
  });
  if (!res.ok) throw new Error("Distance request failed");
  const distances = await res.json();

  cards.forEach((card) => {
    const span = card.querySelector(".distance-value");
    const d = distances[card.dataset.shopId];
    if (!span) return;
    if (!d) {
      span.textContent = "Unavailable";
    } else if (d.approx) {
      span.textContent = d.miles + " miles (approx.)";
    } else {
      span.textContent = d.miles + " miles";
    }
  });
}

if (cards.length) {
  if (!navigator.geolocation) {
    showAll("Unavailable");
  } else {
    navigator.geolocation.getCurrentPosition(
      (pos) =>
        loadDistances(pos.coords.latitude, pos.coords.longitude).catch((e) => {
          console.error(e);
          showAll("Unavailable");
        }),
      () => showAll("Location off"),
      { timeout: 10000, maximumAge: 300000 }
    );
  }
}


