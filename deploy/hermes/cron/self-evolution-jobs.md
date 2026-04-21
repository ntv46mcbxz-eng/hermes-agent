# Self-Evolution Cron Jobs

This MVP does not auto-create cron jobs yet, but it standardizes the first two jobs to add later.

## 1. Session Mining Job

Purpose:

- scan recent sessions
- build a short candidate digest first (instead of scanning all history blindly)
- identify repeated workflows
- draft candidate skills into `skills/experimental/`

Suggested cadence:

- once or twice daily

## 2. Weekly Skills Review Job

Purpose:

- summarize new experimental skills
- flag duplicates
- propose promotions or deprecations

Suggested cadence:

- weekly

## Guardrails

- generation jobs may not write outside `experimental/`
- review jobs may summarize but not auto-promote
- any promotion remains a human decision
- generation jobs should pin a stable provider/model so they do not drift with the main chat runtime
