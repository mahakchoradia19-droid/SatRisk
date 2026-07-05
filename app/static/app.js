const demoAoi = {
  type: "Polygon",
  coordinates: [
    [
      [72.82, 19.02],
      [72.85, 19.02],
      [72.85, 19.05],
      [72.82, 19.05],
      [72.82, 19.02],
    ],
  ],
};

const elements = {
  runButton: document.getElementById("run-analysis"),
  exportGeojson: document.getElementById("export-geojson"),
  exportGeopackage: document.getElementById("export-geopackage"),
  exportQgis: document.getElementById("export-qgis"),
  planScenes: document.getElementById("plan-scenes"),
  checkIntegrations: document.getElementById("check-integrations"),
  runLive: document.getElementById("run-live"),
  runLiveSar: document.getElementById("run-live-sar"),
  copernicusStac: document.getElementById("copernicus-stac"),
  copernicusProducts: document.getElementById("copernicus-products"),
  assetName: document.getElementById("asset-name"),
  waterThreshold: document.getElementById("water-threshold"),
  builtUpThreshold: document.getElementById("built-up-threshold"),
  vegetationDrop: document.getElementById("vegetation-drop"),
  minimumCells: document.getElementById("minimum-cells"),
  minimumChangeCells: document.getElementById("minimum-change-cells"),
  riskSensitivity: document.getElementById("risk-sensitivity"),
  riskPill: document.getElementById("risk-pill"),
  riskScore: document.getElementById("risk-score"),
  riskLevel: document.getElementById("risk-level"),
  currentWater: document.getElementById("metric-current-water"),
  newWater: document.getElementById("metric-new-water"),
  elevation: document.getElementById("metric-elevation"),
  road: document.getElementById("metric-road"),
  builtExpansion: document.getElementById("metric-built-expansion"),
  vegetation: document.getElementById("metric-vegetation"),
  exposure: document.getElementById("metric-exposure"),
  rainfall: document.getElementById("metric-rainfall"),
  decisionAction: document.getElementById("decision-action"),
  decisionConfidence: document.getElementById("decision-confidence"),
  decisionWatch: document.getElementById("decision-watch"),
  summary: document.getElementById("summary"),
  bullets: document.getElementById("bullets"),
  scenePlan: document.getElementById("scene-plan"),
  integrationStatus: document.getElementById("integration-status"),
  copernicusResults: document.getElementById("copernicus-results"),
  riskLayer: document.getElementById("risk-layer"),
  layerLegend: document.getElementById("layer-legend"),
  mapCaption: document.getElementById("map-caption"),
  operationLog: document.getElementById("operation-log"),
};

const layerStyles = [
  { key: "current_water_extent", label: "Water extent", className: "water-extent" },
  { key: "new_flood_water", label: "New flood water", className: "new-flood" },
  { key: "built_up_expansion", label: "Built-up expansion", className: "built-expansion" },
  { key: "vegetation_stress", label: "Vegetation stress", className: "vegetation-stress" },
  { key: "asset_exposure_zones", label: "Exposure zones", className: "asset-exposure" },
];

function percent(value) {
  return `${((value || 0) * 100).toFixed(1)}%`;
}

function humanize(value) {
  return String(value || "")
    .replaceAll("_", " ")
    .replace(/\b\w/g, (char) => char.toUpperCase());
}

function makePayload() {
  return {
    asset_id: "warehouse-mumbai-demo",
    asset_name: elements.assetName.value || "Demo Warehouse",
    aoi: demoAoi,
    analysis_mode: "demo",
    parameters: {
      water_threshold: Number(elements.waterThreshold.value || 0.52),
      built_up_threshold: Number(elements.builtUpThreshold.value || 0.5),
      vegetation_drop_threshold: Number(elements.vegetationDrop.value || 0.2),
      minimum_flood_cells: Number(elements.minimumCells.value || 6),
      minimum_change_cells: Number(elements.minimumChangeCells.value || 8),
      risk_sensitivity: elements.riskSensitivity.value || "balanced",
    },
  };
}

function lonLatBounds(aoi) {
  const ring = aoi.coordinates[0];
  const lons = ring.map((point) => point[0]);
  const lats = ring.map((point) => point[1]);
  return {
    minLon: Math.min(...lons),
    maxLon: Math.max(...lons),
    minLat: Math.min(...lats),
    maxLat: Math.max(...lats),
  };
}

function projectPoint(point, bounds) {
  const [lon, lat] = point;
  const x = ((lon - bounds.minLon) / (bounds.maxLon - bounds.minLon)) * 100;
  const y = 100 - ((lat - bounds.minLat) / (bounds.maxLat - bounds.minLat)) * 100;
  return [x, y];
}

