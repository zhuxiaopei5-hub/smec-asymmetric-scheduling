import unittest
from smecsim.model import ADAPTIVE, Config, Network, Prediction, Predictor, Task, decide, drop_estimate


class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.cfg = Config(ordered_estimates=True)
        self.pred = Prediction(40, 20, 50, 0)

    def test_interpolation_and_scale(self):
        for backlog, weight, estimate in [(0, 0, 20), (10, 0, 20), (30, .5, 30),
                                          (50, 1, 40), (60, 1, 40)]:
            self.assertEqual(drop_estimate(ADAPTIVE, self.pred, 1.4, self.cfg, backlog),
                             (weight, estimate * 1.4))

    def test_decisions_and_boundary(self):
        task = Task(0, 0, 0, 100, 40, 1, 'short')
        def dispatch(b, free=2, pressure=True):
            return decide(task, 50, self.pred, ADAPTIVE, self.cfg, free, pressure, b)
        self.assertEqual(dispatch(10).cores, 2)
        self.assertEqual(dispatch(20, free=1).cores, 1)  # 25+25=50
        self.assertTrue(dispatch(20.01).drop)
        self.assertFalse(dispatch(50, pressure=False).drop)

    def test_prediction_and_validation(self):
        with self.assertRaises(ValueError):
            Config(backlog_high_ms=10)
        for scenario in Network.SCENARIOS:
            predictor = Predictor(Network(scenario, 10, self.cfg.duration_ms), self.cfg)
            for snap in predictor.snapshots:
                self.assertLessEqual(snap.low, snap.point)
                self.assertGreaterEqual(snap.high, snap.point)
                self.assertLess(predictor.at(snap.available_ms - .1).available_ms,
                                snap.available_ms)


class ReplayTests(unittest.TestCase):
    def test_common_prefix_and_resumed_suffix(self):
        from smecsim.study import LOW, POINT
        from smecsim.model import Simulator, generate_tasks
        from smecsim.replay import Replay
        cfg = Config(duration_ms=2500, ordered_estimates=True, backlog_low_ms=5, backlog_high_ms=30)
        tasks = generate_tasks(cfg, 1.1, 12)
        net = Network('switch', 12, cfg.duration_ms)
        pred = Predictor(net, cfg)
        reference = Simulator(cfg,tasks,net,pred,POINT)
        replay = Replay(tasks,net,pred,cfg)
        original = replay.simulate()
        self.assertTrue(replay.snapshots)
        for state, tid, backlog, _, free in replay.snapshots:
            outcome = original | replay.simulate(state)
            _, rows = reference.run(keep_once=tid)
            self.assertEqual(outcome,{r['task_id']:r['outcome']=='on_time' for r in rows})
            self.assertFalse(decide(tasks[tid],state[0],pred.at(state[0]),LOW,cfg,free,True,backlog).drop)

    def test_one_core_changes_feasibility_only(self):
        from smecsim.study import POINT
        from smecsim.availability import dispatch
        task = Task(0,0,0,100,40,1,'short')
        pred = Prediction(20,15,30,0)
        cfg = Config(ordered_estimates=True)
        args = (task,50,pred,POINT,cfg)
        self.assertEqual(decide(*args,1,True).cores,1)
        self.assertTrue(dispatch(*args,1,True,0).drop)
        self.assertEqual(dispatch(*args,2,True,0),decide(*args,2,True))
        self.assertFalse(dispatch(task,40,pred,POINT,cfg,1,True,0).drop)
