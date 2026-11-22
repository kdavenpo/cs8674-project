from datetime import datetime, timezone

import pytest

from analysis.deployment import ranks, read_run, spearman, summarize

NAMES = {("ANY", "/admin/list"): "endpoint:cargo-core:ANY /admin/list",
         ("POST", "/track"): "endpoint:cargo-core:POST /track"}
START = datetime(2026, 11, 22, 21, 0, 0, tzinfo=timezone.utc)


def line(second, request, micros, template, rid, came_with):
    when = datetime.fromtimestamp(START.timestamp() + second, timezone.utc).strftime("%d/%b/%Y:%H:%M:%S +0000")
    return f'[{when}] "{request} HTTP/1.1" 200 {micros} tmpl={template} rid={rid} in={came_with}'


def make_run(folder, lines):
    folder.mkdir()
    t0 = int(START.timestamp())
    history = "Timestamp,User Count\n" + "".join(f"{t0 + s},10\n" for s in range(0, 61))
    (folder / "locust_stats_history.csv").write_text(history, encoding="utf-8")
    (folder / "access-service-0.2026-11-22.log").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return folder


@pytest.fixture
def run(tmp_path):
    internal = "/internal/{cls}/{method}"
    return make_run(tmp_path / "run1", [
        line(-30, "GET /dddsample/admin/list", 99000, "/admin/list", "w", "-"),          # warm-up: outside the window
        line(1, "GET /dddsample/admin/list", 10000, "/admin/list", "a", "-"),
        line(2, "POST /dddsample/track", 20000, "/track", "b", "-"),
        line(2, "POST /dddsample/internal/CargoRepositoryJPA/find", 3000, internal, "b", "b"),
        line(2, "POST /dddsample/internal/HandlingEventRepositoryJPA/store", 3000, internal, "b", "b"),
        line(3, "POST /dddsample/internal/CargoRepositoryJPA/store", 3000, internal, "x", "-"),   # behind a queue
        line(4, "GET /dddsample/admin/list", 30000, "/admin/list", "c", "-"),
    ])


def test_requests_and_their_calls_from_one_run(run):
    by_endpoint, behind, requests = read_run(run, NAMES)
    assert requests == 3                                      # the warm-up's request is outside the window
    assert sorted(by_endpoint[NAMES["ANY", "/admin/list"]]) == [(10.0, 0), (30.0, 0)]
    assert by_endpoint[NAMES["POST", "/track"]] == [(20.0, 2)]  # the two calls carrying its ID
    assert behind == 1                                        # the call that arrived with no ID


def test_summary_over_runs(run):
    per, behind = summarize([run], NAMES)
    track = per[NAMES["POST", "/track"]]
    assert (track["n"], track["measured"], track["p95"]) == (1, 2.0, [20.0])
    assert per[NAMES["ANY", "/admin/list"]]["p95"] == [30.0]
    assert behind == pytest.approx(1 / 3)


def test_rank_correlation_by_hand():
    assert ranks([10, 30, 20, 20]) == [1, 4, 2.5, 2.5]
    assert spearman([1, 2, 3], [10, 20, 30]) == pytest.approx(1.0)
    assert spearman([1, 2, 3], [30, 20, 10]) == pytest.approx(-1.0)
