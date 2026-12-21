const babyBuddyStates = {
  connected: ['Connected', 'Read-only activity is available on the owner dashboard.'],
  link_only: ['Link only', 'Open Baby Buddy to view activity.'],
  unreachable: ['Unavailable', 'Recent activity is temporarily unavailable. You can still open Baby Buddy.'],
};
const babyBuddyDate = new Intl.DateTimeFormat(undefined, {dateStyle:'medium', timeStyle:'short'});

function babyBuddyActivity(title, entries, describe, empty) {
  return `<div class="babybuddy-activity"><h3>${title}</h3>${entries.length
    ? `<ul>${entries.map(entry => `<li><strong>${escape(describe(entry))}</strong>
      <small>${entry.child ? `${escape(entry.child)} · ` : ''}<time datetime="${escape(entry.time)}">${escape(babyBuddyDate.format(new Date(entry.time)))}</time></small>
      </li>`).join('')}</ul>` : `<p class="muted">${empty}</p>`}</div>`;
}

function renderBabyBuddy(root, {tab, result}) {
  if (!root || !result || result.status === 'unconfigured') return;
  const [status, detail] = babyBuddyStates[result.status];
  const link = /^https?:\/\//i.test(result.public_url) ? `<a class="text-button" href="${escape(result.public_url)}"
    target="_blank" rel="noopener noreferrer">Open Baby Buddy<span class="sr-only"> (opens in a new tab)</span>${icon('arrow')}</a>` : '';
  if (tab === 'integrations') {
    root.innerHTML = `<section class="card integration-card babybuddy-connection"><div class="integration-symbol">${icon('book')}</div>
      <div><h2>Baby Buddy</h2><span class="status-dot">${status}</span><p>${detail}</p>${link}</div></section>`;
    return;
  }
  const summary = result.summary;
  root.innerHTML = `<section class="card babybuddy-card" aria-labelledby="babybuddy-title">
    <header><div><p class="eyebrow">CARE AT A GLANCE</p><h2 id="babybuddy-title">Baby Buddy</h2></div>${link}</header>
    ${summary ? `<div class="babybuddy-grid">
      ${babyBuddyActivity('Feedings', summary.feedings, item =>
        [item.type, item.method, item.amount].filter(Boolean).join(' · ') || 'Feeding', 'No feedings recorded yet.')}
      ${babyBuddyActivity('Sleep', summary.sleep, item =>
        `${item.nap ? 'Nap' : 'Sleep'} · ${item.minutes >= 60 ? `${Math.floor(item.minutes / 60)}h ` : ''}${item.minutes % 60}m`, 'No sleep recorded yet.')}
      ${babyBuddyActivity('Diaper changes', summary.changes, item =>
        item.wet && item.solid ? 'Wet and dirty' : item.wet ? 'Wet' : item.solid ? 'Dirty' : 'Change', 'No changes recorded yet.')}
      ${babyBuddyActivity('Active timers', summary.timers, item => item.name || 'Timer', 'No active timers.')}
    </div>` : `<p class="muted">${detail}</p>`}
    </section>`;
}

function mountBabyBuddy(anchor) {
  const root = document.createElement('div');
  root.id = 'babybuddy-root';
  anchor.after(root);
  if (state.babyBuddy?.tab === state.tab) {
    renderBabyBuddy(root, state.babyBuddy);
    return;
  }
  const current = {tab:state.tab, result:null};
  state.babyBuddy = current;
  api('/babybuddy/status').then(result => {
    current.result = result;
    if (state.babyBuddy === current) renderBabyBuddy(document.querySelector('#babybuddy-root'), current);
  }).catch(() => {});
}
