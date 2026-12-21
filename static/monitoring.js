const monitoringServices = [
  {key:'healthchecks', name:'Healthchecks', icon:'check', enable:'Set HEALTHCHECKS_URL to connect.',
    linkOnly:'Set HEALTHCHECKS_URL and a read-only HEALTHCHECKS_API_KEY to show check status.'},
  {key:'ntfy', name:'ntfy', icon:'info', enable:'Set NTFY_URL and NTFY_TOPIC to connect.',
    linkOnly:'Set NTFY_URL and NTFY_TOPIC to show recent alerts.'},
];
const monitoringStates = {connected:'Connected', unconfigured:'Not configured', link_only:'Link only',
  unreachable:'Unavailable'};
const checkLabels = {up:'Up', down:'Down', grace:'Grace', paused:'Paused', new:'New'};

function monitoringLink(service, data) {
  const url = data?.public_url || '';
  return /^https?:\/\//i.test(url)
    ? `<a class="text-button" href="${escape(url)}" target="_blank" rel="noopener noreferrer">Open ${service.name}<span class="sr-only"> (opens in a new tab)</span>${icon('arrow')}</a>`
    : '';
}

function monitoringDetail(service, status) {
  if (status === 'unconfigured') return service.enable;
  if (status === 'link_only') return service.linkOnly;
  if (status === 'unreachable') return `Could not load ${service.name} status. Try reopening this tab in a moment.`;
  return 'Read-only monitoring is available in Homelab.';
}

function monitoringPill(text, tone = '') {
  return `<span class="monitoring-pill${tone ? ` monitoring-${tone}` : ''}">${escape(text)}</span>`;
}

function monitoringTime(value, relative = false) {
  const stamp = typeof value === 'number' ? new Date(value * 1000) : new Date(value || NaN);
  if (!Number.isFinite(stamp.getTime())) return relative ? 'Never pinged' : 'Time unavailable';
  const absolute = stamp.toLocaleString([], {dateStyle:'medium', timeStyle:'short'});
  let label = absolute;
  if (relative) {
    const seconds = (stamp.getTime() - Date.now()) / 1000;
    const [unit, duration] = [['day',86400], ['hour',3600], ['minute',60], ['second',1]]
      .find(([, duration]) => Math.abs(seconds) >= duration) || ['second',1];
    label = new Intl.RelativeTimeFormat(undefined, {numeric:'auto'}).format(Math.trunc(seconds / duration), unit);
  }
  return `<time datetime="${stamp.toISOString()}" title="${escape(absolute)}">${escape(label)}</time>`;
}

function monitoringChecks(data) {
  const pills = ['up','down','grace','paused'].map(status =>
    monitoringPill(`${data.summary[status]} ${checkLabels[status]}`, status)).join('');
  const checks = data.checks.map(check => `<li><div><strong>${escape(check.name)}</strong>
    <small>Last ping: ${monitoringTime(check.last_ping, true)}</small></div>
    ${monitoringPill(checkLabels[check.status], check.status)}</li>`).join('');
  return `<div class="monitoring-pills" aria-label="Check summary">${pills}</div>
    ${checks ? `<ul class="monitoring-list">${checks}</ul>` : '<p class="muted">No checks found.</p>'}`;
}

function monitoringAlerts(data) {
  const alerts = data.alerts.map(alert => {
    const priority = `Priority ${alert.priority}`;
    const tone = alert.priority >= 4 ? 'grace' : '';
    return `<li><div>${alert.title ? `<strong>${escape(alert.title)}</strong>` : ''}
      ${alert.message ? `<p>${escape(alert.message)}</p>` : ''}
      <small>${monitoringTime(alert.time)}</small></div>${monitoringPill(priority, tone)}</li>`;
  }).join('');
  return `<div class="monitoring-pills">${monitoringPill(`Topic: ${data.topic}`)}</div>
    ${alerts ? `<ul class="monitoring-list">${alerts}</ul>` : '<p class="muted">No alerts in the past 72 hours.</p>'}`;
}

function renderMonitoring(root, {tab, result, pending}) {
  if (!root) return;
  if (tab === 'integrations') {
    root.innerHTML = monitoringServices.map(service => {
      const data = result?.[service.key];
      const status = data?.status || 'unreachable';
      return `<section class="card integration-card monitoring-connection"><div class="integration-symbol">${icon(service.icon)}</div>
        <div><h2>${service.name}</h2><div role="status"><span class="status-dot monitoring-${status}">${pending
          ? 'Checking connection…' : monitoringStates[status]}</span>
        <p>${pending ? 'Reading monitoring status.' : monitoringDetail(service, status)}</p></div>
        ${monitoringLink(service, data)}</div></section>`;
    }).join('');
    return;
  }
  const cards = monitoringServices.filter(service => result?.[service.key]?.configured).map(service => {
    const data = result[service.key];
    const body = data.status !== 'connected' ? `<p class="muted">${monitoringDetail(service, data.status)}</p>`
      : service.key === 'healthchecks' ? monitoringChecks(data) : monitoringAlerts(data);
    return `<article class="card monitoring-card"><header><h3>${service.name === 'ntfy' ? 'Recent ntfy alerts' : service.name}</h3>
      ${monitoringLink(service, data)}</header>${body}</article>`;
  });
  root.innerHTML = cards.length ? `<section class="monitoring-section" aria-labelledby="monitoring-title">
    <h2 id="monitoring-title">Healthchecks &amp; Alerts</h2><div class="monitoring-grid">${cards.join('')}</div></section>` : '';
}

function mountMonitoring(vantageRoot) {
  if (state.role !== 'owner' || state.view !== 'owner') return;
  const root = document.createElement('div');
  root.id = 'monitoring-root';
  if (state.tab === 'homelab') vantageRoot.before(root);
  else vantageRoot.after(root);
  if (state.monitoring?.tab === state.tab) {
    renderMonitoring(root, state.monitoring);
    return;
  }
  const current = {tab:state.tab, result:null, pending:true};
  state.monitoring = current;
  renderMonitoring(root, current);
  api('/monitoring/status').then(result => {
    current.result = result;
  }).catch(() => {
    current.result = null;
  }).finally(() => {
    current.pending = false;
    if (state.monitoring === current) renderMonitoring(document.querySelector('#monitoring-root'), current);
  });
}
