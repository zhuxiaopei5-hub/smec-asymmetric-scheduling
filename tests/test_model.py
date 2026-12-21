import unittest

from smecsim.model import Config, Network, POLICIES, Policy, Prediction, Predictor, Simulator, Task, decide, generate_tasks


class ConstantNetwork:
    def __init__(self, delay):
        self.delay = delay

    def downlink(self, now, scale):
        return self.delay * scale


class ConstantPredictor:
    def __init__(self, point, low=None, high=None):
        self.pred = Prediction(point, point if low is None else low,
                               point if high is None else high, -1)

    def at(self, now):
        return self.pred


class ModelTests(unittest.TestCase):
    def test_exact_deadline_and_core_accounting(self):
        cfg = Config(duration_ms=100, cores=2)
        task = Task(0, 0, 0, 50, 40, 1, 'short')
        result, rows = Simulator(cfg, [task], ConstantNetwork(10),
                                  ConstantPredictor(10), POLICIES[0]).run()
        self.assertEqual(result['on_time'], 1)
        self.assertEqual(rows[0]['response_ms'], 50)
        self.assertEqual(result['core_ms'], 40)

    def test_acceleration_is_not_free(self):
        cfg = Config(duration_ms=100, cores=2)
        task = Task(0, 0, 0, 60, 40, 1, 'short')
        _, ordinary = Simulator(cfg, [task], ConstantNetwork(20), ConstantPredictor(20), POLICIES[0]).run()
        result, fast = Simulator(cfg, [task], ConstantNetwork(20), ConstantPredictor(20), POLICIES[1]).run()
        self.assertEqual(fast[0]['cores'], 2)
        self.assertLess(fast[0]['compute_end_ms'], ordinary[0]['compute_end_ms'])
        self.assertGreater(result['core_ms'], task.work_ms)

    def test_conservative_drop_can_reject_locally_feasible_task(self):
        cfg = Config(duration_ms=200, cores=3)
        tasks = [Task(0, 0, 0, 200, 100, 1, 'long'),
                 Task(1, 1, 1, 70, 32, 1, 'short')]
        pred = ConstantPredictor(30, 10, 60)
        uniform = next(p for p in POLICIES if p.name == 'High-High')
        asymmetric = next(p for p in POLICIES if p.name == 'High-Low')
        a, _ = Simulator(cfg, tasks, ConstantNetwork(10), pred, uniform).run()
        b, _ = Simulator(cfg, tasks, ConstantNetwork(10), pred, asymmetric).run()
        self.assertEqual(a['locally_rescuable_drops'], 1)
        self.assertEqual(a['on_time'], 1)
        self.assertEqual(b['on_time'], 2)
        self.assertEqual(a['arrived'], a['on_time'] + a['late'] + a['dropped'])

    def test_future_probe_does_not_change_past_forecasts(self):
        class ChangedFuture:
            def __init__(self, later):
                self.later = later

            def unit_delay(self, time):
                return 12 if time < 300 else self.later

        cfg = Config(duration_ms=1000, feedback_delay_ms=20)
        a, b = Predictor(ChangedFuture(70), cfg), Predictor(ChangedFuture(120), cfg)
        for now in [0, 200, 299, 300, 319]:
            self.assertEqual(a.at(now), b.at(now))
            self.assertLessEqual(a.at(now).available_ms, now)
        # One outlier can legitimately leave median / q90 unchanged. After
        # enough delivered observations the two future histories must diverge.
        self.assertNotEqual(a.at(520), b.at(520))

    def test_all_policies_use_identical_compute_feasibility_rule(self):
        task = Task(0, 0, 0, 75, 40, 1, 'short')
        pred = Prediction(30, 30, 30, -1)
        cfg = Config()
        decisions = [decide(task, 5, pred, p, cfg, 2, True) for p in POLICIES[1:6]]
        self.assertTrue(all(d == decisions[0] for d in decisions))

    def test_capacity_conservation_drain_and_reproducibility(self):
        cfg = Config(duration_ms=1500, cores=4)
        tasks = generate_tasks(cfg, 1.3, 8)
        network = Network('switch', 8, cfg.duration_ms)
        pred = Predictor(network, cfg)
        for policy in POLICIES:
            sim = Simulator(cfg, tasks, network, pred, policy)
            a, rows = sim.run()
            self.assertEqual((a, rows), sim.run())
            self.assertEqual(a['arrived'], len(tasks))
            self.assertLessEqual(a['peak_busy_cores'], cfg.cores)
            self.assertLessEqual(a['core_utilization'], 1 + 1e-10)
            events = []
            expected_core_ms = 0
            for row in rows:
                if row['start_ms'] is not None:
                    events.extend([(row['start_ms'], row['cores']),
                                   (row['compute_end_ms'], -row['cores'])])
                    expected_core_ms += (row['compute_end_ms'] - row['start_ms']) * row['cores']
            busy = 0
            for _, change in sorted(events):  # Releases first at equal timestamps.
                busy += change
                self.assertGreaterEqual(busy, 0)
                self.assertLessEqual(busy, cfg.cores)
            self.assertEqual(busy, 0)
            self.assertAlmostEqual(expected_core_ms, a['core_ms'])

    def test_simultaneous_arrivals_dispatch_by_edf(self):
        cfg = Config(duration_ms=300, cores=2)
        tasks = [Task(0, 0, 0, 200, 40, 1, 'long'),
                 Task(1, 0, 0, 150, 40, 1, 'long'),
                 Task(2, 0, 0, 100, 40, 1, 'short')]
        _, rows = Simulator(cfg, tasks, ConstantNetwork(1), ConstantPredictor(1), POLICIES[0]).run()
        self.assertEqual(rows[2]['start_ms'], 0)
        self.assertEqual(rows[1]['start_ms'], 0)
        self.assertEqual(rows[0]['start_ms'], 40)

    def test_expired_tasks_are_failure_in_denominator(self):
        cfg = Config(duration_ms=100, cores=2)
        task = Task(0, 0, 60, 50, 40, 1, 'short')
        result, rows = Simulator(cfg, [task], ConstantNetwork(1), ConstantPredictor(1), POLICIES[0]).run()
        self.assertEqual(result['arrived'], 1)
        self.assertEqual(result['on_time_rate'], 0)
        self.assertEqual(result['dropped'], 1)
        self.assertEqual(rows[0]['drop_reason'], 'expired')


if __name__ == '__main__':
    unittest.main()
