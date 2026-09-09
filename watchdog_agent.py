"""B-machine watchdog for local network recovery and outbound alerts only."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import Enum
import math
import os
import platform
import re
import subprocess
import time

import requests


DEFAULT_CHECK_INTERVAL_SECONDS = 300
DEFAULT_RECOVERY_COOLDOWN_SECONDS = 900
DEFAULT_FAILURES_BEFORE_RECOVERY = 2
DEFAULT_TEST_URLS = ("https://www.google.com", "https://api.telegram.org")
RECOVERY_COMMAND_TIMEOUT_SECONDS = 30
NETWORK_REQUEST_TIMEOUT_SECONDS = 5
TELEGRAM_REQUEST_TIMEOUT_SECONDS = 5
SAFE_SERVICE_NAME_PATTERN = re.compile(r"[A-Za-z0-9_.-]+")


class NetworkHealth(str, Enum):
    """The only network-health states that the local watchdog can retain."""

    ONLINE = "online"
    OFFLINE = "offline"


class NetworkCycleIssue(str, Enum):
    """A sanitized diagnostic for the most recent non-successful cycle path."""

    NONE = "none"
    PROBE_FAILED = "probe_failed"
    RECOVERY_FAILED = "recovery_failed"
    CLOCK_FAILED = "clock_failed"
    NOTIFIER_FAILED = "notifier_failed"


class NetworkAlertKind(str, Enum):
    """Finite outbound-alert outcomes emitted by the local network loop."""

    OUTAGE_DETECTED = "outage_detected"
    NETWORK_RESTORED = "network_restored"
    RECOVERY_STARTED = "recovery_started"
    RECOVERY_SUCCEEDED = "recovery_succeeded"
    RECOVERY_FAILED = "recovery_failed"
    PROBE_FAILED = "probe_failed"
    CLOCK_FAILED = "clock_failed"


@dataclass(frozen=True, slots=True)
class NetworkAlert:
    """A safe outbound alert; it carries no credentials or raw provider output."""

    kind: NetworkAlertKind
    failure_count: int

    def __post_init__(self) -> None:
        if not isinstance(self.kind, NetworkAlertKind):
            raise TypeError("kind must be a NetworkAlertKind")
        if type(self.failure_count) is not int or self.failure_count < 0:
            raise ValueError("failure_count must be a non-negative integer")


@dataclass(frozen=True, slots=True)
class NetworkWatchdogConfig:
    """Normalized local configuration that is safe to pass into a cycle."""

    check_interval_seconds: int
    recovery_cooldown_seconds: int
    failures_before_recovery: int
    test_urls: tuple[str, ...]
    adapter_name: str | None
    wifi_profile_name: str | None
    allow_adapter_reset: bool
    restart_services: tuple[str, ...]

    def __post_init__(self) -> None:
        for name, value in (
            ("check_interval_seconds", self.check_interval_seconds),
            ("recovery_cooldown_seconds", self.recovery_cooldown_seconds),
            ("failures_before_recovery", self.failures_before_recovery),
        ):
            if type(value) is not int or value <= 0:
                raise ValueError(f"{name} must be a positive integer")

        if not isinstance(self.test_urls, tuple) or not self.test_urls:
            raise ValueError("test_urls must be a non-empty tuple")
        normalized_urls: list[str] = []
        for url in self.test_urls:
            if type(url) is not str or not url.strip():
                raise ValueError("each test URL must be a non-empty string")
            normalized_urls.append(url.strip())

        normalized_adapter = _normalize_optional_text(self.adapter_name, "adapter_name")
        normalized_wifi_profile = _normalize_optional_text(
            self.wifi_profile_name, "wifi_profile_name"
        )
        if type(self.allow_adapter_reset) is not bool:
            raise TypeError("allow_adapter_reset must be a bool")
        if not isinstance(self.restart_services, tuple):
            raise TypeError("restart_services must be a tuple")
        normalized_services: list[str] = []
        for service in self.restart_services:
            if type(service) is not str:
                raise TypeError("each restart service must be a string")
            trimmed_service = service.strip()
            if trimmed_service:
                if SAFE_SERVICE_NAME_PATTERN.fullmatch(trimmed_service) is None:
                    raise ValueError("each restart service must be a safe service name")
                normalized_services.append(trimmed_service)

        object.__setattr__(self, "test_urls", tuple(normalized_urls))
        object.__setattr__(self, "adapter_name", normalized_adapter)
        object.__setattr__(self, "wifi_profile_name", normalized_wifi_profile)
        object.__setattr__(self, "restart_services", tuple(normalized_services))

    @classmethod
    def from_environment(
        cls, environment: Mapping[str, object]
    ) -> NetworkWatchdogConfig:
        """Validates every configured environment value before it reaches the loop."""
        if not isinstance(environment, Mapping):
            raise TypeError("environment must be a mapping")

        raw_urls = _required_url_list(environment)
        return cls(
            check_interval_seconds=_positive_environment_integer(
                environment, "NET_CHECK_INTERVAL", DEFAULT_CHECK_INTERVAL_SECONDS
            ),
            recovery_cooldown_seconds=_positive_environment_integer(
                environment,
                "NET_RECOVERY_COOLDOWN",
                DEFAULT_RECOVERY_COOLDOWN_SECONDS,
            ),
            failures_before_recovery=_positive_environment_integer(
                environment,
                "NET_FAILURES_BEFORE_RECOVERY",
                DEFAULT_FAILURES_BEFORE_RECOVERY,
            ),
            test_urls=raw_urls,
            adapter_name=_optional_environment_text(environment, "NETWORK_ADAPTER_NAME"),
            wifi_profile_name=_optional_environment_text(environment, "WIFI_PROFILE_NAME"),
            allow_adapter_reset=_environment_boolean(
                environment, "ALLOW_NETWORK_ADAPTER_RESET", False
            ),
            restart_services=_environment_csv(environment, "NETWORK_RESTART_SERVICES"),
        )


@dataclass(frozen=True, slots=True)
class NetworkWatchdogState:
    """The complete explicit state that crosses one local cycle boundary."""

    health: NetworkHealth = NetworkHealth.ONLINE
    failure_count: int = 0
    last_recovery_attempt_at: float | None = None
    last_issue: NetworkCycleIssue = NetworkCycleIssue.NONE

    def __post_init__(self) -> None:
        if not isinstance(self.health, NetworkHealth):
            raise TypeError("health must be a NetworkHealth")
        if type(self.failure_count) is not int or self.failure_count < 0:
            raise ValueError("failure_count must be a non-negative integer")
        if self.last_recovery_attempt_at is not None:
            if type(self.last_recovery_attempt_at) not in (int, float):
                raise TypeError("last_recovery_attempt_at must be a number or None")
            normalized_attempt_time = float(self.last_recovery_attempt_at)
            if not math.isfinite(normalized_attempt_time) or normalized_attempt_time < 0:
                raise ValueError("last_recovery_attempt_at must be finite and non-negative")
            object.__setattr__(self, "last_recovery_attempt_at", normalized_attempt_time)
        if not isinstance(self.last_issue, NetworkCycleIssue):
            raise TypeError("last_issue must be a NetworkCycleIssue")


NetworkProbe = Callable[[], bool]
NetworkRecovery = Callable[[], bool]
OutboundNotifier = Callable[[NetworkAlert], None]
MonotonicClock = Callable[[], float]
RecoveryCommand = tuple[str, ...]


def _normalize_optional_text(value: object, field_name: str) -> str | None:
    if value is None:
        return None
    if type(value) is not str:
        raise TypeError(f"{field_name} must be a string or None")
    normalized_value = value.strip()
    return normalized_value or None


def _optional_environment_text(
    environment: Mapping[str, object], key: str
) -> str | None:
    if key not in environment:
        return None
    return _normalize_optional_text(environment[key], key)


def _positive_environment_integer(
    environment: Mapping[str, object], key: str, default: int
) -> int:
    raw_value = _optional_environment_text(environment, key)
    if raw_value is None:
        return default
    try:
        parsed_value = int(raw_value)
    except ValueError as error:
        raise ValueError(f"{key} must be a positive integer") from error
    if parsed_value <= 0:
        raise ValueError(f"{key} must be a positive integer")
    return parsed_value


def _environment_boolean(
    environment: Mapping[str, object], key: str, default: bool
) -> bool:
    raw_value = _optional_environment_text(environment, key)
    if raw_value is None:
        return default
    normalized_value = raw_value.lower()
    if normalized_value in ("1", "true", "yes"):
        return True
    if normalized_value in ("0", "false", "no"):
        return False
    raise ValueError(f"{key} must be a boolean value")


def _environment_csv(environment: Mapping[str, object], key: str) -> tuple[str, ...]:
    raw_value = _optional_environment_text(environment, key)
    if raw_value is None:
        return ()
    return tuple(item.strip() for item in raw_value.split(",") if item.strip())


def _required_url_list(environment: Mapping[str, object]) -> tuple[str, ...]:
    if "NETWORK_TEST_URLS" not in environment:
        return DEFAULT_TEST_URLS
    raw_value = environment["NETWORK_TEST_URLS"]
    if type(raw_value) is not str:
        raise TypeError("NETWORK_TEST_URLS must be a comma-separated string")
    urls = tuple(item.strip() for item in raw_value.split(",") if item.strip())
    if not urls:
        raise ValueError("NETWORK_TEST_URLS must contain at least one URL")
    return urls


def _state(
    health: NetworkHealth,
    failure_count: int,
    last_recovery_attempt_at: float | None,
    last_issue: NetworkCycleIssue,
) -> NetworkWatchdogState:
    return NetworkWatchdogState(
        health=health,
        failure_count=failure_count,
        last_recovery_attempt_at=last_recovery_attempt_at,
        last_issue=last_issue,
    )


def _notify(notifier: OutboundNotifier, alert: NetworkAlert) -> bool:
    try:
        notifier(alert)
        return True
    except Exception:
        print("[network-watchdog] outbound alert delivery failed")
        return False


def _notify_with_issue(
    notifier: OutboundNotifier,
    alert: NetworkAlert,
    current_issue: NetworkCycleIssue,
) -> NetworkCycleIssue:
    delivered = _notify(notifier, alert)
    if delivered or current_issue is not NetworkCycleIssue.NONE:
        return current_issue
    return NetworkCycleIssue.NOTIFIER_FAILED


def _usable_clock_value(clock: MonotonicClock) -> float | None:
    try:
        clock_value = clock()
    except Exception:
        return None
    if type(clock_value) not in (int, float):
        return None
    normalized_clock_value = float(clock_value)
    if not math.isfinite(normalized_clock_value) or normalized_clock_value < 0:
        return None
    return normalized_clock_value


def _cooldown_permits_recovery(
    config: NetworkWatchdogConfig,
    state: NetworkWatchdogState,
    now: float,
) -> bool:
    if state.last_recovery_attempt_at is None:
        return True
    return now - state.last_recovery_attempt_at >= config.recovery_cooldown_seconds


def run_network_watchdog_cycle(
    config: NetworkWatchdogConfig,
    state: NetworkWatchdogState,
    probe: NetworkProbe,
    recovery: NetworkRecovery,
    notifier: OutboundNotifier,
    clock: MonotonicClock,
) -> NetworkWatchdogState:
    """Runs exactly one injected local watchdog cycle and returns its next state."""
    if not isinstance(config, NetworkWatchdogConfig):
        raise TypeError("config must be a NetworkWatchdogConfig")
    if not isinstance(state, NetworkWatchdogState):
        raise TypeError("state must be a NetworkWatchdogState")
    for dependency_name, dependency in (
        ("probe", probe),
        ("recovery", recovery),
        ("notifier", notifier),
        ("clock", clock),
    ):
        if not callable(dependency):
            raise TypeError(f"{dependency_name} must be callable")

    now = _usable_clock_value(clock)
    if now is None:
        clock_issue = NetworkCycleIssue.CLOCK_FAILED
        _notify_with_issue(
            notifier,
            NetworkAlert(NetworkAlertKind.CLOCK_FAILED, state.failure_count),
            clock_issue,
        )
        return _state(
            state.health,
            state.failure_count,
            state.last_recovery_attempt_at,
            clock_issue,
        )

    try:
        probe_result = probe()
    except Exception:
        probe_result = None

    if type(probe_result) is not bool:
        failed_probe_count = state.failure_count + 1
        probe_issue = NetworkCycleIssue.PROBE_FAILED
        _notify_with_issue(
            notifier,
            NetworkAlert(NetworkAlertKind.PROBE_FAILED, failed_probe_count),
            probe_issue,
        )
        return _state(
            NetworkHealth.OFFLINE,
            failed_probe_count,
            state.last_recovery_attempt_at,
            probe_issue,
        )

    if probe_result:
        had_prior_outage = (
            state.health is NetworkHealth.OFFLINE or state.failure_count > 0
        )
        online_issue = NetworkCycleIssue.NONE
        if had_prior_outage:
            online_issue = _notify_with_issue(
                notifier,
                NetworkAlert(NetworkAlertKind.NETWORK_RESTORED, state.failure_count),
                online_issue,
            )
        return _state(
            NetworkHealth.ONLINE,
            0,
            state.last_recovery_attempt_at,
            online_issue,
        )

    offline_failure_count = state.failure_count + 1
    offline_issue = NetworkCycleIssue.NONE
    if state.health is NetworkHealth.ONLINE and state.failure_count == 0:
        offline_issue = _notify_with_issue(
            notifier,
            NetworkAlert(NetworkAlertKind.OUTAGE_DETECTED, offline_failure_count),
            offline_issue,
        )
    offline_state = _state(
        NetworkHealth.OFFLINE,
        offline_failure_count,
        state.last_recovery_attempt_at,
        offline_issue,
    )
    if offline_failure_count < config.failures_before_recovery:
        return offline_state
    if not _cooldown_permits_recovery(config, offline_state, now):
        return offline_state

    recovery_issue = _notify_with_issue(
        notifier,
        NetworkAlert(NetworkAlertKind.RECOVERY_STARTED, offline_failure_count),
        offline_issue,
    )
    try:
        recovery_result = recovery()
    except Exception:
        recovery_result = False
    if type(recovery_result) is not bool:
        recovery_result = False

    if recovery_result:
        success_issue = _notify_with_issue(
            notifier,
            NetworkAlert(NetworkAlertKind.RECOVERY_SUCCEEDED, offline_failure_count),
            recovery_issue,
        )
        return _state(NetworkHealth.ONLINE, 0, now, success_issue)

    failure_issue = NetworkCycleIssue.RECOVERY_FAILED
    _notify_with_issue(
        notifier,
        NetworkAlert(NetworkAlertKind.RECOVERY_FAILED, offline_failure_count),
        failure_issue,
    )
    return _state(
        NetworkHealth.OFFLINE,
        offline_failure_count,
        now,
        failure_issue,
    )


def probe_network(test_urls: tuple[str, ...]) -> bool:
    """Uses the configured URL set only when the real composition root runs."""
    for url in test_urls:
        try:
            response = requests.get(url, timeout=NETWORK_REQUEST_TIMEOUT_SECONDS)
        except requests.RequestException:
            continue
        if response.status_code < 400:
            return True
    return False


def _configured_recovery_commands(
    config: NetworkWatchdogConfig,
) -> tuple[RecoveryCommand, ...]:
    commands: list[RecoveryCommand] = []
    if platform.system().lower() == "windows":
        commands.append(("ipconfig", "/flushdns"))
        if config.allow_adapter_reset and config.adapter_name is not None:
            commands.append(
                (
                    "netsh",
                    "interface",
                    "set",
                    "interface",
                    f"name={config.adapter_name}",
                    "admin=disabled",
                )
            )
            commands.append(
                (
                    "netsh",
                    "interface",
                    "set",
                    "interface",
                    f"name={config.adapter_name}",
                    "admin=enabled",
                )
            )
        if config.wifi_profile_name is not None and config.adapter_name is not None:
            commands.append(
                (
                    "netsh",
                    "wlan",
                    "connect",
                    f"name={config.wifi_profile_name}",
                    f"ssid={config.wifi_profile_name}",
                    f"interface={config.adapter_name}",
                )
            )
        commands.append(("ipconfig", "/renew"))
        for service in config.restart_services:
            commands.append(
                (
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    f"Restart-Service -Name '{service}' -Force",
                )
            )
    else:
        commands.append(
            (
                "sh",
                "-c",
                "command -v systemctl >/dev/null && systemctl restart NetworkManager || true",
            )
        )
    return tuple(commands)


def _run_recovery_command(command: RecoveryCommand) -> bool:
    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=RECOVERY_COMMAND_TIMEOUT_SECONDS,
            shell=False,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return result.returncode == 0


def recover_network(config: NetworkWatchdogConfig) -> bool:
    """Runs only the existing, configured, bounded local recovery plan."""
    for command in _configured_recovery_commands(config):
        _run_recovery_command(command)
    return probe_network(config.test_urls)


def _format_alert(alert: NetworkAlert) -> str:
    messages: dict[NetworkAlertKind, str] = {
        NetworkAlertKind.OUTAGE_DETECTED: "⚠️ B-machine local network outage detected",
        NetworkAlertKind.NETWORK_RESTORED: "✅ B-machine local network restored",
        NetworkAlertKind.RECOVERY_STARTED: "🔄 B-machine local network recovery started",
        NetworkAlertKind.RECOVERY_SUCCEEDED: "✅ B-machine local network recovery succeeded",
        NetworkAlertKind.RECOVERY_FAILED: "❌ B-machine local network recovery failed",
        NetworkAlertKind.PROBE_FAILED: "⚠️ B-machine local network probe failed",
        NetworkAlertKind.CLOCK_FAILED: "⚠️ B-machine watchdog clock failed",
    }
    return f"{messages[alert.kind]} (failures: {alert.failure_count})"


class TelegramOutboundNotifier:
    """A write-only Telegram adapter; it offers no inbound control method."""

    def __init__(self, token: str | None, chat_id: str | None) -> None:
        self._token = token
        self._chat_id = chat_id

    def __call__(self, alert: NetworkAlert) -> None:
        message = _format_alert(alert)
        if self._token is None or self._chat_id is None:
            print(f"[network-watchdog] {message}")
            return
        response = requests.post(
            f"https://api.telegram.org/bot{self._token}/sendMessage",
            json={"chat_id": self._chat_id, "text": message},
            timeout=TELEGRAM_REQUEST_TIMEOUT_SECONDS,
        )
        if response.status_code >= 300:
            raise RuntimeError("outbound alert provider rejected the request")


def _load_local_environment() -> None:
    """Loads existing optional local configuration only from the real entry point."""
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv()
    load_dotenv(".env.agent.local", override=True)


def _main_probe(config: NetworkWatchdogConfig) -> bool:
    return probe_network(config.test_urls)


def _main_recovery(config: NetworkWatchdogConfig) -> bool:
    return recover_network(config)


def main() -> None:
    """Composition root for the B-machine local-network-only watchdog."""
    _load_local_environment()
    config = NetworkWatchdogConfig.from_environment(os.environ)
    notifier = TelegramOutboundNotifier(
        _optional_environment_text(os.environ, "TELEGRAM_BOT_TOKEN"),
        _optional_environment_text(os.environ, "TELEGRAM_CHAT_ID"),
    )
    state = NetworkWatchdogState()
    print("B-machine local network watchdog started")
    while True:
        state = run_network_watchdog_cycle(
            config=config,
            state=state,
            probe=lambda: _main_probe(config),
            recovery=lambda: _main_recovery(config),
            notifier=notifier,
            clock=time.monotonic,
        )
        time.sleep(config.check_interval_seconds)


if __name__ == "__main__":
    main()
