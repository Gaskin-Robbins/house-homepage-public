const plantCareStates = {connected:'Connected', link_only:'Link only', unreachable:'Unavailable'};
const plantCareDates = new Intl.DateTimeFormat(undefined, {month:'short', day:'numeric', year:'numeric', timeZone:'UTC'});

function plantCareLink(care) {
  return care.public_url ? `<a class="text-button" href="${escape(care.public_url)}" target="_blank" rel="noopener noreferrer">Open HortusFox <span class="sr-only">(opens in a new tab)</span>${icon('arrow')}</a>` : '';
}

function plantCareDetail(care, guest) {
  if (care.status === 'connected') {
    const count = care.summary.listed_tasks;
    return count ? `${count} open care ${count === 1 ? 'task' : 'tasks'} listed.` : 'No open care tasks are listed.';
  }
  if (guest) return 'Care tasks aren’t available here. Check with your host for plant care instructions.';
  return care.status === 'link_only' ? 'Add a HortusFox API key and server URL to show open care tasks.' : 'The homepage server couldn’t read care tasks from HortusFox.';
}

function plantCareCard(care, guest = false) {
  if (!care) return '';
  const id = guest ? 'guest-plants' : 'hortusfox-title';
  return `<section class="card plant-care" aria-labelledby="${id}">
    <header><span class="integration-symbol">${icon('leaf')}</span><div>
      <h2 id="${id}" ${guest ? 'tabindex="-1"' : ''}>${guest ? 'Plant-sitter care' : 'Plant care'}</h2>
      <p class="muted">${guest ? 'Read-only care notes for your stay' : 'From HortusFox'}</p>
    </div>${plantCareLink(care)}</header>
    <p>${plantCareDetail(care, guest)}</p>
    ${care.tasks.length ? `<ul class="plant-care-tasks">${care.tasks.map(task => `<li>
      <div><h3>${escape(task.title)}</h3>${task.description ? `<p>${escape(task.description)}</p>` : ''}</div>
      ${task.due_date ? `<time class="tiny-badge" datetime="${escape(task.due_date)}">Due ${escape(plantCareDates.format(new Date(task.due_date)))}</time>` : ''}
    </li>`).join('')}</ul>` : ''}
  </section>`;
}

function plantCareConnection(care) {
  return `<section class="card integration-card plant-care-connection">
    <div class="integration-symbol">${icon('leaf')}</div><div><h2>HortusFox</h2>
      <div role="status"><span class="status-dot">${plantCareStates[care.status]}</span><p>${plantCareDetail(care, false)}</p></div>
      ${plantCareLink(care)}
    </div>
  </section>`;
}

function mountPlantCare(root) {
  if (!root) {
    state.hortusfox = null;
    return;
  }
  const tab = state.tab;
  if (state.hortusfox?.tab !== tab) {
    state.hortusfox = {tab, result:api('/hortusfox/status').catch(() => null)};
  }
  state.hortusfox.result.then(care => {
    if (!root.isConnected || !care?.configured) return;
    root.innerHTML = tab === 'integrations' ? plantCareConnection(care) : plantCareCard(care);
  });
}
