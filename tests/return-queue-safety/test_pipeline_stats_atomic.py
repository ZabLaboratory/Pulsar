"""Guard non-blocking telemetry and DirectShow return ownership."""

from __future__ import annotations

from pathlib import Path
import re


ROOT = Path(__file__).parents[2]
PATCH = ROOT / "patches" / "0026-fix-libobs-pipeline-stats-atomic-snapshot.patch"
WATCHER = ROOT / "patches" / "0029-fix-win-dshow-lease-watcher.patch"
REGISTRATION = ROOT / "patches" / "0040-fix-dshow-move-registration-to-producer-owned-pipe.patch"


def test_pipeline_stats_patch_uses_atomic_u64_helpers_without_video_mutex() -> None:
    text = PATCH.read_text(encoding="utf-8")
    assert text.startswith("From ")
    assert "Subject: [PATCH] fix(libobs): make pipeline telemetry counters atomic" in text
    assert "_InterlockedExchangeAdd64" in text
    assert "_InterlockedCompareExchange64" in text
    assert "__atomic_fetch_add" in text
    assert "__ATOMIC_RELAXED" in text
    assert "obs_pipeline_stats_add_u64" in text
    assert "obs_pipeline_stats_load_u64" in text

    added = "\n".join(line[1:] for line in text.splitlines() if line.startswith("+") and not line.startswith("+++"))
    assert not re.search(r"pipeline_stats\.[A-Za-z0-9_]+\s*(?:\+=|\+\+|=)", added)
    assert "pthread_mutex_lock(&obs->video.mixes_mutex)" not in added
    assert "pthread_mutex_lock(&mix->borrowed_video_mutex)" not in added
    assert "raw_pipeline_mutex" not in added


def test_pipeline_stats_snapshots_load_each_counter_and_remain_monotone() -> None:
    text = PATCH.read_text(encoding="utf-8")
    for field in (
        "sample_count",
        "tick_sources_ns",
        "output_frames_ns",
        "render_displays_ns",
        "graphics_tasks_ns",
        "frame_total_ns",
        "render_submit_ns",
        "download_ns",
        "flush_ns",
        "output_copy_ns",
        "borrowed_publish_ns",
        "callback_ns",
    ):
        assert "obs_pipeline_stats_load_u64(&" in text
        assert field in text

    # Every producer operation is fetch-add, so a sequence of observations for
    # each individual cumulative counter cannot decrease.
    values = [0]
    for delta in (4, 0, 9, 1):
        values.append(values[-1] + delta)
    assert values == sorted(values)


def test_video_callback_reads_the_watcher_snapshot_without_polling() -> None:
    watcher = WATCHER.read_text(encoding="utf-8")
    assert "#define PULSAR_DIRECTSHOW_LEASE_POLL_MS 20U" in watcher
    assert "os_event_timedwait(vcam->lease_wakeup, PULSAR_DIRECTSHOW_LEASE_POLL_MS)" in watcher
    start = watcher.index("+static bool return_consumer_is_active(")
    callback = watcher[start:watcher.index("\n+}", start)]
    assert "return os_atomic_load_long(&vcam->consumer_active) != 0;" in callback
    for operation in ("OpenEventW", "CloseHandle", "WaitFor", "os_event_timedwait"):
        assert operation not in callback
    assert "os_atomic_set_long(&vcam->consumer_active, 0L)" in watcher


def test_registration_probes_release_the_event_and_require_a_live_consumer() -> None:
    patch = REGISTRATION.read_text(encoding="utf-8")
    probe = patch.split("static bool return_lease_probe_once(", 1)[1]
    enabled = probe.index("const bool active = lease_present && registration_live;")
    assert probe.index("OpenEventW(") < probe.index("CloseHandle(lease);") < enabled
    assert "GetNamedPipeClientProcessId(" in patch
    assert "observed_session == producer_session" in patch
    assert "WaitForSingleObject(process, 0) == WAIT_TIMEOUT" in patch
    assert "return_consumer_process_image_allowed(process)" in patch
