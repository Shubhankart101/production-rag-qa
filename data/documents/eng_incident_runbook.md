# Production Incident Response Runbook

## Severity Classification and Response SLAs

On-call engineers classify production incidents into SEV-1, SEV-2, or SEV-3 upon PagerDuty alert acknowledgement. Statuspage must be updated every 30 minutes during active SEV-1 outages.

| Severity | Impact Definition | Initial Response SLA | Postmortem SLA |
| --- | --- | --- | --- |
| SEV-1 | Total outage or critical data loss | 15 minutes | 48 hours |
| SEV-2 | Major feature degraded for >10% users | 30 minutes | 5 business days |
| SEV-3 | Minor bug with available workaround | 4 business hours | Optional |

## Escalation and Blameless Postmortems

If a SEV-1 incident is unresolved after 45 minutes, the Incident Commander must page the VP of Engineering. Blameless postmortems are mandatory within 48 hours of SEV-1 resolution.
