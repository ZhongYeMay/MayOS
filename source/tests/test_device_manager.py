#!/usr/bin/python3 -I
import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"linux/apps"))
from mayos_devices import state, name, matches, identity, snapshot, device_summary, HP5_MODULES, PUBLIC_DRIVERS


class Fake:
    def __init__(self, x):
        self.value = json.dumps(x).encode("ascii")
    def may_devices(self, buf, size):
        if len(self.value) >= size:
            return -1
        buf.value = self.value
        return len(self.value)


class Devices(unittest.TestCase):
    def setUp(self):
        self.row = dict(key="1:1", bus="PCI", model="8086:2668", kind=4,
                        binding=1, transport=0, trusted=1, firmware=0, hint=1,
                        driver="", candidate="snd_hda_intel")

    def test_filters(self):
        self.assertTrue(matches(self.row, "   HDA  "))
        self.assertTrue(matches(self.row, "8086 PCI 音频"))
        self.assertFalse(matches(self.row, "usb"))
        self.assertEqual(name({**self.row, "bus":"USB", "kind":0}), "USB 存储")

    def test_no_assumptions(self):
        for hint in range(4):
            label = state({**self.row,"hint":hint})[0]
            self.assertNotIn("固件",label)
            self.assertNotIn("已绑定",label)
        self.assertEqual(state({**self.row,"trusted":0})[0],"未绑定")
        self.assertEqual(state({**self.row,"binding":0})[0],"状态未知")
        self.assertEqual(state({**self.row,"hint":0})[0],"无匹配项")
        self.assertEqual(state({**self.row,"hint":2})[0],"模块未绑定")
        self.assertEqual(state({**self.row,"hint":3})[0],"模块待核实")
        self.assertEqual(state({**self.row,"firmware":1})[0],"缺少固件")

    def test_virtio(self):
        row = {**self.row, "binding":2, "driver":"virtio-pci", "transport":1}
        self.assertEqual(state(row)[0], "仅总线已绑定")
        self.assertEqual(state({**row, "driver":"virtio_net", "transport":0})[0], "已绑定")

    def test_independent_selection(self):
        self.assertNotEqual(identity(self.row),identity({**self.row, "key":"1:2"}))
        self.assertEqual(identity(self.row),identity({**self.row, "binding":2}))

    def test_reader(self):
        data = {"v":1,"devices":[self.row]}
        self.assertEqual(snapshot(Fake(data)), data)
        for bad in ({"v":2}, {"v":1,"devices":[0]*129}, {"v":1,"devices":["x"*65536]}):
            with self.assertRaises(ValueError):
                snapshot(Fake(bad))


class Summary(unittest.TestCase):
    def setUp(self):
        self.d = dict(key="44:505050", bus="PCI", model="8086:2668", kind=4,
                      binding=1, transport=0, trusted=1, firmware=0, hint=1, multiple=0,
                      driver="", candidate="snd_hda_intel")

    def test_public_names_match_catalog(self):
        import re
        catalog = Path(__file__).resolve().parents[1] / "linux/installed/hardware/device_catalog.h"
        modules = set(re.findall(r'\{"([^"]+)","usr/lib/modules/', catalog.read_text()))
        self.assertEqual(modules, HP5_MODULES)
        self.assertTrue(HP5_MODULES <= PUBLIC_DRIVERS)

    def test_candidate_is_not_a_binding(self):
        for en in (True, False):
            s = device_summary(self.d, english=en)
            self.assertIn("PCI 8086:2668", s)
            self.assertIn("snd_hda_intel", s)
            self.assertIn("candidate" if en else "候选", s)
            self.assertNotIn("Kernel driver:" if en else "内核驱动:", s)
            self.assertNotIn(self.d["key"], s)
            self.assertNotIn("snd_hda", device_summary(dict(self.d, multiple=1), english=en))

    def test_missing_evidence(self):
        for changes in (dict(binding=0), dict(trusted=0), dict(hint=0), dict(binding=2),
                        dict(binding=2, transport=1), dict(firmware=1, trusted=0)):
            s = device_summary(dict(self.d, **changes))
            self.assertNotIn("snd_hda", s)
            self.assertNotIn("缺少固件", s)
        intel = dict(self.d, kind=2, firmware=1, model="8086:2526", hint=0)
        self.assertIn("缺少固件", device_summary(intel))
        for bus in ("USB","SDIO"):
            self.assertNotIn("缺少固件", device_summary(dict(intel, bus=bus)))
        self.assertNotIn("缺少固件", device_summary(intel, partial=True))

    def test_hostile_or_private_values_never_propagate(self):
        for s in ("DEVICE-SERIAL-123", "A1B2C3D4E5F6", "fake\nkey=token", "/home/private",
                  "aa:bb:cc:dd:ee:ff", "host-user", "pci:v00008086d00002668", "abcd" * 100):
            x = dict(self.d, key=s, serial=s, driver=s, candidate=s, uuid=s, log=s, alias=s)
            self.assertNotIn(s, device_summary(x))
            self.assertNotIn(s, device_summary(dict(x, binding=2), english=True))

    def test_rejected_fields(self):
        for k,v in (("kind",-1), ("hint",4), ("model","1234:abdc\n"), ("bus","pci"),
                    ("bus","USB\t"), ("model","abcd:1234:5678"), ("model",21),
                    ("binding",True), ("transport",1), ("multiple",99)):
            with self.assertRaises(ValueError):
                device_summary(dict(self.d, **{k:v}))

    def test_native_transport_and_bound_usb(self):
        usb = dict(self.d, bus="USB", kind=0, binding=2, hint=0, driver="usb-storage")
        self.assertIn("USB 存储", device_summary(usb))
        self.assertIn("Kernel driver: usb-storage", device_summary(usb, english=True))
        self.assertNotIn("candidate", device_summary(usb, english=True))
        v = dict(usb, bus="PCI", transport=1, driver="virtio-pci")
        self.assertIn("Transport only", device_summary(v, english=True))
        self.assertNotIn("Kernel driver", device_summary(v, english=True))

    def test_all_states_and_bounds(self):
        for k in range(10):
            for hint in range(4):
                d = dict(self.d, kind=k, hint=hint)
                for en in (True, False):
                    text = device_summary(d, partial=True, english=en)
                    self.assertIn("unavailable" if en else "部分", text)
                    self.assertLess(len(text.encode("utf-8")), 512)


if __name__=="__main__":
    unittest.main()

