# Security Policy

## Supported Versions

Security fixes are provided for the latest release line on `main`.

## Reporting a Vulnerability

**Do not open public GitHub issues for suspected security vulnerabilities.**

Report vulnerabilities privately via:

- **GitHub Security Advisories (preferred):** <https://github.com/sorane-dev/moji/security/advisories/new>
- **Direct contact:** `security@sorane.dev`

Please include affected component (`moji-kage-engine`, `preview`, `site`), commit/version, reproduction steps, and expected security boundary (OIDC/Passkey auth, MCP schemas, CSP headers, or memory safety).

## Response & Disclosure Timeline

- Acknowledgement target: **3 business days**.
- Actively exploited vulnerabilities follow the Sorane EU CRA workflow (**24h** early warning / **72h** notification / **14d** final report) with CSAF 2.0 / OpenVEX publication.

## Supply Chain & Governance

- AI/ML usage inventory: [`docs/security/aibom.cdx.json`](docs/security/aibom.cdx.json)
- CI enforces SHA-pinned Actions, hash-pinned Python dependencies, `cargo-deny`, and `#![forbid(unsafe_code)]` for pure-Rust crates.
- Font releases use the shared SLSA Build L3 + PQC dual-key workflow.
