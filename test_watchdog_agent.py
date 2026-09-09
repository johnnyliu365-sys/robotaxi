"""TDD contract tests for the B-machine local-network-only watchdog."""

from __future__ import annotations

import importlib
import os
from pathlib import Path
import sys
import types
import unittest
from dataclasses import FrozenInstanceError
from typing import Callable
from unittest.mock import patch


def _import_without_environment_side_effects() -> types.ModuleType:
    """Imports the module while preventing legacy dotenv loading during red TDD."""
    fake_dotenv = types.ModuleType("dotenv")
    fake_dotenv.load_dotenv = lambda *unused_args, **unused_kwargs: False
    previous_dotenv = sys.modules.get("dotenv")
    sys.modules.pop("watchdog_agent", None)
    with patch.dict(os.environ, {}, clear=True):
        sys.modules["dotenv"] = fake_dotenv
        module = importlib.import_module("watchdog_agent")
    if previous_dotenv is None:
        sys.modules.pop("dotenv", None)
    else:
        sys.modules["dotenv"] = previous_dotenv
    return module


watchdog_agent = _import_without_environment_side_effects()


class RecordedNotifier:
    def __init__(self) -> None:
        self.alerts: list[watchdog_agent.NetworkAlert] = []

    def __call__(self, alert: watchdog_agent.NetworkAlert) -> None:
        self.alerts.append(alert)


class FailingNotifier:
    def __call__(self, alert: watchdog_agent.NetworkAlert) -> None:
        raise RuntimeError("simulated notifier failure")


class NetworkWatchdogContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.config = watchdog_agent.NetworkWatchdogConfig(
            check_interval_seconds=5,
            recovery_cooldown_seconds=10,
            failures_before_recovery=2,
            test_urls=("https://probe.example",),
            adapter_name=None,
            wifi_profile_name=None,
            allow_adapter_reset=False,
            restart_services=(),
        )

    def run_cycle(
        self,
        state: watchdog_agent.NetworkWatchdogState,
        probe: Callable[[], bool],
        recovery: Callable[[], bool],
        notifier: Callable[[watchdog_agent.NetworkAlert], None],
        now: float,
    ) -> watchdog_agent.NetworkWatchdogState:
        return watchdog_agent.run_network_watchdog_cycle(
            config=self.config,
            state=state,
            probe=probe,
            recovery=recovery,
            notifier=notifier,
            clock=lambda: now,
        )

    def test_public_types_normalize_and_reject_malformed_boundaries(self) -> None:
        state = watchdog_agent.NetworkWatchdogState(
            health=watchdog_agent.NetworkHealth.ONLINE,
            failure_count=0,
            last_recovery_attempt_at=None,
            last_issue=watchdog_agent.NetworkCycleIssue.NONE,
        )
        alert = watchdog_agent.NetworkAlert(
            kind=watchdog_agent.NetworkAlertKind.OUTAGE_DETECTED,
            failure_count=1,
        )

        self.assertEqual(state.health, watchdog_agent.NetworkHealth.ONLINE)
        self.assertEqual(alert.failure_count, 1)
        with self.assertRaises(FrozenInstanceError):
            state.failure_count = 1
        self.assertEqual(
            watchdog_agent.NetworkHealth("online"),
            watchdog_agent.NetworkHealth.ONLINE,
        )
        with self.assertRaises(ValueError):
            watchdog_agent.NetworkHealth("unknown")
        with self.assertRaises((TypeError, ValueError)):
            watchdog_agent.NetworkWatchdogConfig(
                check_interval_seconds=0,
                recovery_cooldown_seconds=10,
                failures_before_recovery=1,
                test_urls=("https://probe.example",),
                adapter_name=None,
                wifi_profile_name=None,
                allow_adapter_reset=False,
                restart_services=(),
            )
        with self.assertRaises((TypeError, ValueError)):
            watchdog_agent.NetworkWatchdogConfig(
                check_interval_seconds=5,
                recovery_cooldown_seconds=10,
                failures_before_recovery=1,
                test_urls=(),
                adapter_name=None,
                wifi_profile_name=None,
                allow_adapter_reset=False,
                restart_services=(),
            )
        with self.assertRaises((TypeError, ValueError)):
            watchdog_agent.NetworkWatchdogState(
                health=watchdog_agent.NetworkHealth.ONLINE,
                failure_count=None,
                last_recovery_attempt_at=None,
                last_issue=watchdog_agent.NetworkCycleIssue.NONE,
            )
        with self.assertRaises((TypeError, ValueError)):
            watchdog_agent.NetworkWatchdogState(
                health=watchdog_agent.NetworkHealth.ONLINE,
                failure_count=0,
                last_recovery_attempt_at="",
                last_issue=watchdog_agent.NetworkCycleIssue.NONE,
            )
        with self.assertRaises((TypeError, ValueError)):
            watchdog_agent.NetworkAlert(
                kind=watchdog_agent.NetworkAlertKind.OUTAGE_DETECTED,
                failure_count=-1,
            )
        with self.assertRaises((TypeError, ValueError)):
            watchdog_agent.NetworkWatchdogConfig.from_environment(
                {"NETWORK_RESTART_SERVICES": "dns; Restart-Computer"}
            )

    def test_environment_normalization_defaults_and_rejects_invalid_url_boundaries(self) -> None:
        defaults = watchdog_agent.NetworkWatchdogConfig.from_environment({})
        normalized = watchdog_agent.NetworkWatchdogConfig.from_environment(
            {
                "NET_CHECK_INTERVAL": "  ",
                "NET_RECOVERY_COOLDOWN": None,
                "NET_FAILURES_BEFORE_RECOVERY": "2",
                "NETWORK_TEST_URLS": "https://one.example, https://two.example ",
                "NETWORK_ADAPTER_NAME": "  Ethernet  ",
                "WIFI_PROFILE_NAME": "  ",
                "ALLOW_NETWORK_ADAPTER_RESET": "true",
                "NETWORK_RESTART_SERVICES": " dns, , wlan ",
            }
        )

        self.assertGreater(defaults.check_interval_seconds, 0)
        self.assertEqual(normalized.check_interval_seconds, defaults.check_interval_seconds)
        self.assertEqual(normalized.recovery_cooldown_seconds, defaults.recovery_cooldown_seconds)
        self.assertEqual(normalized.test_urls, ("https://one.example", "https://two.example"))
        self.assertEqual(normalized.adapter_name, "Ethernet")
        self.assertIsNone(normalized.wifi_profile_name)
        self.assertTrue(normalized.allow_adapter_reset)
        self.assertEqual(normalized.restart_services, ("dns", "wlan"))

        for invalid_environment in (
            None,
            {"NETWORK_TEST_URLS": None},
            {"NETWORK_TEST_URLS": ""},
            {"NETWORK_TEST_URLS": "   "},
            {"NETWORK_TEST_URLS": []},
        ):
            with self.subTest(invalid_environment=invalid_environment):
                with self.assertRaises((TypeError, ValueError)):
                    watchdog_agent.NetworkWatchdogConfig.from_environment(invalid_environment)

    def test_online_probe_resets_outage_and_only_notifies_genuine_restoration(self) -> None:
        notifier = RecordedNotifier()
        prior_outage = watchdog_agent.NetworkWatchdogState(
            health=watchdog_agent.NetworkHealth.OFFLINE,
            failure_count=2,
            last_recovery_attempt_at=5.0,
            last_issue=watchdog_agent.NetworkCycleIssue.NONE,
        )
        recovery_calls = 0

        def recovery_must_not_run() -> bool:
            nonlocal recovery_calls
            recovery_calls += 1
            return True

        restored = self.run_cycle(
            state=prior_outage,
            probe=lambda: True,
            recovery=recovery_must_not_run,
            notifier=notifier,
            now=20.0,
        )
        stable = self.run_cycle(
            state=restored,
            probe=lambda: True,
            recovery=recovery_must_not_run,
            notifier=notifier,
            now=21.0,
        )

        self.assertEqual(recovery_calls, 0)
        self.assertEqual(restored.health, watchdog_agent.NetworkHealth.ONLINE)
        self.assertEqual(restored.failure_count, 0)
        self.assertEqual(stable.failure_count, 0)
        self.assertEqual(
            [alert.kind for alert in notifier.alerts],
            [watchdog_agent.NetworkAlertKind.NETWORK_RESTORED],
        )

    def test_threshold_recovery_runs_once_and_respects_cooldown(self) -> None:
        notifier = RecordedNotifier()
        recovery_calls = 0

        def successful_recovery() -> bool:
            nonlocal recovery_calls
            recovery_calls += 1
            return True

        initial = watchdog_agent.NetworkWatchdogState()
        below_threshold = self.run_cycle(
            initial, lambda: False, successful_recovery, notifier, now=1.0
        )
        recovered = self.run_cycle(
            below_threshold, lambda: False, successful_recovery, notifier, now=2.0
        )
        first_failure_after_recovery = self.run_cycle(
            recovered, lambda: False, successful_recovery, notifier, now=3.0
        )
        cooling_down = self.run_cycle(
            first_failure_after_recovery,
            lambda: False,
            successful_recovery,
            notifier,
            now=4.0,
        )
        retry_after_cooldown = self.run_cycle(
            cooling_down,
            lambda: False,
            successful_recovery,
            notifier,
            now=12.0,
        )

        self.assertEqual(below_threshold.failure_count, 1)
        self.assertEqual(recovery_calls, 2)
        self.assertEqual(recovered.health, watchdog_agent.NetworkHealth.ONLINE)
        self.assertEqual(cooling_down.health, watchdog_agent.NetworkHealth.OFFLINE)
        self.assertEqual(cooling_down.failure_count, 2)
        self.assertEqual(retry_after_cooldown.health, watchdog_agent.NetworkHealth.ONLINE)
        self.assertEqual(
            [alert.kind for alert in notifier.alerts].count(
                watchdog_agent.NetworkAlertKind.RECOVERY_STARTED
            ),
            2,
        )

    def test_recovery_failure_is_reported_and_a_following_cycle_remains_runnable(self) -> None:
        config = watchdog_agent.NetworkWatchdogConfig(
            check_interval_seconds=5,
            recovery_cooldown_seconds=1,
            failures_before_recovery=1,
            test_urls=("https://probe.example",),
            adapter_name=None,
            wifi_profile_name=None,
            allow_adapter_reset=False,
            restart_services=(),
        )
        notifier = RecordedNotifier()
        state = watchdog_agent.NetworkWatchdogState()
        failed = watchdog_agent.run_network_watchdog_cycle(
            config, state, lambda: False, lambda: False, notifier, lambda: 5.0
        )
        recovered = watchdog_agent.run_network_watchdog_cycle(
            config, failed, lambda: True, lambda: True, notifier, lambda: 6.0
        )

        self.assertEqual(failed.health, watchdog_agent.NetworkHealth.OFFLINE)
        self.assertEqual(failed.failure_count, 1)
        self.assertEqual(failed.last_issue, watchdog_agent.NetworkCycleIssue.RECOVERY_FAILED)
        self.assertEqual(recovered.health, watchdog_agent.NetworkHealth.ONLINE)
        self.assertEqual(recovered.failure_count, 0)
        self.assertIn(
            watchdog_agent.NetworkAlertKind.RECOVERY_FAILED,
            [alert.kind for alert in notifier.alerts],
        )

    def test_injected_failures_do_not_escape_or_claim_success(self) -> None:
        initial = watchdog_agent.NetworkWatchdogState()
        notifier = RecordedNotifier()

        def raise_probe() -> bool:
            raise RuntimeError("simulated probe failure")

        probe_failed = self.run_cycle(
            initial, raise_probe, lambda: True, notifier, now=1.0
        )
        self.assertEqual(probe_failed.health, watchdog_agent.NetworkHealth.OFFLINE)
        self.assertEqual(probe_failed.last_issue, watchdog_agent.NetworkCycleIssue.PROBE_FAILED)
        self.assertNotIn(
            watchdog_agent.NetworkAlertKind.RECOVERY_SUCCEEDED,
            [alert.kind for alert in notifier.alerts],
        )

        recovery_config = watchdog_agent.NetworkWatchdogConfig(
            check_interval_seconds=5,
            recovery_cooldown_seconds=1,
            failures_before_recovery=1,
            test_urls=("https://probe.example",),
            adapter_name=None,
            wifi_profile_name=None,
            allow_adapter_reset=False,
            restart_services=(),
        )

        def raise_recovery() -> bool:
            raise RuntimeError("simulated recovery failure")

        recovery_failed = watchdog_agent.run_network_watchdog_cycle(
            recovery_config,
            initial,
            lambda: False,
            raise_recovery,
            RecordedNotifier(),
            lambda: 2.0,
        )
        self.assertEqual(recovery_failed.health, watchdog_agent.NetworkHealth.OFFLINE)
        self.assertEqual(
            recovery_failed.last_issue,
            watchdog_agent.NetworkCycleIssue.RECOVERY_FAILED,
        )

        notifier_failed = self.run_cycle(
            watchdog_agent.NetworkWatchdogState(
                health=watchdog_agent.NetworkHealth.OFFLINE,
                failure_count=1,
                last_recovery_attempt_at=None,
                last_issue=watchdog_agent.NetworkCycleIssue.NONE,
            ),
            lambda: True,
            lambda: True,
            FailingNotifier(),
            now=3.0,
        )
        self.assertEqual(notifier_failed.health, watchdog_agent.NetworkHealth.ONLINE)
        self.assertEqual(
            notifier_failed.last_issue,
            watchdog_agent.NetworkCycleIssue.NOTIFIER_FAILED,
        )

        clock_failed = watchdog_agent.run_network_watchdog_cycle(
            self.config,
            initial,
            lambda: self.fail("probe must not run without a usable clock"),
            lambda: self.fail("recovery must not run without a usable clock"),
            RecordedNotifier(),
            lambda: (_ for _ in ()).throw(RuntimeError("simulated clock failure")),
        )
        self.assertEqual(clock_failed.last_issue, watchdog_agent.NetworkCycleIssue.CLOCK_FAILED)

    def test_local_cycle_has_no_inbound_or_lifecycle_bypass_surface(self) -> None:
        source = Path(watchdog_agent.__file__).read_text(encoding="utf-8")
        for forbidden_symbol in (
            "logic_engine.py",
            "start_logic_engine",
            "get_tg_updates",
            "SlaveHeartbeatHandler",
            "start_slave_heartbeat_server",
            "report_queue",
            "BaseHTTPRequestHandler",
            "HTTPServer",
            "getattr(",
            "setattr(",
            "__new__(",
            "subprocess.Popen",
            ".poll(",
            ".terminate(",
        ):
            with self.subTest(forbidden_symbol=forbidden_symbol):
                self.assertNotIn(forbidden_symbol, source)

        cycle_source = Path(watchdog_agent.__file__).read_text(encoding="utf-8")
        self.assertIn("def run_network_watchdog_cycle", cycle_source)
        self.assertNotIn("requests.", cycle_source.split("def run_network_watchdog_cycle", 1)[1].split("def ", 1)[0])
        self.assertNotIn("subprocess.", cycle_source.split("def run_network_watchdog_cycle", 1)[1].split("def ", 1)[0])


