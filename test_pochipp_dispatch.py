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

    def test_search_and_registration_validation(self):
        base={"id":"now-register","site":"mynewgear","attempt":1,"operation":"pochipp_search","query":"BOSS SD-1"}
        validate(base)
        for query in ("", "https://example.com", "<script>", "one\ntwo"):
            with self.assertRaises(ValueError): validate({**base,"query":query})
        job={**base,"operation":"pochipp_register","slug":"boss-sd-1","title":"BOSS SD-1",
             "expected_title":"BOSS SD-1 Super Overdrive","itemcode":"shop:sku-1","approved":True}
        validate(job)
        for field,value in (("approved",False),("itemcode","https://example.com"),("site","minna")):
            with self.assertRaises(ValueError): validate({**job,field:value})
