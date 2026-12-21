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
function redeemGuestLink() {
  const code = takeInviteCode();
  return code ? redeemGuestCode(code) : null;
}
function setupGuestUnlock() {
  const form = document.querySelector('#guest-unlock-form');
  if (!form) return redeemGuestLink();
  const input = document.querySelector('#guest-code');
  form.addEventListener('submit', async event => {
    event.preventDefault();
    await submitGuestUnlock(form, input);
  });
  const submitLink = () => {
    const code = takeInviteCode();
    if (code) {
      input.value = code;
      form.requestSubmit();
    }
  };
  window.addEventListener('hashchange', submitLink);
  submitLink();
  return null;
}
async function redeemGuestCode(code) {
  try {
    const response = await fetch('/api/guest/unlock', {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({code}),
    });
    if (response.ok) return null;
    const result = await response.json();
    return {message:result.error, invalid:response.status === 401};
  } catch {
    return {message:'Could not unlock the guide. Check your connection and try again.'};
  }
}
async function submitGuestUnlock(form, input) {
  const error = document.querySelector('#guest-unlock-error');
  const submit = form.querySelector('button');
  error.textContent = '';
  input.removeAttribute('aria-invalid');
  submit.disabled = true;
  try {
    const failure = await redeemGuestCode(input.value);
    if (!failure) {
      form.reset();
      location.reload();
      return;
    }
    error.textContent = failure.message;
    if (failure.invalid) {
      input.setAttribute('aria-invalid', 'true');
      input.select();
    }
  } finally {
    submit.disabled = false;
  }
}
const linkedGuestUnlock = setupGuestUnlock();
