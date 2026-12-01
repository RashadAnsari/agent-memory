---
expect:
  query: string
---

[
  {
    "id": 14,
    "project_id": 1,
    "content": "Bun: never run bun test or bun <file> directly, because that uses the installed release and not your changes; use bun bd test <file>, which builds and runs the debug build.",
    "source": "agent",
    "source_ref": null,
    "created_at": "2026-10-02T09:14:00+00:00",
    "updated_at": "2026-10-02T09:14:00+00:00",
    "archived_at": null,
    "project_name": null,
    "project_root": null
  },
  {
    "id": 15,
    "project_id": 1,
    "content": "Bun tests must use port: 0 for servers (Bun.serve({ port: 0 })); never hardcode a port or pick a random port yourself.",
    "source": "agent",
    "source_ref": null,
    "created_at": "2026-10-02T09:14:00+00:00",
    "updated_at": "2026-10-02T09:14:00+00:00",
    "archived_at": null,
    "project_name": null,
    "project_root": null
  }
]
