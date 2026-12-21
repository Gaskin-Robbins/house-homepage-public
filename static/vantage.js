const vantageStates = {
  up: 'Up', down: 'Down', running: 'Running', exited: 'Exited', restarting: 'Restarting',
  paused: 'Paused', dead: 'Dead', created: 'Created', ok: 'OK', firing: 'Firing', no_data: 'No data',
};
const vantageText = value => typeof value === 'string' && value.trim() ? value : '';
const vantageStatus = value => Object.hasOwn(vantageStates, value) ? vantageStates[value] : 'No data';
const vantageNumber = (value, unit = '') => Number.isFinite(value) ? `${value.toLocaleString()}${unit}` : '';
const vantageDate = seconds => {
  const date = new Date(seconds * 1000);
  return Number.isFinite(seconds) && Number.isFinite(date.getTime()) ? date.toLocaleString() : '';
};
const vantageDetail = (...parts) => parts.filter(Boolean).join(' · ');
const vantageSize = (used, total) => vantageDetail(
  Number.isFinite(used) ? `${vantageNumber(used / 2**20)} MiB used` : '',
  Number.isFinite(total) ? `${vantageNumber(total / 2**20)} MiB total` : ''
);

function vantageFacts(facts) {
  return `<dl class="vantage-facts">${facts.map(([label, value]) =>
    `<div><dt>${label}</dt><dd>${escape(value || 'No data')}</dd></div>`).join('')}</dl>`;
}

function vantageList(items, empty, describe) {
  if (!items.length) return `<p class="muted">${empty}</p>`;
  return `<ul class="vantage-list">${items.map(item => {
    const [name, status, detail] = describe(item);
    return `<li><div><strong>${escape(name)}</strong>${detail ? `<small>${escape(detail)}</small>` : ''}</div>${status ? `<span class="tiny-badge">${escape(status)}</span>` : ''}</li>`;
  }).join('')}</ul>`;
}

function vantageSection(title, content, status = '', wide = false) {
  return `<section class="card vantage-section${wide ? ' vantage-wide' : ''}"><header><h2>${title}</h2>${status ? `<span class="tiny-badge">${escape(status)}</span>` : ''}</header>${content}</section>`;
}

