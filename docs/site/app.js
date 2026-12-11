const LIVE_API_BASE = "https://wquifgncqob3xodilpqtctenve0jqvkf.lambda-url.ap-southeast-2.on.aws";

function getActiveApiBase() {
  const select = document.getElementById("api-target");
  return select && select.value ? select.value : LIVE_API_BASE;
}

function updateActiveTargetLabel() {
  const label = document.getElementById("api-target-url");
  if (label) {
    label.textContent = getActiveApiBase();
  }
}

document.getElementById("api-target")?.addEventListener("change", updateActiveTargetLabel);
updateActiveTargetLabel();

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
  const baseUrl = getActiveApiBase();
  output.textContent = `Requesting ${baseUrl}${path} ...`;
  try {
    const res = await fetch(`${baseUrl}${path}`, options);
    const data = await res.json();
    output.textContent = `HTTP ${res.status} (${baseUrl}${path})\n\n${JSON.stringify(data, null, 2)}`;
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
