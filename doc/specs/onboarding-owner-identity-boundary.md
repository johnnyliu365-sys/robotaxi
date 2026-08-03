# Onboarding Bot Owner Identity and Notification Chat Boundary

- **SPEC ID:** SPEC-RTX-ONBOARDING-AUTH-001
- **Status:** APPROVED — project-owner approval recorded 2026-08-03 Asia/Taipei
- **Owner:** Project owner
- **Prepared by:** wayfinder-spec
- **Date:** 2026-08-03 Asia/Taipei
- **Change record:** RCL-2026-08-03-012

## Problem

The onboarding bot's configuration and documentation use an owner chat-ID
term, while the documented authorization intent is a Telegram user's stable
numeric ID. Current source authorizes owner operations if either sender user ID
or message chat ID is configured. A group notification chat would therefore
authorize every group participant to manage client tokens.

## Proposed contract

1. Administrative authorization for text commands and callback actions is
   based only on a separately configured set of stable Telegram owner user IDs.
2. Outbound owner-notification chat routing is a separate setting and cannot
   authorize an incoming command or callback.
3. Bot startup fails closed with a sanitized, actionable configuration error
   if no owner user ID is configured.
4. Existing legitimate single-owner operation remains supported by configuring
   that owner's numeric user ID and, independently, its intended notification
   chat destination.
5. Migration documentation uses placeholders only and makes clear that an
   existing chat ID must not be assumed to be a user ID when it identifies a
   group.

## Scope

Included:

- onboarding bot configuration parsing and owner authorization helper;
- focused isolated tests for command and callback authorization;
- `.env.onboarding.local.example`; and
- directly related onboarding/deployment documentation.

Excluded:

- token format, database schema, payment verification, user onboarding flow,
  Android automation, watchdogs, Logic Engine, production configuration,
  deployment rollout, and external Telegram calls.

## Acceptance criteria

| ID | Requirement |
| --- | --- |
| BOT-AUTH-001 | A configured owner user ID can perform every existing owner command and authorized callback action. |
| BOT-AUTH-002 | An unconfigured user cannot perform an owner command or callback even when its chat ID is configured for notifications. |
| BOT-AUTH-003 | A group notification chat alone does not grant owner authority to its members. |
| BOT-AUTH-004 | Startup fails closed with a sanitized configuration error when owner user IDs are absent. |
| BOT-AUTH-005 | Notification routing continues to use its configured destination independently of authorization. |
| BOT-TEST-001 | Focused tests cover user-ID authorization, chat-only rejection, callback rejection, and missing-config startup validation without Telegram network calls. |

## Verification and handoff

Tests must use synthetic numeric IDs and mocked bot transport. The implementer
must provide a placeholder-only migration note and must not read, print, edit,
or rotate deployed environment files. Any real deployment migration is a
separately approved operator action.

## Approval record

Approved by the project owner on 2026-08-03 Asia/Taipei. This authorizes only
the stated ticket scope in the separate Implementation worktree; every listed
exclusion remains unapproved.
