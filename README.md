# LFC-Website

Louisiana Furry Convention, LLC's **one unified website** for public/attendees and authenticated staff. Development 0.1.0-dev.11 (Transaction 009 public search and metadata). This is an independently runnable LFC-owned presentation runtime, not a registration or staff authority and not a completed site.

## Build and test locally

Requirements: Python 3.12, isolated Foundation runtime dependencies as required, OpenSSL executable for ephemeral TLS fixture checks. Use the separately verified Foundation dev.18 development candidate from commit `b74d6af2f4ac6a5ff63da4d4f31559f3cb74e9c8`; exact artifact and evidence hashes are in `src/website/foundation-pin.json`. Do not use a production secret or actual attendee/staff data.

```sh
python scripts/build.py
python dist/lfc-website-0.1.0-dev.11.pyz --foundation-candidate /path/to/candidate --config config/example.json doctor
python dist/lfc-website-0.1.0-dev.11.pyz --foundation-candidate /path/to/candidate --config config/example.json serve
python tests/smoke.py /path/to/candidate
```

Serve prints its assigned literal loopback address and port. For local HTTPS provide both `--cert /path/to/test-cert.pem --key /path/to/test-key.pem`. Do not expose the local listener or use it for real accounts. The public home and schedule plus separate denied staff/attendee shells are a responsive development preview; protected staff and attendee routes deny access until authoritative secure session integration exists. No third-party CMS, app framework, payment engine, attendee DB or staff DB. OS TLS and Python standard-library HTTP server are documented transitional runtime capabilities; production replacement/hardening requires owner-approved deployment requirements.

- [Build and scope](docs/BUILD_SCOPE_PLAN.md)
- [Transaction 001 evidence and boundaries](docs/transactions/001-WEBSITE_SCAFFOLD.md)
- [Transaction 002 presentation evidence](docs/transactions/002-UNIFIED_PRESENTATION.md)
- [Transaction 003 editorial evidence](docs/transactions/003-EDITORIAL.md)
- [Transaction 004 event information evidence](docs/transactions/004-EVENT_INFORMATION.md)
- [Transaction 005 Staff views evidence](docs/transactions/005-AUTHORITATIVE_STAFF_VIEWS.md)
- [Transaction 006.01 Registration presentation](docs/transactions/006.01-ATTENDEE_REGISTRATION.md)
- [Transaction 006.02 Returning attendee presentation](docs/transactions/006.02-RETURNING_ATTENDEE.md)
- [Transaction 006.03 Staff console presentation](docs/transactions/006.03-STAFF_CONSOLE.md)
- [Transaction 007 approved news and notices](docs/transactions/007-NOTICES.md)
- [Transaction 008 vendor and panel listings](docs/transactions/008-VENDORS_PANELS.md)
- [Transaction 009 search and metadata](docs/transactions/009-DISCOVERY.md)

Run `python tests/presentation.py /path/to/candidate` (Node 24 installed) for semantic structure, route denial, palette contrast, responsive CSS, exact verified Foundation JavaScript served and executed by a Node module harness. Real browser/mobile/keyboard and approved branding remain open. Create an isolated Website test content store using the CLI `--store-root /path/to/scratch migrate` with the test config; then serve with that root for published content routes. Run `python tests/editorial.py /path/to/candidate /path/to/pinned-staff-dev.12.pyz` for actual Staff-grant TLS, separate audience proof, scoped revision/preview/publish/unpublish and safe rendered public text. Staff roles are not persisted in Website. Protected browser editor session/forms and approved event publication integration remain later. Published `event-home` editorial revision enables the event information landing route; optional approved `venue-travel`, `faq`, `policies`, `support`, and `contact` pages appear only when published. No fabricated event details or messages sent. Actual scoped Staff event publication is required for event information; schedule uses verified Staff TLS, room/timezone filters and no stale fallback pretending availability. Test-only trusted in-memory staff session enables actual authorized operations dashboard over HTTPS; no live sign-in, no browser role assertion and no private caching. Run `python tests/staff_views.py /path/to/candidate /path/to/pinned-staff-dev.12.pyz`. Actual public catalog and test-only server-held attendee session enable event profile, ticket hold/cart, order, explicitly synthetic checkout, receipt history and signed test badge; strict origin/CSRF/form checks and separate cookie. Run `python tests/registration_views.py /path/to/candidate /path/to/pinned-staff-dev.5.pyz /path/to/pinned-reg-dev.15.pyz`. Returning account self-profile and consent discovery, scoped profile change, explicit consent/preferences and privacy-review request, pending order cancellation, multiple transient carts and existing order-line badge forms now integrate actual Reg 1.1 API. Actual Staff console TLS session context, directory/shifts/program/vendors/safety/finance/desk UI with explicit scoped forms and separate same-actor Reg proof now implemented. Browser-facing test session and CSRF, no real federation or production actions. Run python tests/console_views.py with exact Foundation, Staff dev.16 and Reg dev.13 candidate artifacts. Published event-scoped editorial news/announcements/emergency notice listing, draft and withdrawal denial, actual attendee optional-updates consent link (no message delivery). Actual approved dealer/artist and panel views use current owning Staff TLS projection; scoped staff console applicants can submit synthetic panel/booth applications, public intake and paid release remain policy-gated. Bounded public-only search, current published event metadata and same-origin canonical/sitemap/robots development preview. Private pages/results never indexed or cached, final domains and indexing require approved production setup. Next 010 safe media; remaining real issuer/hardware/content approval and deployment gates persist. All local development is subject to Thor's final product acceptance. GitHub Actions require separate owner approval; none used.
