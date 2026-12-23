// Progressive enhancement. Server-rendered links remain fully keyboard usable without JS.
import { WebView, navigation } from '/assets/foundation/lfc-presentation/navigation.mjs';
export function currentRoute(realm, pathname) {
  if (realm !== 'public' && realm !== 'staff' && realm !== 'attendee') throw new TypeError('Invalid realm');
  if (realm !== 'public') return null;
  const view = new WebView('public');
  const route = navigation('public').find(r => r.path === pathname);
  return route && view.navigate(route.id) ? view.snapshot().route : null;
}
if (typeof document !== 'undefined') {
  const realm = document.body.dataset.realm;
  const route = currentRoute(realm, location.pathname);
  // The verified Foundation navigation may enhance public routes; it NEVER grants staff access.
  for (const link of document.querySelectorAll('#primary-navigation a')) {
    const entry = realm === 'public' && navigation('public').find(r => r.path === link.getAttribute('href'));
    if (entry && entry.id === route) link.setAttribute('aria-current','page');
  }
}

// Local test-account forms may reveal one field on request. No credential
// value is read, copied, stored or sent by the enhancement.
if (typeof document !== 'undefined') {
  for (const form of document.querySelectorAll('.local-account-form')) {
    for (const button of form.querySelectorAll('button[data-password-toggle]')) {
      const id = button.getAttribute('aria-controls');
      const input = document.getElementById(id);
      if (!input || input.form !== form || input.type !== 'password') continue;
      const label = button.dataset.passwordLabel;
      const show = visible => {
        input.type = visible ? 'text' : 'password';
        button.setAttribute('aria-pressed', String(visible));
        button.textContent = (visible ? 'Hide ' : 'Show ') + label;
      };
      button.hidden = false;
      button.addEventListener('click', () => show(input.type === 'password'));
      form.addEventListener('submit', () => show(false));
      window.addEventListener('pagehide', () => show(false));
    }
  }
}
