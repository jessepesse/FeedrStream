# Security Policy

## Supported Versions

Currently, the following versions of FeedrStream are supported with security updates:

| Version | Supported          |
| ------- | ------------------ |
| v0.1.x  | :white_check_mark: |
| < v0.1  | :x:                |

## Reporting a Vulnerability

Security is a high priority for FeedrStream, especially since it acts as a proxy for media streams and handles incoming network requests.

If you discover a security vulnerability within FeedrStream, please **DO NOT** open a public issue. 

Instead, please report it privately:
1. Check if the project owner has enabled GitHub Private Vulnerability Reporting on the repository (Security -> Advisories -> Report a vulnerability).
2. If private reporting is not enabled, please reach out to the repository owner directly to disclose the issue privately.

We will try to acknowledge receipt of the vulnerability within 48 hours and work on patching it promptly. When the patch is ready, we will release an updated GHCR image and a GitHub security advisory.

### Scope
We are mostly concerned with:
- Remote Code Execution (RCE) via `yt-dlp` or `ffmpeg` commands.
- Directory Traversal or Server-Side Request Forgery (SSRF) in the `/api/proxy` pathways.
- SQL Injection in the SQLite database layer.

Since FeedrStream is designed as a *single-user, self-hosted* application placed behind a reverse proxy, issues regarding missing session authentication in the frontend/backend are considered standard behavior and are not classified as security vulnerabilities.