function drawRiskFeatures(result) {
  const bounds = lonLatBounds(demoAoi);
  elements.riskLayer.innerHTML = "";
  elements.layerLegend.innerHTML = "";

  let totalFeatures = 0;
  layerStyles.forEach((layerStyle) => {
    const features = result.layers?.[layerStyle.key]?.features || [];
    totalFeatures += features.length;
    features.forEach((feature) => {
      const ring = feature.geometry.coordinates[0];
      const pathData = ring
        .map((point, index) => {
          const [x, y] = projectPoint(point, bounds);
          return `${index === 0 ? "M" : "L"} ${x.toFixed(2)} ${y.toFixed(2)}`;
        })
        .join(" ");

      const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
      path.setAttribute("class", `risk-polygon ${layerStyle.className}`);
      path.setAttribute("d", `${pathData} Z`);
      elements.riskLayer.appendChild(path);
    });

    const legendItem = document.createElement("span");
    legendItem.className = `legend-item ${layerStyle.className}`;
    legendItem.textContent = `${layerStyle.label}: ${features.length}`;
    elements.layerLegend.appendChild(legendItem);
  });

  elements.mapCaption.textContent = `${totalFeatures} vector feature(s) generated from raster cells.`;
}

function renderResult(result) {
  elements.riskScore.textContent = result.risk.score;
  elements.riskLevel.textContent = result.risk.level;
  elements.riskPill.textContent = result.risk.level;
  elements.riskPill.className = `risk-pill ${result.risk.level}`;
  elements.currentWater.textContent = percent(result.metrics.current_water_ratio);
  elements.newWater.textContent = percent(result.metrics.new_water_ratio);
  elements.elevation.textContent = percent(result.metrics.low_elevation_overlap);
  elements.road.textContent = percent(result.metrics.road_exposure);
  elements.builtExpansion.textContent = percent(result.metrics.built_up_expansion_ratio);
  elements.vegetation.textContent = percent(result.metrics.vegetation_stress_ratio);
  elements.exposure.textContent = percent(result.metrics.asset_exposure_ratio);
  elements.rainfall.textContent = percent(result.metrics.rainfall_hotspot_ratio);
  elements.decisionAction.textContent = humanize(result.decision?.recommended_action || "not available");
  elements.decisionConfidence.textContent = result.decision?.confidence ? `${Math.round(result.decision.confidence * 100)}%` : "--";
  elements.decisionWatch.innerHTML = "";
  (result.decision?.watch_items || []).forEach((text) => {
    const item = document.createElement("li");
    item.textContent = text;
    elements.decisionWatch.appendChild(item);
  });
  elements.summary.textContent = result.explanation.summary;

  elements.bullets.innerHTML = "";
  result.explanation.plain_english_bullets.forEach((text) => {
    const item = document.createElement("li");
    item.textContent = text;
    elements.bullets.appendChild(item);
  });

  drawRiskFeatures(result);
}

async function runAnalysis() {
  elements.runButton.disabled = true;
  elements.runButton.textContent = "Running";

  try {
    const response = await fetch("/api/analyze", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify(makePayload()),
    });

    if (!response.ok) {
      const error = await response.json();
      throw new Error(error.detail || "Analysis failed");
    }

    renderResult(await response.json());
  } catch (error) {
    elements.summary.textContent = error.message;
  } finally {
    elements.runButton.disabled = false;
    elements.runButton.textContent = "Run Analysis";
  }
}

async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const error = await response.json();
    throw new Error(error.detail || "Request failed");
  }

  return response.json();
}

async function exportGeojson() {
  elements.operationLog.textContent = "Creating GeoJSON export...";
  try {
    const result = await postJson("/api/export/geojson", makePayload());
    elements.operationLog.textContent = `GeoJSON saved: ${result.file_path}`;
  } catch (error) {
    elements.operationLog.textContent = error.message;
  }
}

async function exportGeopackage() {
  elements.operationLog.textContent = "Creating GeoPackage export...";
  try {
    const result = await postJson("/api/export/geopackage", makePayload());
    elements.operationLog.textContent = `GeoPackage saved: ${result.geopackage_path}`;
  } catch (error) {
    elements.operationLog.textContent = error.message;
  }
}

async function exportQgis() {
  elements.operationLog.textContent = "Creating QGIS export...";
  try {
    const result = await postJson("/api/export/qgis", makePayload());
    elements.operationLog.textContent = `QGIS project saved: ${result.qgis_project_path}`;
  } catch (error) {
    elements.operationLog.textContent = error.message;
  }
}

async function planScenes() {
  elements.operationLog.textContent = "Planning satellite scene searches...";
  try {
    const result = await postJson("/api/satellite/plan", {
      aoi: demoAoi,
      event_date: "2024-07-15",
      days_before: 30,
      days_after: 10,
      limit: 8,
      cloud_cover_lte: 80,
    });

    elements.scenePlan.innerHTML = "";
    result.plans.forEach((plan) => {
      const item = document.createElement("li");
      item.textContent = `${plan.name}: ${plan.request_body.datetime}`;
      elements.scenePlan.appendChild(item);
    });
    elements.operationLog.textContent = "Scene plan ready.";
  } catch (error) {
    elements.operationLog.textContent = error.message;
  }
}

