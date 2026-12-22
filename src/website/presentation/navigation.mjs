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
