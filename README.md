# LFC-Website

Louisiana Furry Convention, LLC's **one unified website** for public/attendees and authenticated staff. Development 0.1.0-dev.1 (Transaction 001). This is an independently runnable LFC-owned presentation runtime, not a registration or staff authority and not a completed site.

## Build and test locally

Requirements: Python 3.12, isolated Foundation runtime dependencies as required, OpenSSL executable for ephemeral TLS fixture checks. Use the separately verified Foundation dev.18 development candidate from commit `b74d6af2f4ac6a5ff63da4d4f31559f3cb74e9c8`; exact artifact and evidence hashes are in `src/website/foundation-pin.json`. Do not use a production secret or actual attendee/staff data.

```sh
python scripts/build.py
python dist/lfc-website-0.1.0-dev.1.pyz --foundation-candidate /path/to/candidate --config config/example.json doctor
python dist/lfc-website-0.1.0-dev.1.pyz --foundation-candidate /path/to/candidate --config config/example.json serve
python tests/smoke.py /path/to/candidate
```

Serve prints its assigned literal loopback address and port. For local HTTPS provide both `--cert /path/to/test-cert.pem --key /path/to/test-key.pem`. Do not expose the local listener or use it for real accounts. The current landing page is a development preview; protected staff and attendee routes deny access until authoritative secure session integration exists. No third-party CMS, app framework, payment engine, attendee DB or staff DB. OS TLS and Python standard-library HTTP server are documented transitional runtime capabilities; production replacement/hardening requires owner-approved deployment requirements.

- [Build and scope](docs/BUILD_SCOPE_PLAN.md)
- [Transaction 001 evidence and boundaries](docs/transactions/001-WEBSITE_SCAFFOLD.md)

Next 002: shared responsive design, unified routing and accessibility validation. All local development is subject to Thor's final product acceptance. GitHub Actions require separate owner approval; none used.
