"""Integration tests for incremental live stepping and mid-run call injection."""

from __future__ import annotations

from pathlib import Path
from typing import Final

import pytest

from src.algorithms import SmartDestinationDispatchAlgorithm
from src.constants import CSV_ENCODING, EXAMPLE_CONFIG_PATH
from src.generator import RequestGenerator, TrafficProfile
from src.models import ElevatorState, Request, Response, SimulationConfig
from src.simulator import SimulationEngine
from src.validation import ContractValidationError, ContractValidator

LIVE_TEST_COUNT: Final[int] = 20
LIVE_TEST_DURATION_S: Final[float] = 120.0
LIVE_STEP_SIZE_S: Final[float] = 0.5
LIVE_MAX_STEPS: Final[int] = 2000
INJECT_TIME_MID_S: Final[float] = 10.0
FLOOR_ZERO: Final[int] = 0
FLOOR_FIVE: Final[int] = 5
FLOOR_TWELVE: Final[int] = 12
FLOOR_FIFTEEN: Final[int] = 15


class _StrictOnlineClockSpy:
    """
    Wrapper around SmartDestinationDispatchAlgorithm recording the exact live
    horizon at every allocate() call to prove zero future lookahead.

    Input:
        inner (SmartDestinationDispatchAlgorithm): Underlying real allocator.
    Output:
        _StrictOnlineClockSpy: Instrumented allocator verifying online causality.
    """

    def __init__(self, inner: SmartDestinationDispatchAlgorithm) -> None:
        """
        Store the wrapped allocator and initialize recorded allocation timestamps.

        Input:
            inner (SmartDestinationDispatchAlgorithm): Underlying Smart DD instance.
        Output:
            None.
        """
        self._inner = inner
        self.allocated_times: list[float] = []

    @property
    def name(self) -> str:
        """
        Return the underlying algorithm name.

        Input:
            None.
        Output:
            str: Algorithm name.
        """
        return self._inner.name

    def initialize(self, config: SimulationConfig) -> None:
        """
        Forward initialize() to the wrapped allocator.

        Input:
            config (SimulationConfig): Validated SimulationConfig.
        Output:
            None.
        """
        self._inner.initialize(config)

    def allocate(self, request: Request) -> Response:
        """
        Record request.time_s and forward allocate() to the wrapped allocator.

        Input:
            request (Request): Incoming online passenger Request.
        Output:
            Response: Allocation response from the wrapped allocator.
        """
        self.allocated_times.append(request.time_s)
        return self._inner.allocate(request)

    def update_state(self, state: ElevatorState) -> None:
        """
        Forward ElevatorState telemetry to the wrapped allocator.

        Input:
            state (ElevatorState): Latest integer-floor elevator state.
        Output:
            None.
        """
        self._inner.update_state(state)

    def close(self) -> None:
        """
        Close the wrapped allocator cleanly.

        Input:
            None.
        Output:
            None.
        """
        self._inner.close()


@pytest.mark.integration
def test_live_step_until_matches_batch_run_bit_for_bit() -> None:
    """
    Verify incremental live stepping (initialize_live + step_until + finalize_live)
    never invokes allocate() ahead of the live simulation clock and produces
    byte-for-byte identical output.csv and KPIs compared to batch engine.run().

    Input:
        None.
    Output:
        None: Raises AssertionError if live stepping diverges from batch run().
    """
    validator = ContractValidator()
    config = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    requests = RequestGenerator(config).generate(
        count=LIVE_TEST_COUNT,
        duration_s=LIVE_TEST_DURATION_S,
        profile=TrafficProfile.MORNING_UP_PEAK,
    )

    batch_result = SimulationEngine(
        config=config,
        allocator=SmartDestinationDispatchAlgorithm(),
        validator=validator,
    ).run(requests)

    spy = _StrictOnlineClockSpy(SmartDestinationDispatchAlgorithm())
    live_engine = SimulationEngine(config=config, allocator=spy, validator=validator)
    live_engine.initialize_live(requests)
    assert spy.allocated_times == []

    streamed_rows = []
    target_t: float = 0.0
    steps = 0
    while not live_engine.is_finished() and steps < LIVE_MAX_STEPS:
        target_t += LIVE_STEP_SIZE_S
        new_rows = live_engine.step_until(target_t)
        streamed_rows.extend(new_rows)
        # Every allocation fired so far must have occurred at or before target_t
        assert all(t <= target_t + 1e-6 for t in spy.allocated_times)
        snap = live_engine.get_live_snapshot()
        assert snap["sim_time_s"] == pytest.approx(target_t)
        steps += 1

    assert live_engine.is_finished()
    live_result = live_engine.finalize_live()

    assert live_result.output_csv_text == batch_result.output_csv_text
    assert len(streamed_rows) == len(batch_result.output_rows)
    assert live_result.summary.completed_requests == batch_result.summary.completed_requests
    assert live_result.summary.avg_total_time_s == pytest.approx(
        batch_result.summary.avg_total_time_s
    )
    assert live_result.summary.avg_waiting_time_s == pytest.approx(
        batch_result.summary.avg_waiting_time_s
    )


@pytest.mark.integration
def test_live_inject_request_allocates_serves_and_validates_contract(
    tmp_path: Path,
) -> None:
    """
    Verify mid-simulation inject_request() immediately allocates an eligible car,
    rejects invalid calls (src == dst), delivers both scheduled and injected
    passengers, and exports a strictly valid CONTRACT.md Section-12 output.csv.

    Input:
        tmp_path (Path): Pytest temporary directory fixture.
    Output:
        None: Raises AssertionError if live injection violates contract rules.
    """
    validator = ContractValidator()
    config = validator.validate_config_file(EXAMPLE_CONFIG_PATH)
    scheduled = RequestGenerator(config).generate(
        count=5,
        duration_s=30.0,
        profile=TrafficProfile.MIXED,
    )

    engine = SimulationEngine(
        config=config,
        allocator=SmartDestinationDispatchAlgorithm(),
        validator=validator,
    )
    engine.initialize_live(scheduled)
    engine.step_until(INJECT_TIME_MID_S)

    # Invalid call (src == dst) must raise without corrupting live session
    with pytest.raises(ContractValidationError):
        engine.inject_request(src=FLOOR_FIVE, dst=FLOOR_FIVE)

    injected_express = engine.inject_request(src=FLOOR_ZERO, dst=FLOOR_FIFTEEN)
    injected_local = engine.inject_request(src=FLOOR_FIVE, dst=FLOOR_TWELVE)
    new_rows = engine.drain_new_output_rows()
    assigned_ids = {r.request_id for r in new_rows if r.event.value == "ASSIGN"}
    assert injected_express.request_id in assigned_ids
    assert injected_local.request_id in assigned_ids

    # Finish stepping until all scheduled + injected passengers arrive
    t_cursor = engine.current_time_s
    while not engine.is_finished():
        t_cursor += LIVE_STEP_SIZE_S
        engine.step_until(t_cursor)

    result = engine.finalize_live()
    assert result.summary.completed_requests == len(scheduled) + 2

    out_path = tmp_path / "live_injected_output.csv"
    out_path.write_text(result.output_csv_text, encoding=CSV_ENCODING)
    validated = validator.validate_output_csv(out_path, config)
    assert len(validated) == len(result.output_rows)
