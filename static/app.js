/* No build step, external assets, or browser-side secrets. */
const icons = {
  home: '<path d="m3 10 9-7 9 7v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1Z"/><path d="M9 21V12h6v9"/>',
  grid: '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
  light: '<path d="M9 18h6m-5 3h4M8.5 15.5a6 6 0 1 1 7 0L15 18H9Z"/><path d="M12 1v1M2 9H1m22 0h-1M4 3l1 1m14 0 1-1"/>',
  climate: '<path d="M12 2v20M3.3 7l17.4 10M3.3 17 20.7 7M9 4l3 3 3-3M9 20l3-3 3 3M3 10l4-1-1-4m12 14-1-4 4-1M6 19l1-4-4-1m18-4-4-1 1-4"/>',
  fan: '<circle cx="12" cy="12" r="2"/><path d="M10 10C3-1 20-1 15 9m0 2c13-3 6 13 0 5m-4-2c-3 13-13-1-4-2"/>',
  book: '<path d="M12 5C8 2 3 3 2 4v16c3-2 7-2 10 0 3-2 7-2 10 0V4c-1-1-6-2-10 1Zm0 0v15"/>',
  tool: '<path d="m14 7 3 3 4-4a7 7 0 0 1-9 9l-6 6-3-3 6-6a7 7 0 0 1 9-9Z"/>',
  systems: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M4 8h16m-12-2h1"/><circle cx="12" cy="14" r="3.5"/>',
  inventory: '<path d="M4 8h16v13H4ZM3 3h18v5H3Zm7 9h4"/>',
  homelab: '<rect x="3" y="4" width="18" height="7" rx="2"/><rect x="3" y="13" width="18" height="7" rx="2"/><path d="M7 7.5h.01M7 16.5h.01"/>',
  plug: '<path d="M8 2v5m8-5v5M6 7h12v3a6 6 0 0 1-12 0Zm6 9v6"/>',
  arrow: '<path d="M5 12h14m-6-6 6 6-6 6"/>',
  shield: '<path d="m12 2 8 4v6c0 6-8 10-8 10S4 18 4 12V6Z"/><path d="m8 12 3 3 5-6"/>',
  sun: '<circle cx="12" cy="12" r="4"/><path d="M12 1v2m0 18v2M1 12h2m18 0h2M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2"/>',
  moon: '<path d="M21 13A9 9 0 0 1 11 3a9 9 0 1 0 10 10Z"/>',
  cloud: '<path d="M6 18a4 4 0 1 1 .6-8A6 6 0 0 1 18 11a3.5 3.5 0 0 1-.5 7Z"/>',
  'partly-cloudy': '<path d="M10 20a3.5 3.5 0 1 1 .5-7A5 5 0 0 1 20 15a2.5 2.5 0 0 1-.5 5ZM7 2v2M2 8h2m-.5-4.5 1.4 1.4M11 3l-1 2M3 12l2-1m.5-1a3 3 0 0 1 4-4"/>',
  fog: '<path d="M5 14a3.5 3.5 0 0 1 1-7 5.5 5.5 0 0 1 10.5 1 3 3 0 0 1 2.5 6M5 17h14M8 21h8"/>',
  rain: '<path d="M6 15a3.5 3.5 0 1 1 .5-7 5.5 5.5 0 0 1 10.5 1 3 3 0 0 1 1 6ZM8 18l-1 3m6-3-1 3m6-3-1 3"/>',
  snow: '<path d="M6 15a3.5 3.5 0 1 1 .5-7 5.5 5.5 0 0 1 10.5 1 3 3 0 0 1 1 6ZM8 19v.1m4 2v.1m4-2v.1"/>',
  storm: '<path d="M6 15a3.5 3.5 0 1 1 .5-7 5.5 5.5 0 0 1 10.5 1 3 3 0 0 1 1 6M13 12l-4 6h5l-3 5"/>',
  leaf: '<path d="M20 3C6 0 1 8 6 16c8 7 17 0 14-13ZM4 21l11-12"/>',
  trash: '<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
  phone: '<path d="M7 3H3c-1 10 8 19 18 18v-4l-5-2-2 2a17 17 0 0 1-7-7l2-2Z"/>',
  check: '<path d="m5 12 4 4L19 6"/>',
  lock: '<rect x="5" y="10" width="14" height="11" rx="2"/><path d="M8 10V6a4 4 0 0 1 8 0v4m-4 4v3"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-11v1"/>',
};
const icon = (name, cls = '') => `<svg class="icon ${cls}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || icons.home}</svg>`;
const escape = value => String(value).replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const emptyTask = () => ({title:'', detail:'', due_date:'', repeat_mode:'', repeat_interval:1, repeat_unit:'days', system_id:''});
const state = {role:'guest', view:'guest', tab:'overview', room:'', devices:[], guide:null, csrf:'', demo:true, busy:false};
Object.assign(state, {deviceBackend:null, taskItems:[], taskToday:null, systems:[], systemCategory:'', systemSearch:'', guideEditor:null});
resetTaskForm();
resetSystemForm();
function resetTaskForm() {
  state.editingTask = null; state.taskDraft = emptyTask();
}
function resetSystemForm() {
  state.editingSystem = null; state.systemDraft = {category:'other'};
}
function clearOwnerData() {
  state.devices = []; state.deviceBackend = null; state.taskItems = []; state.taskToday = null; state.systems = [];
  state.systemCategory = ''; state.systemSearch = ''; state.guideEditor = null;
  state.vantage = null;
  state.monitoring = null;
  state.reminders = null;
  state.hortusfox = null;
  state.babyBuddy = null;
  state.ownerServices = null;
  resetTaskForm(); resetSystemForm();
}
async function loadTasks() {
  const maintenance = await api('/maintenance');
  state.taskItems = maintenance.items; state.taskToday = maintenance.today;
}
let toastTimer;
function toast(message, error = false) {
  const el = document.querySelector('#toast');
  el.textContent = message;
  el.className = `visible${error ? ' error' : ''}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { el.className = ''; }, 4000);
}
async function api(path, method = 'GET', body) {
  const multipart = body instanceof FormData;
  const headers = {'X-CSRF-Token':state.csrf, ...(!multipart && {'Content-Type':'application/json'})};
  const response = await fetch(`/api${path}`, {method, headers, body: multipart ? body : JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401 && !['/login', '/guide'].includes(path)) {
      state.role = 'guest'; state.view = 'guest'; state.tab = 'overview'; clearOwnerData(); render();
    }
    throw new Error(result.error || 'Something went wrong. Please try again.', {cause: result.code});
  }
  return result;
}
async function loadOwner() {
  const [, directory] = await Promise.all([loadDevices(), api('/systems'), loadTasks()]);
  state.systems = directory.systems;
}
async function loadDevices() {
  const {devices, ...backend} = await api('/devices');
  state.devices = devices; state.deviceBackend = backend;
  if (!deviceRooms().includes(state.room)) state.room = '';
}
async function deviceChange(path, method, body) {
  try {
    return await api(path, method, body);
  } catch (error) {
    if (error.cause === 'device_backend_error') await loadDevices();
    throw error;
  }
}
function restoreOwnerLocation() {
  const [tab, query = ''] = location.hash.slice(1).split('?');
  if (['overview','maintenance','systems','inventory','homelab','guide','integrations'].includes(tab)) state.tab = tab;
  const room = new URLSearchParams(query).get('room');
  state.room = state.devices.some(device => device.room === room) ? room : '';
}
function ownerLocation() {
  const room = state.room ? `?room=${encodeURIComponent(state.room)}` : '';
  return `/owner#${state.tab}${room}`;
}
function pickupCard(compact = false, guide = state.guide) {
  const pickup = guide.pickup;
  const date = new Date(`${pickup.date}T12:00:00`);
  const day = date.toLocaleDateString('en-US',{weekday:'long'});
  return `<article class="card pickup-card ${compact ? 'compact' : ''}"><div class="section-label">${icon('trash')} NEXT PICKUP <span class="tiny-badge">${guide.demo_content ? 'Example schedule' : 'Weekly schedule'}</span></div><div class="pickup-main"><div><h3>${pickup.days_away === 0 ? 'Today' : pickup.days_away === 1 ? 'Tomorrow' : day}</h3><p>${escape(pickup.bins)} <span class="dot-separator">·</span> ${escape(pickup.time)}</p></div><div class="calendar"><span>${date.toLocaleDateString('en-US',{month:'short'})}</span><strong>${date.getDate()}</strong></div></div>${!compact ? `<p class="muted small">${escape(pickup.instructions)}</p>` : ''}<div class="card-foot">${compact ? '<button class="text-button" data-nav="guide">Pickup details '+icon('arrow')+'</button>' : icon('info')+' Confirm collection day with your host.'}</div></article>`;
}
function hero(guest, guide = state.guide) {
  return `<section class="hero"><div class="hero-copy"><span class="eyebrow">${guest ? 'WELCOME TO OUR LITTLE CORNER' : 'YOUR HOME, AT A GLANCE'}</span><h2>${guest ? 'Make yourself<br>at home.' : 'A little more<br>at home.'}</h2><p>${guest ? escape(guide.welcome) : 'The little things, all in one place.<br>Settle in. Your house is in good hands.'}</p><span class="hero-note">${icon(guest ? 'leaf' : 'home')} ${guest ? 'A few helpful things for your stay' : 'Old house. A new chapter.'}</span></div><img src="/static/house.svg" alt="An illustrated green-roofed house surrounded by trees" class="house-art"></section>`;
}
function deviceCard(device) {
  const active = device.on;
  const unit = device.temperature_unit ?? '°F';
  const mock = state.deviceBackend.provider === 'mock';
  const unavailable = device.available === false;
  let control;
  if (unavailable) {
    control = '<p class="muted small">Unavailable in Home Assistant. Check this entity’s mapping and state.</p>';
  } else if (device.kind === 'climate') {
    const {target, temperature} = device;
    const min = device.target_min ?? (mock ? 60 : null);
    const max = device.target_max ?? (mock ? 85 : null);
    const modes = device.modes ?? ['cool','heat','auto','off'];
    const modeNames = {cool:'Cool',heat:'Heat',auto:'Auto',off:'Off',heat_cool:'Heat / cool',dry:'Dry',fan_only:'Fan only'};
    const stepButton = (step, label, end) => `<button class="step-button" data-device="${device.id}" data-step="${step}" aria-label="${label} target temperature" ${target == null || min == null || max == null || end ? 'disabled' : ''}>${step < 0 ? '−' : '+'}</button>`;
    control = `<div class="thermostat">${stepButton(-1,'Decrease',target <= min)}<div><strong>${target ?? '—'}${target == null ? '' : `<sup>${unit}</sup>`}</strong><span>${target == null ? 'No single target' : 'Target'} · ${temperature == null ? 'No reading' : `${temperature}${unit} inside`}</span></div>${stepButton(1,'Increase',target >= max)}</div>${modes.length ? `<label class="select-label">Mode <select data-device="${device.id}" data-setting="mode" aria-label="${escape(device.name)} mode">${modes.includes(device.mode) ? '' : '<option selected disabled>Choose mode</option>'}${modes.map(mode => `<option value="${mode}" ${mode === device.mode ? 'selected' : ''}>${modeNames[mode]}</option>`).join('')}</select></label>` : ''}`;
  } else if (device.kind === 'light') {
    control = device.dimmable === false ? `<div class="device-reading"><strong class="word-reading">${active ? 'On' : 'Off'}</strong></div>`
      : `<div class="device-reading light-level"><strong>${device.brightness == null ? '—' : `${device.brightness}<span>%</span>`}</strong><span>${active ? 'Brightness' : 'Off · set brightness to turn on'}</span></div><label class="range-label"><span class="sr-only">${escape(device.name)} brightness</span>${icon('sun')}<input type="range" min="0" max="100" value="${device.brightness ?? 0}" data-device="${device.id}" data-setting="brightness" aria-label="${escape(device.name)} brightness">${icon('sun')}</label>`;
  } else if (device.kind === 'plug') {
    control = `<div class="device-reading"><strong class="word-reading">${active ? 'On' : 'Off'}</strong><span>Smart plug</span></div>`;
  } else {
    control = `<div class="device-reading"><strong class="word-reading">${active ? 'On' : 'Off'}</strong><span>Keep things breezy</span></div>${device.has_speed === false ? '' : `<label class="select-label">Speed <select data-device="${device.id}" data-setting="speed" aria-label="${escape(device.name)} speed">${device.speed == null ? '<option selected disabled>Choose speed</option>' : ''}${['low','medium','high'].map(speed => `<option value="${speed}" ${speed === device.speed ? 'selected' : ''}>${speed[0].toUpperCase()+speed.slice(1)}</option>`).join('')}</select></label>`}`;
  }
  const power = unavailable ? '<span class="tiny-badge">Unavailable</span>'
    : device.kind === 'climate' ? `<span class="status-dot">${mock ? 'Mock' : active ? 'On' : 'Off'}</span>`
      : `<button class="switch ${active ? 'on' : ''}" role="switch" aria-checked="${active}" aria-label="${escape(device.name)} power" data-power="${device.id}"><span></span></button>`;
  return `<article class="card device-card ${active ? 'is-on' : ''}"><div class="device-top"><div class="device-icon ${device.kind}">${icon(device.kind)}</div>${power}</div><p class="room-label">${escape(device.room)}</p><h3>${escape(device.name)}</h3>${control}</article>`;
}
const deviceRooms = () => ['', ...new Set(state.devices.map(device => device.room))];
function quickScenes() {
  const {provider, health, scenes} = state.deviceBackend;
  const presets = [
    ['morning','sun','Good morning','Indoor lights 80% · outside off · AC 72°F Auto · fan off'],
    ['evening','moon','Cozy evening','All lights 45% · AC 72°F Auto · fan off'],
    ['away','leaf','Heading out','Lights &amp; fan off · AC 78°F Auto'],
  ];
  return `<section class="scenes-section"><div class="section-heading"><div><h2>Set the mood</h2><p>A small change for the whole house.</p></div><span class="subtle-label">QUICK SCENES</span></div><div class="scenes">${presets.map(([id,symbol,name,description]) => {
    const mapped = scenes.includes(id);
    const detail = provider === 'mock' ? description : !mapped ? 'Not mapped' : health === 'connected' ? 'Home Assistant scene' : 'Home Assistant unavailable';
    return `<button data-scene="${id}" ${!mapped || health === 'unreachable' ? 'disabled' : ''}><span class="scene-icon ${id}">${icon(symbol)}</span><span><strong>${name}</strong><small>${detail}</small></span>${icon('arrow')}</button>`;
  }).join('')}</div></section>`;
}
const weatherDay = new Intl.DateTimeFormat(undefined, {weekday:'short', timeZone:'UTC'});
function weatherCard(weather) {
  if (!weather) return '';
  if (!weather.current) {
    const message = weather.status === 'loading' ? 'Getting the local forecast…' : 'Weather is temporarily unavailable.';
    return `<section class="card weather-card"><h2>Local weather</h2><p class="muted" role="status">${message}</p></section>`;
  }
  const {current, today, forecast, location_name, wind_unit} = weather;
  const scale = weather.units === 'celsius' ? 'C' : 'F';
  const temp = value => `${Math.round(value)}°${scale}`;
  const extremes = day => `<span>High ${temp(day.high)}</span><span>Low ${temp(day.low)}</span>`;
  const details = [
    current.feels_like != null ? `Feels like ${temp(current.feels_like)}` : '',
    current.wind_speed != null ? `Wind ${Math.round(current.wind_speed)} ${escape(wind_unit)}` : '',
    current.humidity != null ? `Humidity ${Math.round(current.humidity)}%` : '',
  ].filter(Boolean).join(' · ');
  return `<section class="card weather-card" aria-label="Local weather">
    <div class="weather-summary"><h2>Local weather</h2>
      ${location_name ? `<p class="muted weather-location">${escape(location_name)}</p>` : ''}
      <div class="weather-current"><span class="weather-icon">${icon(current.condition.icon)}</span>
        <div><strong>${temp(current.temperature)}</strong><p>${escape(current.condition.label)}</p></div>
      </div>
      ${today ? `<p class="weather-range"><span>Today</span>${extremes(today)}</p>` : ''}
      ${details ? `<p class="muted">${details}</p>` : ''}
    </div>
    ${forecast.length ? `<div class="weather-outlook"><h3>${forecast.length}-day outlook</h3><ul>${forecast.map(day => `<li>
      <time datetime="${escape(day.date)}">${escape(weatherDay.format(new Date(day.date)))}</time>
      ${icon(day.condition.icon)}<span class="weather-condition">${escape(day.condition.label)}</span>
      <p class="weather-range">${extremes(day)}</p>
      ${day.precipitation == null ? '' : `<p class="muted">${Math.round(day.precipitation)}% precip.</p>`}
    </li>`).join('')}</ul></div>` : ''}
    <p class="weather-source muted">${weather.status === 'stale' ? 'Last available forecast · ' : ''}<a href="https://open-meteo.com/">Weather data by Open-Meteo</a></p>
  </section>`;
}
const weatherSlot = weather => weather ? `<div data-local-weather>${weatherCard(weather)}</div>` : '';
function setGuide(guide) {
  state.guide = guide;
  if (['loading', 'stale'].includes(guide.weather?.status)) refreshWeather(guide);
}
async function refreshWeather(guide) {
  // Use the existing guest proxy allowlist.
  for (const delay of [500, 1200, 1800]) {
    await new Promise(resolve => setTimeout(resolve, delay));
    if (state.guide !== guide) return;
    try {
      const {weather} = await api('/guide');
      if (state.guide !== guide) return;
      const previous = guide.weather?.status;
      guide.weather = weather;
      const slot = document.querySelector('[data-local-weather]');
      if (slot && weather?.status !== previous) slot.innerHTML = weatherCard(weather);
      if (!['loading', 'stale'].includes(weather?.status)) return;
    } catch {
      break;
    }
  }
  if (state.guide === guide && guide.weather?.status === 'loading') {
    guide.weather = {status:'unavailable'};
    const slot = document.querySelector('[data-local-weather]');
    if (slot) slot.innerHTML = weatherCard(guide.weather);
  }
}
function overview() {
  const lights = state.devices.filter(device => device.kind === 'light' && device.on).length;
  const climate = state.devices.find(device => device.kind === 'climate' && device.temperature != null);
  const {provider, health} = state.deviceBackend;
  const mock = provider === 'mock';
  const backendStatus = mock ? 'Simulated · no hardware connected' : health === 'connected' ? 'Connected' : 'Unavailable · controls paused';
  const rooms = deviceRooms();
  const devices = state.devices.filter(device => !state.room || state.room === device.room);
  const empty = health === 'unreachable' ? 'Device controls will return when Home Assistant reconnects.' : mock ? 'No mock devices configured.' : 'No Home Assistant devices mapped.';
  return `${hero(false)}<div class="stats"><div>${icon('light')}<strong>${health === 'unreachable' ? 'Lights unavailable' : `${lights} lights on`}</strong><span>A little glow</span></div><div>${icon('climate')}<strong>${climate ? `${climate.temperature}${climate.temperature_unit ?? '°F'} inside` : 'No temperature reading'}</strong><span>${mock ? 'Simulated reading' : 'Home Assistant reading'}</span></div><div>${icon('shield')}<strong>${mock ? 'Mock devices' : 'Home Assistant'}</strong><span>${backendStatus}</span></div></div>${weatherSlot(state.guide.weather)}<div id="plant-care-root"></div>${quickScenes()}<div class="dashboard-bottom"><section class="rooms-section"><div class="section-heading"><div><h2>Around the house <span class="count">${devices.length}</span></h2><p>All your everyday comforts.</p></div><button class="text-button" data-nav="integrations">Connections ${icon('arrow')}</button></div><div class="room-tabs" role="group" aria-label="Filter devices by room">${rooms.map((room, index) => `<button data-room="${index}" class="${state.room === room ? 'selected' : ''}" aria-pressed="${state.room === room}">${room ? escape(room) : 'All rooms'}</button>`).join('')}</div><div class="devices">${devices.map(deviceCard).join('') || `<p class="muted">${empty}</p>`}</div></section><aside class="right-rail">${pickupCard(true)}<article class="card house-note"><span class="note-icon">${icon('tool')}</span><p class="eyebrow">A NEW CHAPTER</p><h3>Good things take<br>a little time.</h3><p class="muted small">An old house, a fresh start. Keep the next little jobs in one place.</p><button class="text-button" data-nav="maintenance">House to-dos ${icon('arrow')}</button></article><button class="guest-link" data-action="guest">${icon('book')} Take a peek at the guest guide ${icon('arrow')}</button></aside></div>`;
}
const staySections = [['arrival','Arrival'],['parking','Parking'],['checkout','Checkout'],['appliance-tips','Appliance quick tips']];
const guideSections = guide => [...(guide.plants ? [['plants','Plant-sitter care']] : []), ...staySections,
  ['pickup','Trash pickup'],['wifi','Wi-Fi'],['rules','House rules'],['care','House care'],['contacts','Contacts']];