function vantageDetails(summary) {
  const {system, services, containers, tailscale, backups, alerts} = summary;
  const model = vantageText(system.model);
  const kernel = vantageText(system.kernel);
  const throttle = typeof system.throttle_active === 'boolean' ? (system.throttle_active ? 'Active' : 'Not active') : '';
  const throttleHistory = typeof system.throttle_since_boot === 'boolean' ?
    (system.throttle_since_boot ? 'Occurred since boot' : 'None since boot') : '';
  return `<div class="vantage-grid">
    ${vantageSection('Pi hardware &amp; system', `${model ? `<p class="vantage-model">${escape(model)}</p>` : ''}${vantageFacts([
      ['CPU', vantageNumber(system.cpu_percent, '%')],
      ['Temperature', vantageNumber(system.temperature_c, ' °C')],
      ['RAM', vantageDetail(vantageNumber(system.ram_percent, '%'), vantageSize(system.ram_used_bytes, system.ram_total_bytes))],
      ['Zram', vantageSize(system.zram_used_bytes, system.zram_total_bytes)],
      ['Disk', vantageDetail(vantageNumber(system.disk_percent, '%'), vantageSize(system.disk_used_bytes, system.disk_total_bytes))],
      ['Uptime', Number.isFinite(system.uptime_seconds) ? `${Math.floor(system.uptime_seconds / 3600)}h ${Math.floor(system.uptime_seconds / 60) % 60}m` : ''],
      ['Throttling', vantageDetail(throttle, throttleHistory)], ['Kernel', kernel],
    ])}`, '', true)}
    ${vantageSection('Hosted services', vantageList(services, 'No service status reported.', service => [
      vantageText(service.name) || vantageText(service.id) || 'Service', vantageStatus(service.status),
      vantageDetail(Number.isFinite(service.port) && `Port ${service.port}`,
        Number.isFinite(service.http_status) && `HTTP ${service.http_status}`, vantageNumber(service.latency_ms, ' ms')),
    ]))}
    ${vantageSection('Docker containers', vantageList(containers.items,
      containers.status === 'no_data' ? 'No container data reported.' : 'No containers reported.', container => [
        vantageText(container.name) || vantageText(container.id) || 'Container', vantageStatus(container.state),
        vantageDetail(vantageText(container.image), vantageText(container.uptime),
          vantageNumber(container.cpu_percent, '% CPU'), vantageText(container.ram)),
      ]), vantageStatus(containers.status))}
    ${vantageSection('Tailscale', `
      ${vantageText(tailscale.backend) ? `<p class="muted">Backend: ${escape(tailscale.backend)}</p>` : ''}
      <h3>Peers</h3>${vantageList(tailscale.peers, 'No peer data reported.', peer => [
        vantageText(peer.name) || 'Peer', vantageStatus(peer.status), vantageDetail(vantageText(peer.os), peer.ips.join(', ')),
      ])}
      <h3>Serve routes</h3>${vantageList(tailscale.serve || [], tailscale.serve === null ? 'No Serve data reported.' : 'No Serve routes reported.', route => [
        vantageText(route.endpoint) || 'Serve endpoint',
        typeof route.funnel === 'boolean' ? (route.funnel ? 'Funnel on' : 'Tailnet only') : '',
        route.paths.join(', '),
      ])}`, vantageStatus(tailscale.status), true)}
    ${vantageSection('Backups', vantageFacts([
      ['Last completed', vantageDate(backups.completed_at)], ['Last wake', vantageDate(backups.last_wake_at)],
      ['Last result', vantageText(backups.result)], ['Backup desktop', vantageStatus(backups.desktop_status)],
    ]), vantageStatus(backups.status))}
    ${vantageSection('Alerts', alerts ? vantageList(alerts.rules, 'No alert rules configured.', rule => [
      vantageText(rule.name) || vantageText(rule.metric) || 'Alert rule',
      rule.enabled === false ? 'Disabled' : vantageStatus(rule.state),
      vantageDate(rule.changed_at) && `Last changed ${vantageDate(rule.changed_at)}`,
    ]) : '<p class="muted">No alert data reported.</p>')}
  </div>`;
}

function renderVantage(root, {tab, result, pending}) {
  const refreshFocused = root.querySelector('[data-action="refresh-vantage"]') === document.activeElement;
  const connected = result?.status === 'connected';
  const unconfigured = result?.status === 'unconfigured';
  const unavailable = !pending && !connected && !unconfigured;
  const status = pending ? 'Checking connection…' : connected ? 'Connected' : unconfigured ? 'Not configured' : 'Unavailable';
  const sampled = vantageDate(result?.summary?.sampled_at);
  const detail = pending ? 'Reading the latest snapshot.' : connected ?
    (sampled ? `Last sampled ${sampled}.` : 'Waiting for the first monitoring sample.') : unconfigured ?
      'Set VANTAGE_URL on the homepage server to connect.' :
      result?.error || 'Could not load the Homelab Vantage status. Try refreshing.';
  const url = result?.public_url || '';
  const link = /^https?:\/\//i.test(url) ? `<a class="text-button" href="${escape(url)}" target="_blank" rel="noopener noreferrer">Open Homelab Vantage <span class="sr-only">(opens in a new tab)</span>${icon('arrow')}</a>` : '';
  root.innerHTML = `<section class="card integration-card vantage-connection"><div class="integration-symbol">${icon('homelab')}</div><div>
    <h2>Homelab Vantage</h2><p class="eyebrow">READ-ONLY MONITORING</p>
    <div role="status"><span class="status-dot${unavailable ? ' vantage-unavailable' : connected && !pending ? ' vantage-connected' : ''}">${status}</span><p>${escape(detail)}</p></div>
    <div class="connection-actions">
      ${tab === 'integrations' ? '<button class="text-button" data-nav="homelab">Go to Homelab</button>' : ''}
      <button class="text-button" data-action="refresh-vantage" aria-disabled="${pending}">Refresh</button>${link}
    </div>
  </div></section>${tab === 'homelab' && connected ? vantageDetails(result.summary) : ''}`;
  if (refreshFocused) root.querySelector('[data-action="refresh-vantage"]').focus({preventScroll:true});
}
