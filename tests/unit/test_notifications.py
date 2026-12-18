"""Unit tests of the NotificationCenter model, channels, aggregation and
retention (prompt 09-01 §8, ui 13 §1/§6/§7, CUI-1302/1306/1307/1315)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from orbit.core.notifications.aggregation import NotificationAggregator
from orbit.core.notifications.center import NotificationCenter
from orbit.core.notifications.model import (
    Notification,
    NotificationAction,
    NotificationCategory,
    NotificationChannel,
    NotificationLevel,
    NotificationPriority,
    NotificationRequestState,
    NotificationValidationError,
    channels_for_priority,
)
from orbit.core.notifications.store import NotificationStore
from orbit.core.storage.manager import StorageManager


@pytest.fixture
async def storage(tmp_path: Path) -> StorageManager:
    manager = StorageManager(tmp_path / "home")
    await manager.start()
    yield manager
    await manager.stop()


def _notification(
    *,
    source: str = "plugin:ci-monitor",
    level: NotificationLevel = NotificationLevel.WARNING,
    priority: NotificationPriority = NotificationPriority.NORMAL,
    category: NotificationCategory = NotificationCategory.INFORMATIVE,
    title: str = "Build failed",
    body: str = "",
    created_at: str | None = None,
    expires_at: str | None = None,
) -> Notification:
    return Notification(
        id=f"n-{title}-{level.value}-{category.value}",
        source=source,
        category=category,
        level=level,
        priority=priority,
        title=title,
        body=body,
        created_at=created_at or datetime.now(UTC).isoformat(),
        expires_at=expires_at,
    )


class TestModel:
    def test_invalid_source_is_rejected(self) -> None:
        with pytest.raises(NotificationValidationError):
            _notification(source="someone-else")

    def test_blank_title_is_rejected(self) -> None:
        with pytest.raises(NotificationValidationError):
            _notification(title="   ")

    def test_interactive_requires_actions_and_state(self) -> None:
        with pytest.raises(NotificationValidationError):
            _notification(category=NotificationCategory.INTERACTIVE)
        request = Notification(
            id="r-1",
            source="plugin:ci-monitor",
            category=NotificationCategory.INTERACTIVE,
            level=NotificationLevel.WARNING,
            priority=NotificationPriority.CRITICAL,
            title="Run a command?",
            actions=(NotificationAction(id="accept", label="Allow", style="primary"),),
            request_state=NotificationRequestState.PENDING,
        )
        assert request.request_state is NotificationRequestState.PENDING

    def test_informative_cannot_carry_actions(self) -> None:
        with pytest.raises(NotificationValidationError):
            Notification(
                id="n-1",
                source="core",
                category=NotificationCategory.INFORMATIVE,
                level=NotificationLevel.INFO,
                priority=NotificationPriority.LOW,
                title="Hello",
                actions=(NotificationAction(id="x", label="X"),),
            )

    def test_action_style_is_validated(self) -> None:
        with pytest.raises(NotificationValidationError):
            NotificationAction(id="x", label="X", style="rainbow")

    def test_invalid_expiration_is_rejected(self) -> None:
        with pytest.raises(NotificationValidationError):
            _notification(expires_at="not-a-date")

    def test_title_and_body_are_kept_as_plain_text(self) -> None:
        # CUI-1302: the Core stores the text verbatim, it never interprets it.
        notification = _notification(
            title="<script>alert(1)</script>", body="<img src=x onerror=alert(2)>"
        )
        assert notification.title == "<script>alert(1)</script>"
        assert notification.body == "<img src=x onerror=alert(2)>"


class TestPriorityChannels:
    @pytest.mark.parametrize(
        ("priority", "category", "expected"),
        [
            (
                NotificationPriority.LOW,
                NotificationCategory.INFORMATIVE,
                (NotificationChannel.CENTER, NotificationChannel.BADGE),
            ),
            (
                NotificationPriority.NORMAL,
                NotificationCategory.INFORMATIVE,
                (NotificationChannel.CENTER, NotificationChannel.TOAST),
            ),
            (
                NotificationPriority.CRITICAL,
                NotificationCategory.INFORMATIVE,
                (NotificationChannel.CENTER, NotificationChannel.PERSISTENT_TOAST),
            ),
            (
                NotificationPriority.CRITICAL,
                NotificationCategory.INTERACTIVE,
                (
                    NotificationChannel.CENTER,
                    NotificationChannel.PERSISTENT_TOAST,
                    NotificationChannel.MODAL,
                ),
            ),
        ],
    )
    def test_priority_drives_channels(
        self,
        priority: NotificationPriority,
        category: NotificationCategory,
        expected: tuple[NotificationChannel, ...],
    ) -> None:
        assert channels_for_priority(priority, category) == expected

    def test_low_never_toasts(self) -> None:
        notification = _notification(priority=NotificationPriority.LOW)
        assert NotificationChannel.TOAST not in notification.channels
        assert NotificationChannel.PERSISTENT_TOAST not in notification.channels


class TestAggregation:
    def test_twelve_warnings_in_a_minute_become_one_group(self) -> None:
        aggregator = NotificationAggregator(window_seconds=60, quota_per_window=1000)
        decisions = [
            aggregator.decide(_notification(title=f"warning {index}")) for index in range(12)
        ]
        keys = {decision.key for decision in decisions if decision is not None}
        assert keys == {"plugin:ci-monitor|informative|warning"}

    def test_critical_request_is_never_aggregated(self) -> None:
        aggregator = NotificationAggregator()
        request = Notification(
            id="r-1",
            source="plugin:ci-monitor",
            category=NotificationCategory.INTERACTIVE,
            level=NotificationLevel.WARNING,
            priority=NotificationPriority.CRITICAL,
            title="Run?",
            actions=(NotificationAction(id="accept", label="Allow"),),
            request_state=NotificationRequestState.PENDING,
        )
        assert aggregator.decide(request) is None

    def test_quota_exceeded_forces_aggregation_not_loss(self) -> None:
        aggregator = NotificationAggregator(window_seconds=60, quota_per_window=2)
        first = aggregator.decide(_notification(title="a"))
        second = aggregator.decide(_notification(title="b"))
        third = aggregator.decide(_notification(title="c"))
        assert first is not None and first.quota_exceeded is False
        assert second is not None and second.quota_exceeded is False
        assert third is not None and third.quota_exceeded is True


class TestRetention:
    async def test_purge_keeps_interactive_and_old_informative(
        self, storage: StorageManager
    ) -> None:
        store = NotificationStore(storage)
        now = datetime.now(UTC)
        old = (now - timedelta(days=40)).isoformat()
        store.insert(
            _notification(
                title="old informative",
                level=NotificationLevel.INFO,
                created_at=old,
            )
        )
        store.insert(
            _notification(
                title="expired informative",
                level=NotificationLevel.ERROR,
                expires_at=(now - timedelta(minutes=1)).isoformat(),
            )
        )
        request = Notification(
            id="r-pending",
            source="plugin:ci-monitor",
            category=NotificationCategory.INTERACTIVE,
            level=NotificationLevel.WARNING,
            priority=NotificationPriority.CRITICAL,
            title="Decision",
            actions=(NotificationAction(id="accept", label="Allow"),),
            request_state=NotificationRequestState.PENDING,
            created_at=old,
        )
        store.insert(request)
        deleted = store.purge_expired(retention_days=30, now=now)
        assert deleted == 2
        remaining, _ = store.list()
        assert [item.id for item in remaining] == ["r-pending"]

    async def test_center_purges_at_start(self, storage: StorageManager) -> None:
        store = NotificationStore(storage)
        old = (datetime.now(UTC) - timedelta(days=60)).isoformat()
        store.insert(_notification(title="stale", created_at=old))
        center = NotificationCenter(storage, retention_days=30)
        await center.start()
        assert center.list()[0] == []
        await center.stop()
