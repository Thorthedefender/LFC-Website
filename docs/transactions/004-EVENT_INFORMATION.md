# Website 004 — Organization and event information

Unified public organization page with factual organization name and no invented venue, event dates, ticket costs or contact addresses. Event information pages are driven by the actual Website editorial revisions and independent publication workflow implemented in 003. A published `event-home` revision enables the scoped event information landing; only published `venue-travel`, `faq`, `policies`, `support`, and `contact` revisions appear in contextual navigation. Missing or draft content returns 404 rather than pretending a convention is open. No public access to private attendee/staff information, no external communication, contact submission or subscription.

Structured slug, title/body bounds, plain-text rendering and HTML escaping use the existing owning content model. All event operational truth (publication, dates, rooms, prices and ticket availability) remains Staff/Reg authoritative; Website editorial publications are not proof of Staff event status. Transaction 005 will require actual Staff event projection for event routes. No concrete event branding/contact data are supplied or assumed.

`python tests/editorial.py /path/to/candidate /path/to/pinned-staff-dev.12.pyz` extends the actual TLS publishing test to overview gating, only approved travel link, escaped content and unpublish disappearance. Semantic organization-route and prior smoke/packaging tests pass. Actual owner-approved content and browser UI acceptance remain open.

Rollback: retain verified dev.3; no new schema. No Actions or deployment.
