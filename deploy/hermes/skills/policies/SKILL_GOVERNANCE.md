# Skill Governance

This file defines the guardrails for self-evolving skills in the Docker deployment.

## Allowed Automatic Actions

- Draft a new candidate skill into `experimental/`
- Revise an existing experimental skill
- Attach metadata linking the skill to source sessions or tasks
- Mark experimental skills as duplicates for human review

## Forbidden Automatic Actions

- Editing `core/` skills
- Promoting skills directly into `learned/`
- Changing approval or allowlist policy
- Changing credentials, `.env`, or deployment settings
- Granting broader filesystem, network, or shell permissions

## Review Requirements

Every candidate skill should include:

- purpose
- trigger conditions
- non-trigger conditions
- required tools
- ordered workflow
- safety notes
- source sessions or evidence
- generation timestamp
- review status

## Promotion Policy

A skill may move from `experimental/` to `learned/` only after a human confirms:

- it solves a repeated or important workflow
- it does not duplicate an existing learned/core skill
- its instructions are clear enough to execute safely
- it does not weaken any security boundary

## Deprecation Policy

Move a skill to `deprecated/` when:

- it is superseded by a better skill
- it repeatedly fails review
- it becomes unsafe or outdated
- its trigger conditions are too broad or noisy
