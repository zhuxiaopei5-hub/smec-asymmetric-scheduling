import unittest
from tempfile import TemporaryDirectory
from pathlib import Path
from dataclasses import replace
from smecsim.vehicle import Vehicle,capacity,CFG,Predictor
from smecsim.compute_robust import limits

class TestVehicleReplay(unittest.TestCase):
    def test_budget_prefix(self):
        self.assertEqual(capacity(60000,100), limits(100,'dynamic'))
        self.assertEqual(capacity(39900,101),[x for x in limits(101,'dynamic') if x[0]<39900])
    def test_failed_radio_and_lag(self):
        with TemporaryDirectory() as tmp:
            file=Path(tmp)/'radio'
            file.write_text('1 2 24 36\n-1 -1 0 0\n1 2 24 36\n')
            net=Vehicle(file,8)
            self.assertEqual(net.unit_delay(49.9),9)
            self.assertEqual(net.unit_delay(50.),28)
            self.assertEqual(net.downlink(25,1.4),9*1.4)
            self.assertGreater(net.downlink(50.,1),150)
            self.assertLess(net.ul[1],0)
            predictor=Predictor(net,replace(CFG,duration_ms=100,feedback_delay_ms=30,warmup_ms=0))
            self.assertEqual(predictor.at(29.999).point,15)
            self.assertEqual(predictor.at(30).point,9)
            self.assertEqual(predictor.at(79.999).point,9)
            self.assertEqual(predictor.at(80).point,18.5)

if __name__=='__main__': unittest.main()
