import unittest
from dispatch import validate
class PochippDispatchTest(unittest.TestCase):
    def test_probe_only_mynewgear(self):
        job = {"id":"now-probe","site":"mynewgear","operation":"pochipp_probe","attempt":1}
        validate(job)
        for site in ("trunkroom","minna"):
            with self.assertRaises(ValueError):
                validate({**job,"site":site})
        with self.assertRaises(ValueError):
            validate({**job,"post_id":1293})
        with self.assertRaises(ValueError):
            validate({**job,"attempt":0})
