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

// Search only the already-rendered public vendor list. No requests or account
// state are involved; server-rendered entries remain available without JS.
export function attachVendorFilter(root) {
  const controls = root.querySelector('[data-vendor-filter]');
  const search = root.querySelector('[data-vendor-search]');
  const kind = root.querySelector('[data-vendor-kind-filter]');
  const reset = root.querySelector('[data-vendor-reset]');
  const status = root.querySelector('[data-vendor-status]');
  if (!controls || !search || !kind || !reset || !status) return;
  const groups = Array.from(root.querySelectorAll('[data-vendor-group]')).map(group => ({
    element: group, kind: group.dataset.vendorGroup,
    entries: Array.from(group.querySelectorAll('[data-vendor-entry]'))
  }));
  const normalize = value => value.normalize('NFC').toLowerCase().trim();
  const total = groups.reduce((sum, group) => sum + group.entries.length, 0);
  const apply = () => {
    const query = normalize(search.value);
    const selected = kind.value;
    const active = Boolean(query || selected);
    let shown = 0;
    for (const group of groups) {
      let count = 0;
      for (const row of group.entries) {
        const match = (!selected || selected === group.kind) && normalize(row.textContent).includes(query);
        row.hidden = !match;
        if (match) count++;
      }
      group.element.hidden = active && count === 0;
      shown += count;
    }
    status.textContent = active
      ? (shown ? shown + ' of ' + total + ' published listings' : 'No matching vendors (' + total + ' published listings)')
      : total + ' published listings';
  };
  search.addEventListener('input', apply);
  kind.addEventListener('change', apply);
  reset.addEventListener('click', () => { search.value = ''; kind.value = ''; apply(); search.focus(); });
  apply();
  controls.hidden = false;
  const fallback = root.querySelector('[data-vendor-server-filter]');
  if (fallback) fallback.hidden = true;
}
if (typeof document !== 'undefined' && document.body.dataset.realm === 'public') {
  for (const root of document.querySelectorAll('[data-vendor-directory]')) attachVendorFilter(root);
}