function guidePage(guest, guide = state.guide, preview = false) {
  if (!guest) return guideEditorPage();
  const notes = items => items.map((item,index) => `<article class="guide-item"><span class="number">${String(index+1).padStart(2,'0')}</span><div><h3>${escape(item.title)}</h3><p>${escape(item.text)}</p></div></article>`).join('');
  const rules = guide.house_rules || [];
  return `<div class="guest-guide">
    ${guide.demo_content ? `<div class="guide-notice">${icon('info')}<p><strong>Sample guide — confirm with your host.</strong><br>The information below is an example, not verified house details.</p></div>` : ''}
    ${preview ? '' : `<nav class="guide-shortcuts" aria-label="Find guest information">
      ${guideSections(guide).map(([id,label]) => `<a href="/guest#guest-${id}">${label}</a>`).join('')}
    </nav>`}
    ${hero(true, guide)}
    ${preview ? '' : weatherSlot(guide.weather)}
    ${preview ? '' : plantCareCard(guide.plants, true)}
    ${preview ? '' : `<a class="arrival-card-link" href="/guest/card">${icon('book')} Printable arrival card ${icon('arrow')}</a>`}
    ${!preview && state.guest_gate && state.role !== 'owner' ? '<button class="text-button" data-action="lock-guide">Lock guest guide</button>' : ''}
    <div class="stay-details">
      ${staySections.map(([id,label]) => `<section class="card guest-essentials" aria-labelledby="guest-${id}">
        <h2 id="guest-${id}" tabindex="-1">${label}</h2>
        ${id === 'appliance-tips'
          ? (guide.appliance_tips?.length ? notes(guide.appliance_tips) : '<p>Ask your host for help using the appliances.</p>')
          : `<p>${escape(guide[id] || 'Ask your host for details before your stay.')}</p>`}
      </section>`).join('')}
    </div>
    <div class="guide-columns"><section>
      <section aria-labelledby="guest-pickup"><h2 id="guest-pickup" tabindex="-1">Trash pickup</h2>${pickupCard(false, guide)}</section>
      <section class="guide-section card guest-essentials" aria-labelledby="guest-wifi"><h2 id="guest-wifi" tabindex="-1">Wi-Fi</h2>
        <h3>${guide.wifi?.network ? `Network: ${escape(guide.wifi.network)}` : 'Connection details from your host'}</h3>
        <p>${escape(guide.wifi?.instructions || 'Ask your host for the guest network name and password. Keep connection details private.')}</p>
      </section>
      <section class="guide-section" aria-labelledby="guest-rules"><h2 id="guest-rules" tabindex="-1">House rules</h2>
        ${rules.length ? notes(rules) : '<p>Please ask your host about parking, quiet hours, pets, smoking and checkout arrangements. House rules have not been published yet.</p>'}
      </section>
      <section class="guide-section" aria-labelledby="guest-care"><h2 id="guest-care" tabindex="-1">House care &amp; maintenance</h2>
        ${guide.maintenance.length ? notes(guide.maintenance) : '<p>No house care notes have been published yet. Report problems to your host; please do not attempt repairs yourself.</p>'}
      </section>
    </section><aside><article class="card contacts-card" aria-labelledby="guest-contacts">
      <div class="section-label">${icon('phone')} GOOD PEOPLE TO KNOW</div><h2 id="guest-contacts" tabindex="-1">Useful contacts</h2>
      <p class="muted small">For immediate danger, use your local emergency number. Do not wait for a reply from your host.</p>
      ${guide.contacts.map((contact,index) => `<div class="contact"><span class="avatar">${escape(contact.name[0])}</span><div><strong>${escape(contact.name)}</strong><span>${escape(contact.role)}</span><p>${escape(contact.detail)}</p>${contact.phone && /^\+?[\d ()-]+$/.test(contact.phone) ? `<a href="tel:${escape(contact.phone)}" aria-label="Call ${escape(contact.name)} at ${escape(contact.phone)}">${escape(contact.phone)}</a>` : '<small class="contact-fallback">Phone number not provided.</small>'}</div></div>`).join('')}
      <p class="arrival-note">Before your stay, save your host’s phone number and the house address offline. ${guide.contacts.length ? 'If a number is missing, ask the person who invited you.' : 'No contacts have been published yet; contact the person who invited you.'}</p>
      ${guide.address ? `<address class="contact-address"><strong>House address</strong><br>${escape(guide.address)}</address>` : '<p class="arrival-note"><strong>House address not provided.</strong><br>Confirm it with your host so you can share your location in an emergency.</p>'}
    </article><div class="guest-note">${icon('leaf')}<p>Thank you for being part<br>of our home's story.</p></div></aside></div>
  </div>`;
}
function guideEditorPage() {
  const editor = state.guideEditor;
  if (!editor || editor.loading) return '<p role="status">Loading the guide editor…</p>';
  if (editor.loadError) return `<section class="card guide-editor"><p role="alert">${escape(editor.loadError)}</p><button class="text-button" data-action="retry-guide-editor">Try again</button></section>`;
  const revisions = editor.revisions.map(revision => `<li>
    <div><strong>Revision ${revision.id} · ${escape(revision.name)}</strong>
    <time datetime="${escape(revision.saved_at)}">${escape(new Date(revision.saved_at).toLocaleString())}</time></div>
    ${editor.writable ? `<div class="guide-revision-actions"><button class="text-button" data-guide-revision="${revision.id}">Load revision</button><button class="text-button" data-guide-revision="${revision.id}" data-before-publish>Load previous version</button></div>` : ''}
  </li>`).join('');
  return `<div class="guide-workbench">
    <section class="card guide-editor" aria-labelledby="edit-guide-title">
      <p class="eyebrow">THE SHARED SIDE OF HOME</p>
      <h2 id="edit-guide-title">Edit the guest guide</h2>
      <p>Changes are private until you publish. The published guide is visible to anyone who can reach this house page; leave out passwords, door codes and private notes.</p>
      ${editor.warning ? `<p class="guide-read-only">${escape(editor.warning)}</p>` : ''}
      <form id="guide-editor-form">
        <label for="guide-source">Guide JSON</label>
        <p id="guide-source-help" class="muted">Change text inside double quotes. Keep the property names and JSON punctuation in place.</p>
        <textarea id="guide-source" rows="12" spellcheck="false" autocapitalize="off" aria-describedby="guide-source-help guide-feedback" ${editor.writable && !editor.publishing ? '' : 'readonly'}></textarea>
        <p class="guide-feedback" id="guide-feedback" role="status" aria-live="polite"></p>
        <div class="guide-editor-actions">
          <button class="primary" type="submit" ${editor.writable && !editor.publishing && editor.dirty && editor.valid ? '' : 'disabled'}>Publish guide</button>
          <a href="/api/owner/guide/export" download="house.json">Export published JSON</a>
        </div>
      </form>
    </section>
    <section class="card guide-history" aria-labelledby="guide-history-title">
      <h2 id="guide-history-title">Revision history</h2>
      <p>Publications are saved here. Loading a revision changes only your draft.</p>
      ${revisions ? `<ol>${revisions}</ol>` : '<p class="muted">No revisions yet.</p>'}
    </section>
    <section aria-labelledby="guide-preview-title">
      <div class="section-heading guide-preview-heading"><div><p class="eyebrow">WHAT GUESTS WILL SEE</p><h2 id="guide-preview-title">Live guest preview</h2><p id="guide-preview-status"></p></div></div>
      <div id="guide-preview"></div>
    </section>
  </div>`;
}
function updateGuidePreview(editor, redraw = false) {
  const source = document.querySelector('#guide-source');
  if (!source || state.guideEditor !== editor) return;
  source.setAttribute('aria-invalid', String(Boolean(editor.validationError)));
  const feedback = document.querySelector('#guide-feedback');
  feedback.classList.toggle('invalid', Boolean(editor.validationError || editor.error));
  feedback.textContent = editor.validationError || editor.error || editor.message || '';
  document.querySelector('#guide-editor-form button[type=submit]').disabled = !(editor.writable && !editor.publishing && editor.dirty && editor.valid);
  document.querySelector('#guide-preview-status').textContent = editor.valid
    ? (editor.dirty ? 'Previewing your unpublished draft.' : 'Showing the published guide.')
    : 'Showing the last valid guide while you edit.';
  if (redraw) {
    const guide = editor.preview;
    document.querySelector('#guide-preview').innerHTML = `<div class="guide-preview-identity"><strong>${escape(guide.name)}</strong><span>${escape(guide.tagline)}</span></div>${guidePage(true, guide, true)}`;
  }
}
async function loadGuideEditor() {
  const editor = {loading:true};
  state.guideEditor = editor;
  try {
    const data = await api('/owner/guide');
    Object.assign(editor, data, {preview:state.guide, valid:true, dirty:false});
  } catch (error) {
    editor.loadError = error.message;
  } finally {
    editor.loading = false;
    if (state.guideEditor === editor && state.view === 'owner' && state.tab === 'guide') render();
  }
}
function updateGuideDraft(editor, source) {
  clearTimeout(editor.timer);
  editor.draft = source;
  editor.dirty = source !== editor.source;
  editor.valid = !editor.dirty;
  editor.validationError = '';
  editor.error = '';
  editor.message = editor.dirty ? 'Checking your draft…' : '';
  if (!editor.dirty) editor.preview = state.guide;
  const requestId = editor.requestId = (editor.requestId || 0) + 1;
  updateGuidePreview(editor, !editor.dirty);
  if (!editor.dirty) return;
  editor.timer = setTimeout(async () => {
    if (state.guideEditor !== editor) return;
    try {
      const response = await api('/owner/guide/preview', 'POST', {source});
      if (editor.requestId !== requestId) return;
      editor.preview = response.guide;
      editor.valid = true;
      editor.message = 'Draft is valid. Publish when you’re ready.';
    } catch (error) {
      if (editor.requestId !== requestId) return;
      editor.validationError = error.message;
    }
    updateGuidePreview(editor, true);
  }, 280);
}
async function loadGuideRevision(button) {
  const editor = state.guideEditor;
  if (!editor.writable || editor.publishing) return;
  const draft = editor.draft;
  try {
    const revision = await api(`/owner/guide/revisions/${button.dataset.guideRevision}`);
    const textarea = document.querySelector('#guide-source');
    if (state.guideEditor !== editor || editor.publishing || editor.draft !== draft || !textarea) return;
    textarea.value = button.hasAttribute('data-before-publish') ? revision.previous_source : revision.source;
    updateGuideDraft(editor, textarea.value);
    textarea.focus();
  } catch (error) {
    toast(error.message, true);
  }
}
async function publishGuide() {
  const editor = state.guideEditor;
  if (!editor?.valid || !editor.writable || !editor.dirty || editor.publishing) return;
  editor.publishing = true;
  editor.error = '';
  editor.message = 'Publishing…';
  document.querySelector('#guide-source').readOnly = true;
  updateGuidePreview(editor);
  try {
    const result = await api('/owner/guide/publish', 'POST', {source:editor.draft, base:editor.base});
    if (state.guideEditor !== editor) return;
    setGuide(result.guide);
    Object.assign(editor, {source:result.source, base:result.base, draft:result.source, preview:result.guide, dirty:false,
      revisions:result.revisions, message:'Guide published. Guests can see it now.'});
    toast(editor.message);
  } catch (error) {
    if (error.cause === 'read_only_guide') {
      editor.writable = false;
      editor.warning = error.message;
      editor.message = '';
    } else editor.error = error.message;
  } finally {
    editor.publishing = false;
    if (state.guideEditor === editor && state.view === 'owner' && state.tab === 'guide') {
      render();
      document.querySelector('#guide-source').focus({preventScroll:true});
    }
  }
}
function taskSystemBadge(task) {
  const system = state.systems.find(item => item.id === task.system_id);
  return system ? `<button type="button" class="tiny-badge task-system-badge" data-show-system="${escape(system.id)}">${escape(system.name)}</button>` : '';
}
const taskDate = value => new Date(value + 'T00:00:00Z').toLocaleDateString('en-US', {month:'short', day:'numeric', year:'numeric', timeZone:'UTC'});
function taskGroup(task) {
  if (task.done) return 'Done';
  if (!task.due_date) return 'No due date';
  if (task.due_date < state.taskToday) return 'Overdue';
  return Date.parse(task.due_date) - Date.parse(state.taskToday) <= 7 * 86400000 ? 'Due soon' : 'Later';
}
function taskRow(task) {
  const repeat = task.repeat_mode ? `Every ${task.repeat_interval} ${task.repeat_interval === 1 ? task.repeat_unit.slice(0,-1) : task.repeat_unit} · ${task.repeat_mode === 'fixed' ? 'Fixed schedule' : 'After completion'}` : '';
  const info = `<span><strong>${escape(task.title)}</strong>${task.detail ? `<small>${escape(task.detail)}</small>` : ''}${task.due_date ? `<small class="task-due">Due <time datetime="${escape(task.due_date)}">${taskDate(task.due_date)}</time></small>` : ''}${repeat ? `<small>${repeat}</small>` : ''}${task.last_completed ? `<small>Last completed <time datetime="${escape(task.last_completed)}">${taskDate(task.last_completed)}</time></small>` : ''}</span>`;
  return `<div class="task-row">${repeat ? `<div class="task task-repeat">${info}</div>` : `<label class="task ${task.done ? 'done' : ''}"><input type="checkbox" data-task="${task.id}" ${task.done ? 'checked' : ''}>${info}</label>`}
      <div class="task-actions">${taskSystemBadge(task)}${repeat ? `<button class="text-button" data-complete-task="${task.id}" aria-label="Complete ${escape(task.title)}">Complete</button>` : ''}<button class="text-button" data-edit-task="${task.id}" aria-label="Edit ${escape(task.title)}">Edit</button><button class="text-button" data-delete-task="${task.id}" aria-label="Remove ${escape(task.title)}">Remove</button></div></div>`;
}
function renderReminders() {
  const root = document.querySelector('#task-reminders');
  const current = state.reminders;
  if (!root || !current) return;
  const status = current.status;
  root.querySelector('[data-reminder-status]').textContent = current.loadError ? 'Reminder status unavailable.'
    : !status ? 'Checking reminder settings…'
    : !status.configured ? 'Push alerts are not configured.'
    : status.enabled ? `Push alerts active · ${status.topic}` : `Automatic push alerts disabled · ${status.topic}`;
  const button = root.querySelector('[data-action="test-reminder"]');
  button.hidden = !status?.configured;
  button.setAttribute('aria-disabled', String(Boolean(current.sending)));
  button.textContent = current.sending ? 'Sending…' : 'Send test alert';
  const feedback = root.querySelector('[data-reminder-feedback]');
  feedback.textContent = current.feedback ?? '';
  feedback.classList.toggle('reminder-error', Boolean(current.sendError));
}
function mountReminders() {
  if (state.role !== 'owner' || state.view !== 'owner' || state.tab !== 'maintenance') {
    state.reminders = null;
    return;
  }
  if (!state.reminders) {
    const current = {};
    state.reminders = current;
    api('/maintenance/reminders/status').then(status => {
      current.status = status;
    }).catch(() => {
      current.loadError = true;
    }).finally(() => {
      if (state.reminders === current) renderReminders();
    });
  }
  renderReminders();
}
async function sendTestReminder() {
  const current = state.reminders;
  if (!current?.status?.configured || current.sending) return;
  Object.assign(current, {sending:true, feedback:'', sendError:false});
  renderReminders();
  try {
    const {topic} = await api('/maintenance/reminders/test', 'POST', {});
    current.feedback = `Test alert sent to ${topic}.`;
  } catch (error) {
    current.feedback = error.message;
    current.sendError = true;
  } finally {
    current.sending = false;
    if (state.reminders === current) renderReminders();
  }
}
function maintenancePage() {
  const tasks = state.taskItems;
  const groups = ['Overdue', 'Due soon', 'Later', 'No due date', 'Done'].map(name => {
    const items = tasks.filter(task => taskGroup(task) === name).sort((a,b) => (a.due_date || '').localeCompare(b.due_date || ''));
    return items.length ? `<section class="task-group${name === 'Overdue' ? ' task-overdue' : ''}"><h3>${name}</h3>${items.map(taskRow).join('')}</section>` : '';
  }).join('');
  const draft = state.taskDraft;
  return `<div class="page-intro"><span class="eyebrow">A LITTLE CARE, REGULARLY</span><h2>Look after the place.</h2><p>A simple owner-only checklist for the next small jobs.</p></div>
    <div class="maintenance-layout"><section class="card task-card">
    <div class="section-heading"><h2>House to-dos</h2><span class="tiny-badge">${tasks.filter(task => task.done).length} of ${tasks.length} done</span></div>
    <div id="task-reminders" class="task-reminders">
      <div><strong>ntfy reminders</strong><p class="small muted" role="status" data-reminder-status></p></div>
      <button type="button" class="text-button" data-action="test-reminder" hidden>Send test alert</button>
      <p class="small" role="status" data-reminder-feedback></p>
    </div>
    ${groups}
    ${tasks.length ? '' : '<p class="muted">Nothing on your list. Add the next small job below.</p>'}
    <form id="task-form" class="task-form"><h3>${state.editingTask ? 'Edit to-do' : 'Add a house to-do'}</h3>
      <label for="task-title">What needs doing?</label><input id="task-title" name="title" data-task-field="title" maxlength="160" required value="${escape(state.taskDraft.title)}" placeholder="e.g. Book the chimney sweep">
      <label for="task-detail">Notes <span class="muted">(optional)</span></label><textarea id="task-detail" name="detail" data-task-field="detail" maxlength="500" rows="2" placeholder="Room, supplies, or who to call">${escape(state.taskDraft.detail)}</textarea>
      <div class="task-schedule">
        <div><label for="task-due">Due date ${draft.repeat_mode === 'fixed' ? '' : '<span class="muted">(optional)</span>'}</label><input id="task-due" data-task-field="due_date" type="date" max="9999-12-31" ${draft.repeat_mode === 'fixed' ? 'required' : ''} value="${escape(draft.due_date)}"></div>
        <div><label for="task-repeat">Repeat</label><select id="task-repeat" data-task-field="repeat_mode"><option value="">Does not repeat</option><option value="fixed" ${draft.repeat_mode === 'fixed' ? 'selected' : ''}>Fixed schedule</option><option value="after_completion" ${draft.repeat_mode === 'after_completion' ? 'selected' : ''}>After completion</option></select></div>
      </div>
      ${draft.repeat_mode ? `<div class="task-schedule">
        <div><label for="task-interval">Repeat every</label><input id="task-interval" data-task-field="repeat_interval" type="number" min="1" max="365" required value="${escape(draft.repeat_interval)}"></div>
        <div><label for="task-unit">Interval unit</label><select id="task-unit" data-task-field="repeat_unit">${['days','weeks','months'].map(unit => `<option ${draft.repeat_unit === unit ? 'selected' : ''}>${unit}</option>`).join('')}</select></div>
      </div><p class="small muted">${draft.repeat_mode === 'fixed' ? 'Keeps the original schedule, skipping missed dates when you complete it late.' : 'Starts the next interval on the day you complete it.'}</p>` : ''}
      <label for="task-system">Linked system <span class="muted">(optional)</span></label><select id="task-system" name="system_id" data-task-field="system_id"><option value="">No linked system</option>${state.systems.map(system => `<option value="${escape(system.id)}" ${draft.system_id === system.id ? 'selected' : ''}>${escape(system.name)}</option>`).join('')}</select>
      <div class="task-form-actions"><button class="primary" type="submit">${state.editingTask ? 'Save changes' : 'Add to-do'}</button>${state.editingTask ? '<button type="button" class="text-button" data-action="cancel-task">Cancel</button>' : ''}</div>
    </form><p class="small muted">Due soon includes today and the next 7 days. No automatic reminders are sent.</p>
    ${tasks.some(task => !task.done && task.due_date) ? '<p class="small"><a href="/api/maintenance.ics" download>Download due to-dos (.ics)</a></p>' : '<p class="small muted">No open to-dos with a due date to export.</p>'}</section>
    <article class="card house-note"><span class="note-icon">${icon('lock')}</span><h3>Just for the owner.</h3><p class="muted">Guests can see the published house guide, but not this checklist or your device controls.</p><button class="text-button" data-nav="guide">View shared guide ${icon('arrow')}</button></article></div>`;
}
const systemCategories = {hvac:'HVAC', appliance:'Appliances', plumbing:'Plumbing', electrical:'Electrical', exterior:'Exterior', other:'Other'};
const systemDetails = [
  ['location','Location',120], ['model','Model number',120], ['serial','Serial number',120],
  ['filter_size','Filter size or type',120], ['manual_url','Manual URL',500], ['warranty','Warranty',240],
  ['service_provider','Service provider',160], ['service_contact','Service contact',160], ['notes','Notes',1000],
];
function systemContact(value) {
  const international = value.startsWith('+');
  const number = international ? value.replace('(0)', '') : value;
  const digits = number.replace(/\D/g, '');
  const phone = /^\+?[\d(). -]+$/.test(value) && digits.length >= 7 && digits.length <= 15;
  return phone ? `<a href="tel:${international ? '+' : ''}${digits}">${escape(value)}</a>` : escape(value);
}
function systemCard(system) {
  const id = escape(system.id);
  const tasks = state.taskItems.filter(task => task.system_id === system.id);
  const details = systemDetails.filter(([field]) => !['notes','manual_url'].includes(field) && system[field]);
  const manual = /^https?:\/\//.test(system.manual_url) ? `<a href="${escape(system.manual_url)}" target="_blank" rel="noopener noreferrer">Open manual ↗</a>` : '';
  return `<article class="card system-card" id="system-${id}" aria-labelledby="system-name-${id}">
    <div class="system-card-header"><div><span class="tiny-badge">${systemCategories[system.category]}</span><h3 id="system-name-${id}">${escape(system.name)}</h3></div>
      <div class="system-actions"><button type="button" class="text-button" data-edit-system="${id}" aria-label="Edit ${escape(system.name)}">Edit</button><button type="button" class="text-button" data-delete-system="${id}" aria-label="Remove ${escape(system.name)}">Remove</button></div></div>
    ${details.length ? `<dl class="system-details">${details.map(([field,label]) => `<div><dt>${label}</dt><dd>${field === 'service_contact' ? systemContact(system[field]) : escape(system[field])}</dd></div>`).join('')}</dl>` : ''}
    ${manual}${system.notes ? `<p class="system-notes muted">${escape(system.notes)}</p>` : ''}
    <div class="system-linked"><div class="system-actions"><h4>Linked house to-dos</h4><button type="button" class="text-button" data-system-task="${id}" aria-label="Add to-do for ${escape(system.name)}">Add to-do</button></div>
      ${tasks.length ? `<ul>${tasks.map(task => `<li><span>${escape(task.title)}</span><span class="tiny-badge">${task.done ? 'Done' : 'Open'}</span></li>`).join('')}</ul>` : '<p class="small muted">No linked to-dos yet.</p>'}</div>
  </article>`;
}
function systemResults() {
  const query = state.systemSearch.trim().toLowerCase();
  const systems = state.systems.filter(system =>
    (!state.systemCategory || system.category === state.systemCategory) &&
    (!query || [system.name, systemCategories[system.category], ...systemDetails.map(([field]) => system[field])]
      .some(value => value.toLowerCase().includes(query))));
  if (systems.length) return systems.map(systemCard).join('');
  return `<p class="card muted">${state.systems.length ? 'No systems match your search and filters.' : 'No systems yet. Add your first appliance or home system.'}</p>`;
}
function systemField([field, label, limit]) {
  const value = escape(state.systemDraft[field] || '');
  const attributes = `id="system-field-${field}" name="${field}" data-system-field="${field}" maxlength="${limit}"`;
  return `<div class="system-field ${field === 'notes' ? 'system-field-wide' : ''}"><label for="system-field-${field}">${label}</label>${field === 'notes'
    ? `<textarea ${attributes} rows="3">${value}</textarea>`
    : `<input ${attributes} type="${field === 'manual_url' ? 'url' : 'text'}" value="${value}" ${field === 'name' ? 'required' : ''}>`}</div>`;
}
function systemsPage() {
  return `<div class="page-intro"><span class="eyebrow">THE WORKING PARTS OF HOME</span><h2>Know what keeps the house running.</h2><p>Keep equipment details, manuals, warranties and service contacts together, just for the owner.</p></div>
    <div class="systems-layout"><section class="system-directory" aria-labelledby="system-directory-title">
      <div class="section-heading"><h2 id="system-directory-title">Equipment directory</h2><span class="tiny-badge">${state.systems.length} saved</span></div>
      <label for="system-search">Search systems</label><input type="search" id="system-search" data-system-search value="${escape(state.systemSearch)}" placeholder="Name, location, model or provider">
      <div class="system-filters" role="group" aria-label="System categories">${Object.entries({'':'All', ...systemCategories}).map(([value,label]) => `<button type="button" class="tiny-badge" data-system-category="${value}" aria-pressed="${state.systemCategory === value}">${label}</button>`).join('')}</div>
      <div id="system-results">${systemResults()}</div>
    </section><form id="system-form" class="card system-form">
      <h2>${state.editingSystem ? 'Edit system' : 'Add a system'}</h2><p class="small muted">Only the name is required. Use the fields that fit your equipment.</p>
      <div class="system-form-fields">${systemField(['name','Name',120])}
        <div class="system-field"><label for="system-field-category">Category</label><select id="system-field-category" name="category" data-system-field="category">${Object.entries(systemCategories).map(([value,label]) => `<option value="${value}" ${state.systemDraft.category === value ? 'selected' : ''}>${label}</option>`).join('')}</select></div>
        ${systemDetails.map(systemField).join('')}
      </div><div class="system-actions"><button type="submit" class="primary">${state.editingSystem ? 'Save changes' : 'Add system'}</button>${state.editingSystem ? '<button type="button" class="text-button" data-action="cancel-system">Cancel</button>' : ''}</div>
    </form></div>`;
}
function shortcutField(label, value, name, id) {
  return `<div class="shortcut-field"><div><small>${label}</small><code id="${id}">${escape(value)}</code></div><button class="text-button" data-copy-shortcut="${id}" aria-label="Copy ${label} for ${escape(name)}">Copy</button></div>`;
}
function shortcutGroup(label, entries, id) {
  return `<details class="shortcut-group"><summary>${label} <span class="tiny-badge">${entries.length}</span></summary>${entries.map(([name, path, body], index) => `
    <div class="shortcut-example"><h4>${escape(name)}</h4>
      ${shortcutField('URL', `${location.origin}/api/shortcuts/${path}`, name, `shortcut-${id}-${index}-url`)}
      ${shortcutField('JSON body', JSON.stringify(body), name, `shortcut-${id}-${index}-body`)}
    </div>`).join('') || '<p class="muted small">None configured.</p>'}</details>`;
}
function shortcutsCard({configured, rooms, devices, scenes}) {
  const roomExamples = rooms.filter(room => room.lights.length).map(({name}) => {
    const encoded = encodeURIComponent(name);
    const path = name.includes('/') || name === '.' || name === '..' ? `rooms/lights?room=${encoded}` : `rooms/${encoded}/lights`;
    return [name, path, {action:'toggle'}];
  });
  return `<section class="card shortcuts-card" aria-labelledby="shortcuts-heading">
    <header><div><span class="eyebrow">HOME AUTOMATION</span><h2 id="shortcuts-heading">iOS Shortcuts</h2></div>
      <span class="tiny-badge">API token ${configured ? 'configured' : 'not configured'}</span>
    </header>
    <p class="muted">${configured ? 'Use your private server token to run these actions without signing in on your iPhone.' : 'Shortcuts are disabled. Set API_TOKEN on the server and restart to enable them.'} The token isn’t shown here.</p>
    <ol>
      <li>In Apple Shortcuts, create a shortcut and add <strong>Get Contents of URL</strong>. Paste an example URL below from your private Tailscale HTTPS connection.</li>
      <li>Set the method to <strong>POST</strong>. Add the <strong>Authorization</strong> header with <code>Bearer YOUR_API_TOKEN</code>, replacing the placeholder with your private token. Choose a <strong>JSON</strong> request body and enter the example’s fields (scenes need no body). Optionally show the response’s <code>message</code> in a notification.</li>
      <li>Add the <strong>Shortcuts</strong> widget to your Home Screen or Lock Screen, then choose your shortcut.</li>
    </ol>
    <p class="muted small">Change <code>action</code> to <code>on</code>, <code>off</code>, or <code>toggle</code>. Lights accept an optional <code>brightness</code> (0–100); thermostats accept a numeric <code>target</code> in their configured unit.</p>
    <div class="shortcut-groups">
      ${shortcutGroup('Room lights', roomExamples, 'rooms')}
      ${shortcutGroup('Devices', devices.map(({id, name, room}) => [`${name} · ${room}`, `devices/${encodeURIComponent(id)}`, {action:'toggle'}]), 'devices')}
      ${shortcutGroup('Scenes', scenes.map(id => [id, `scenes/${encodeURIComponent(id)}`, {}]), 'scenes')}
    </div>
    ${shortcutField('Status URL (GET)', `${location.origin}/api/shortcuts/status`, 'Shortcuts discovery', 'shortcut-status-url')}
  </section>`;
}
function integrationsPage() {
  const {provider, health, url, detail, shortcuts} = state.deviceBackend;
  const mock = provider === 'mock';
  const status = mock ? 'Simulated' : health === 'connected' ? 'Connected' : 'Unavailable';
  const description = mock ? 'Simulated devices are saved locally. These controls don’t operate real equipment.'
    : health === 'connected' ? 'The house dashboard can read and control your mapped devices and scenes.'
      : `${escape(detail)} Device controls are paused; nothing switches back to simulation.`;
  const actions = mock ? '<span class="tiny-badge">Local SQLite storage</span>'
    : `<div class="connection-actions"><a class="text-button" href="${escape(url)}" target="_blank" rel="noopener noreferrer">Open Home Assistant <span class="sr-only">(opens in a new tab)</span>${icon('arrow')}</a><button class="text-button" data-action="refresh-devices">Check connection</button></div>`;
  return `<div class="page-intro"><span class="eyebrow">ROOM TO GROW</span><h2>A home that grows with you.</h2><p>See which backend powers your devices and whether it’s ready.</p></div><section class="card integration-card"><div class="integration-symbol">${icon('plug')}</div><div><span class="status-dot">Active provider · ${status}</span><h2>${mock ? 'Mock devices' : 'Home Assistant'}</h2><p>${description}</p>${actions}</div></section>${state.role === 'owner' ? '<section id="guest-invites-root" class="card guest-invites" aria-label="Guest Invites"><p role="status">Loading guest invites…</p></section>' : ''}<div id="vantage-root"></div><div id="plant-care-root"></div>${state.role === 'owner' && shortcuts ? shortcutsCard(shortcuts) : ''}<div class="integration-grid"><article class="card"><span class="eyebrow">DEVICE SETUP</span><h3>${mock ? 'Connect the real house' : 'Manage your mappings'}</h3><p>${mock ? 'Set HA_URL and HA_TOKEN on the server and map your entities in the private device config. Follow the repository’s Home Assistant setup guide.' : 'Only mapped devices and scenes are exposed here. Edit the private device config and restart this app to change the mappings.'}</p></article><article class="card"><span class="eyebrow">SELF-HOSTED BY DESIGN</span><h3>Stay close to home</h3><p>Run locally or reach the homelab over your LAN or Tailscale. Follow the repository’s deployment guide before opening network access.</p></article></div>`;
}
async function loadVantage(root, result = null) {
  if (state.role !== 'owner' || state.view !== 'owner' || !root) return;
  const current = {tab:state.tab, result, pending:true};
  state.vantage = current;
  renderVantage(root, current);
  try {
    current.result = await api('/vantage/summary');
  } catch {
    current.result = null;
  } finally {
    current.pending = false;
    if (state.vantage === current) renderVantage(document.querySelector('#vantage-root'), current);
  }
}
function mountOwnerServices(vantageRoot) {
  if (!vantageRoot || state.role !== 'owner' || state.view !== 'owner' || state.tab !== 'homelab') {
    state.ownerServices = null;
    return;
  }
  const root = document.createElement('div');
  root.id = 'owner-services-root';
  vantageRoot.before(root);
  function renderServices(services) {
    const currentRoot = document.querySelector('#owner-services-root');
    if (!currentRoot || !services?.length) return;
    currentRoot.innerHTML = `<section class="owner-services" aria-labelledby="owner-services-title">
      <h2 id="owner-services-title">Services</h2>
      <div class="owner-services-grid">${services.map(({name, url, description}) => `
        <article class="card owner-service-card">
          <h3>${escape(name)}</h3>
          ${description ? `<p class="muted">${escape(description)}</p>` : ''}
          <a class="text-button" href="${escape(url)}" target="_blank" rel="noopener noreferrer">
            Open ${escape(name)}<span class="sr-only"> (opens in a new tab)</span>${icon('arrow')}
          </a>
        </article>`).join('')}</div>
    </section>`;
  }
  if (state.ownerServices) {
    renderServices(state.ownerServices.services);
    return;
  }
  const current = {};
  state.ownerServices = current;
  api('/owner/services').then(({services}) => {
    current.services = services;
    if (state.ownerServices === current) renderServices(services);
  }).catch(() => {});
}
function render(focusTarget) {
  // Full renders replace controls. Match stable data attributes so a keyboard
  // user can continue operating the same control after a save (or an error).
  const active = document.activeElement;
  let restore = '';
  if (document.querySelector('#app').contains(active) && active.matches('button,input,select')) {
    const attributes = [...active.attributes].filter(attribute => attribute.name.startsWith('data-'));
    if (attributes.length) restore = active.tagName.toLowerCase() + attributes.map(attribute => `[${attribute.name}="${CSS.escape(attribute.value)}"]`).join('');
  }
  const guest = state.view === 'guest';
  if (!guest) history.replaceState({}, '', ownerLocation());
  const nav = guest ? [['overview','book','Your stay'],['contacts','phone','Useful contacts']] : [['overview','grid','Overview'],['maintenance','tool','House to-dos'],['systems','systems','Systems'],['inventory','inventory','Inventory'],['homelab','homelab','Homelab'],['guide','book','House guide'],['integrations','plug','Connections']];
  const title = guest ? 'The guest guide' : ({overview:'Home, sweet home',maintenance:'House to-dos',systems:'Appliances & systems',inventory:'Home inventory',homelab:'Homelab',guide:'The house guide',integrations:'Connections'}[state.tab]);
  document.title = `${title} · ${state.guide.name}`;
  const ownerBadge = state.auth_method === 'cloudflare_access' ? `<span class="owner-email">${escape(state.owner_email)}</span>` : 'Owner view';
  document.querySelector('#app').innerHTML = `<aside class="sidebar"><a href="/" class="brand" aria-label="Our house home"><span class="brand-icon">${icon('home')}</span><span>${escape(state.guide.name)}<small>A LITTLE PLACE FOR EVERYTHING</small></span></a><div class="workspace-label">${guest ? 'MAKE YOURSELF AT HOME' : 'YOUR SPACE'}</div><nav aria-label="Main navigation">${nav.map(([tab,name,label]) => `<button data-nav="${tab}" class="nav-item ${state.tab === tab ? 'active' : ''}" ${state.tab === tab ? 'aria-current="page"' : ''}>${icon(name)}${label}${state.tab === tab ? '<span class="nav-dot"></span>' : ''}</button>`).join('')}</nav><div class="sidebar-bottom"><div class="sidebar-note">${icon('leaf')}<p>${escape(state.guide.tagline)}</p></div>${guest ? `<button class="owner-profile" aria-label="Owner space — ${state.role === 'owner' ? 'Back to your dashboard' : 'Sign in'}" data-action="${state.role === 'owner' ? 'owner' : 'login'}"><span class="profile-avatar">${icon('lock')}</span><span><strong>Owner space</strong><small>${state.role === 'owner' ? 'Back to your dashboard' : 'A little more behind the door'}</small></span>${icon('arrow')}</button>` : `<div class="owner-profile"><span class="profile-avatar">H</span><span><strong>Homeowner</strong><small>House owner</small></span><button class="icon-button" data-action="logout" aria-label="Sign out">↪</button></div>`}</div></aside><main><header class="topbar"><div class="breadcrumb">${icon('home')}<span>${escape(state.guide.name)}</span><span class="slash">/</span><strong>${guest ? 'Guest guide' : 'Owner space'}</strong></div><div class="topbar-right"><span class="access-badge">${icon(guest ? 'book' : 'lock')}${guest ? 'Guest view' : ownerBadge}</span>${!guest ? '<button class="view-button" data-action="guest">Guest view ↗</button>' : state.role === 'owner' ? '<button class="view-button" data-action="owner">Back to owner ↗</button>' : ''}</div></header><div class="page-content"><div class="page-heading"><div><p class="eyebrow">${guest ? 'THE DOOR IS OPEN' : 'IT\'S GOOD TO BE HOME'}</p><h1>${title}<span class="title-dot">.</span></h1></div><span class="date-label">${new Date().toLocaleDateString('en-US',{weekday:'long',month:'short',day:'numeric'})}</span></div>${!guest && state.deviceBackend.provider === 'mock' ? `<div class="demo-banner">${icon('info')} <span><strong>Room to imagine.</strong> You're trying mock devices. Nothing here controls the real house.</span><span class="demo-pill">DEMO HOME</span></div>` : ''}${guest ? guidePage(true) : state.tab === 'overview' ? overview() : state.tab === 'maintenance' ? maintenancePage() : state.tab === 'systems' ? systemsPage() : state.tab === 'inventory' ? '<div id="inventory-root"></div>' : state.tab === 'homelab' ? '<div id="vantage-root"></div>' : state.tab === 'guide' ? guidePage(false) : integrationsPage()}<footer><span>${icon('home')} A little home for everything about the house.</span><span>Made for everyday living.</span></footer></div></main>`;
  mountReminders();
  if (!guest && state.tab === 'inventory') mountInventory(document.querySelector('#inventory-root'));
  mountPlantCare(document.querySelector('#plant-care-root'));
  const invitesRoot = document.querySelector('#guest-invites-root');
  if (invitesRoot) mountGuestInvites(invitesRoot);
  const vantageRoot = document.querySelector('#vantage-root');
  if (!guest && vantageRoot) {
    if (state.vantage?.tab === state.tab) renderVantage(vantageRoot, state.vantage);
    else loadVantage(vantageRoot);
    mountMonitoring(vantageRoot);
  } else {
    state.vantage = null;
    state.monitoring = null;
  }
  const babyBuddyAnchor = !guest && (state.tab === 'overview' ? document.querySelector('.stats')
    : state.tab === 'integrations' ? vantageRoot : null);
  if (babyBuddyAnchor) mountBabyBuddy(babyBuddyAnchor);
  else state.babyBuddy = null;
  mountOwnerServices(vantageRoot);
  const heading = document.querySelector('main h1');
  heading.id = 'main-heading';
  heading.tabIndex = -1;
  if (!guest && state.tab === 'guide') {
    const editor = state.guideEditor;
    if (!editor) loadGuideEditor();
    const source = document.querySelector('#guide-source');
    if (source) {
      source.value = editor.draft ?? editor.source;
      updateGuidePreview(editor, true);
    }
  }
  if (focusTarget) focusContent(focusTarget);
  else if (restore) {
    const replacement = document.querySelector(restore);
    if (replacement && !replacement.disabled) {
      replacement.focus({preventScroll:true});
      replacement.scrollIntoView({block:'nearest',inline:'nearest'});
    }
    else focusContent('#main-heading');
  }
}
function focusContent(selector) {
  const target = document.querySelector(selector);
  if (!target) return;
  target.tabIndex = -1;
  target.focus();
}
function showLogin() {
  if (!state.password_login) {
    toast('Open the Cloudflare Access protected address to sign in.', true);
    return;
  }
  document.querySelector('#login-error').textContent = '';
  document.querySelector('#login-help').textContent = state.demo_password ? 'Local demo password: welcome-home' : 'Use the owner password configured on this server.';
  document.querySelector('#password').removeAttribute('aria-invalid');
  document.querySelector('#login-dialog').showModal();
  document.querySelector('#password').focus();
}
async function runChange(work) {
  if (state.busy) return;
  state.busy = true;
  document.querySelector('main')?.setAttribute('aria-busy','true');
  try { await work(); render(); } catch(error) { toast(error.message,true); render(); }
  finally { state.busy = false; }
}
document.addEventListener('click', async event => {
  const button = event.target.closest('button');
  if (!button) return;
  if (button.dataset.copyShortcut) {
    const field = document.getElementById(button.dataset.copyShortcut);
    try {
      await navigator.clipboard.writeText(field.textContent);
      toast('Copied to clipboard.');
    } catch {
      const selection = window.getSelection();
      const range = document.createRange();
      range.selectNodeContents(field);
      selection.removeAllRanges();
      selection.addRange(range);
      toast('Copy the selected text manually.');
    }
    return;
  }
  if (button.dataset.guideRevision) await loadGuideRevision(button);
  if (button.dataset.action === 'retry-guide-editor') {
    loadGuideEditor();
    render('#main-heading');
  }
  if (button.dataset.action === 'test-reminder') await sendTestReminder();
  if (button.dataset.editTask) {
    const task = state.taskItems.find(item => item.id === button.dataset.editTask);
    state.editingTask = task.id;
    state.taskDraft = {title:task.title, detail:task.detail, due_date:task.due_date ?? '', repeat_mode:task.repeat_mode ?? '',
      repeat_interval:task.repeat_interval ?? 1, repeat_unit:task.repeat_unit ?? 'days', system_id:task.system_id};
    render();
    document.querySelector('#task-title').focus();
  }
  if (button.dataset.completeTask) await runChange(async () => {
    const id = button.dataset.completeTask;
    const previous = state.taskItems.find(task => task.id === id);
    await api(`/maintenance/${id}`,'PATCH',{done:true});
    await loadTasks();
    const next = state.taskItems.find(task => task.id === id);
    if (state.editingTask === id && state.taskDraft.due_date === (previous.due_date ?? '')) state.taskDraft.due_date = next.due_date;
    toast(`To-do completed · next due ${taskDate(next.due_date)}`);
  });
  if (button.dataset.action === 'cancel-task') { resetTaskForm(); render(); }
  if (button.dataset.systemCategory !== undefined) {
    state.systemCategory = button.dataset.systemCategory; render();
  }
  if (button.dataset.editSystem) {
    const system = state.systems.find(item => item.id === button.dataset.editSystem);
    state.editingSystem = system.id;
    state.systemDraft = Object.fromEntries(['name','category', ...systemDetails.map(([field]) => field)].map(field => [field, system[field]]));
    render(); document.querySelector('#system-field-name').focus();
  }
  if (button.dataset.action === 'cancel-system') { resetSystemForm(); render(); }
  if (button.dataset.deleteSystem) {
    const system = state.systems.find(item => item.id === button.dataset.deleteSystem);
    if (confirm(`Remove “${system.name}” from your directory? Any linked to-dos will stay on your checklist.`)) await runChange(async () => {
      await api(`/systems/${system.id}`,'DELETE',{});
      state.systems = state.systems.filter(item => item.id !== system.id);
      if (state.editingSystem === system.id) resetSystemForm();
      if (state.taskDraft.system_id === system.id) state.taskDraft.system_id = '';
      await loadTasks(); toast('System removed');
    });
  }
  if (button.dataset.systemTask) {
    if (state.editingTask || state.taskDraft.title.trim() || state.taskDraft.detail.trim()) {
      if (!confirm('Discard your unsaved to-do changes?')) return;
      resetTaskForm();
    }
    state.taskDraft.system_id = button.dataset.systemTask;
    state.tab = 'maintenance'; render(); document.querySelector('#task-title').focus();
  }
  if (button.dataset.showSystem) {
    state.systemCategory = ''; state.systemSearch = '';
    state.tab = 'systems'; render(`#system-${CSS.escape(button.dataset.showSystem)}`);
  }
  if (button.dataset.deleteTask) {
    const task = state.taskItems.find(item => item.id === button.dataset.deleteTask);
    if (confirm(`Remove “${task.title}” from your house to-dos?`)) await runChange(async () => {
      await api(`/maintenance/${task.id}`, 'DELETE', {});
      if (state.editingTask === task.id) resetTaskForm();
      await loadTasks(); toast('To-do removed');
    });
  }
  if (button.dataset.nav) {
    state.tab = button.dataset.nav; render(state.view === 'guest' && state.tab === 'contacts' ? '#guest-contacts' : '#main-heading');
    if (state.view === 'guest' && state.tab === 'contacts') document.querySelector('.contacts-card').scrollIntoView({behavior:'smooth',block:'start'});
    else window.scrollTo(0,0);
  }
  if (button.dataset.room !== undefined) { state.room = deviceRooms()[Number(button.dataset.room)]; render(); }
  if (button.dataset.action === 'login') showLogin();
  if (button.dataset.action === 'close-login') document.querySelector('#login-dialog').close();
  if (['guest','owner'].includes(button.dataset.action)) {
    state.view = button.dataset.action; state.tab = 'overview';
    history.replaceState({},'',state.view === 'guest' ? '/guest' : '/owner'); render('#main-heading'); window.scrollTo(0,0);
  }
  if (button.dataset.action === 'logout') await runChange(async () => {
    await api('/logout','POST',{});
    if (state.auth_method === 'cloudflare_access') {
      location.replace('/cdn-cgi/access/logout');
      return;
    }
    if (state.guest_gate) {
      state.guide = null; clearOwnerData(); location.replace('/guest');
      return;
    }
    Object.assign(state, await api('/session')); state.view = 'guest'; state.tab = 'overview'; clearOwnerData(); history.replaceState({},'','/guest'); toast('Signed out. You’re in the guest view.');
  });
  if (button.dataset.action === 'lock-guide') await runChange(async () => {
    await api('/guest/lock','POST',{});
    state.guide = null; location.reload();
  });
  if (button.dataset.action === 'refresh-devices') await runChange(async () => {
    await loadDevices();
    if (state.deviceBackend.health === 'unreachable') toast('Home Assistant is unavailable.',true);
    else toast('Home Assistant is connected.');
  });
  if (button.dataset.action === 'refresh-vantage' && !state.vantage?.pending) {
    await loadVantage(document.querySelector('#vantage-root'), state.vantage?.result);
  }
  if (button.dataset.power) await runChange(async () => {
    const device = state.devices.find(item => item.id === button.dataset.power);
    const response = await deviceChange(`/devices/${device.id}`,'PATCH',{on:!device.on});
    Object.assign(device,response.device); toast(`${device.name} updated`);
  });
  if (button.dataset.step) await runChange(async () => {
    const device = state.devices.find(item => item.id === button.dataset.device);
    const next = device.target + (device.target_step ?? 1) * Number(button.dataset.step);
    const target = Math.min(device.target_max ?? 85, Math.max(device.target_min ?? 60, Number(next.toFixed(3))));
    const response = await deviceChange(`/devices/${device.id}`,'PATCH',{target});
    Object.assign(device,response.device); toast('Target temperature updated');
  });
  if (button.dataset.scene) await runChange(async () => {
    const response = await deviceChange(`/scenes/${button.dataset.scene}`,'POST',{}); state.devices=response.devices;
    toast(`${button.querySelector('strong').textContent} · scene applied`);
  });
});
document.addEventListener('change', async event => {
  const input = event.target;
  if (input.dataset.taskField === 'repeat_mode') { state.taskDraft.repeat_mode = input.value; render(); }
  if (input.dataset.setting) await runChange(async () => {
    const device = state.devices.find(item => item.id === input.dataset.device);
    const setting = input.dataset.setting;
    const value = setting === 'brightness' ? Number(input.value) : input.value;
    const response = await deviceChange(`/devices/${device.id}`,'PATCH',{[setting]:value}); Object.assign(device,response.device); toast(`${device.name} updated`);
  });
  if (input.dataset.task) await runChange(async () => {
    await api(`/maintenance/${input.dataset.task}`,'PATCH',{done:input.checked}); await loadTasks(); toast('House checklist saved');
  });
});
document.addEventListener('input', event => {
  if (event.target.id === 'guide-source') updateGuideDraft(state.guideEditor, event.target.value);
  if (event.target.dataset.taskField) state.taskDraft[event.target.dataset.taskField] = event.target.value;
  if (event.target.dataset.systemField) state.systemDraft[event.target.dataset.systemField] = event.target.value;
  if (event.target.id === 'system-search') {
    state.systemSearch = event.target.value;
    document.querySelector('#system-results').innerHTML = systemResults();
  }
  if (event.target.dataset.setting !== 'brightness') return;
  const reading = event.target.closest('.device-card').querySelector('.light-level');
  reading.querySelector('strong').innerHTML = `${Number(event.target.value)}<span>%</span>`;
  reading.querySelector(':scope > span').textContent = 'Release to save brightness';
});
document.addEventListener('submit', async event => {
  if (event.target.id === 'guide-editor-form') {
    event.preventDefault();
    await publishGuide();
    return;
  }
  if (event.target.id === 'system-form') {
    event.preventDefault();
    await runChange(async () => {
      const editing = state.editingSystem;
      const {system} = await api(editing ? `/systems/${editing}` : '/systems', editing ? 'PATCH' : 'POST', state.systemDraft);
      state.systems = [...state.systems.filter(item => item.id !== system.id), system].sort((a,b) => a.name.localeCompare(b.name));
      resetSystemForm(); state.systemCategory = ''; state.systemSearch = '';
      toast(editing ? 'System updated' : 'System added');
    });
    return;
  }
  if (event.target.id !== 'task-form') return;
  event.preventDefault();
  await runChange(async () => {
    const editing = state.editingTask;
    const draft = state.taskDraft;
    const body = {title:draft.title, detail:draft.detail, system_id:draft.system_id, due_date:draft.due_date || null, repeat_mode:draft.repeat_mode || null,
      repeat_interval:draft.repeat_mode ? Number(draft.repeat_interval) : null, repeat_unit:draft.repeat_mode ? draft.repeat_unit : null};
    await api(editing ? `/maintenance/${editing}` : '/maintenance', editing ? 'PATCH' : 'POST', body);
    resetTaskForm(); await loadTasks(); toast(editing ? 'To-do updated' : 'To-do added');
  });
});
document.querySelector('#login-form').addEventListener('submit', async event => {
  event.preventDefault();
  const submit = event.target.querySelector('[type=submit]'); submit.disabled=true;
  try {
    const response = await api('/login','POST',{password:new FormData(event.target).get('password')}); Object.assign(state,response);
    if (!state.guide) setGuide(await api('/guide'));
    await loadOwner(); state.view='owner'; state.tab='overview'; restoreOwnerLocation(); document.querySelector('#login-dialog').close(); event.target.reset(); render('#main-heading'); toast('Welcome home.');
  } catch(error) {
    document.querySelector('#password').setAttribute('aria-invalid','true');
    document.querySelector('#login-error').textContent=error.message;
    document.querySelector('#password').focus();
  }
  finally { submit.disabled=false; }
});
async function init() {
  try {
    const linkError = await linkedGuestUnlock;
    Object.assign(state, await api('/session'));
    setGuide(await api('/guide'));
    if (state.role === 'owner') { await loadOwner(); state.view=location.pathname === '/guest' ? 'guest' : 'owner'; restoreOwnerLocation(); }
    const guideTarget = guideSections(state.guide).some(([id]) => location.hash === `#guest-${id}`) ? location.hash.slice(1) : '';
    if (guideTarget) state.view = 'guest';
    render();
    if (linkError) toast(linkError.message, true);
    if (guideTarget) {
      history.replaceState({}, '', `/guest#${guideTarget}`);
      document.getElementById(guideTarget)?.focus();
    }
    if (location.pathname === '/owner' && state.role !== 'owner') showLogin();
  } catch(error) {
    if (error.cause === 'guest_passcode_required') {
      if (location.pathname !== '/owner') {
        location.replace(`/guest${location.hash}`);
        return;
      }
      document.querySelector('#app').innerHTML = '<main class="startup-error"><h1 id="main-heading" tabindex="-1">Owner space</h1><p>Sign in to look after your house, or <a href="/guest">open the guest guide</a>.</p><button class="primary" data-action="login">Owner sign-in</button></main>';
      showLogin();
      return;
    }
    document.querySelector('#app').innerHTML='<main class="startup-error"><h1>The house is taking a moment.</h1><p>We couldn’t reach the server. Check the connection, then refresh to try again.</p><button class="primary">Try again</button></main>';
    if (error.cause === 'invalid_house_guide') {
      document.querySelector('.startup-error p').textContent = error.message;
    }
    document.querySelector('.startup-error button').addEventListener('click',()=>location.reload());
  }
}
window.addEventListener('hashchange', async () => {
  const linkError = await redeemGuestLink();
  if (linkError) toast(linkError.message, true);
});
init();
