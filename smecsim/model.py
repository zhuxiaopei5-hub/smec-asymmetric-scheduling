from __future__ import annotations

from bisect import bisect_right
from collections import deque
from dataclasses import dataclass
import heapq
import math
import random
from statistics import median


def quantile(values, probability):
    if not values:
        raise ValueError("A quantile needs observations")
    ordered = sorted(values)
    position = (len(ordered) - 1) * probability
    lower = int(position)
    fraction = position - lower
    return ordered[lower] * (1 - fraction) + ordered[min(lower + 1, len(ordered) - 1)] * fraction


@dataclass(frozen=True)
class Config:
    duration_ms: float = 10_000
    cores: int = 4
    boost_speed: float = 1.6
    urgency_fraction: float = 0.1
    probe_interval_ms: float = 50
    feedback_delay_ms: float = 20
    warmup_ms: float = 2_000
    point_window: int = 10
    error_window: int = 40
    low_quantile: float = 0.1
    high_quantile: float = 0.9

    ordered_estimates: bool = False  # Keep the v0.1 pilot reproducible.
    backlog_low_ms: float = 10
    backlog_high_ms: float = 50

    def __post_init__(self):
        if not 0 <= self.backlog_low_ms < self.backlog_high_ms < math.inf:
            raise ValueError("Backlog thresholds require 0 <= low < high < infinity")
        if self.duration_ms <= 0 or self.cores < 2:
            raise ValueError("Positive duration and at least two cores required")
        if not 1 < self.boost_speed < 2:
            raise ValueError("Two-core boost must be faster but sublinear: 1 < speed < 2")
        if self.probe_interval_ms <= 0 or self.feedback_delay_ms < 0 or self.warmup_ms < 0:
            raise ValueError("Invalid probe timing")
        if self.point_window < 1 or self.error_window < 1:
            raise ValueError("History windows must be positive")
        if not 0 <= self.low_quantile < self.high_quantile <= 1:
            raise ValueError("Invalid quantile probabilities")


@dataclass(frozen=True)
class Policy:
    name: str
    acceleration: str | None
    dropping: str | None


POLICIES = (
    Policy("EDF", None, None),
    Policy("Point-Point", "point", "point"),
    Policy("High-Point", "high", "point"),
    Policy("Point-Low", "point", "low"),
    Policy("High-High", "high", "high"),
    Policy("High-Low", "high", "low"),
    Policy("High-NoDrop", "high", None),
)


@dataclass(frozen=True)
class Task:
    task_id: int
    generated_ms: float
    edge_arrival_ms: float
    slo_ms: float
    work_ms: float  # Known, calibrated one-core processing demand in this model.
    response_scale: float
    task_class: str

    @property
    def deadline_ms(self):
        return self.generated_ms + self.slo_ms


ADAPTIVE = Policy("High-Adaptive", "high", "adaptive")


