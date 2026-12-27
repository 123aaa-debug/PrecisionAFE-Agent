"""Archive isolation and netlist regeneration, independent of local EDA availability."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from component_pool import blank_board, inventory, sheet
from native_cache import _rows
from review_cases import main


def records(*rows):
    return "\n".join(json.dumps(h,separators=(",",":"))+"||"+json.dumps(b,separators=(",",":"))+"|"
                     for h,b in rows)


class LocalComponents(unittest.TestCase):
    def test_blank_board_drops_old_electrical_data(self):
        text = records(({"type":"DOCHEAD"},{"docType":"PCB"}),
                       ({"type":"META"},{"board":"b"}),
                       *(({"type":kind},{"netName":"OLD"}) for kind in
                         ("NET","PAD_NET","LINE","COMPONENT","POUR","PAD","VIA","ATTR")))
        self.assertNotIn("OLD",blank_board(text))
        self.assertIn("META",blank_board(text))

    def test_pool_duplicates_clean_instances_only(self):
        text = records(({"type":"DOCHEAD"},{"docType":"SCH_PAGE"}),
                       ({"type":"COMPONENT","id":"frame"},{"partId":"frame"}),
                       ({"type":"COMPONENT","id":"old"},{"partId":"unwanted"}),
                       ({"type":"ATTR"},{"parentId":"old","key":"Designator","value":"R9"}),
                       ({"type":"WIRE"},{"id":"old-signal"}))
        attrs = [({"type":"ATTR"},{"key":k,"value":v,"x":1,"y":1}) for k,v in
                 [("Designator","R5"),("Unique ID","gge9")]]
        instance = ({"type":"COMPONENT","id":"from-source"},{"x":0,"y":0},attrs)
        stock = {("C21190","R",0):(instance,{},dict(reference="R5"))}
        untouched = copy.deepcopy(stock)
        data = {}
        parts = [[r,"C21190",x,200,{"1":"NEW","2":"GND"}] for r,x in (("R1",100),("R2",300))]
        result,ids = sheet(text,parts,stock,data)
        self.assertEqual(stock,untouched)
        self.assertEqual(len(set(ids.values())),2)
        self.assertNotIn("old-signal",result)
        self.assertNotIn("unwanted",result)
        _,rows = _rows(result,"SCH_PAGE")
        self.assertEqual({b["value"] for a,b in rows if b.get("key")=="Unique ID"},{"gge1","gge2"})
        self.assertEqual({b["x"] for a,b in rows if b.get("key")=="Designator"},{101,301})
        with self.assertRaises(ValueError):
            sheet(text,[parts[0]+[180]],stock,{})
        with self.assertRaises(ValueError):
            sheet(text,[["R1","C99999",100,200,{}]],stock,{})

    def test_unverified_inventory_and_overwrite_rejected(self):
        with TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d/"eda-check.json").write_text('{"netlistVerified":false}',"utf8")
            with self.assertRaises(ValueError):
                inventory([d])
            entry = d/"index.html"
            entry.write_text("keep","utf8")
            with self.assertRaises(ValueError):
                main(entry,"case")
            self.assertEqual(entry.read_text("utf8"),"keep")

