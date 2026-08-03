# 01 — Separate Owner User ID from Notification Chat

- **Ticket ID:** RTX-ONBOARDING-AUTH-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-03 Asia/Taipei
- **Specification:** SPEC-RTX-ONBOARDING-AUTH-001
- **Change record:** RCL-2026-08-03-012
- **Current owner:** wayfinder-spec
- **Implementation owner:** To be assigned only after approval and master
  integration

## Objective

Ensure only explicit Telegram owner user identities can manage onboarding and
client-token operations; notification chat routing remains notification-only.

## Implementation scope after approval

- Introduce explicit owner-user-ID configuration distinct from notification
  chat configuration.
- Make both text owner commands and callbacks authorize only the user identity.
- Fail closed with a sanitized startup/configuration error if owner identities
  are absent.
- Add focused synthetic-ID tests and update the configuration example/runbook.

## Explicitly prohibited

- Do not alter client token format, database schema, payment verification, or
  general user onboarding behavior.
- Do not alter Android automation, watchdogs, Logic Engine behavior, correct
  13-dimensional tensors, `.npy` output, or the `v12` artifact name.
- Do not read, edit, print, rotate, or deploy real bot secrets, chat IDs, user
  IDs, or token records.
- Do not call Telegram or change master as part of this ticket.

## TDD verification matrix

| Test ID | Red behavior to demonstrate | Green behavior |
| --- | --- | --- |
| BOT-AUTH-001 | A configured owner user is rejected. | Its command/callback is authorized. |
| BOT-AUTH-002 | A configured notification chat authorizes an unconfigured sender. | The sender is rejected. |
| BOT-AUTH-003 | A group chat grants all participants owner authority. | Only a configured owner user is authorized. |
| BOT-AUTH-004 | Missing owner-user configuration permits privileged startup. | Startup validation fails closed without sensitive output. |
| BOT-AUTH-005 | Separating auth breaks notification routing. | Synthetic notification routing remains independent. |

## Completion evidence

Before handoff, the implementer must provide:

1. focused test command and passing output with mocked transport;
2. applicable regression results and any environment blocker;
3. a CodeReview.md-compliant review conclusion;
4. placeholder-only migration instructions; and
5. confirmation that no real Telegram account, identifier, token, or database
   record was used.

## Handoff gate

Project-owner approval is recorded on 2026-08-03 and this ticket is now on
master. Implementation may begin only in the separate Implementation worktree,
within this ticket's stated scope and exclusions.
