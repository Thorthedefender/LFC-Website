# Unified local development and release gates

## Reproduce local evidence
Use isolated Python dependencies from the Foundation and Website media locks, OpenSSL, and independently built development artifacts matching repository pins. No live data, passwords, card data or production access. The current developer stack expects Staff 0.1.0-dev.18 (9be718f7d50cde3bd4dfd7c341c6ac1039506dc8), Reg 0.1.0-dev.16 (e70e25ca07b584e16a0fa6ceb6a7906aca4ada43) and Foundation 0.1.0-dev.18 (b74d6af2f4ac6a5ff63da4d4f31559f3cb74e9c8).

```sh
python scripts/demo.py --candidate /path/to/foundation-candidate --staff /path/to/lfc-staff-system-0.1.0-dev.18.pyz --reg /path/to/lfc-reg-system-0.1.0-dev.16.pyz
python scripts/demo.py --candidate /path/to/foundation-candidate --staff /path/to/lfc-staff-system-0.1.0-dev.18.pyz --reg /path/to/lfc-reg-system-0.1.0-dev.16.pyz --serve
```

First command validates actual TLS services, public data, role separation and synthetic checkout; second prints local URLs and single-use codes in your terminal, with a generated public fixture certificate. Use a dedicated test browser profile with precise test certificate trust; never disable TLS globally. The same fixture provides public native feed configuration for Android and Windows test configuration plus separate private synthetic proof files (never real account credentials). Windows test mode requires strict OS trust of the fixture certificate in an isolated developer environment. The explicit native developer config is local-only; do not copy proof files into source or share them. Codes are not production login. Do not expose ports outside loopback. Use fresh launch to reset test state. No external email/notification and no real charge. An actual Windows or Android device test must remain isolated; review device/SDK acceptance separately.

## Production acceptance checklist (not authorized by this development build)
- Thor approves feature scope, role/audience policies, branding, privacy notice, retention and legal execution, payment rail/settlement, vendor refund policy.
- Provision real verified issuer and scoped client audience; MFA/revocation, rotated service credentials, OS secure stores; approved domain/certificates and network topology. No test issuer, fixture routes, demo CA, synthetic rail or build/test credentials in production.
- Review production HTTP concurrency, request body/timeouts, origin policy and certificate monitoring; use reviewed operational hosting configuration, backups/encryption, restore drills and monitoring. Bounded local reads are not capacity guarantees.
- Regression across independently reviewed versioned artifacts, actual Windows and Android target devices, browser accessibility/assistive technology, physical badge printers/scanners and offline drills. Dependency/license inventory and signed release/rollback test.
- Maintain separate durable backups for Staff, Registration and Website stores, verify schema and recovery in isolation before a change. Confirm product acceptance and deployment authorization separately. Record exact release digests and operational rollback plan; don't downgrade databases by copying older application binaries over migrated data.
- GitHub Actions require Thor's approval; local verification is the normal development path.