class Network:
    """Exogenous downlink trace. Decisions cannot access this object's truth."""

    SCENARIOS = ("stable", "spike", "congestion", "switch")

    def __init__(self, scenario: str, seed: int, duration_ms: float):
        if scenario not in self.SCENARIOS:
            raise ValueError(scenario)
        self.scenario = scenario
        self.seed = seed
        self.duration_ms = duration_ms
        rng = random.Random(seed + 74_491)
        self.states = []
        bad = False
        # Far longer than the maximum drain needed for generated workloads.
        for _ in range(math.ceil((duration_ms * 5 + 30_000) / 200)):
            if bad:
                bad = rng.random() >= 0.35
            else:
                bad = rng.random() < 0.12
            self.states.append(bad)

    def unit_delay(self, time_ms: float):
        extra = 0.0
        if time_ms >= 0:
            if self.scenario == "spike":
                phase = (time_ms + self.seed * 37) % 1_200
                extra = 50.0 if 400 <= phase < 600 else 0.0
            elif self.scenario == "congestion":
                ramp = (time_ms / self.duration_ms - 0.35) / 0.30
                extra = 45 * min(1, max(0, ramp))
            elif self.scenario == "switch":
                index = min(int(time_ms // 200), len(self.states) - 1)
                extra = 45.0 if self.states[index] else 0.0
        # Fixed global 10 ms bins, shared by every policy. No policy-dependent RNG.
        bucket = math.floor(time_ms / 10)
        rng = random.Random((self.seed + 1) * 1_000_003 + bucket)
        return max(1.0, 12.0 + extra + rng.gauss(0, 2))

    def downlink(self, time_ms: float, response_scale: float):
        return self.unit_delay(time_ms) * response_scale


@dataclass(frozen=True)
class Prediction:
    point: float
    low: float
    high: float
    available_ms: float

    def get(self, kind: str, response_scale: float):
        return getattr(self, kind) * response_scale


class Predictor:
    """Forecast snapshots indexed by when probe feedback became available.

    Each residual uses the forecast made at probe *send* time. No future probe
    or task-completion outcome is available to a policy. Probing is independent
    of task completion, avoiding policy-dependent survivor feedback.
    """

    def __init__(self, network: Network, cfg: Config):
        self.snapshots = []
        self.times = []
        self.probe_log = []
        history = deque(maxlen=cfg.point_window)
        errors = deque(maxlen=cfg.error_window)
        point = 15.0  # Shared prior, not read from the true trace.
        pending = []
        serial = 0
        count = math.ceil((cfg.duration_ms + cfg.warmup_ms) / cfg.probe_interval_ms) + 1
        for k in range(count):
            sent = -cfg.warmup_ms + k * cfg.probe_interval_ms
            heapq.heappush(pending, (sent, 1, serial, "send", None))
            serial += 1
        while pending:
            now, _, _, kind, payload = heapq.heappop(pending)
            if kind == "send":
                actual = network.unit_delay(now)
                # A normalized one-way observation with a fixed reporting lag.
                # This abstracts SMEC probing; it is not its full timing protocol.
                heapq.heappush(pending, (now + cfg.feedback_delay_ms, 0, serial,
                                         "feedback", (now, point, actual)))
                serial += 1
            else:
                sent, forecast, actual = payload
                errors.append(actual - forecast)
                history.append(actual)
                point = median(history)
                low = max(0.1, point + quantile(errors, cfg.low_quantile))
                high = max(low, point + quantile(errors, cfg.high_quantile))
                if cfg.ordered_estimates:
                    low, high = min(point, low), max(point, high)
                prediction = Prediction(point, low, high, now)
                self.snapshots.append(prediction)
                self.times.append(now)
                self.probe_log.append(dict(sent_ms=sent, feedback_ms=now,
                                           forecast_at_send=forecast, observed_ms=actual,
                                           point=point, low=low, high=high))

    def at(self, now: float):
        index = bisect_right(self.times, now) - 1
        if index < 0:
            return Prediction(15, 15, 15, float("-inf"))
        return self.snapshots[index]


def generate_tasks(cfg: Config, load: float, seed: int):
    if load <= 0:
        raise ValueError("Load must be positive")
    # 60% short: 36 core-ms, 40% long: 64 core-ms. Load is offered one-core work.
    mean_work = 0.6 * 36 + 0.4 * 64
    rate_per_ms = cfg.cores * load / mean_work
    arrivals = random.Random(seed + 4_111)
    classes = random.Random(seed + 91_007)
    uplinks = random.Random(seed + 18_013)
    generated = 0.0
    tasks = []
    while True:
        generated += arrivals.expovariate(rate_per_ms)
        if generated >= cfg.duration_ms:
            break
        short = classes.random() < 0.6
        uplink = max(1.0, uplinks.gauss(12, 3))
        tasks.append(Task(len(tasks), generated, generated + uplink,
                          100 if short else 150, 36 if short else 64,
                          1.0 if short else 1.4, "short" if short else "long"))
    return tasks


@dataclass(frozen=True)
class Decision:
    drop: bool
    cores: int
    reason: str = ""


def drop_estimate(policy, prediction, scale, cfg, backlog_ms):
    if not policy.dropping:
        return None, None
    if policy.dropping != "adaptive":
        return None, prediction.get(policy.dropping, scale)
    if not cfg.ordered_estimates:
        raise ValueError("Adaptive requires v0.2 ordered estimates")
    width = cfg.backlog_high_ms - cfg.backlog_low_ms
    weight = min(1.0, max(0.0, (backlog_ms - cfg.backlog_low_ms) / width))
    estimate = (1 - weight) * prediction.low + weight * prediction.point
    return weight, estimate * scale


def decide(task: Task, now: float, prediction: Prediction, policy: Policy,
           cfg: Config, free_cores: int, under_pressure: bool, backlog_ms=0.0):
    """Only scheduler-visible inputs. No actual future delays or RNG here."""
    if free_cores < 1:
        raise ValueError("Decisions are made only when at least one core is free")
    if now >= task.deadline_ms:
        return Decision(True, 0, "expired")
    if policy.dropping and under_pressure:
        # The same optimistic processing lower estimate for *every* dropping
        # policy. It ignores waiting for two cores, so cannot prove infeasibility.
        fastest_compute = task.work_ms / cfg.boost_speed
        _, estimate = drop_estimate(policy, prediction, task.response_scale, cfg, backlog_ms)
        finish = now + fastest_compute + estimate
        if finish > task.deadline_ms:
            return Decision(True, 0, "predicted_infeasible")
    cores = 1
    if policy.acceleration and free_cores >= 2:
        slack = task.deadline_ms - now - task.work_ms - prediction.get(policy.acceleration, task.response_scale)
        if slack < cfg.urgency_fraction * task.slo_ms:
            cores = 2
    return Decision(False, cores)


class Simulator:
    def __init__(self, cfg: Config, tasks: list[Task], network: Network,
                 predictor: Predictor, policy: Policy):
        self.cfg, self.tasks = cfg, tasks
        self.network, self.predictor, self.policy = network, predictor, policy

    def run(self, *, keep_once=None):
        cfg = self.cfg
        events = []
        serial = 0
        for task in self.tasks:
            heapq.heappush(events, (task.edge_arrival_ms, serial, "arrival", task))
            serial += 1
        queue = []
        busy = 0
        records = {}
        total_core_ms = wasted_core_ms = boosted_core_ms = 0.0
        queue_max = peak_busy = 0
        final_time = 0.0
        while events:
            now = events[0][0]
            final_time = now
            # Batch simultaneous arrivals and completions before EDF dispatch.
            while events and events[0][0] == now:
                _, _, kind, payload = heapq.heappop(events)
                if kind == "arrival":
                    task = payload
                    heapq.heappush(queue, (task.deadline_ms, task.task_id, task))
                    records[task.task_id] = dict(task_id=task.task_id, task_class=task.task_class,
                        generated_ms=task.generated_ms, edge_arrival_ms=task.edge_arrival_ms,
                        deadline_ms=task.deadline_ms, work_ms=task.work_ms,
                        start_ms=None, compute_end_ms=None, response_ms=None, drop_ms=None,
                        cores=0, point_ms=None, low_ms=None, high_ms=None,
                        outcome="pending", drop_reason="", locally_rescuable=False)
                elif kind == "compute_done":
                    task, allocated, start, prediction = payload
                    busy -= allocated
                    # True future downlink is accessed only by the environment
                    # after compute finishes, never by decide().
                    downlink = self.network.downlink(now, task.response_scale)
                    response = now + downlink
                    rec = records[task.task_id]
                    rec.update(compute_end_ms=now, actual_downlink_ms=downlink,
                               interval_covered=prediction.low * task.response_scale <= downlink <= prediction.high * task.response_scale)
                    core_ms = (now - start) * allocated
                    rec["core_ms"] = core_ms
                    total_core_ms += core_ms
                    if allocated == 2:
                        boosted_core_ms += core_ms
                    if response > task.deadline_ms:
                        wasted_core_ms += core_ms
                    heapq.heappush(events, (response, serial, "response", task))
                    serial += 1
                else:
                    task = payload
                    records[task.task_id].update(response_ms=now,
                        outcome="on_time" if now <= task.deadline_ms else "late")
            queue_max = max(queue_max, len(queue))
            while queue and busy < cfg.cores:
                _, _, task = heapq.heappop(queue)
                free = cfg.cores - busy
                prediction = self.predictor.at(now)
                pressure = busy > 0 or bool(queue)
                # EDF has already removed the candidate. Running jobs are excluded.
                work = sum(other.work_ms for _, _, other in queue)
                backlog = work / cfg.cores
                alpha, estimate = drop_estimate(self.policy, prediction, task.response_scale,
                                                cfg, backlog)
                policy = self.policy
                if task.task_id == keep_once:
                    policy = Policy("KeepOnce", policy.acceleration, None)
                decision = decide(task, now, prediction, policy, cfg, free, pressure, backlog)
                rec = records[task.task_id]
                rec.update(decision_ms=now, free_cores=free, queue_work=work,
                           backlog_ms=backlog, alpha=alpha, n_drop_ms=estimate,
                           under_pressure=pressure, core_ms=0.0, point_ms=prediction.point * task.response_scale,
                           low_ms=prediction.low * task.response_scale,
                           high_ms=prediction.high * task.response_scale,
                           prediction_available_ms=prediction.available_ms)
                if decision.drop:
                    # Evaluation-only local counterfactual: starting *now* with
                    # currently free cores. Not a guarantee of global benefit.
                    fastest_cores = 2 if free >= 2 else 1
                    runtime = task.work_ms / (cfg.boost_speed if fastest_cores == 2 else 1)
                    earliest_end = now + runtime
                    potential_response = earliest_end + self.network.downlink(earliest_end, task.response_scale)
                    rec.update(outcome="dropped", drop_ms=now, drop_reason=decision.reason,
                               locally_rescuable=potential_response <= task.deadline_ms)
                    continue
                runtime = task.work_ms / (cfg.boost_speed if decision.cores == 2 else 1)
                busy += decision.cores
                peak_busy = max(peak_busy, busy)
                assert busy <= cfg.cores
                rec.update(start_ms=now, cores=decision.cores)
                heapq.heappush(events, (now + runtime, serial, "compute_done",
                                       (task, decision.cores, now, prediction)))
                serial += 1
        assert busy == 0 and not queue
        rows = [records[i] for i in sorted(records)]
        assert all(r['outcome'] != 'pending' for r in rows)
        n = len(rows)
        def count(outcome):
            return sum(r['outcome'] == outcome for r in rows)
        executed = [r for r in rows if r['start_ms'] is not None]
        on_time, late, dropped = count('on_time'), count('late'), count('dropped')
        assert on_time + late + dropped == n
        span = max(final_time, cfg.duration_ms)
        metrics = dict(policy=self.policy.name, arrived=n, on_time=on_time, late=late,
            dropped=dropped, on_time_rate=on_time / n if n else 0,
            drop_rate=dropped / n if n else 0,
            locally_rescuable_drops=sum(r['locally_rescuable'] for r in rows),
            locally_rescuable_drop_rate=sum(r['locally_rescuable'] for r in rows) / n if n else 0,
            core_ms=total_core_ms, wasted_core_ms=wasted_core_ms,
            wasted_core_fraction=wasted_core_ms / total_core_ms if total_core_ms else 0,
            boosted_core_fraction=boosted_core_ms / total_core_ms if total_core_ms else 0,
            core_utilization=total_core_ms / (cfg.cores * span),
            executed_interval_coverage=sum(r['interval_covered'] for r in executed) / len(executed) if executed else 0,
            short_on_time_rate=sum(r['outcome'] == 'on_time' for r in rows if r['task_class'] == 'short') / max(1, sum(r['task_class'] == 'short' for r in rows)),
            long_on_time_rate=sum(r['outcome'] == 'on_time' for r in rows if r['task_class'] == 'long') / max(1, sum(r['task_class'] == 'long' for r in rows)),
            peak_busy_cores=peak_busy, max_queue_length=queue_max, drained_until_ms=final_time)
        return metrics, rows
