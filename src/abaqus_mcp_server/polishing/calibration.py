"""Protected contact-force bracketing and secant/bisection calibration."""

from __future__ import annotations

import inspect
import math
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Awaitable, Callable


class CalibrationError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class CalibrationPhase(StrEnum):
    PREVIEW = "PREVIEW"
    VALIDATE_BASE_MODEL = "VALIDATE_BASE_MODEL"
    ZERO_CHECK = "ZERO_CHECK"
    SEARCH_CONTACT = "SEARCH_CONTACT"
    BUILD_BRACKET = "BUILD_BRACKET"
    ITERATE = "ITERATE"
    FINAL_VERIFY = "FINAL_VERIFY"
    CONVERGED = "CONVERGED"
    FAILED = "FAILED"


@dataclass(frozen=True)
class CalibrationPoint:
    candidate: float
    force_N: float
    contact_area_mm2: float = 1.0
    converged: bool = True
    job_id: str | None = None
    metrics: dict[str, Any] | None = None


Evaluator = Callable[[float, bool], CalibrationPoint | Awaitable[CalibrationPoint]]


class ContactForceCalibrator:
    def __init__(
        self,
        *,
        target_force_N: float,
        absolute_tolerance_N: float = 0.5,
        relative_tolerance_pct: float = 3.0,
        maximum_candidate: float = 2.0,
        maximum_force_N: float = 1000.0,
        maximum_jobs: int = 24,
        maximum_failures: int = 4,
        jump_force_N: float = 1000.0,
        jump_ratio: float = 20.0,
    ) -> None:
        numeric = (
            target_force_N,
            absolute_tolerance_N,
            relative_tolerance_pct,
            maximum_candidate,
            maximum_force_N,
            jump_force_N,
            jump_ratio,
        )
        if any(
            isinstance(value, bool)
            or not math.isfinite(float(value))
            or float(value) <= 0
            for value in numeric
        ):
            raise ValueError("calibration limits must be positive finite numbers")
        self.target_force_N = float(target_force_N)
        self.absolute_tolerance_N = float(absolute_tolerance_N)
        self.relative_tolerance_pct = float(relative_tolerance_pct)
        self.maximum_candidate = float(maximum_candidate)
        self.maximum_force_N = float(maximum_force_N)
        self.maximum_jobs = int(maximum_jobs)
        self.maximum_failures = int(maximum_failures)
        self.jump_force_N = float(jump_force_N)
        self.jump_ratio = float(jump_ratio)
        self.points: list[CalibrationPoint] = []
        self.cache: dict[float, CalibrationPoint] = {}
        self.cache_hits = 0
        self.failures = 0
        self.phase = CalibrationPhase.PREVIEW

    def _within_tolerance(self, force: float) -> bool:
        error = abs(force - self.target_force_N)
        return error <= self.absolute_tolerance_N or (
            100.0 * error / self.target_force_N <= self.relative_tolerance_pct
        )

    async def _evaluate(
        self, evaluator: Evaluator, candidate: float, *, final: bool = False
    ) -> CalibrationPoint:
        key = round(candidate, 12)
        if not final and key in self.cache:
            self.cache_hits += 1
            return self.cache[key]
        if len(self.points) >= self.maximum_jobs:
            raise CalibrationError("MAX_JOBS_EXCEEDED", "maximum calibration jobs reached")
        result = evaluator(candidate, final)
        point = await result if inspect.isawaitable(result) else result
        if not isinstance(point, CalibrationPoint):
            raise CalibrationError("INVALID_EVALUATOR_RESULT", "evaluator returned invalid data")
        if not math.isfinite(point.force_N) or point.force_N < 0:
            raise CalibrationError("INVALID_FORCE", "force must be finite and nonnegative")
        if not point.converged:
            self.failures += 1
            if self.failures > self.maximum_failures:
                raise CalibrationError("MAX_SOLVER_FAILURES", "too many failed candidate jobs")
        self.points.append(point)
        if not final:
            self.cache[key] = point
        return point

    def _detect_bad_response(self, ordered: list[CalibrationPoint]) -> None:
        valid = [point for point in ordered if point.converged]
        for previous, current in zip(valid, valid[1:]):
            if current.candidate > previous.candidate and current.force_N + 1e-9 < previous.force_N:
                raise CalibrationError(
                    "NON_CALIBRATABLE_CONTACT_RESPONSE",
                    "force response is non-monotonic",
                )
            if (
                previous.force_N <= max(0.1, 0.01 * self.target_force_N)
                and current.force_N >= self.jump_force_N
            ):
                raise CalibrationError(
                    "NON_CALIBRATABLE_CONTACT_RESPONSE",
                    "force response has a zero-to-high-force discontinuity",
                )
            if (
                previous.force_N > 0
                and current.force_N / previous.force_N > self.jump_ratio
                and current.force_N > 2.0 * self.target_force_N
            ):
                raise CalibrationError(
                    "NON_CALIBRATABLE_CONTACT_RESPONSE",
                    "adjacent force ratio exceeds the jump limit",
                )

    async def calibrate(
        self,
        evaluator: Evaluator,
        *,
        initial_step: float = 0.01,
    ) -> dict[str, Any]:
        self.phase = CalibrationPhase.ZERO_CHECK
        zero = await self._evaluate(evaluator, 0.0)
        if zero.force_N > max(self.absolute_tolerance_N, 0.1 * self.target_force_N):
            raise CalibrationError(
                "INITIAL_INTERFERENCE_OR_PRELOAD_ERROR",
                "zero-load force is not near zero",
            )

        self.phase = CalibrationPhase.SEARCH_CONTACT
        low = zero
        candidate = initial_step
        high: CalibrationPoint | None = None
        while candidate <= self.maximum_candidate + 1e-12:
            point = await self._evaluate(evaluator, candidate)
            ordered = sorted(self.points, key=lambda item: item.candidate)
            self._detect_bad_response(ordered)
            if point.force_N > self.maximum_force_N:
                raise CalibrationError("MAX_FORCE_EXCEEDED", "candidate exceeded force limit")
            if point.force_N >= self.target_force_N:
                high = point
                break
            if point.converged:
                low = point
            candidate *= 2.0
        if high is None:
            raise CalibrationError("NO_BRACKET", "target force is unreachable within limits")

        self.phase = CalibrationPhase.ITERATE
        best = min((low, high), key=lambda point: abs(point.force_N - self.target_force_N))
        while not self._within_tolerance(best.force_N):
            denominator = high.force_N - low.force_N
            if denominator > 1e-12:
                proposal = low.candidate + (
                    (self.target_force_N - low.force_N)
                    * (high.candidate - low.candidate)
                    / denominator
                )
            else:
                proposal = (low.candidate + high.candidate) / 2.0
            margin = 0.05 * (high.candidate - low.candidate)
            if not (low.candidate + margin < proposal < high.candidate - margin):
                proposal = (low.candidate + high.candidate) / 2.0
            point = await self._evaluate(evaluator, proposal)
            self._detect_bad_response(sorted(self.points, key=lambda item: item.candidate))
            if not point.converged:
                proposal = (low.candidate + high.candidate) / 2.0
                point = await self._evaluate(evaluator, proposal)
            if point.force_N < self.target_force_N:
                low = point
            else:
                high = point
            best = min((best, point), key=lambda item: abs(item.force_N - self.target_force_N))

        self.phase = CalibrationPhase.FINAL_VERIFY
        final = await self._evaluate(evaluator, best.candidate, final=True)
        if not final.converged or not self._within_tolerance(final.force_N):
            raise CalibrationError(
                "FINAL_VERIFY_FAILED", "independent final job did not meet tolerance"
            )
        self.phase = CalibrationPhase.CONVERGED
        return {
            "status": self.phase.value,
            "candidate": final.candidate,
            "force_N": final.force_N,
            "job_id": final.job_id,
            "iterations": len(self.points) - 1,
            "cache_hits": self.cache_hits,
            "failed_jobs": self.failures,
            "points": [
                {
                    "candidate": point.candidate,
                    "force_N": point.force_N,
                    "contact_area_mm2": point.contact_area_mm2,
                    "converged": point.converged,
                    "job_id": point.job_id,
                }
                for point in self.points
            ],
            "final_independent": True,
            "metrics": final.metrics or {},
        }
