import unittest
from unittest.mock import patch
from analyzer import ANALYZER_VERSION
from run_analysis import merge_inventory, select_targets, make_document, group_targets, update_group

def disk(i, status="pending", fmt="ATR", path=None):
    return {"id":str(i),"path":path or f"Holmes 1/Disk {i}.atr","url":f"https://langesite.com/Holmes/{i}.atr","format":fmt,"status":status,"files":[]}

class TestRunAnalysis(unittest.TestCase):
    def setUp(self):
        self.records = [disk(1),disk(2,"error"),disk(3,"indexed"),disk(4,"unsupported","DCM"),disk(5,path="Holmes 2/Action/DEMO.ATR")]
    def test_pending(self):
        self.assertEqual([d["id"] for d in select_targets(self.records,"pending","","all")],["1","5"])
    def test_retry_excludes_pending(self):
        self.assertEqual([d["id"] for d in select_targets(self.records,"retry-errors","","all")],["2"])
    def test_literal_filter(self):
        self.assertEqual([d["id"] for d in select_targets(self.records,"pending","Holmes 2/action","all")],["5"])
        self.assertEqual(select_targets(self.records,"pending",".*","all"),[])
    def test_rescan(self):
        self.assertEqual([d["id"] for d in select_targets(self.records,"rescan-match","disk 3","all")],["3"])
        with self.assertRaises(ValueError):select_targets(self.records,"rescan-match","","all")
    def test_batch(self):
        self.assertEqual(len(select_targets(self.records,"pending","","1")),1)
    def test_merge(self):
        items=[{k:v for k,v in d.items() if k not in ("status","files")} for d in self.records]
        prior={"schema":1,"analyzer_version":ANALYZER_VERSION,"disks":self.records}
        self.assertEqual(merge_inventory(items,prior)[2]["status"],"indexed")
        with self.assertRaises(ValueError):merge_inventory(items[:2],prior)
    def test_summary(self):
        doc=make_document(self.records,5)
        self.assertEqual(doc["summary"]["disks"],5)
        self.assertEqual(doc["summary"]["statuses"]["pending"],2)
    def test_version_migration(self):
        d=disk(1,"unrecognized")
        prior={"schema":1,"analyzer_version":"1.0.0","disks":[d]}
        result=merge_inventory([d],prior)
        self.assertEqual(result[0]["analysis_version"],"1.0.0")
        self.assertEqual(len(select_targets(result,"reanalyze-unrecognized","","all")),1)
    def test_second_pass_groups_and_resume(self):
        ds=[disk(i,"unrecognized") for i in range(4)]
        ds[0]["sha256"]=ds[1]["sha256"]="same"
        ds[3]["analysis_version"]=ANALYZER_VERSION
        targets=select_targets(ds,"reanalyze-unrecognized","","1")
        self.assertEqual(len(targets),2)
        groups=group_targets(targets,"reanalyze-unrecognized")
        self.assertEqual(len(groups),1)
        self.assertEqual(update_group(groups[0],{"sha256":"same","status":"boot_candidate","files":[]}),2)
        self.assertEqual(ds[1]["reused_from"],ds[0]["path"])
        self.assertEqual(len(select_targets(ds,"reanalyze-unrecognized","","all")),1)
    def test_changed_duplicate_no_propagation(self):
        a,b=disk(1,"unrecognized"),disk(2,"unrecognized")
        a["sha256"]=b["sha256"]="old"
        self.assertEqual(update_group([a,b],{"sha256":"changed","status":"unrecognized","files":[]}),1)
        self.assertEqual(b["sha256"],"old")
        self.assertNotIn("analysis_version",b)

if __name__ == "__main__":unittest.main()
