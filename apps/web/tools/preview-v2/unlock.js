// The access code is random. Never substitute a user-chosen password.
export async function unlock(encoded, code) {
  const bytes = Uint8Array.from(atob(encoded), (c) => c.charCodeAt(0));
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(code));
  const key = await crypto.subtle.importKey('raw', digest, 'AES-GCM', false, ['decrypt']);
  const data = await crypto.subtle.decrypt({ name: 'AES-GCM', iv: bytes.slice(0, 12) }, key, bytes.slice(12));
  const stream = new Blob([data]).stream().pipeThrough(new DecompressionStream('gzip'));
  return new Response(stream).json();
}

if (typeof document !== 'undefined') {
  const form = document.querySelector('form');
  const field = document.querySelector('#code');
  const submit = form.querySelector('button');
  const message = document.querySelector('#message');
  const sealed = document.querySelector('#sealed');
  if (!globalThis.crypto?.subtle || !globalThis.DecompressionStream) {
    message.textContent = 'Apri il link in una versione aggiornata di Safari o Chrome.';
  } else submit.disabled = false;

  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (submit.disabled) return;
    submit.disabled = true;
    submit.textContent = 'Apertura…';
    message.textContent = '';
    field.removeAttribute('aria-invalid');
    let app;
    try {
      app = await unlock(sealed.content.textContent.trim(), field.value.trim());
    } catch {
      field.setAttribute('aria-invalid', 'true');
      message.textContent = 'Codice non valido. Copialo per intero dalla chat e riprova.';
      field.focus();
      field.select();
      submit.disabled = false;
      submit.textContent = 'Apri la dashboard';
      return;
    }
    field.value = '';
    const url = URL.createObjectURL(new Blob([app.js], { type: 'text/javascript' }));
    try {
      await import(url);
      document.querySelector('#preview-style').textContent = app.css;
      document.title = 'Job Watch · Dashboard demo';
      document.querySelector('main').remove();
      sealed.remove();
    } catch {
      message.textContent = 'Impossibile aprire la dashboard. Ricarica la pagina e riprova.';
      submit.textContent = 'Apri la dashboard';
      submit.disabled = false;
    } finally {
      URL.revokeObjectURL(url);
    }
  });
}
