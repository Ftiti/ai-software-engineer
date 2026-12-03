"""Health: latency, availability, status; retry policy; heartbeat (FR-005, FR-007)."""

import asyncio

from app.mcp import HealthMonitor, HealthTracker, RetryPolicy, ServerStatus


def test_status_from_successes_failures_and_latency() -> None:
    tracker = HealthTracker(degraded_latency_ms=100, max_failures=2)
    assert tracker.availability is None and tracker.status() is ServerStatus.READY
    tracker.success(20)
    tracker.success(40)
    assert (tracker.latency_ms, tracker.latency_avg_ms) == (40, 26.0) and tracker.availability == 1
    tracker.failure("boom")
    assert tracker.status() is ServerStatus.DEGRADED and tracker.availability == 0.667
    tracker.failure("boom again")
    assert tracker.status() is ServerStatus.UNAVAILABLE and tracker.consecutive_failures == 2
    tracker.success(500)
    assert tracker.status() is ServerStatus.DEGRADED  # healthy again but slow
    report = tracker.report(tracker.status())
    assert report.last_error == "boom again" and report.availability == 0.6 and report.last_ok is not None


def test_retry_policy() -> None:
    policy = RetryPolicy(max_attempts=4, base_delay=0.5, max_delay=1.5, jitter=0)
    assert [policy.delay(a) for a in (1, 2, 3)] == [0.5, 1.0, 1.5]
    assert RetryPolicy(base_delay=0).delay(3) == 0
    assert policy.retryable_call(sent=False, read_only=False)  # never reached the server
    assert policy.retryable_call(sent=True, read_only=True)  # reading twice is harmless
    assert not policy.retryable_call(sent=True, read_only=False)  # a write may have happened


async def test_heartbeat_runs_until_stopped() -> None:
    beats = 0

    async def beat() -> None:
        nonlocal beats
        beats += 1
        if beats == 2:
            raise RuntimeError("one bad beat does not stop the monitor")

    monitor = HealthMonitor(beat, 0.01)
    monitor.start()
    await asyncio.sleep(0.08)
    await monitor.stop()
    assert beats >= 3 and not monitor.running
    disabled = HealthMonitor(beat, 0)
    disabled.start()
    assert not disabled.running
