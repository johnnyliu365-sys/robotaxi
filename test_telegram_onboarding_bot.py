import unittest
from unittest.mock import patch

import telegram_onboarding_bot as bot


class OnboardingAuthorizationTests(unittest.TestCase):
    def setUp(self):
        self.original_user_ids = set(bot.OWNER_USER_IDS)
        self.original_notification_chat_ids = set(bot.OWNER_NOTIFICATION_CHAT_IDS)
        bot.OWNER_USER_IDS = {"1001"}
        bot.OWNER_NOTIFICATION_CHAT_IDS = {"-2001"}

    def tearDown(self):
        bot.OWNER_USER_IDS = self.original_user_ids
        bot.OWNER_NOTIFICATION_CHAT_IDS = self.original_notification_chat_ids

    def test_configured_owner_user_can_run_owner_command(self):
        with patch.object(bot, "issue_test_token", return_value=("RTTEST", "2099-01-01")) as issue_token, \
                patch.object(bot, "send_message") as send_message:
            handled = bot.handle_owner_command({"id": 1001}, -2001, "/testtoken")

        self.assertTrue(handled)
        issue_token.assert_called_once_with(-2001, "")
        send_message.assert_called_once()

    def test_notification_chat_does_not_authorize_unconfigured_sender(self):
        with patch.object(bot, "issue_test_token") as issue_token, patch.object(bot, "send_message") as send_message:
            handled = bot.handle_owner_command({"id": 9999}, -2001, "/testtoken")

        self.assertFalse(handled)
        issue_token.assert_not_called()
        send_message.assert_not_called()

    def test_group_notification_chat_does_not_authorize_member(self):
        with patch.object(bot, "issue_test_token") as issue_token:
            handled = bot.handle_owner_command({"id": 9999}, -2001, "/testtoken")

        self.assertFalse(handled)
        issue_token.assert_not_called()

    def test_configured_owner_user_can_use_callback_from_notification_chat(self):
        callback = {
            "id": "callback-1",
            "from": {"id": 1001},
            "message": {"chat": {"id": -2001}, "message_id": 7},
            "data": "reject:42",
        }
        with patch.object(bot, "reject_application", return_value=({"telegram_chat_id": "3001"}, "rejected")) as reject, \
                patch.object(bot, "answer_callback") as answer, \
                patch.object(bot, "edit_message") as edit, \
                patch.object(bot, "send_message") as send:
            bot.handle_callback(callback)

        reject.assert_called_once_with(42, -2001)
        answer.assert_called_once()
        edit.assert_called_once()
        send.assert_called_once_with("3001", unittest.mock.ANY)

    def test_notification_chat_does_not_authorize_callback_sender(self):
        callback = {
            "id": "callback-2",
            "from": {"id": 9999},
            "message": {"chat": {"id": -2001}, "message_id": 7},
            "data": "reject:42",
        }
        with patch.object(bot, "reject_application") as reject, patch.object(bot, "answer_callback") as answer:
            bot.handle_callback(callback)

        reject.assert_not_called()
        answer.assert_called_once()

    def test_malformed_callback_does_not_grant_owner_access(self):
        with patch.object(bot, "answer_callback") as answer:
            bot.handle_callback({})

        answer.assert_not_called()

    def test_notification_routing_is_independent_of_authorization(self):
        bot.OWNER_USER_IDS = set()
        with patch.object(bot, "send_message") as send:
            bot.notify_owner_text("synthetic notification")

        send.assert_called_once_with("-2001", "synthetic notification")


class OnboardingConfigurationTests(unittest.TestCase):
    def test_user_id_parser_rejects_missing_and_non_numeric_values(self):
        for raw_value in (None, "", "   ", "owner-placeholder", "1001, ,owner-placeholder"):
            parsed = bot.parse_telegram_user_ids(raw_value)
            if raw_value == "1001, ,owner-placeholder":
                self.assertEqual(parsed, {"1001"})
            else:
                self.assertEqual(parsed, set())

    def test_startup_fails_closed_without_owner_user_ids(self):
        with self.assertRaises(SystemExit) as raised:
            bot.validate_startup_configuration("synthetic-bot-token", set())

        self.assertEqual(str(raised.exception), "Missing OWNER_TELEGRAM_USER_IDS.")
        self.assertNotIn("synthetic-bot-token", str(raised.exception))

    def test_malformed_message_does_not_reach_owner_dispatch(self):
        with patch.object(bot, "handle_owner_command") as owner_command, patch.object(bot, "send_message") as send:
            bot.handle_user_message({"chat": {"id": -2001}, "from": {}, "text": "/testtoken"})
            bot.handle_user_message({"chat": {}, "from": {"id": 1001}, "text": "/testtoken"})

        owner_command.assert_not_called()
        send.assert_not_called()

    def test_poll_continues_after_malformed_handler_exception(self):
        with patch.object(bot, "get_bot_offset", return_value=None), \
                patch.object(bot, "tg_api", return_value={"result": [{"update_id": 17, "callback_query": {}}]}), \
                patch.object(bot, "handle_callback", side_effect=RuntimeError("synthetic transport failure")), \
                patch.object(bot, "save_bot_offset") as save_offset:
            bot.poll_updates()

        save_offset.assert_called_once_with(17)


if __name__ == "__main__":
    unittest.main()
