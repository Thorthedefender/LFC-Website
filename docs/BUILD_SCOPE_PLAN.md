# LFC Rebirth — Build and Scope Plan
Status: Draft for owner approval | Baseline: 0.0.0 | Transaction 000
Date: 2026-12-21

## Charter and shared constraints
Clean-room implementation; historical artifacts are reference only. Louisiana Furry Convention, LLC is the proposed organization boundary; support multiple conventions and editions without hardcoded event IDs. Three independent repositories: Thorthedefender/LFC-Reg-System, LFC-Staff-System, LFC-Website. Future Android, iPhone/iPad, Windows EXE and distant-future Linux distribution are API clients; additional repositories TBD. No future client implementation in this scope.
Self-host on existing server initially, then distribute across physical hosts. Prefer direct TLS endpoints without reverse proxies or VPN dependency. With one public IPv4 use distinct HTTPS ports if reachable; standard 443 per service requires separate routable addresses or a routing intermediary. Confirm ISP, DNS, certificate issuance/renewal, IPv6 and venue network constraints before production. Never expose databases, queues or admin management ports. Separate private service networks, firewall allowlists, TLS, least privilege, encrypted backups and restore drills. Do not assume public IPv6 alone provides universal client reachability.
All repositories are public: no credentials, real attendee records, production configuration or private incident data in source, fixtures, logs or CI. Use synthetic fixtures and runtime secrets. External payment processor handles card data; no PAN/CVV storage. 
## Integration contract
Proposed ownership: Registration owns attendee identities, tickets, orders, payments and badge/check-in records; Staff owns staff identities/roles, events/editions, operational schedules and departments; Website owns editorial content and public presentation. Shared identity federation via standards-based OIDC/OAuth2 (issuer deployment and account-linking design TBD); distinct staff and attendee privileges, staff MFA, short-lived scoped tokens, service credentials and explicit event authorization. No direct cross-service database access. Stable opaque IDs, UTC timestamps, explicit currency/minor units, versioned OpenAPI contracts, pagination, structured errors, idempotency keys, signed replay-protected webhooks and contract tests. Each service publishes its own contract; consumers pin compatible versions. Public projections must exclude private fields. Use retries with bounded backoff, durable outbox/inbox where needed, reconciliation and documented degraded modes. No shared gateway required. Native clients use authorization code + PKCE and secure OS credential storage.
## Build governance
Transaction 000: approve architecture, ownership, threat model, stack and deployment choices across all three repositories. Proposed stack: PostgreSQL, containerized services, REST/JSON, OpenAPI, optional Redis only when justified; languages/frameworks TBD. Each subsequent transaction must deliver working code, migrations where needed, tests, docs and rollback notes; no placeholder features counted as complete. Use independent semantic versions, reviewed PRs, reproducible builds, dependency pinning, CI unit/integration/contract/security checks and release artifacts. No production deployment without owner approval. Cross-repo changes use linked PRs and backwards-compatible rollout order (provider before consumer); destructive migrations require backup and tested recovery.
## Shared release gates
Clean checkout builds; automated tests pass; authorization and cross-event isolation tested; secrets/dependency scanning; accessibility checks; load targets agreed and measured; backup/restore verified; TLS renewal tested; outage and recovery exercised; deployment and rollback documented. Record unresolved risks and evidence in each transaction. No live payments or real PII in development.

## Mission and scope
Public convention information and discovery platform for multiple conventions and annual editions. Own editorial content and presentation; consume approved Staff event/program projections and Registration ticket availability. Do not duplicate attendee accounts or payment processing.
## Build sequence
| Transaction | Deliverable and acceptance |
|---|---|
| 001 | Repository scaffold, container deployment, direct HTTPS configuration design, health/readiness and smoke tests. |
| 002 | Site routing, responsive design system, accessibility baseline, event branding and reusable layouts; keyboard/mobile tests. |
| 003 | Editorial content model, authenticated editor roles, drafts, preview, publish/unpublish, revisions and audit; unauthorized publish denied. |
| 004 | Organization and event landing pages, venue/hotel/travel information, FAQ, policies and contact pages; content validation. |
| 005 | Staff event/program API integration, approved schedule and room views, filtering and timezone handling; stale data behavior tested. |
| 006 | Registration public catalog/availability integration and secure registration handoff; no payment or attendee PII collected by Website. |
| 007 | News, announcements, emergency notices and subscription preferences where approved; publication and consent tests. |
| 008 | Dealer/artist/panel public listings and application links, approved public projections only. |
| 009 | Search, SEO metadata, sitemap, canonical URLs, performance and accessibility audits; no indexing of private routes. |
| 010 | Media upload pipeline with size/type checks, safe rendering, rights metadata and backups; malicious upload tests. |
| 011 | Cross-system integration, caching with explicit freshness, outage fallback, security hardening, load tests and deployment/rollback runbooks. |
## Data and API boundaries
Page, revision, media asset, navigation, theme, announcement and publication audit. Proposed endpoints /v1/content, /v1/public/pages, /v1/public/announcements; consume Staff public event/program and Registration public ticket APIs. Editorial content must not override authoritative ticket pricing or schedule data. Use safe links, allowlisted origins, content sanitization and CSP. Public site should remain useful during upstream outages, clearly marking stale data and disabling unavailable transactions.
## Exclusions and decisions
No WordPress dependency assumed, no direct checkout, no staff management database, no native app implementation. Decide domain names, branding, CMS approach, languages, analytics/privacy policy, accessibility target (proposed WCAG 2.2 AA), media storage and notification provider before implementation.
