# Diagrams

All diagrams are Mermaid and are embedded in the documents that explain them, so they render on GitHub and stay next to
the prose they describe.

| Diagram | Document |
| --- | --- |
| System context and layering | [ARCHITECTURE](ARCHITECTURE.md) §1 |
| Tenancy entity relationships | [ARCHITECTURE](ARCHITECTURE.md) §2 |
| VM creation sequence | [ARCHITECTURE](ARCHITECTURE.md) §3 |
| Deployment topology | [DEPLOYMENT](DEPLOYMENT.md) §2 |
| Job state machine | [PROVISIONING_WORKFLOW](PROVISIONING_WORKFLOW.md) §1 |
| Two runtimes, one queue | [PROVISIONING_WORKFLOW](PROVISIONING_WORKFLOW.md) §9 |
| Scheduler race resolution | [SCHEDULER_DESIGN](SCHEDULER_DESIGN.md) §4 |
| Worker crash and reclamation | [FAILURE_RECOVERY](FAILURE_RECOVERY.md) §6 |

If you need standalone image files, render with the Mermaid CLI:

```bash
npx @mermaid-js/mermaid-cli -i ../docs/ARCHITECTURE.md -o architecture.png
```

No rendered binaries are committed: a stale PNG next to changed prose is worse than no PNG.
