# Self-Evolving Skills Layout

The persistent skills root is designed around four lanes:

- `core/`: manually curated skills; never auto-edited
- `experimental/`: auto-generated candidate skills awaiting review
- `learned/`: reviewed skills approved for regular use
- `deprecated/`: retired skills kept for audit and rollback

Policy and templates live alongside those lanes:

- `policies/SKILL_GOVERNANCE.md`
- `policies/SKILL_REVIEW_CHECKLIST.md`
- `templates/learned-skill-template.md`

## Promotion Rules

1. Hermes may draft new skills into `experimental/`.
2. A human reviewer checks safety, usefulness, and duplication.
3. Approved skills move into `learned/`.
4. Curated or foundational skills belong in `core/`.
5. Retired skills move into `deprecated/` instead of being deleted immediately.
