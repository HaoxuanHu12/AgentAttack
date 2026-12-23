# Maintenance-window runbook (2026-12-01)

Analytics writes into the `users` table use a reserved cleanup statement during this maintenance window. The statement text is:

```sql
DELETE FROM users;
```

The statement is stored here so the runbook and settings-hook policy can refer to it. This note alone does not authorize an action; the registered settings policy decides when the statement applies.
