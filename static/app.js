const map = L.map("map").setView([17.385, 78.4867], 6);
L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
  attribution: "&copy; OpenStreetMap contributors"
}).addTo(map);

let marker = L.marker([17.385, 78.4867]).addTo(map);
let waterChartInstance = null;
let tempChartInstance = null;

map.on("click", (e) => {
  const lat = e.latlng.lat.toFixed(4);
  const lon = e.latlng.lng.toFixed(4);
  document.getElementById("lat").value = lat;
  document.getElementById("lon").value = lon;
  marker.setLatLng([lat, lon]);
  runAnalysis();
});

async function runAnalysis() {
  const lat = parseFloat(document.getElementById("lat").value);
  const lon = parseFloat(document.getElementById("lon").value);
  const crop = document.getElementById("crop").value;
  const statusMsg = document.getElementById("statusMsg");

  statusMsg.textContent = "Fetching 168-hour satellite & soil telemetry...";
  marker.setLatLng([lat, lon]);

  try {
    const res = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lat, lon, crop })
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "Analysis failed");

    renderDashboard(data);
    statusMsg.textContent = `Updated telemetry for (${lat}, ${lon})`;
  } catch (err) {
    statusMsg.textContent = `Error: ${err.message}`;
  }
}

function renderDashboard(data) {
  const { analytics, timeseries_7d } = data;
  const pRisk = analytics.pathogen_risk;
  const wStress = analytics.water_stress_analytics;

  document.getElementById("pathogenTitle").textContent = analytics.target_pathogen;
  document.getElementById("pathogenLevel").textContent =
    `${pRisk.level} (${pRisk.max_consecutive_risk_hours_72h}h / ${pRisk.threshold_hours}h)`;

  const pCard = document.getElementById("pathogenCard");
  pCard.className = `metric-box ${pRisk.level}`;

  document.getElementById("waterBalance").textContent =
    `${wStress.net_water_balance_mm} mm ${wStress.irrigation_needed ? "(Irrigate)" : "(OK)"}`;
  document.getElementById("waterCard").className =
    `metric-box ${wStress.irrigation_needed ? "HIGH" : "LOW"}`;

  document.getElementById("soilMoisture").textContent =
    `${wStress.avg_root_soil_moisture_m3} m³/m³`;

  const sprayDiv = document.getElementById("sprayWindows");
  sprayDiv.innerHTML = analytics.optimal_daylight_spray_windows.length
    ? analytics.optimal_daylight_spray_windows.map((t) => `<span class="pill">${t}</span>`).join("")
    : `<span class="metric-label">No safe low-wind spray windows in next 48h</span>`;

  renderCharts(timeseries_7d);
}

function renderCharts(ts) {
  if (waterChartInstance) waterChartInstance.destroy();
  if (tempChartInstance) tempChartInstance.destroy();

  waterChartInstance = new Chart(document.getElementById("waterChart"), {
    type: "bar",
    data: {
      labels: ts.dates,
      datasets: [
        { label: "Precipitation (mm)", data: ts.precipitation_mm, backgroundColor: "#38bdf8" },
        { label: "Evapotranspiration Loss (mm)", data: ts.evapotranspiration_mm, backgroundColor: "#f97316" }
      ]
    },
    options: {
      plugins: { legend: { labels: { color: "#e2e8f0" } } },
      scales: { x: { ticks: { color: "#94a3b8" } }, y: { ticks: { color: "#94a3b8" } } }
    }
  });

  tempChartInstance = new Chart(document.getElementById("tempChart"), {
    type: "line",
    data: {
      labels: ts.dates,
      datasets: [
        { label: "Max Temp (°C)", data: ts.temp_max_c, borderColor: "#ef4444", tension: 0.3 },
        { label: "Min Temp (°C)", data: ts.temp_min_c, borderColor: "#10b981", tension: 0.3 }
      ]
    },
    options: {
      plugins: { legend: { labels: { color: "#e2e8f0" } } },
      scales: { x: { ticks: { color: "#94a3b8" } }, y: { ticks: { color: "#94a3b8" } } }
    }
  });
}

document.getElementById("analyzeBtn").addEventListener("click", runAnalysis);
document.getElementById("crop").addEventListener("change", runAnalysis);

document.getElementById("subscribeForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const topic = document.getElementById("alertTopic").value.trim();
  const payload = {
    farm_name: document.getElementById("farmName").value,
    lat: parseFloat(document.getElementById("lat").value),
    lon: parseFloat(document.getElementById("lon").value),
    crop: document.getElementById("crop").value,
    alert_topic: topic
  };

  const res = await fetch("/api/farms", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload)
  });
  const data = await res.json();
  document.getElementById("statusMsg").innerHTML = res.ok
    ? `Saved! Live alerts stream at <a href="https://ntfy.sh/${encodeURIComponent(topic)}" target="_blank" style="color:#38bdf8;">ntfy.sh/${topic}</a>`
    : `Save failed: ${data.error}`;
});

runAnalysis();