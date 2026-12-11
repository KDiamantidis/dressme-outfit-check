// dressme — Outfit Check (front end). Milestone 1: page shell + health check.

const statusEl = document.getElementById("status");
const form = document.getElementById("check-form");
const progress = document.getElementById("progress");

// Default the date to today.
form.elements.date.valueAsDate = new Date();

async function checkHealth() {
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    statusEl.textContent = data.status === "ok" ? "Service is up" : "Service has a problem";
  } catch {
    statusEl.textContent = "Service is not reachable";
  }
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  progress.innerHTML = "";
  const li = document.createElement("li");
  li.textContent = "The stylist agent is not connected yet. Coming soon.";
  progress.appendChild(li);
});

checkHealth();