async function checkIntegrations() {
  elements.operationLog.textContent = "Checking integrations...";
  try {
    const response = await fetch("/api/integrations/status");
    if (!response.ok) {
      throw new Error("Could not check integrations");
    }
    const result = await response.json();
    elements.integrationStatus.innerHTML = "";
    [
      `PyQGIS: ${result.pyqgis.available ? "available" : "not available"}`,
      `Planetary Computer signing: ${result.planetary_computer.available ? "available" : "not available"}`,
      `Copernicus credentials: ${result.copernicus.configured ? "configured" : "not configured"}`,
      result.pyqgis.message,
      result.planetary_computer.message,
      result.copernicus.message,
    ].forEach((text) => {
      const item = document.createElement("li");
      item.textContent = text;
      elements.integrationStatus.appendChild(item);
    });
    elements.operationLog.textContent = "Integration status ready.";
  } catch (error) {
    elements.operationLog.textContent = error.message;
  }
}

async function runLiveSentinel2() {
  elements.operationLog.textContent = "Running live Sentinel-2 analysis...";
  try {
    const result = await postJson("/api/analyze/live", {
      asset_id: "warehouse-mumbai-live",
      asset_name: elements.assetName.value || "Demo Warehouse",
      aoi: demoAoi,
      event_date: "2024-07-15",
      days_before: 30,
      days_after: 10,
      limit: 5,
      cloud_cover_lte: 100,
      water_threshold: 0.2,
      max_size: 256,
    });
    renderResult(result);
    elements.operationLog.textContent = "Live Sentinel-2 analysis complete.";
  } catch (error) {
    elements.operationLog.textContent = error.message;
  }
}

async function runLiveSentinel1() {
  elements.operationLog.textContent = "Running live Sentinel-1 SAR analysis...";
  try {
    const result = await postJson("/api/analyze/live-sar", {
      asset_id: "warehouse-mumbai-live-sar",
      asset_name: elements.assetName.value || "Demo Warehouse",
      aoi: demoAoi,
      event_date: "2024-07-15",
      days_before: 30,
      days_after: 15,
      limit: 5,
      polarization: "vv",
      backscatter_threshold_db: -14,
      max_size: 256,
    });
    renderResult(result);
    elements.operationLog.textContent = "Live Sentinel-1 SAR analysis complete.";
  } catch (error) {
    elements.operationLog.textContent = error.message;
  }
}

function renderCopernicusList(rows, emptyText) {
  elements.copernicusResults.innerHTML = "";
  if (!rows.length) {
    const item = document.createElement("li");
    item.textContent = emptyText;
    elements.copernicusResults.appendChild(item);
    return;
  }
  rows.forEach((text) => {
    const item = document.createElement("li");
    item.textContent = text;
    elements.copernicusResults.appendChild(item);
  });
}

async function searchCopernicusStac() {
  elements.operationLog.textContent = "Searching Copernicus STAC...";
  try {
    const result = await postJson("/api/copernicus/stac/search", {
      bbox: [72.7, 18.8, 73.1, 19.3],
      date_range: "2024-07-01/2024-07-31",
      collections: ["sentinel-2-l2a"],
      limit: 5,
      cloud_cover_lte: 80,
    });
    renderCopernicusList(
      result.items.map((item) => `${item.id} (${item.collection})`),
      result.error || "No Copernicus STAC items found.",
    );
    elements.operationLog.textContent = `Copernicus STAC returned ${result.raw_count} item(s).`;
  } catch (error) {
    elements.operationLog.textContent = error.message;
  }
}

async function searchCopernicusProducts() {
  elements.operationLog.textContent = "Searching Copernicus OData products...";
  try {
    const result = await postJson("/api/copernicus/products/search", {
      bbox: [72.7, 18.8, 73.1, 19.3],
      date_start: "2024-07-01T00:00:00.000Z",
      date_end: "2024-07-31T23:59:59.999Z",
      collection_name: "SENTINEL-2",
      limit: 5,
    });
    renderCopernicusList(
      result.products.map((item) => `${item.name} (${item.id})`),
      result.error || "No Copernicus products found.",
    );
    elements.operationLog.textContent = `Copernicus OData returned ${result.raw_count} product(s).`;
  } catch (error) {
    elements.operationLog.textContent = error.message;
  }
}

elements.runButton.addEventListener("click", runAnalysis);
elements.exportGeojson.addEventListener("click", exportGeojson);
elements.exportGeopackage.addEventListener("click", exportGeopackage);
elements.exportQgis.addEventListener("click", exportQgis);
elements.planScenes.addEventListener("click", planScenes);
elements.checkIntegrations.addEventListener("click", checkIntegrations);
elements.runLive.addEventListener("click", runLiveSentinel2);
elements.runLiveSar.addEventListener("click", runLiveSentinel1);
elements.copernicusStac.addEventListener("click", searchCopernicusStac);
elements.copernicusProducts.addEventListener("click", searchCopernicusProducts);
runAnalysis();
checkIntegrations();
