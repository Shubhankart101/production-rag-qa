# Disaster Recovery and Backup Runbook

## Recovery Objectives and Replication

Tier-1 production databases maintain a Recovery Time Objective (RTO) of 2 hours and a Recovery Point Objective (RPO) of 15 minutes. Encrypted snapshots replicate continuously from us-east-1 to us-west-2.

| Tier | RTO Target | RPO Target | Failover Drill Cadence |
| --- | --- | --- | --- |
| Tier-1 Production DB | 2 hours | 15 minutes | Quarterly |
| Tier-2 Internal Tools | 8 hours | 1 hour | Semi-annual |