class NetworkWatchdogSmokeTest(unittest.TestCase):
    """A fake-only observable smoke sequence: online, recovery, then failure."""

    def test_fake_only_network_outcomes(self) -> None:
        config = watchdog_agent.NetworkWatchdogConfig(
            check_interval_seconds=1,
            recovery_cooldown_seconds=1,
            failures_before_recovery=1,
            test_urls=("https://probe.example",),
            adapter_name=None,
            wifi_profile_name=None,
            allow_adapter_reset=False,
            restart_services=(),
        )
        notifier = RecordedNotifier()
        online = watchdog_agent.run_network_watchdog_cycle(
            config,
            watchdog_agent.NetworkWatchdogState(),
            lambda: True,
            lambda: self.fail("online probe must not recover"),
            notifier,
            lambda: 1.0,
        )
        recovered = watchdog_agent.run_network_watchdog_cycle(
            config, online, lambda: False, lambda: True, notifier, lambda: 2.0
        )
        recovery_failed = watchdog_agent.run_network_watchdog_cycle(
            config, recovered, lambda: False, lambda: False, notifier, lambda: 3.0
        )

        self.assertEqual(online.health, watchdog_agent.NetworkHealth.ONLINE)
        self.assertEqual(recovered.health, watchdog_agent.NetworkHealth.ONLINE)
        self.assertEqual(recovery_failed.health, watchdog_agent.NetworkHealth.OFFLINE)
        self.assertIn(
            watchdog_agent.NetworkAlertKind.RECOVERY_FAILED,
            [alert.kind for alert in notifier.alerts],
        )


if __name__ == "__main__":
    unittest.main()
