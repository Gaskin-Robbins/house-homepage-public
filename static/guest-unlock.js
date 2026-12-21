const form = document.querySelector('#guest-unlock-form');
form.addEventListener('submit', async event => {
  event.preventDefault();
  const input = document.querySelector('#passcode');
  const error = document.querySelector('#guest-unlock-error');
  const submit = form.querySelector('button');
  error.textContent = '';
  input.removeAttribute('aria-invalid');
  submit.disabled = true;
  try {
    const response = await fetch(form.action, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({passcode: input.value}),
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
});
