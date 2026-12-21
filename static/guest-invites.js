async function mountGuestInvites(root) {
  let invites = [];
  let created = null;
  let pending = false;
  const date = value => value ? escape(new Date(value).toLocaleString()) : '—';
  const statuses = {active:'Active', expired:'Expired', revoked:'Revoked'};
  const endpoint = '/guest/invites';
  const load = async () => { ({invites} = await api(endpoint)); };
  const render = () => {
    root.innerHTML = `
      <span class="eyebrow">GUEST GUIDE ACCESS</span>
      <h2 id="guest-invites-heading">Guest Invites</h2>
      <p class="muted">Invites unlock the guide when invite mode is enabled on the server.</p>
      <form class="invite-controls">
        <label>Label <input name="label" required maxlength="100" placeholder="Weekend guests"></label>
        <label>Expires after <select name="expiry">
          <option value="24">24 hours</option><option value="72">3 days</option><option value="168">7 days</option>
          <option value="720">30 days</option><option value="">No expiration</option>
        </select></label>
        <button class="primary" type="submit">Create invite</button>
      </form>
      ${created ? `<section class="invite-created" aria-labelledby="invite-created-heading">
        <h3 id="invite-created-heading" tabindex="-1">Share your new invite</h3>
        <p class="muted small">Copy these now. The full code and link won’t be shown again.</p>
        <div class="shortcut-field"><div><small>Invite code</small><br><code id="new-guest-code">${escape(created.code)}</code></div>
          <button class="text-button" data-copy-shortcut="new-guest-code">Copy code</button></div>
        <div class="shortcut-field"><div><small>Invite link</small><br><code id="new-guest-link">${escape(created.invite_url)}</code></div>
          <button class="text-button" data-copy-shortcut="new-guest-link">Copy link</button></div>
        <button class="text-button" data-dismiss-invite>Done</button>
      </section>` : ''}
      ${invites.length ? `<ul class="invite-list">${invites.map(invite => `<li>
        <div><strong>${escape(invite.label)}</strong> <span class="tiny-badge invite-${escape(invite.status)}">${statuses[invite.status]}</span>
          <p class="muted small">Expires: ${invite.expires_at ? date(invite.expires_at) : 'Never'} · Uses: ${invite.use_count} · Last used: ${date(invite.last_used_at)}</p></div>
        <div class="invite-controls">
          ${invite.status === 'active' ? `<button class="text-button" data-invite-action="revoke" data-invite-id="${escape(invite.id)}" aria-label="Revoke ${escape(invite.label)}">Revoke</button>` : ''}
          <button class="text-button" data-invite-action="delete" data-invite-id="${escape(invite.id)}" aria-label="Delete ${escape(invite.label)}">Delete</button>
        </div></li>`).join('')}</ul>` : '<p class="muted">No invites yet.</p>'}
      <p class="invite-error" role="alert"></p>`;
  };
  const change = async (button, work, focus) => {
    if (pending) return;
    pending = true;
    button.disabled = true;
    root.querySelector('.invite-error').textContent = '';
    try {
      await work();
      render();
      root.querySelector(focus)?.focus();
    } catch (error) {
      root.querySelector('.invite-error').textContent = error.message;
    } finally {
      button.disabled = false;
      pending = false;
    }
  };
  root.addEventListener('submit', async event => {
    event.preventDefault();
    const form = new FormData(event.target);
    await change(event.submitter, async () => {
      const expiry = form.get('expiry');
      created = await api(endpoint, 'POST', {label:form.get('label'), expires_in_hours:expiry ? Number(expiry) : null});
      const {code, invite_url, ...summary} = created;
      invites = [summary, ...invites];
    }, '#invite-created-heading');
  });
  root.addEventListener('click', async event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.hasAttribute('data-dismiss-invite')) {
      created = null;
      render();
      root.querySelector('input[name=label]').focus();
    }
    const {inviteAction, inviteId} = button.dataset;
    if (!inviteAction) return;
    const deleting = inviteAction === 'delete';
    if (!confirm(deleting ? 'Delete this invite? Anyone using it will lose access.' : 'Revoke this invite? Anyone using it will lose access.')) return;
    await change(button, async () => {
      await api(`${endpoint}/${encodeURIComponent(inviteId)}${deleting ? '' : '/revoke'}`, deleting ? 'DELETE' : 'POST', {});
      if (created?.id === inviteId) created = null;
      await load();
    }, 'input[name=label]');
  });
  try {
    await load();
    render();
  } catch (error) {
    root.querySelector('[role=status]').textContent = error.message;
  }
}
