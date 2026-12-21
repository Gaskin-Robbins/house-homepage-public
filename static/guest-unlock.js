function takeInviteCode() {
  const url = new URL(location.href);
  const fragment = new URLSearchParams(url.hash.slice(1));
  const code = fragment.get('invite') ?? url.searchParams.get('invite');
  if (code === null) return null;
  url.searchParams.delete('invite');
  if (fragment.has('invite')) url.hash = '';
  history.replaceState(history.state, '', url);
  return code;
}
function setupGuestUnlock() {
  const code = takeInviteCode();
  const form = document.querySelector('#guest-unlock-form');
  if (!form) return;
  const input = document.querySelector('#guest-code');
  form.addEventListener('submit', async event => {
    event.preventDefault();
    await submitGuestUnlock(form, input);
  });
  if (code) {
    input.value = code;
    form.requestSubmit();
  }
}
async function submitGuestUnlock(form, input) {
  const error = document.querySelector('#guest-unlock-error');
  const submit = form.querySelector('button');
  error.textContent = '';
  input.removeAttribute('aria-invalid');
  submit.disabled = true;
  try {
    const response = await fetch(form.action, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({code: input.value}),
    });
    if (response.ok) {
      form.reset();
      location.reload();
      return;
    }
    const result = await response.json();
    error.textContent = result.error;
    if (response.status === 401) {
      input.setAttribute('aria-invalid', 'true');
      input.select();
    }
  } catch {
    error.textContent = 'Could not unlock the guide. Check your connection and try again.';
  } finally {
    submit.disabled = false;
  }
}
setupGuestUnlock();
