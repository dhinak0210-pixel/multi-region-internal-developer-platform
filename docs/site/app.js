const LIVE_API_BASE = "https://atlasidp-dhinak0210-pixels-projects.vercel.app";

document.querySelectorAll(".tab").forEach((button) => {
  button.addEventListener("click", () => {
    const target = button.getAttribute("data-tab");
    document.querySelectorAll(".tab").forEach((btn) => {
      btn.classList.remove("active");
      btn.setAttribute("aria-selected", "false");
    });
    document.querySelectorAll(".panel").forEach((panel) => {
      panel.classList.remove("active");
    });
    button.classList.add("active");
    button.setAttribute("aria-selected", "true");
    document.getElementById(`tab-${target}`).classList.add("active");
  });
});

async function runApiRequest(path, options = {}) {
  const output = document.getElementById("api-output");
  output.textContent = `Requesting ${LIVE_API_BASE}${path} ...`;
  try {
    const res = await fetch(`${LIVE_API_BASE}${path}`, options);
    const data = await res.json();
    output.textContent = JSON.stringify(data, null, 2);
  } catch (err) {
    output.textContent = `Request error: ${String(err)}`;
  }
}

document.getElementById("btn-health")?.addEventListener("click", () => {
  runApiRequest("/health");
});

document.getElementById("btn-catalog")?.addEventListener("click", () => {
  runApiRequest("/api/catalog");
});

document.getElementById("btn-predict")?.addEventListener("click", () => {
  const raw = document.getElementById("features-input").value;
  try {
    const features = JSON.parse(raw);
    runApiRequest("/predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ features }),
    });
  } catch (err) {
    document.getElementById("api-output").textContent = `Invalid JSON array: ${String(err)}`;
  }
});
