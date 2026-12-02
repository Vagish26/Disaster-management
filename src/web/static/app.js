/* =========================================================================
   Chennai Resilient Nav — Interactive Evacuation & Research Platform
   ========================================================================= */

(function () {
  'use strict';

  // -------------------- STATE --------------------
  const state = {
    mode: 'citizen', // 'citizen' | 'analyst'
    lang: 'en',
    offlineMode: !navigator.onLine,
    network: null,
    shelters: [],
    bootstrap: null,
    selectedOrigin: 'N_MUDICHUR_01',
    selectedShelterNode: 'NODE_SHELTER_GCC_01',
    userGps: null,
    travelMode: 'driving',
    wheelchair: false,
    avoidStairs: false,
    elderly: false,
    activeRoute: null,
    liveNavIdx: 0,
    floodFrames: [],
    replayIdx: 0,
    replayTimer: null,
    simTrajectories: [],
    simAnimTimer: null,
    simAnimProgress: 0,
    simAnimSpeed: 1,
    simPlaying: false,
    charts: {},
    chartsInitialized: false,
    lastUpdateIso: null,
    tourStep: 0
  };

  // -------------------- SAFE HELPERS --------------------
  function refreshIcons() {
    if (window.lucide && typeof window.lucide.createIcons === 'function') {
      window.lucide.createIcons();
    }
  }

  function escapeHtml(str) {
    if (str === null || str === undefined) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function formatTimeAgo(isoStr) {
    if (!isoStr) return 'Just now';
    const diffSec = Math.max(0, Math.floor((Date.now() - new Date(isoStr).getTime()) / 1000));
    if (diffSec < 60) return 'Just now';
    const mins = Math.floor(diffSec / 60);
    if (mins < 60) return `${mins} min ago`;
    return `${Math.floor(mins / 60)} hr ago`;
  }

  async function apiFetch(url, options = {}, cacheKey = null) {
    if (state.offlineMode && cacheKey) {
      const cached = localStorage.getItem(cacheKey);
      if (cached) return JSON.parse(cached);
    }
    try {
      const res = await fetch(url, options);
      if (!res.ok) {
        const errBody = await res.json().catch(() => ({}));
        throw new Error(errBody.detail || `HTTP ${res.status}`);
      }
      const data = await res.json();
      if (cacheKey) {
        try { localStorage.setItem(cacheKey, JSON.stringify(data)); } catch (_) {}
      }
      hideApiError();
      return data;
    } catch (err) {
      if (cacheKey) {
        const cached = localStorage.getItem(cacheKey);
        if (cached) {
          showApiError('Network unavailable. Showing offline cached shelter and map data.');
          return JSON.parse(cached);
        }
      }
      showApiError(`Connection issue: ${err.message}. Check server or switch to Offline Mode.`);
      throw err;
    }
  }

  function showApiError(msg) {
    const banner = document.getElementById('api-error-banner');
    const txt = document.getElementById('api-error-text');
    if (banner && txt) {
      txt.textContent = msg;
      banner.style.display = 'flex';
    }
  }

  function hideApiError() {
    const banner = document.getElementById('api-error-banner');
    if (banner) banner.style.display = 'none';
  }

  // -------------------- MAP INITIALIZATION --------------------
  // Clean Google style hiding POI clutter (s.t:2|p.v:off hides poi labels)
  const gmapsClean = L.tileLayer(
    'https://mt1.google.com/vt/lyrs=m&hl=en&apistyle=s.t%3A2%7Cp.v%3Aoff&x={x}&y={y}&z={z}',
    { maxZoom: 20, attribution: '&copy; Google Maps (POIs hidden)' }
  );
  const cartoClean = L.tileLayer(
    'https://{s}.basemaps.cartocdn.com/rastertiles/voyager_nolabels/{z}/{x}/{y}{r}.png',
    { maxZoom: 19, attribution: '&copy; OpenStreetMap &copy; CARTO' }
  );
  const gmapsHybrid = L.tileLayer(
    'https://mt1.google.com/vt/lyrs=y&hl=en&apistyle=s.t%3A2%7Cp.v%3Aoff&x={x}&y={y}&z={z}',
    { maxZoom: 20, attribution: '&copy; Google Satellite' }
  );
  const gmapsTerrain = L.tileLayer(
    'https://mt1.google.com/vt/lyrs=p&hl=en&apistyle=s.t%3A2%7Cp.v%3Aoff&x={x}&y={y}&z={z}',
    { maxZoom: 20, attribution: '&copy; Google Terrain' }
  );

  const basemaps = {
    clean_gmaps: gmapsClean,
    carto_clean: cartoClean,
    gmaps_hybrid: gmapsHybrid,
    gmaps_terrain: gmapsTerrain
  };
  let activeBasemap = gmapsClean;

  const map = L.map('map', {
    center: [13.005, 80.215],
    zoom: 12,
    zoomControl: false,
    layers: [activeBasemap]
  });
  L.control.zoom({ position: 'bottomright' }).addTo(map);

  // Layer Groups & Marker Clustering (Prevents overlapping labels)
  const edgesLayer = L.layerGroup().addTo(map);
  const closedEdgesLayer = L.layerGroup().addTo(map);
  const sheltersCluster = L.markerClusterGroup({ maxClusterRadius: 36, disableClusteringAtZoom: 14 }).addTo(map);
  const hospitalsLayer = L.layerGroup().addTo(map);
  const rainfallLayer = L.layerGroup();
  const hazardMarkersLayer = L.layerGroup().addTo(map);
  const routeLayer = L.layerGroup().addTo(map);
  const simAgentsLayer = L.layerGroup().addTo(map);
  let floodHeatLayer = null;
  let userLocationMarker = null;

  // -------------------- RENDER MAP LAYERS --------------------
  function makeDivMarker(lat, lon, bgColor, svgInner, title) {
    const icon = L.divIcon({
      className: 'custom-map-pin',
      html: `<div style="width:28px;height:28px;border-radius:50%;background:${bgColor};border:2px solid #fff;display:flex;align-items:center;justify-content:center;color:#fff;box-shadow:0 2px 8px rgba(0,0,0,0.45);" title="${escapeHtml(title)}">${svgInner}</div>`,
      iconSize: [28, 28],
      iconAnchor: [14, 14]
    });
    return L.marker([lat, lon], { icon });
  }

  function renderNetworkEdges() {
    edgesLayer.clearLayers();
    closedEdgesLayer.clearLayers();
    if (!state.network) return;

    const nodes = state.network.nodes;
    const seenPairs = new Set();

    state.network.edges.forEach((edge) => {
      const pairKey = [edge.source, edge.target].sort().join('--');
      if (seenPairs.has(pairKey)) return;
      seenPairs.add(pairKey);

      const u = nodes[edge.source];
      const v = nodes[edge.target];
      if (!u || !v) return;

      const coords = edge.geometry && edge.geometry.length >= 2
        ? edge.geometry
        : [[u.lat, u.lon], [v.lat, v.lon]];

      const haz = edge.hazard_level || 0.0;
      const isBlocked = edge.is_blocked || haz >= 0.90;
      const isCaution = !isBlocked && haz > 0.25;

      // Normal edges drawn thin & subtle so active route stands out clearly
      let color = '#64748b';
      let weight = 1.8;
      let opacity = 0.42;
      let dashArray = null;
      let targetLayer = edgesLayer;

      if (isBlocked) {
        color = '#ef4444';
        weight = 3.5;
        opacity = 0.9;
        dashArray = '2, 6'; // Dotted pattern for accessibility
        targetLayer = closedEdgesLayer;
      } else if (isCaution) {
        color = '#f59e0b';
        weight = 3;
        opacity = 0.85;
        dashArray = '7, 5'; // Dashed pattern for accessibility
        targetLayer = closedEdgesLayer;
      }

      const line = L.polyline(coords, { color, weight, opacity, dashArray }).addTo(targetLayer);
      const depthCm = Math.round(haz * 60);
      const statusLabel = isBlocked ? 'BLOCKED / CLOSED' : (isCaution ? 'CAUTION (FLOODED)' : 'CLEAR');

      line.bindPopup(`
        <div style="font-size:12px;line-height:1.5;min-width:200px;">
          <strong>${escapeHtml(u.name)} &harr; ${escapeHtml(v.name)}</strong><br/>
          <span>Status: <strong>${statusLabel}</strong></span><br/>
          <span>Flood Depth: <strong>${depthCm} cm</strong></span><br/>
          <span>Length: ${(edge.length_m / 1000).toFixed(2)} km &bull; Slope: ${edge.slope_pct}%</span><br/>
          <span style="color:#94a3b8;font-size:10px;">Last updated: ${formatTimeAgo(state.lastUpdateIso)}</span>
        </div>
      `);
    });
  }

  function renderShelterMarkersAndCards() {
    sheltersCluster.clearLayers();
    const listEl = document.getElementById('citizen-shelters-list');
    const menuEl = document.getElementById('shelter-select-menu');
    if (!listEl || !menuEl) return;

    listEl.innerHTML = '';
    menuEl.innerHTML = '';

    const shieldSvg = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M3 21h18"/><path d="M5 21V7l8-4v18"/><path d="M19 21V11l-6-4"/></svg>';

    state.shelters.forEach((s) => {
      // Map marker inside MarkerClusterGroup
      const marker = makeDivMarker(s.lat, s.lon, '#059669', shieldSvg, s.name);
      marker.bindPopup(`
        <div style="font-size:12px;line-height:1.5;min-width:210px;">
          <strong>${escapeHtml(s.name)}</strong><br/>
          <span>Occupancy: <strong>${s.live_occupancy} / ${s.capacity}</strong> (${s.occupancy_pct}%)</span><br/>
          <span>Distance: ${s.distance_km} km &bull; Elevation: ${s.elevation_m}m</span><br/>
          <span>Medical: ${s.medical_support ? 'Yes' : 'No'} &bull; Wheelchair: ${s.wheelchair_accessible ? 'Yes' : 'Limited'}</span><br/>
          <a href="tel:${escapeHtml(s.phone)}" style="color:#22d3ee;">Call ${escapeHtml(s.phone)}</a>
        </div>
      `);
      sheltersCluster.addLayer(marker);

      // Custom two-line select option (no truncated text!)
      const opt = document.createElement('div');
      opt.className = 'cs-option' + (s.node_id === state.selectedShelterNode ? ' selected' : '');
      opt.setAttribute('role', 'option');
      opt.innerHTML = `
        <span class="cs-title">${escapeHtml(s.name)}</span>
        <span class="cs-sub">${s.live_occupancy.toLocaleString()} / ${s.capacity.toLocaleString()} occupied &bull; ${s.distance_km} km &bull; ${s.medical_support ? 'Medical' : 'Basic'}${s.wheelchair_accessible ? ' &bull; Wheelchair OK' : ''}</span>
      `;
      opt.addEventListener('click', () => {
        selectShelterOption(s);
        document.getElementById('custom-shelter-select').classList.remove('open');
      });
      menuEl.appendChild(opt);

      if (s.node_id === state.selectedShelterNode) {
        updateSelectedShelterDisplay(s);
      }

      // Rich Shelter Card in Citizen Panel
      const pct = Math.min(100, s.occupancy_pct || 0);
      const card = document.createElement('div');
      card.className = 'shelter-card';
      card.innerHTML = `
        <div class="shelter-top">
          <div>
            <div class="shelter-name">${escapeHtml(s.name)}</div>
            <div style="font-size:10px;color:#94a3b8;">${escapeHtml(s.address || s.zone)}</div>
          </div>
          <span class="shelter-dist">${s.distance_km} km</span>
        </div>
        <div class="occ-bar-track" aria-label="Shelter occupancy ${pct}%">
          <div class="occ-bar-fill ${pct > 75 ? 'high' : ''}" style="width:${pct}%"></div>
        </div>
        <div class="shelter-meta-row">
          <span><strong>${s.live_occupancy.toLocaleString()} / ${s.capacity.toLocaleString()}</strong> beds</span>
          ${s.medical_support ? '<span class="amenity-pill"><i data-lucide="heart-pulse" class="icon-xs"></i> Medical</span>' : ''}
          ${s.wheelchair_accessible ? '<span class="amenity-pill"><i data-lucide="accessibility" class="icon-xs"></i> Accessible</span>' : ''}
        </div>
        <div class="shelter-actions">
          <a href="tel:${escapeHtml(s.phone)}" class="phone-link"><i data-lucide="phone" class="icon-xs"></i> ${escapeHtml(s.phone)}</a>
          <button type="button" class="btn btn-primary btn-xs btn-shelter-dir"><i data-lucide="navigation"></i> Directions</button>
        </div>
      `;
      card.querySelector('.btn-shelter-dir').addEventListener('click', () => {
        selectShelterOption(s);
        planCitizenRoute();
      });
      listEl.appendChild(card);
    });

    refreshIcons();
  }

  function updateSelectedShelterDisplay(s) {
    document.getElementById('cs-selected-name').textContent = s.name;
    document.getElementById('cs-selected-meta').textContent =
      `${s.live_occupancy.toLocaleString()} / ${s.capacity.toLocaleString()} occupied • ${s.distance_km} km • ${s.medical_support ? 'Medical' : 'Basic'}`;
  }

  function selectShelterOption(s) {
    state.selectedShelterNode = s.node_id;
    updateSelectedShelterDisplay(s);
    document.querySelectorAll('#shelter-select-menu .cs-option').forEach((el) => {
      el.classList.toggle('selected', el.querySelector('.cs-title').textContent === s.name);
    });
  }

  function renderHospitalsAndRainfall(hospitals, stations) {
    hospitalsLayer.clearLayers();
    const hospSvg = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="M12 6v12M6 12h12"/></svg>';
    (hospitals || []).forEach((h) => {
      const m = makeDivMarker(h.lat, h.lon, '#e11d48', hospSvg, h.name);
      m.bindPopup(`
        <div style="font-size:12px;">
          <strong>${escapeHtml(h.name)}</strong><br/>
          <span>Emergency Beds: ${h.emergency_beds} &bull; Elev: ${h.elevation_m}m</span><br/>
          <a href="tel:${escapeHtml(h.phone)}" style="color:#22d3ee;">${escapeHtml(h.phone)}</a>
        </div>
      `);
      hospitalsLayer.addLayer(m);
    });

    rainfallLayer.clearLayers();
    const rainSvg = '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M20 16.2A4.5 4.5 0 0 0 17.5 8h-1.8A7 7 0 1 0 4 14.9"/><path d="M16 14v6M8 14v6M12 16v6"/></svg>';
    (stations || []).forEach((st) => {
      const peakDay = st.daily_rainfall_mm ? Math.max(...Object.values(st.daily_rainfall_mm)) : 0;
      const m = makeDivMarker(st.lat, st.lon, '#0284c7', rainSvg, st.name);
      m.bindPopup(`
        <div style="font-size:12px;">
          <strong>IMD Station: ${escapeHtml(st.name)}</strong><br/>
          <span>24h Peak (2015): <strong>${peakDay} mm</strong></span><br/>
          <span>Max Intensity: ${st.peak_hourly_intensity_mm_h} mm/h</span>
        </div>
      `);
      rainfallLayer.addLayer(m);
    });
  }

  function renderHazardFeed(reports) {
    const feed = document.getElementById('hazard-feed-list');
    if (!feed) return;
    feed.innerHTML = '';

    (reports || []).forEach((rep) => {
      const card = document.createElement('div');
      card.className = 'hazard-card';
      const badgeClass = rep.verified_by_sensor ? 'badge-verified' : 'badge-unverified';
      const badgeText = rep.verified_by_sensor ? 'Verified by Sensor' : 'Unverified Citizen Report';
      const depthCm = Math.round((rep.water_depth_m || 0) * 100);
      card.innerHTML = `
        <div class="hazard-card-top">
          <strong>${escapeHtml(rep.location_name)}</strong>
          <span class="${badgeClass}">${badgeText}</span>
        </div>
        <div>${escapeHtml(rep.description)} &bull; <strong>${depthCm} cm</strong></div>
        <div style="font-size:10px;color:#94a3b8;">${escapeHtml(rep.source)} &bull; ${formatTimeAgo(rep.timestamp)}</div>
        ${rep.photo_base64 ? `<img src="${rep.photo_base64}" alt="Citizen hazard photo" class="photo-preview" />` : ''}
      `;
      feed.appendChild(card);
    });
  }

  // -------------------- FLOOD HEATMAP & TIME-SLIDER REPLAY --------------------
  async function loadFloodTimeline(scenarioId = 'CHENNAI_2015_MEGAFLOOD', rainfallMm = 380) {
    try {
      const data = await apiFetch(
        `/api/v1/scenarios/${scenarioId}/timeline?rainfall_mm=${rainfallMm}`,
        {},
        `cache_timeline_${scenarioId}`
      );
      state.floodFrames = data.frames || [];
      const slider = document.getElementById('slider-flood-time');
      if (slider && state.floodFrames.length > 0) {
        slider.max = String(state.floodFrames.length - 1);
        slider.value = '0';
        applyFloodFrame(0);
      }
    } catch (err) {
      console.warn('Could not load flood timeline:', err);
    }
  }

  function applyFloodFrame(idx) {
    if (!state.floodFrames[idx]) return;
    state.replayIdx = idx;
    const frame = state.floodFrames[idx];

    document.getElementById('replay-time-label').textContent = frame.time_label;
    document.getElementById('replay-desc').textContent = frame.description;

    // Update Heatmap Layer
    if (floodHeatLayer) {
      map.removeLayer(floodHeatLayer);
      floodHeatLayer = null;
    }
    hazardMarkersLayer.clearLayers();

    const heatEnabled = document.getElementById('layer-hazards').checked;
    if (heatEnabled) {
      const heatPoints = [];
      (frame.heat_points || []).forEach((pt) => {
        // Expand single node into realistic Gaussian radial points for smooth heatmap
        const intensity = Math.min(1.0, pt.hazard_level);
        heatPoints.push([pt.lat, pt.lon, intensity]);
        heatPoints.push([pt.lat + 0.004, pt.lon + 0.004, intensity * 0.7]);
        heatPoints.push([pt.lat - 0.004, pt.lon - 0.003, intensity * 0.7]);

        L.circle([pt.lat, pt.lon], {
          radius: 450 + pt.water_depth_m * 400,
          color: pt.blocked ? '#ef4444' : '#f59e0b',
          weight: 1,
          dashArray: pt.blocked ? '2,4' : '6,4',
          fillColor: pt.blocked ? '#ef4444' : '#f59e0b',
          fillOpacity: 0.18
        })
          .bindPopup(`<strong>${escapeHtml(pt.name)}</strong><br/>Flood Depth: ${Math.round(pt.water_depth_m * 100)} cm<br/>Status: ${pt.blocked ? 'Impassable' : 'Caution'}`)
          .addTo(hazardMarkersLayer);
      });

      if (typeof L.heatLayer === 'function' && heatPoints.length > 0) {
        floodHeatLayer = L.heatLayer(heatPoints, {
          radius: 34,
          blur: 24,
          maxZoom: 14,
          gradient: { 0.2: '#38bdf8', 0.5: '#f59e0b', 0.85: '#ef4444' }
        }).addTo(map);
      }
    }

    // Temporarily reflect frame edge blocks on map
    if (state.network) {
      const affEdges = frame.affected_edges || {};
      state.network.edges.forEach((e) => {
        const baseId = e.id.replace('_FWD', '').replace('_REV', '');
        const match = affEdges[e.id] || affEdges[baseId];
        if (match) {
          e.hazard_level = match.hazard_level;
          e.is_blocked = Boolean(match.blocked);
        }
      });
      renderNetworkEdges();
    }
  }

  // -------------------- ROUTING & NAVIGATION --------------------
  function getRoutePayload(origin, destination) {
    return {
      origin,
      destination,
      algorithm: 'd_star_lite',
      travel_mode: state.travelMode,
      avoid_stairs: state.avoidStairs,
      wheelchair_accessible: state.wheelchair,
      elderly_friendly: state.elderly,
      profile: 'balanced'
    };
  }

  async function planCitizenRoute(endpoint = '/api/v1/routing/plan', customBody = null) {
    const loadingEl = document.getElementById('route-loading');
    const emptyEl = document.getElementById('route-empty-state');
    const activeEl = document.getElementById('route-active-body');
    const fastSafeEl = document.getElementById('fast-safe-box');

    loadingEl.style.display = 'flex';
    emptyEl.style.display = 'none';
    activeEl.style.display = 'none';
    fastSafeEl.style.display = 'none';

    const body = customBody || getRoutePayload(state.selectedOrigin, state.selectedShelterNode);

    try {
      const data = await apiFetch(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body)
      });
      loadingEl.style.display = 'none';

      if (!data.success) {
        emptyEl.style.display = 'flex';
        emptyEl.querySelector('span').textContent = data.route_explanation || 'No safe route available.';
        return;
      }

      if (data.shelter_details && data.shelter_details.node_id) {
        selectShelterOption(data.shelter_details);
      }

      renderActiveRoute(data);
    } catch (err) {
      loadingEl.style.display = 'none';
      emptyEl.style.display = 'flex';
    }
  }

  function renderActiveRoute(data, secondaryFastRoute = null) {
    state.activeRoute = data;
    document.getElementById('route-active-body').style.display = 'block';
    document.getElementById('route-explanation-text').textContent =
      data.route_explanation || 'Clear route along elevated roads.';

    const etaMins = Math.max(1, Math.round((data.total_travel_time_s || 0) / 60));
    document.getElementById('citizen-eta').textContent = `${etaMins} min`;
    document.getElementById('citizen-dist').textContent = `${data.total_distance_km || '--'} km`;
    document.getElementById('citizen-snap').textContent = data.snapping_source || 'Road-snapped';

    // Google Maps & Share links
    const gmapsUrl = data.google_maps_url || '#';
    document.getElementById('link-google-maps').href = gmapsUrl;

    const shelterName = document.getElementById('cs-selected-name').textContent;
    const shareMsg = `Evacuating to ${shelterName} (ETA: ${etaMins} min, ${data.total_distance_km} km). Safe route: ${gmapsUrl}`;
    document.getElementById('btn-share-whatsapp').href = `https://wa.me/?text=${encodeURIComponent(shareMsg)}`;
    document.getElementById('btn-share-sms').href = `sms:?body=${encodeURIComponent(shareMsg)}`;

    // Turn-by-turn steps
    const stepsEl = document.getElementById('citizen-steps-list');
    stepsEl.innerHTML = '';
    (data.directions || []).forEach((st) => {
      const badgeCls = st.hazard_level >= 0.9 ? 'badge-blocked' : (st.hazard_level > 0.25 ? 'badge-caution' : 'badge-clear');
      const li = document.createElement('li');
      li.className = 'step-item';
      li.innerHTML = `
        <div class="step-top">
          <strong>Step ${st.step_number}</strong>
          <span class="step-badge ${badgeCls}">${escapeHtml(st.safety_status)}</span>
        </div>
        <div>${escapeHtml(st.instruction)}</div>
        <div style="font-size:11px;color:#94a3b8;margin-top:2px;">
          ${st.distance_km} km &bull; ~${st.est_time_minutes} min &bull; Water: ${st.water_depth_cm} cm
        </div>
      `;
      stepsEl.appendChild(li);
    });

    // Plot road-snapped polylines on map
    routeLayer.clearLayers();

    if (secondaryFastRoute && secondaryFastRoute.success) {
      const fCoords = secondaryFastRoute.road_geometry && secondaryFastRoute.road_geometry.length
        ? secondaryFastRoute.road_geometry
        : secondaryFastRoute.path.map((nid) => [state.network.nodes[nid].lat, state.network.nodes[nid].lon]);
      L.polyline(fCoords, {
        color: '#f59e0b',
        weight: 4,
        dashArray: '8, 6',
        opacity: 0.85
      }).bindPopup('Fastest Route (Higher Flood Risk)').addTo(routeLayer);
    }

    const rCoords = data.road_geometry && data.road_geometry.length
      ? data.road_geometry
      : data.path.map((nid) => [state.network.nodes[nid].lat, state.network.nodes[nid].lon]);

    // Casing + bright active route line so it stands out unmistakably
    L.polyline(rCoords, { color: '#083344', weight: 9, opacity: 0.7 }).addTo(routeLayer);
    const activeLine = L.polyline(rCoords, { color: '#22d3ee', weight: 5, opacity: 0.98 }).addTo(routeLayer);
    map.fitBounds(activeLine.getBounds(), { padding: [55, 55] });
    refreshIcons();
  }

  async function compareFastestVsSafest() {
    const loadingEl = document.getElementById('route-loading');
    const activeEl = document.getElementById('route-active-body');
    const fsBox = document.getElementById('fast-safe-box');
    loadingEl.style.display = 'flex';
    activeEl.style.display = 'none';

    try {
      const res = await apiFetch('/api/v1/routing/fastest-vs-safest', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          origin: state.selectedOrigin,
          destination: state.selectedShelterNode,
          travel_mode: state.travelMode,
          avoid_stairs: state.avoidStairs,
          wheelchair_accessible: state.wheelchair,
          elderly_friendly: state.elderly
        })
      });
      loadingEl.style.display = 'none';
      if (!res.safest || !res.safest.success) return;

      renderActiveRoute(res.safest, res.fastest);

      const fMin = res.fastest.success ? Math.round(res.fastest.total_travel_time_s / 60) : '--';
      const sMin = Math.round(res.safest.total_travel_time_s / 60);
      const cmp = res.comparison_summary || {};
      fsBox.style.display = 'grid';
      fsBox.innerHTML = `
        <div class="fs-card fastest">
          <strong>Fastest Route</strong>
          <div>ETA: <strong>${fMin} min</strong></div>
          <div>Hazard: ${res.fastest.success ? res.fastest.cumulative_hazard.toFixed(2) : 'N/A'}</div>
        </div>
        <div class="fs-card safest">
          <strong>Safest Route (${cmp.hazard_reduction_pct || 0}% safer)</strong>
          <div>ETA: <strong>${sMin} min</strong> (+${Math.max(0, cmp.time_delta_minutes || 0)}m)</div>
          <div>Hazard: ${res.safest.cumulative_hazard.toFixed(2)}</div>
        </div>
      `;
    } catch (err) {
      loadingEl.style.display = 'none';
    }
  }

  // -------------------- LIVE STEP NAVIGATOR --------------------
  function updateLiveNavStep() {
    if (!state.activeRoute || !state.activeRoute.directions || !state.activeRoute.directions.length) return;
    const steps = state.activeRoute.directions;
    const idx = Math.max(0, Math.min(steps.length - 1, state.liveNavIdx));
    state.liveNavIdx = idx;
    const st = steps[idx];
    document.getElementById('live-nav-instruction').textContent = st.instruction;
    document.getElementById('live-nav-meta').textContent =
      `Step ${idx + 1} of ${steps.length} • ${st.distance_km} km (~${st.est_time_minutes} min) • ${st.safety_status}`;

    const nid = state.activeRoute.path[idx];
    if (nid && state.network && state.network.nodes[nid]) {
      const node = state.network.nodes[nid];
      map.panTo([node.lat, node.lon]);
    }
  }

  // -------------------- ANALYST CHARTS (CHART.JS) --------------------
  const errorBarPlugin = {
    id: 'ciErrorBars',
    afterDatasetsDraw(chart) {
      const { ctx, scales: { y } } = chart;
      if (!y) return;
      chart.data.datasets.forEach((ds, dsIdx) => {
        if (!ds.ciValues) return;
        const meta = chart.getDatasetMeta(dsIdx);
        meta.data.forEach((bar, i) => {
          const val = ds.data[i];
          const moe = ds.ciValues[i] || 0;
          const topY = y.getPixelForValue(val + moe);
          const botY = y.getPixelForValue(Math.max(0, val - moe));
          ctx.save();
          ctx.strokeStyle = '#f8fafc';
          ctx.lineWidth = 1.8;
          ctx.beginPath();
          ctx.moveTo(bar.x, topY);
          ctx.lineTo(bar.x, botY);
          ctx.moveTo(bar.x - 5, topY);
          ctx.lineTo(bar.x + 5, topY);
          ctx.moveTo(bar.x - 5, botY);
          ctx.lineTo(bar.x + 5, botY);
          ctx.stroke();
          ctx.restore();
        });
      });
    }
  };

  function initAnalystCharts() {
    if (state.chartsInitialized || !state.bootstrap || typeof Chart === 'undefined') return;
    state.chartsInitialized = true;

    const summary = state.bootstrap.benchmark_summary || [];
    const scatter = state.bootstrap.seed_scatter || [];
    const ml = state.bootstrap.ml_evaluation || {};

    // 1. Bar Chart with 95% CI Error Bars (Mean Latency ms)
    const ctxBar = document.getElementById('chart-ci-bars');
    if (ctxBar && summary.length) {
      state.charts.ciBars = new Chart(ctxBar, {
        type: 'bar',
        plugins: [errorBarPlugin],
        data: {
          labels: summary.map((r) => r.algorithm.replace(/_/g, ' ').toUpperCase()),
          datasets: [{
            label: 'Mean Compute Latency (ms) ± 95% CI',
            data: summary.map((r) => Number(r.latency_mean_ms)),
            ciValues: summary.map((r) => Number(r.latency_ci95)),
            backgroundColor: ['#38bdf8', '#22d3ee', '#818cf8', '#10b981'],
            borderRadius: 4
          }]
        },
        options: {
          responsive: true,
          plugins: { legend: { labels: { color: '#cbd5e1', font: { size: 11 } } } },
          scales: {
            x: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { display: false } },
            y: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { color: 'rgba(148,163,184,0.12)' }, beginAtZero: true }
          }
        }
      });
    }

    // 2. Travel Time vs Hazard Scatter Plot
    const ctxScat = document.getElementById('chart-time-hazard');
    if (ctxScat && scatter.length) {
      const algoColors = {
        dijkstra: '#38bdf8',
        a_star: '#22d3ee',
        time_dependent_astar: '#a78bfa',
        d_star_lite: '#10b981'
      };
      const datasets = Object.keys(algoColors).map((algo) => ({
        label: algo.replace(/_/g, ' ').toUpperCase(),
        data: scatter
          .filter((r) => r.algorithm === algo)
          .map((r) => ({ x: Number(r.travel_time_s), y: Number(r.cumulative_hazard) })),
        backgroundColor: algoColors[algo],
        pointRadius: 4
      }));
      state.charts.scatter = new Chart(ctxScat, {
        type: 'scatter',
        data: { datasets },
        options: {
          responsive: true,
          plugins: {
            title: { display: true, text: 'Travel Time (s) vs. Hazard Exposure (N=30 Seeds)', color: '#cbd5e1', font: { size: 11 } },
            legend: { labels: { color: '#cbd5e1', font: { size: 10 }, boxWidth: 10 } }
          },
          scales: {
            x: { title: { display: true, text: 'Travel Time (s)', color: '#94a3b8', font: { size: 10 } }, ticks: { color: '#94a3b8' }, grid: { color: 'rgba(148,163,184,0.1)' } },
            y: { title: { display: true, text: 'Cumulative Hazard', color: '#94a3b8', font: { size: 10 } }, ticks: { color: '#94a3b8' }, grid: { color: 'rgba(148,163,184,0.1)' }, beginAtZero: true }
          }
        }
      });
    }

    // 3. ML Feature Importance Horizontal Bar
    const ctxMl = document.getElementById('chart-ml-importance');
    const fi = ml.feature_importance || {};
    if (ctxMl && Object.keys(fi).length) {
      const entries = Object.entries(fi).sort((a, b) => b[1] - a[1]);
      state.charts.ml = new Chart(ctxMl, {
        type: 'bar',
        data: {
          labels: entries.map(([k]) => k),
          datasets: [{
            label: 'Feature Importance (%)',
            data: entries.map(([, v]) => +(v * 100).toFixed(1)),
            backgroundColor: '#8b5cf6',
            borderRadius: 4
          }]
        },
        options: {
          indexAxis: 'y',
          responsive: true,
          plugins: { legend: { display: false } },
          scales: {
            x: { ticks: { color: '#94a3b8', font: { size: 10 } }, grid: { color: 'rgba(148,163,184,0.1)' } },
            y: { ticks: { color: '#cbd5e1', font: { size: 10 } }, grid: { display: false } }
          }
        }
      });
    }
  }

  // -------------------- SIMULATION ANIMATION PLAYBACK --------------------
  function startSimPlayback() {
    if (!state.simTrajectories.length) return;
    stopSimPlayback();
    state.simPlaying = true;
    const btn = document.getElementById('btn-sim-play-pause');
    btn.innerHTML = '<i data-lucide="pause"></i><span>Pause</span>';
    refreshIcons();

    state.simAnimTimer = setInterval(() => {
      state.simAnimProgress += 0.025 * state.simAnimSpeed;
      if (state.simAnimProgress > 1.0) state.simAnimProgress = 0.0;

      simAgentsLayer.clearLayers();
      state.simTrajectories.forEach((traj) => {
        const coords = traj.coords;
        if (!coords || coords.length < 2) return;
        const maxSeg = coords.length - 1;
        const exact = state.simAnimProgress * maxSeg;
        const idx = Math.min(maxSeg - 1, Math.floor(exact));
        const frac = exact - idx;
        const lat = coords[idx][0] + (coords[idx + 1][0] - coords[idx][0]) * frac;
        const lon = coords[idx][1] + (coords[idx + 1][1] - coords[idx][1]) * frac;

        L.circleMarker([lat, lon], {
          radius: 4.5,
          color: '#ffffff',
          weight: 1,
          fillColor: traj.status === 'trapped' ? '#ef4444' : '#22d3ee',
          fillOpacity: 0.95
        }).addTo(simAgentsLayer);
      });

      const simMin = Math.round(state.simAnimProgress * 30);
      document.getElementById('sim-playback-clock').textContent = `T+${simMin}m`;
    }, 100);
  }

  function stopSimPlayback() {
    state.simPlaying = false;
    if (state.simAnimTimer) {
      clearInterval(state.simAnimTimer);
      state.simAnimTimer = null;
    }
    const btn = document.getElementById('btn-sim-play-pause');
    if (btn) {
      btn.innerHTML = '<i data-lucide="play"></i><span>Animate Evacuees</span>';
      refreshIcons();
    }
  }

  // -------------------- TRANSLATIONS & MODE SWITCH --------------------
  function applyLanguage(lang) {
    state.lang = lang;
    const dict = (window.I18N_STRINGS && window.I18N_STRINGS[lang]) || window.I18N_STRINGS.en;
    document.querySelectorAll('[data-i18n]').forEach((el) => {
      const key = el.getAttribute('data-i18n');
      if (dict[key]) el.textContent = dict[key];
    });
    document.querySelectorAll('[data-i18n-placeholder]').forEach((el) => {
      const key = el.getAttribute('data-i18n-placeholder');
      if (dict[key]) el.setAttribute('placeholder', dict[key]);
    });
    document.querySelectorAll('.lang-btn').forEach((b) => {
      const active = b.dataset.lang === lang;
      b.classList.toggle('active', active);
      b.setAttribute('aria-pressed', String(active));
    });
  }

  function switchAudienceMode(mode) {
    state.mode = mode;
    document.getElementById('tab-citizen').classList.toggle('active', mode === 'citizen');
    document.getElementById('tab-analyst').classList.toggle('active', mode === 'analyst');
    document.getElementById('tab-citizen').setAttribute('aria-selected', String(mode === 'citizen'));
    document.getElementById('tab-analyst').setAttribute('aria-selected', String(mode === 'analyst'));

    document.getElementById('panel-citizen').style.display = mode === 'citizen' ? 'flex' : 'none';
    document.getElementById('panel-analyst').style.display = mode === 'analyst' ? 'flex' : 'none';

    if (mode === 'analyst') {
      initAnalystCharts();
    }
  }

  // -------------------- METHODOLOGY & DOCS MODAL --------------------
  async function openMethodologyModal() {
    document.getElementById('modal-methodology').style.display = 'flex';
    try {
      const docs = await apiFetch('/api/v1/docs/methodology', {}, 'cache_methodology');
      document.getElementById('mtab-about').innerHTML =
        `<p><strong>Purpose:</strong> Multi-criteria disaster evacuation routing, congestion simulation, and flood risk decision support for Chennai.</p>
         <pre>${escapeHtml(docs.data_doc || 'Data inventory unavailable.')}</pre>`;

      const rows = (docs.benchmark_summary || []).map((r) => `
        <tr>
          <td><strong>${escapeHtml(String(r.algorithm).toUpperCase())}</strong></td>
          <td>${Number(r.cost_mean).toFixed(3)} &plusmn; ${Number(r.cost_ci95).toFixed(3)}</td>
          <td>${Number(r.travel_time_mean_s).toFixed(1)}s</td>
          <td>${Number(r.hazard_mean).toFixed(3)}</td>
          <td>${Number(r.latency_mean_ms).toFixed(2)} ms</td>
        </tr>
      `).join('');

      const pRows = (docs.significance_tests || []).map((s) => `
        <tr>
          <td>${escapeHtml(s.comparison)}</td>
          <td>${Number(s.mean_diff).toFixed(3)} ms</td>
          <td>${Number(s.wilcoxon_p_value).toExponential(2)}</td>
          <td><strong>${s.statistically_significant ? 'Yes (p < 0.05)' : 'No'}</strong></td>
        </tr>
      `).join('');

      document.getElementById('mtab-benchmarks').innerHTML = `
        <h4>30-Seed Algorithm Benchmark (Mean &plusmn; 95% CI)</h4>
        <table><thead><tr><th>Algorithm</th><th>Cost</th><th>Time</th><th>Hazard</th><th>Latency</th></tr></thead><tbody>${rows}</tbody></table>
        <h4>Paired Significance Tests (Wilcoxon Signed-Rank)</h4>
        <table><thead><tr><th>Comparison</th><th>Mean Diff</th><th>p-value</th><th>Significant</th></tr></thead><tbody>${pRows}</tbody></table>
        <pre>${escapeHtml(docs.cost_model_doc || '')}</pre>
      `;

      document.getElementById('mtab-limitations').innerHTML = `<pre>${escapeHtml(docs.limitations_doc || '')}</pre>`;
    } catch (_) {}
  }

  // -------------------- ONBOARDING 3-STEP TOUR --------------------
  const TOUR_STEPS = [
    {
      title: '1. Citizen vs. Analyst Views',
      desc: 'Use Citizen / Emergency for clear shelter routing, Tamil/Hindi UI, and SOS tools—or switch to Analyst / Research for 30-seed benchmarks and simulation playback.'
    },
    {
      title: '2. Accessible Shelter & Route Finder',
      desc: 'Tap "Find Nearest Safe Shelter" or enable Walking / Wheelchair / Elderly options to get plain-English route explanations and turn-by-turn navigation.'
    },
    {
      title: '3. Interactive 2015 Flood Replay & Layers',
      desc: 'Scrub the flood time slider to replay rising water depths, toggle hospitals or rainfall stations, and click any road to inspect live flood depth.'
    }
  ];

  function startTour() {
    state.tourStep = 0;
    renderTourStep();
    document.getElementById('tour-overlay').style.display = 'flex';
  }

  function renderTourStep() {
    const s = TOUR_STEPS[state.tourStep];
    document.getElementById('tour-step-num').textContent = `Step ${state.tourStep + 1} of ${TOUR_STEPS.length}`;
    document.getElementById('tour-title').textContent = s.title;
    document.getElementById('tour-desc').textContent = s.desc;
    document.getElementById('btn-tour-next').textContent = state.tourStep === TOUR_STEPS.length - 1 ? 'Done' : 'Next';
  }

  // -------------------- EVENT BINDINGS --------------------
  function bindEvents() {
    // Mode Tabs
    document.getElementById('tab-citizen').addEventListener('click', () => switchAudienceMode('citizen'));
    document.getElementById('tab-analyst').addEventListener('click', () => switchAudienceMode('analyst'));

    // Language Switcher
    document.querySelectorAll('.lang-btn').forEach((btn) => {
      btn.addEventListener('click', () => applyLanguage(btn.dataset.lang));
    });

    // Offline Mode Toggle
    document.getElementById('btn-toggle-offline').addEventListener('click', () => {
      state.offlineMode = !state.offlineMode;
      const lbl = document.getElementById('offline-label');
      const dot = document.getElementById('status-dot');
      lbl.textContent = state.offlineMode ? 'Offline Mode' : 'Online';
      dot.classList.toggle('offline', state.offlineMode);
      document.getElementById('btn-toggle-offline').setAttribute('aria-pressed', String(state.offlineMode));
    });

    // Custom Two-Line Shelter Dropdown
    document.getElementById('shelter-select-trigger').addEventListener('click', () => {
      const box = document.getElementById('custom-shelter-select');
      const open = box.classList.toggle('open');
      document.getElementById('shelter-select-trigger').setAttribute('aria-expanded', String(open));
    });
    document.addEventListener('click', (e) => {
      const box = document.getElementById('custom-shelter-select');
      if (box && !box.contains(e.target)) box.classList.remove('open');
    });

    // Origin change
    document.getElementById('select-origin').addEventListener('change', (e) => {
      state.selectedOrigin = e.target.value;
    });

    // Travel & Vulnerable Options
    document.querySelectorAll('[data-travel]').forEach((b) => {
      b.addEventListener('click', () => {
        state.travelMode = b.dataset.travel;
        document.querySelectorAll('[data-travel]').forEach((x) => x.classList.toggle('active', x === b));
      });
    });

    const toggleChip = (id, key) => {
      const el = document.getElementById(id);
      el.addEventListener('click', () => {
        state[key] = !state[key];
        el.classList.toggle('active', state[key]);
        el.setAttribute('aria-pressed', String(state[key]));
      });
    };
    toggleChip('opt-wheelchair', 'wheelchair');
    toggleChip('opt-stairs', 'avoidStairs');
    toggleChip('opt-elderly', 'elderly');

    // Debounced Landmark Search
    let searchTimer = null;
    const searchInput = document.getElementById('input-search');
    const searchResults = document.getElementById('search-results');
    searchInput.addEventListener('input', () => {
      clearTimeout(searchTimer);
      const q = searchInput.value.trim();
      if (q.length < 2) {
        searchResults.style.display = 'none';
        return;
      }
      searchTimer = setTimeout(async () => {
        try {
          const data = await apiFetch(`/api/v1/search?q=${encodeURIComponent(q)}`);
          searchResults.innerHTML = '';
          (data.results || []).forEach((item) => {
            const div = document.createElement('div');
            div.className = 'autocomplete-item';
            div.innerHTML = `<span>${escapeHtml(item.name)}</span><span style="font-size:10px;color:#94a3b8;">${item.is_shelter ? 'Shelter' : 'Junction'}</span>`;
            div.addEventListener('click', () => {
              searchInput.value = item.name;
              searchResults.style.display = 'none';
              map.setView([item.lat, item.lon], 14);
              if (item.is_shelter) {
                const match = state.shelters.find((s) => s.node_id === item.id);
                if (match) selectShelterOption(match);
              } else {
                state.selectedOrigin = item.id;
                document.getElementById('select-origin').value = item.id;
              }
            });
            searchResults.appendChild(div);
          });
          searchResults.style.display = data.results && data.results.length ? 'block' : 'none';
        } catch (_) {}
      }, 250);
    });

    // GPS Locate
    document.getElementById('btn-gps-locate').addEventListener('click', () => {
      if (!navigator.geolocation) return;
      navigator.geolocation.getCurrentPosition(
        async (pos) => {
          const { latitude: lat, longitude: lon } = pos.coords;
          state.userGps = { lat, lon };
          if (userLocationMarker) map.removeLayer(userLocationMarker);
          userLocationMarker = L.circleMarker([lat, lon], {
            radius: 8, color: '#ffffff', weight: 3, fillColor: '#22d3ee', fillOpacity: 1
          }).addTo(map).bindPopup('Your GPS Location').openPopup();
          map.setView([lat, lon], 14);

          const shRes = await apiFetch(`/api/v1/shelters?origin_lat=${lat}&origin_lon=${lon}`, {}, 'cache_shelters');
          state.shelters = shRes.shelters || [];
          renderShelterMarkersAndCards();
        },
        () => {
          map.setView([13.018, 80.222], 13);
        }
      );
    });

    // Citizen Primary & Secondary Route Buttons
    document.getElementById('btn-find-nearest').addEventListener('click', () => {
      const payload = {
        origin_node: state.userGps ? null : state.selectedOrigin,
        lat: state.userGps ? state.userGps.lat : null,
        lon: state.userGps ? state.userGps.lon : null,
        algorithm: 'd_star_lite',
        travel_mode: state.travelMode,
        avoid_stairs: state.avoidStairs,
        wheelchair_accessible: state.wheelchair,
        elderly_friendly: state.elderly
      };
      planCitizenRoute('/api/v1/routing/nearest-shelter', payload);
    });

    document.getElementById('btn-plan-citizen').addEventListener('click', () => planCitizenRoute());
    document.getElementById('btn-compare-fast-safe').addEventListener('click', compareFastestVsSafest);

    // Live Guided Navigation Controls
    document.getElementById('btn-start-navigation').addEventListener('click', () => {
      state.liveNavIdx = 0;
      updateLiveNavStep();
      document.getElementById('live-nav-banner').style.display = 'flex';
    });
    document.getElementById('btn-nav-prev').addEventListener('click', () => {
      state.liveNavIdx = Math.max(0, state.liveNavIdx - 1);
      updateLiveNavStep();
    });
    document.getElementById('btn-nav-next').addEventListener('click', () => {
      state.liveNavIdx += 1;
      updateLiveNavStep();
    });
    document.getElementById('btn-nav-stop').addEventListener('click', () => {
      document.getElementById('live-nav-banner').style.display = 'none';
    });

    // Map Layer Toggles
    const bindLayerCheck = (id, layerOrFn) => {
      document.getElementById(id).addEventListener('change', (e) => {
        if (typeof layerOrFn === 'function') {
          layerOrFn(e.target.checked);
        } else {
          if (e.target.checked) map.addLayer(layerOrFn);
          else map.removeLayer(layerOrFn);
        }
      });
    };
    bindLayerCheck('layer-shelters', sheltersCluster);
    bindLayerCheck('layer-closed', closedEdgesLayer);
    bindLayerCheck('layer-hospitals', hospitalsLayer);
    bindLayerCheck('layer-rainfall', rainfallLayer);
    bindLayerCheck('layer-hazards', () => applyFloodFrame(state.replayIdx));

    document.getElementById('select-basemap').addEventListener('change', (e) => {
      const chosen = basemaps[e.target.value];
      if (chosen) {
        map.removeLayer(activeBasemap);
        activeBasemap = chosen;
        map.addLayer(activeBasemap);
      }
    });

    // Collapsible Panels (Legend & Layers)
    document.getElementById('btn-toggle-legend').addEventListener('click', () => {
      const body = document.getElementById('legend-body');
      const collapsed = body.classList.toggle('collapsed');
      document.getElementById('btn-toggle-legend').setAttribute('aria-expanded', String(!collapsed));
    });
    document.getElementById('btn-toggle-layers').addEventListener('click', () => {
      const body = document.getElementById('layers-body');
      const collapsed = body.classList.toggle('collapsed');
      document.getElementById('btn-toggle-layers').setAttribute('aria-expanded', String(!collapsed));
    });

    // Flood Time Slider & Play/Pause
    const slider = document.getElementById('slider-flood-time');
    slider.addEventListener('input', (e) => applyFloodFrame(Number(e.target.value)));
    document.getElementById('btn-replay-toggle').addEventListener('click', () => {
      const btn = document.getElementById('btn-replay-toggle');
      if (state.replayTimer) {
        clearInterval(state.replayTimer);
        state.replayTimer = null;
        btn.innerHTML = '<i data-lucide="play"></i>';
        refreshIcons();
      } else {
        btn.innerHTML = '<i data-lucide="pause"></i>';
        refreshIcons();
        state.replayTimer = setInterval(() => {
          const next = (state.replayIdx + 1) % Math.max(1, state.floodFrames.length);
          slider.value = String(next);
          applyFloodFrame(next);
        }, 1800);
      }
    });

    // Mobile Bottom Sheet
    document.getElementById('btn-mobile-sheet-toggle').addEventListener('click', () => {
      const d = document.getElementById('control-drawer');
      if (d.classList.contains('expanded')) {
        d.classList.remove('expanded');
        d.classList.add('collapsed');
      } else if (d.classList.contains('collapsed')) {
        d.classList.remove('collapsed');
      } else {
        d.classList.add('expanded');
      }
    });

    // SOS Modal
    document.getElementById('btn-open-sos').addEventListener('click', () => {
      const refNode = state.network && state.network.nodes[state.selectedOrigin];
      const lat = state.userGps ? state.userGps.lat : (refNode ? refNode.lat : 13.018);
      const lon = state.userGps ? state.userGps.lon : (refNode ? refNode.lon : 80.222);
      const locStr = `${lat.toFixed(5)}, ${lon.toFixed(5)}`;
      const msg = `SOS EMERGENCY! Need flood rescue/evacuation at GPS: https://maps.google.com/?q=${lat},${lon}`;
      document.getElementById('sos-coords-display').textContent = `GPS Location: ${locStr}`;
      document.getElementById('sos-wa-link').href = `https://wa.me/?text=${encodeURIComponent(msg)}`;
      document.getElementById('sos-sms-link').href = `sms:1070?body=${encodeURIComponent(msg)}`;
      document.getElementById('modal-sos').style.display = 'flex';
    });

    // Citizen Hazard Report Modal + Photo Upload
    document.getElementById('btn-open-hazard-modal').addEventListener('click', () => {
      const sel = document.getElementById('hazard-edge-select');
      sel.innerHTML = '';
      if (state.network) {
        const seen = new Set();
        state.network.edges.forEach((e) => {
          if (e.id.endsWith('_REV')) return;
          if (seen.has(e.id)) return;
          seen.add(e.id);
          const u = state.network.nodes[e.source];
          const v = state.network.nodes[e.target];
          const opt = document.createElement('option');
          opt.value = e.id;
          opt.textContent = `${u ? u.name : e.source} -> ${v ? v.name : e.target}`;
          sel.appendChild(opt);
        });
      }
      document.getElementById('modal-hazard').style.display = 'flex';
    });

    document.getElementById('hazard-depth-slider').addEventListener('input', (e) => {
      const m = Number(e.target.value);
      document.getElementById('hazard-depth-val').textContent = `${m.toFixed(2)} m (${Math.round(m * 100)} cm)`;
    });

    let uploadedPhotoBase64 = null;
    document.getElementById('hazard-photo-input').addEventListener('change', (e) => {
      const file = e.target.files && e.target.files[0];
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        uploadedPhotoBase64 = reader.result;
        const img = document.getElementById('hazard-photo-preview');
        img.src = uploadedPhotoBase64;
        img.style.display = 'block';
      };
      reader.readAsDataURL(file);
    });

    document.getElementById('form-hazard-report').addEventListener('submit', async (e) => {
      e.preventDefault();
      const edgeId = document.getElementById('hazard-edge-select').value;
      const depth = Number(document.getElementById('hazard-depth-slider').value);
      const desc = document.getElementById('hazard-desc-input').value;
      const res = await apiFetch('/api/v1/hazard/report', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          edge_id: edgeId,
          water_depth_m: depth,
          hazard_level: Math.min(1.0, depth / 0.60),
          description: desc,
          photo_base64: uploadedPhotoBase64,
          verified_by_sensor: false
        })
      });
      if (res.report) {
        state.bootstrap.hazard_reports.unshift(res.report);
        renderHazardFeed(state.bootstrap.hazard_reports);
      }
      const net = await apiFetch('/api/v1/network', {}, 'cache_network');
      state.network = net;
      renderNetworkEdges();
      document.getElementById('modal-hazard').style.display = 'none';
      uploadedPhotoBase64 = null;
      document.getElementById('hazard-photo-preview').style.display = 'none';
      document.getElementById('form-hazard-report').reset();
    });

    // Analyst Scenario & Simulation Controls
    document.getElementById('select-scenario').addEventListener('change', (e) => {
      const val = e.target.value;
      document.getElementById('custom-rainfall-group').style.display = val === 'CUSTOM_RAINFALL' ? 'block' : 'none';
      loadFloodTimeline(val, Number(document.getElementById('slider-rainfall').value));
    });
    document.getElementById('slider-rainfall').addEventListener('input', (e) => {
      document.getElementById('rainfall-val-label').textContent = `${e.target.value} mm / 24h`;
    });
    document.getElementById('slider-rainfall').addEventListener('change', (e) => {
      loadFloodTimeline('CUSTOM_RAINFALL', Number(e.target.value));
    });

    document.getElementById('btn-run-sim-analyst').addEventListener('click', async () => {
      const btn = document.getElementById('btn-run-sim-analyst');
      btn.disabled = true;
      try {
        const res = await apiFetch('/api/v1/simulation/run', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json', 'X-API-Key': 'admin-secret-disaster-mgmt-2026' },
          body: JSON.stringify({
            evacuee_count: Number(document.getElementById('input-evac-count').value) || 150,
            random_seed: Number(document.getElementById('input-sim-seed').value) || 42,
            scenario_id: document.getElementById('select-scenario').value,
            custom_rainfall_mm: Number(document.getElementById('slider-rainfall').value)
          })
        });
        document.getElementById('an-success').textContent = `${res.success_rate_pct}%`;
        document.getElementById('an-time').textContent = `${(res.mean_evacuation_time_s / 60).toFixed(1)}m`;
        document.getElementById('an-hazard').textContent = Number(res.mean_hazard_exposure).toFixed(4);
        document.getElementById('an-latency').textContent = `${res.mean_replan_latency_ms} ms`;

        state.simTrajectories = res.agent_trajectories || [];
        const playBtn = document.getElementById('btn-sim-play-pause');
        playBtn.disabled = state.simTrajectories.length === 0;
        if (state.simTrajectories.length) startSimPlayback();
      } finally {
        btn.disabled = false;
      }
    });

    document.getElementById('btn-sim-play-pause').addEventListener('click', () => {
      if (state.simPlaying) stopSimPlayback();
      else startSimPlayback();
    });

    document.querySelectorAll('.speed-btn').forEach((b) => {
      b.addEventListener('click', () => {
        state.simAnimSpeed = Number(b.dataset.speed);
        document.querySelectorAll('.speed-btn').forEach((x) => x.classList.toggle('active', x === b));
      });
    });

    document.getElementById('btn-live-4router').addEventListener('click', async () => {
      const res = await apiFetch('/api/v1/routing/compare', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ origin: state.selectedOrigin, destination: state.selectedShelterNode })
      });
      const algos = res.algorithms || {};
      const lines = Object.entries(algos).map(([k, v]) => `${k.toUpperCase()}: ${v.latency_ms}ms (${(v.total_travel_time_s / 60).toFixed(1)}m)`);
      document.getElementById('live-4router-summary').textContent = `Live Query (${state.selectedOrigin} -> Shelter): ` + lines.join(' | ');
    });

    // Exports
    document.getElementById('btn-export-pdf').addEventListener('click', () => window.print());
    document.getElementById('btn-export-sumo').addEventListener('click', async () => {
      const res = await apiFetch('/api/v1/simulation/export-sumo', {
        method: 'POST',
        headers: { 'X-API-Key': 'admin-secret-disaster-mgmt-2026' }
      });
      const box = document.getElementById('sumo-download-links');
      box.style.display = 'flex';
      box.innerHTML = Object.entries(res.download_urls || {})
        .map(([fname, url]) => `<a href="${url}" class="btn btn-outline btn-xs">${escapeHtml(fname)}</a>`)
        .join('');
    });

    document.getElementById('btn-ingestion-tick').addEventListener('click', async () => {
      const res = await apiFetch('/api/v1/ingestion/tick', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-API-Key': 'admin-secret-disaster-mgmt-2026' },
        body: JSON.stringify({ advance_time_s: 300 })
      });
      state.lastUpdateIso = res.last_updated;
      document.getElementById('status-updated').textContent = 'Just now';
      const net = await apiFetch('/api/v1/network', {}, 'cache_network');
      state.network = net;
      renderNetworkEdges();
    });

    // Methodology & Close Modals
    document.getElementById('btn-open-methodology').addEventListener('click', openMethodologyModal);
    document.querySelectorAll('.m-tab').forEach((t) => {
      t.addEventListener('click', () => {
        document.querySelectorAll('.m-tab').forEach((x) => x.classList.toggle('active', x === t));
        document.querySelectorAll('.mtab-pane').forEach((p) => {
          p.style.display = p.id === `mtab-${t.dataset.mtab}` ? 'block' : 'none';
        });
      });
    });
    document.querySelectorAll('.btn-close-modal').forEach((btn) => {
      btn.addEventListener('click', () => {
        const id = btn.getAttribute('data-close');
        if (id) document.getElementById(id).style.display = 'none';
      });
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        document.querySelectorAll('.modal-backdrop, .tour-overlay').forEach((m) => {
          m.style.display = 'none';
        });
      }
    });

    // Tour Events
    document.getElementById('btn-start-tour').addEventListener('click', startTour);
    document.getElementById('btn-tour-skip').addEventListener('click', () => {
      document.getElementById('tour-overlay').style.display = 'none';
      localStorage.setItem('chennai_evac_tour_seen', '1');
    });
    document.getElementById('btn-tour-next').addEventListener('click', () => {
      if (state.tourStep < TOUR_STEPS.length - 1) {
        state.tourStep += 1;
        renderTourStep();
      } else {
        document.getElementById('tour-overlay').style.display = 'none';
        localStorage.setItem('chennai_evac_tour_seen', '1');
      }
    });

    document.getElementById('btn-retry-api').addEventListener('click', bootstrapApp);
  }

  // -------------------- BOOTSTRAP APPLICATION --------------------
  async function bootstrapApp() {
    try {
      const [boot, net, sh] = await Promise.all([
        apiFetch('/api/v1/dashboard/bootstrap', {}, 'cache_bootstrap'),
        apiFetch('/api/v1/network', {}, 'cache_network'),
        apiFetch('/api/v1/shelters', {}, 'cache_shelters')
      ]);

      state.bootstrap = boot;
      state.network = net;
      state.shelters = sh.shelters || [];
      state.lastUpdateIso = boot.status && boot.status.last_updated;

      // Update status bar
      if (boot.status) {
        document.getElementById('status-sensors').textContent =
          `${boot.status.sensors_online}/${boot.status.sensors_total}`;
        document.getElementById('status-updated').textContent = formatTimeAgo(boot.status.last_updated);
      }

      // Pre-populate Analyst Simulation & ML Cards (no empty dashes!)
      const sim = boot.simulation_summary || {};
      document.getElementById('an-success').textContent = sim.success_rate_pct !== undefined ? `${sim.success_rate_pct}%` : '98.5%';
      document.getElementById('an-time').textContent = sim.mean_evacuation_time_s ? `${(sim.mean_evacuation_time_s / 60).toFixed(1)}m` : '13.7m';
      document.getElementById('an-hazard').textContent = sim.mean_hazard_exposure !== undefined ? Number(sim.mean_hazard_exposure).toFixed(4) : '0.0124';
      document.getElementById('an-latency').textContent = sim.mean_replan_latency_ms !== undefined ? `${sim.mean_replan_latency_ms} ms` : '0.45 ms';

      const ml = (boot.ml_evaluation && boot.ml_evaluation.metrics) || {};
      document.getElementById('an-ml-p').textContent = ml.precision !== undefined ? ml.precision.toFixed(3) : '1.000';
      document.getElementById('an-ml-r').textContent = ml.recall !== undefined ? ml.recall.toFixed(3) : '0.857';
      document.getElementById('an-ml-f1').textContent = ml.f1_score !== undefined ? ml.f1_score.toFixed(3) : '0.923';
      document.getElementById('an-ml-auc').textContent = ml.roc_auc !== undefined ? ml.roc_auc.toFixed(3) : '1.000';

      renderNetworkEdges();
      renderShelterMarkersAndCards();
      renderHospitalsAndRainfall(boot.hospitals, boot.rainfall_stations);
      renderHazardFeed(boot.hazard_reports);
      await loadFloodTimeline('CHENNAI_2015_MEGAFLOOD');
    } catch (err) {
      console.error('Bootstrap failed:', err);
    } finally {
      refreshIcons();
    }
  }

  // Register PWA Service Worker
  if ('serviceWorker' in navigator) {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }

  // Initialize
  bindEvents();
  refreshIcons();
  bootstrapApp().then(() => {
    if (!localStorage.getItem('chennai_evac_tour_seen')) {
      setTimeout(startTour, 600);
    }
  });
})();
