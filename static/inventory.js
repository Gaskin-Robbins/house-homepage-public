function mountInventory(root) {
  const base = '/inventory';
  const fields = [
    ['name', 'Name', 120], ['location', 'Room / location', 120], ['category', 'Category', 80],
    ['tags', 'Tags (comma-separated)', 820], ['quantity', 'Quantity', 'number', 'min="1" max="999999" required'],
    ['manufacturer', 'Manufacturer', 120], ['model', 'Model', 120], ['serial', 'Serial number', 120],
    ['purchase_date', 'Purchase date', 'date'],
    ['purchase_price', 'Purchase price per unit (USD)', 'number', 'min="0" max="9999999.99" step="0.01"'],
    ['vendor', 'Vendor / store', 160], ['warranty_expiration', 'Warranty expiration', 'date'],
    ['warranty_notes', 'Warranty notes', 2000], ['notes', 'General notes', 2000],
  ];
  const kinds = {receipt: 'Receipt', manual: 'Manual', warranty: 'Warranty document'};
  const currency = new Intl.NumberFormat('en-US', {style: 'currency', currency: 'USD'});
  const formatDate = value => new Date(`${value}T12:00:00`).toLocaleDateString();
  const itemPath = id => `${base}/${encodeURIComponent(id)}`;
  let selected = null;
  let listVersion = 0;
  let detailVersion = 0;
  let searchTimer;
  let busy = false;

  root.innerHTML = `
    <div class="inventory-intro">
      <p>Keep track of what you own and find the paperwork when you need it.</p>
      <button class="primary" type="button" data-inventory-action="add">${icon('inventory')} Add item</button>
    </div>
    <section class="card inventory-browser" aria-label="Browse inventory">
      <div class="inventory-controls">
        <label>Search inventory<input name="q" type="search" maxlength="160" placeholder="Name, serial, tags…"></label>
        <label>Room / location<select name="location"><option value="">All locations</option></select></label>
        <label>Category<select name="category"><option value="">All categories</option></select></label>
      </div>
      <div class="inventory-toolbar">
        <label class="inventory-toggle"><input type="checkbox" name="expiring"> Expiring warranties <small>(next 30 days)</small></label>
        <div class="inventory-actions"><a href="/api/inventory/export/csv">Export CSV</a><a href="/api/inventory/export/json">Export JSON</a></div>
      </div>
      <p class="inventory-summary" role="status"></p>
    </section>
    <div class="inventory-layout">
      <section class="inventory-results" aria-label="Inventory items"></section>
      <div class="inventory-detail"></div>
    </div>`;
  const summary = root.querySelector('.inventory-summary');
  const results = root.querySelector('.inventory-results');
  const panel = root.querySelector('.inventory-detail');
  const filters = [...root.querySelectorAll('.inventory-browser input, .inventory-browser select')];

  function setOptions(name, options, caption) {
    const control = filters.find(input => input.name === name);
    const value = control.value;
    control.replaceChildren(new Option(caption, ''), ...options.map(option => new Option(option, option)));
    control.value = options.includes(value) ? value : '';
    return Boolean(value && !control.value);
  }

  async function refresh() {
    const version = ++listVersion;
    const params = new URLSearchParams();
    for (const filter of filters) {
      if (filter.type === 'checkbox' ? filter.checked : filter.value) {
        params.set(filter.name, filter.type === 'checkbox' ? '1' : filter.value);
      }
    }
    const query = params.size ? `?${params}` : '';
    try {
      const data = await api(`${base}${query}`);
      if (version !== listVersion || !root.isConnected) return;
      const locationRemoved = setOptions('location', data.locations, 'All locations');
      const categoryRemoved = setOptions('category', data.categories, 'All categories');
      if (locationRemoved || categoryRemoved) return refresh();
      for (const link of root.querySelectorAll('.inventory-toolbar a')) {
        link.search = query;
      }
      summary.innerHTML = `<strong>${data.item_count} ${data.item_count === 1 ? 'item' : 'items'}</strong><span>Total value <strong>${currency.format(data.total_value)}</strong></span>`;
      results.innerHTML = data.items.length ? data.items.map(item => {
        const expires = item.warranty_expiration;
        const soon = expires && data.warranty_window.start <= expires && expires <= data.warranty_window.end;
        return `<article class="card inventory-item${soon ? ' warranty-soon' : ''}">
          <div>
            <h2><button type="button" class="inventory-item-name" data-inventory-action="open" data-item="${escape(item.id)}" aria-expanded="${selected?.item.id === item.id}" aria-controls="inventory-item-panel">${escape(item.name)}</button></h2>
            <p>${[item.location, item.category, `Qty ${item.quantity}`].filter(Boolean).map(escape).join(' · ')}</p>
            ${item.tags.length ? `<p class="inventory-tags">${item.tags.map(tag => `<span>${escape(tag)}</span>`).join('')}</p>` : ''}
            ${expires ? `<p class="inventory-expiration">${soon ? 'Warranty expiring' : 'Warranty expires'} · ${formatDate(expires)}</p>` : ''}
          </div>
          <strong>${item.purchase_price === null ? '—' : currency.format(item.purchase_price * item.quantity)}</strong>
        </article>`;
      }).join('') : '<p class="card inventory-empty">No inventory items match these filters.</p>';
    } catch (error) {
      if (version === listVersion && root.isConnected) summary.textContent = error.message;
    }
  }

  function showPanel(markup, focus) {
    panel.innerHTML = `<section id="inventory-item-panel" class="card inventory-panel">${markup}</section>`;
    for (const button of results.querySelectorAll('[data-item]')) {
      button.setAttribute('aria-expanded', String(button.dataset.item === selected?.item.id));
    }
    if (focus) panel.querySelector(focus)?.focus();
  }

  function showDetails() {
    const {item, attachments} = selected;
    const path = itemPath(item.id);
    showPanel(`
      <div class="inventory-panel-heading">
        <h2 tabindex="-1">${escape(item.name)}</h2>
        <button type="button" class="text-button" data-inventory-action="close">Close</button>
      </div>
      <dl class="inventory-facts">${fields.filter(([key]) => key !== 'name' && item[key] != null && item[key] !== '' && item[key].length !== 0)
        .map(([key, label, type]) => `<div><dt>${escape(label.replace(' (comma-separated)', ''))}</dt><dd>${escape(key === 'purchase_price' ? currency.format(item[key]) : type === 'date' ? formatDate(item[key]) : key === 'tags' ? item[key].join(', ') : item[key])}</dd></div>`).join('')}</dl>
      <div class="inventory-actions">
        <button class="text-button" type="button" data-inventory-action="edit">Edit item</button>
        <button class="text-button inventory-remove" type="button" data-inventory-action="delete-item">Delete item</button>
      </div>
      <h3>Receipts, manuals &amp; warranty documents</h3>
      ${attachments.length ? `<ul class="inventory-files">${attachments.map(file => {
        const url = `/api${path}/attachments/${encodeURIComponent(file.id)}`;
        return `<li><strong>${escape(file.filename)}</strong><small>${kinds[file.kind]} · ${Math.ceil(file.size / 1024)} KiB</small>
          <div class="inventory-actions">
            <a href="${url}" target="_blank" rel="noopener">Preview<span class="sr-only"> ${escape(file.filename)} (opens in a new tab)</span></a>
            <a href="${url}?download=1">Download<span class="sr-only"> ${escape(file.filename)}</span></a>
            <button type="button" class="text-button inventory-remove" data-inventory-action="delete-file" data-file="${escape(file.id)}">Remove<span class="sr-only"> ${escape(file.filename)}</span></button>
          </div></li>`;
      }).join('')}</ul>` : '<p class="small muted">No files attached yet.</p>'}
      <form class="inventory-upload">
        <label>Document type<select name="kind">${Object.entries(kinds).map(([value, label]) => `<option value="${value}">${label}</option>`).join('')}</select></label>
        <label>File <small>(PDF, PNG, JPEG, WebP · max 10 MiB)</small><input name="file" type="file" accept=".pdf,.png,.jpg,.jpeg,.webp" required></label>
        <button class="primary" type="submit">Upload document</button>
      </form>`, 'h2');
  }

  function showEditor() {
    ++detailVersion;
    const item = selected?.item;
    showPanel(`
      <h2>${item ? 'Edit item' : 'Add an item'}</h2>
      <form class="inventory-editor">
        <div class="inventory-fields">${fields.map(([name, label, type, attributes = '']) => {
          const value = item?.[name] ?? (name === 'quantity' ? 1 : '');
          const input = type === 2000
            ? `<textarea name="${name}" rows="3" maxlength="${type}">${escape(value)}</textarea>`
            : `<input name="${name}" type="${typeof type === 'number' ? 'text' : type}" value="${escape(name === 'tags' && item ? value.join(', ') : value)}" ${typeof type === 'number' ? `maxlength="${type}"` : attributes} ${name === 'name' ? 'required' : ''}>`;
          return `<label>${label}${input}</label>`;
        }).join('')}</div>
        <div class="inventory-actions"><button class="primary" type="submit">${item ? 'Save changes' : 'Add item'}</button>
          <button class="text-button" type="button" data-inventory-action="cancel">Cancel</button></div>
      </form>`, '[name=name]');
  }

  function closePanel() {
    const button = selected && results.querySelector(`[data-item="${CSS.escape(selected.item.id)}"]`);
    ++detailVersion;
    selected = null;
    showPanel('<p>Select an item to view its details and documents.</p>');
    (button || root.querySelector('[data-inventory-action=add]')).focus();
  }

  async function openItem(id) {
    const version = ++detailVersion;
    const data = await api(itemPath(id));
    if (version !== detailVersion || !root.isConnected) return;
    selected = data;
    showDetails();
  }

  async function change(control, work) {
    if (busy) return;
    ++detailVersion;
    busy = true;
    panel.setAttribute('aria-busy', 'true');
    control.disabled = true;
    try { await work(); }
    catch (error) { if (root.isConnected) toast(error.message, true); }
    finally {
      busy = false;
      panel.removeAttribute('aria-busy');
      if (control.isConnected) control.disabled = false;
    }
  }

  root.addEventListener('click', async event => {
    const button = event.target.closest('[data-inventory-action]');
    if (!button || busy) return;
    const {inventoryAction: action, item, file} = button.dataset;
    if (action === 'add') {
      selected = null;
      showEditor();
    } else if (action === 'open') {
      try { await openItem(item); } catch (error) { if (root.isConnected) toast(error.message, true); }
    } else if (action === 'close' || action === 'cancel' && !selected) {
      closePanel();
    } else if (action === 'cancel') {
      showDetails();
    } else if (action === 'edit') {
      showEditor();
    } else if (action === 'delete-item' && confirm(`Delete “${selected.item.name}” and all of its documents?`)) {
      await change(button, async () => {
        await api(itemPath(selected.item.id), 'DELETE', {});
        closePanel();
        await refresh();
        if (root.isConnected) root.querySelector('[data-inventory-action=add]').focus();
      });
    } else if (action === 'delete-file' && confirm('Remove this document?')) {
      await change(button, async () => {
        const id = selected.item.id;
        await api(`${itemPath(id)}/attachments/${encodeURIComponent(file)}`, 'DELETE', {});
        await openItem(id);
      });
    }
  });

  root.addEventListener('submit', event => {
    event.preventDefault();
    const form = event.target;
    const values = new FormData(form);
    change(event.submitter ?? form.querySelector('[type=submit]'), async () => {
      if (form.classList.contains('inventory-upload')) {
        const id = selected.item.id;
        if (values.get('file').size > 10 * 1024 * 1024) throw new Error('Files must be 10 MiB or smaller.');
        await api(`${itemPath(id)}/attachments`, 'POST', values);
        await openItem(id);
      } else {
        const id = selected?.item.id;
        const body = Object.fromEntries(values);
        body.quantity = Number(body.quantity);
        body.tags = body.tags.split(',').map(tag => tag.trim()).filter(Boolean);
        for (const key of ['purchase_date', 'purchase_price', 'warranty_expiration']) body[key] ||= null;
        const {item} = await api(id ? itemPath(id) : base, id ? 'PATCH' : 'POST', body);
        await openItem(item.id);
        await refresh();
      }
    });
  });

  filters[0].addEventListener('input', () => {
    clearTimeout(searchTimer);
    ++listVersion;
    searchTimer = setTimeout(() => { if (root.isConnected) refresh(); }, 180);
  });
  for (const filter of filters.slice(1)) filter.addEventListener('change', () => {
    clearTimeout(searchTimer);
    refresh();
  });
  showPanel('<p>Select an item to view its details and documents.</p>');
  summary.textContent = 'Loading inventory…';
  refresh();
}
