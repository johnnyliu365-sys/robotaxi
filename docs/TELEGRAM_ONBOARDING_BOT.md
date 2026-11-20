# Telegram Onboarding Bot

## Purpose

`telegram_onboarding_bot.py` is separate from `Reciever.py`.

It handles tester onboarding:

```text
User applies
-> user enters payment account last 5 digits
-> owner reviews in Telegram
-> approved applications generate a random token
-> token is written into robotaxi_monitor.db client_tokens
-> user receives token and install guide
```

`Reciever.py` remains the APP data API and token verifier.

## Files

```text
telegram_onboarding_bot.py
.env.onboarding.local.example
docs/TELEGRAM_ONBOARDING_BOT.md
```

Create the real local config:

```bat
copy .env.onboarding.local.example .env.onboarding.local
```

Then fill:

```text
ONBOARDING_BOT_TOKEN
OWNER_TELEGRAM_USER_IDS
OWNER_TELEGRAM_CHAT_ID
APK_DOWNLOAD_URL
```

Do not share `.env.onboarding.local`.

`OWNER_TELEGRAM_USER_IDS` is the comma-separated list of stable numeric
Telegram user IDs allowed to run owner commands and approve or reject callback
buttons. `OWNER_TELEGRAM_CHAT_ID` is a separate outbound notification
destination. A group chat ID must never be copied into
`OWNER_TELEGRAM_USER_IDS`: being a member of the notification group does not
grant owner authority.

## Run

From the A-machine project folder:

```bat
python telegram_onboarding_bot.py
```

The bot uses the same DB:

```text
robotaxi_monitor.db
```

## User Commands

BotFather command menu can use:

```text
start - 開始使用
apply - 申請加入測試
status - 查詢申請狀態
guide - 使用教學
support - 聯絡管理員
cancel - 取消目前輸入
```

The bot also shows buttons:

```text
申請加入
查詢狀態
使用教學
聯絡管理員
```

## Owner Commands

Only Telegram users whose numeric ID is listed in `OWNER_TELEGRAM_USER_IDS` can
use these commands. Notification routing uses `OWNER_TELEGRAM_CHAT_ID` only and
cannot authorize an inbound command or callback.

```text
Approve 12345
/approve 12345
Delete RTABC1234
Delete(RTABC1234)
```

`Approve 12345` uses the five digits as a one-time approval key:

- If a pending application already has the same five digits, the bot approves that application, generates a token, writes it into `client_tokens`, sends the token and guide to the user, then removes the five-digit approval key.
- If no matching application exists yet, the bot saves the five digits in `bot_approved_last5`. The next applicant who enters the same five digits is approved automatically, then the key is removed.

`Delete TOKEN` revokes a token:

- `client_tokens.is_active = 0`
- `client_tokens.can_upload = 0`
- `client_devices.is_active = 0`
- Matching `bot_applications` rows are marked `revoked`.

When `Reciever.py` receives the first successful UID binding for a non-`TEST999` token, it sends the owner a Telegram message with the token, UID, IP, and binding time.

## Tables

The bot creates:

```text
bot_applications
bot_user_states
bot_state
bot_approved_last5
```

It also creates `client_tokens` if missing, using the same schema as `Reciever.py`.

Approved users are inserted into:

```text
client_tokens
```

with:

```text
role = driver
is_active = 1
can_upload = 1
can_debug = 0
```

## Payment Verification API Hook

The bot reserves:

```text
ONBOARDING_VERIFY_API_URL
ONBOARDING_VERIFY_API_TOKEN
ONBOARDING_VERIFY_STRICT
```

When configured, it POSTs:

```json
{
  "telegram_user_id": "...",
  "telegram_username": "...",
  "full_name": "...",
  "payment_last5": "12345"
}
```

Expected success:

```json
{"ok": true, "message": "matched"}
```

Expected failure:

```json
{"ok": false, "message": "not found"}
```

Default behavior is manual review. If `ONBOARDING_VERIFY_STRICT=1`, failed API verification blocks the application before owner review.
