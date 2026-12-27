from datetime import UTC, datetime, timedelta

from apps.api.monitoring import episode_at, incident_episodes


def test_recovery_requires_recorded_evidence_and_does_not_cross_environment():
    start = datetime(2026, 12, 1, tzinfo=UTC)

    def signal(identity, step, value, environment="PROD", source="Контроль"):
        return {
            "id": identity,
            "instance": "esb",
            "environment": environment,
            "occurred": start + timedelta(seconds=step),
            "up": value,
            "source": source,
        }

    outage = signal(1, 0, 0)
    hypothesis = signal(4, 20, None)
    recovery = signal(6, 40, 1)
    timeline = [
        outage,
        signal(2, 5, 0),  # Repeated failure does not move the start.
        signal(3, 10, 1, "TEST"),
        hypothesis,
        signal(5, 30, 1, source=None),
        recovery,
        signal(7, 42, 0),
    ]
    periods, latest = incident_episodes(timeline)
    assert len(periods) == 2
    assert latest[0]["start_event"] == 7 and latest[0]["observed_seconds"] is None
    assert episode_at(periods, outage)["recovery_event"] == recovery["id"]
    assert episode_at(periods, hypothesis)["observed_seconds"] == 40
    assert episode_at(periods, timeline[2]) is None
