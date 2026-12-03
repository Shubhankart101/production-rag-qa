# 2026 Auth Gateway Vulnerability Postmortem

## Root Cause Summary

An internal security audit identified a JWT kid header path traversal defect in auth-service prior to version v4.12.3. Forensics confirmed 0 customer tenants were exploited before the emergency patch shipped within 3 hours.

## Permanent Remediation

Added strict allowlist validation for JWKS key identifiers and deployed automated Semgrep SAST blocking rules in CI.
