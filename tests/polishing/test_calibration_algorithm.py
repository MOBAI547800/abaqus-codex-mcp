import pytest

from abaqus_mcp_server.polishing.calibration import (
    CalibrationError,
    CalibrationPoint,
    ContactForceCalibrator,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "curve",
    [
        lambda x: 100.0 * x,
        lambda x: 50.0 * x * x,
        lambda x: 100.0 * x + (0.02 if x > 0 else 0.0),
    ],
)
async def test_hybrid_solver_converges_and_reruns_final(curve):
    calls = []

    async def evaluate(candidate, final):
        calls.append((candidate, final))
        return CalibrationPoint(candidate, curve(candidate), 2.0, True, f"job-{len(calls)}")

    result = await ContactForceCalibrator(
        target_force_N=30.0, maximum_candidate=2.0
    ).calibrate(evaluate)
    assert result["status"] == "CONVERGED"
    assert result["final_independent"] is True
    assert calls[-1][1] is True


@pytest.mark.asyncio
async def test_step_response_is_rejected():
    async def evaluate(candidate, final):
        return CalibrationPoint(candidate, 0.0 if candidate < 0.1 else 5000.0)

    with pytest.raises(CalibrationError) as error:
        await ContactForceCalibrator(
            target_force_N=30.0, maximum_candidate=1.0
        ).calibrate(evaluate)
    assert error.value.code == "NON_CALIBRATABLE_CONTACT_RESPONSE"


@pytest.mark.asyncio
async def test_nonmonotonic_and_unreachable_are_rejected():
    points = {0.0: 0.0, 0.01: 2.0, 0.02: 1.0}

    async def nonmonotonic(candidate, final):
        return CalibrationPoint(candidate, points.get(round(candidate, 2), 1.0))

    with pytest.raises(CalibrationError) as error:
        await ContactForceCalibrator(
            target_force_N=30.0, maximum_candidate=0.02
        ).calibrate(nonmonotonic)
    assert error.value.code == "NON_CALIBRATABLE_CONTACT_RESPONSE"

    async def unreachable(candidate, final):
        return CalibrationPoint(candidate, candidate)

    with pytest.raises(CalibrationError) as error:
        await ContactForceCalibrator(
            target_force_N=30.0, maximum_candidate=0.1
        ).calibrate(unreachable)
    assert error.value.code == "NO_BRACKET"
