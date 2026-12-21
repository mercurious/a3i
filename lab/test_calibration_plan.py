"""python3 lab/test_calibration_plan.py: C2 offline checks (DOSSIER.md §14.3).

Read the two archives, a hypothetical machine and public inputs only.
No device queries, model reads, services or inference. Check both frame policies.
"""
import hashlib
import json
from pathlib import Path
import unittest

import calibrate
import calibration_discover as discovery
import calibration_plan as planning
import calibration_records as records

LAB = Path(__file__).parent


def saved(name):
    return calibrate.snapshot(LAB / "calibration" / (name + ".json"))


class Planning(unittest.TestCase):
    def test_max_and_air_contrasts(self):
        corpus = (LAB / "macos/corpus.txt").read_bytes()
        parity = json.loads((LAB / "results/parity/asahi.json").read_bytes())
        for name, archive, context, loops, late in (("m1-max", "gate2.json", 65536, 1010000, 12.5),
                                                    ("m1-air", "air/gate2.json", 32768, 994994, 25)):
            with self.subTest(name=name):
                machine = saved(name)
                plan = planning.plan(machine)
                workload = plan["workload"]
                bars = json.loads((LAB / "results" / archive).read_bytes())["verdict"]["bars"]
                self.assertEqual(json.loads(json.dumps(workload["gate2_bars"])), bars)
                self.assertEqual(workload["browser_late_ms"], late)
                self.assertEqual(workload["context"], context)
                self.assertEqual(workload["cpu_probe"]["loops_2ms"], loops)
                self.assertEqual(workload["corpus"]["sha256"], hashlib.sha256(corpus).hexdigest())
                self.assertEqual(workload["prompt_tokens"], parity["prompt_n"]["small"])
                model, = workload["files"]
                self.assertEqual(model["sha256"], parity["hashes"][model["name"]])
                arm, = plan["candidates"]
                self.assertEqual(plan["evidence"][arm["evidence"]]["scope"], "historical")
                self.assertEqual(arm["delta"], {"budget_us": 3000})
                self.assertEqual(plan["baseline"]["budget_us"], 8000)
                self.assertFalse(plan["execution_authorized"])
                self.assertEqual(plan["limits"]["max_requests"], len(plan["run_order"]))
                for desktop in ("clean", "scroll"):
                    arms = [r["arm"] for r in plan["run_order"] if r["route"] == "governor" and r["desktop"] == desktop]
                    self.assertEqual(arms, ["baseline", "candidate", "candidate", "baseline"])

    def test_air_heap_is_not_inferred_from_install_setting(self):
        plan = planning.plan(saved("m1-air"))
        self.assertGreater(plan["baseline"]["requested_hk_sysmem_mib"], 0)
        self.assertIsNone(plan["memory"]["observed_heap_gib"])
        self.assertEqual(plan["prerequisites"]["gpu_heap"], "unknown")
        self.assertIn("headroom", plan["blockers"])
        self.assertEqual(plan["status"], "blocked")
        self.assertIn("model_floor", planning.plan(saved("m1-air"), "mid")["blockers"])
        self.assertIn("identity", planning.plan(saved("m1-air"), "qwen")["blockers"])

    def test_partial_machine_does_not_borrow_support(self):
        m = saved("hypothetical")
        report = planning.describe(m)
        self.assertIn("compatibility.preemption_arg_present", report["assessment"]["unknowns"])
        p = planning.plan(m)
        self.assertTrue({"preemption", "model_floor", "ram", "display", "probe"} <= p["blockers"].keys())
        self.assertIsNone(p["workload"]["gate2_bars"])
        self.assertEqual(p["run_order"], [])
        self.assertTrue(all(x["scope"] == "hypothesis_only" for x in p["evidence"].values()))
        self.assertIn("mesa", p["evidence"]["m1-max"]["matching_driver_fields"])
        # Even otherwise identical, a related chip cannot inherit a contrast or calibration.
        m = saved("m1-max")
        m["compatibility"]["soc"] = "apple,t6000"
        p = planning.plan(m)
        self.assertEqual(p["candidates"], [])
        self.assertIn("probe", p["blockers"])

    def test_driver_invalidates_even_with_an_old_assessment(self):
        # A new driver invalidates the evidence, not the run that would measure it (DOSSIER.md §4.160).
        for key, value in (("mesa", "Mesa 26.3.2"), ("icd_sha256", "0" * 64)):
            report = planning.describe(saved("m1-max"))
            report["compatibility"]["driver"][key] = value
            p = planning.plan(records.machine(report))
            self.assertEqual(p["evidence"]["m1-max"]["scope"], "driver_invalidated")
            self.assertNotEqual(p["compatibility_sha256"], report["assessment"]["compatibility_sha256"])
            arm, = p["candidates"]
            self.assertTrue(p["evidence"][arm["evidence"]]["same_soc"])

    def test_transient_headroom_blocks_without_reclassifying_hardware(self):
        m = saved("m1-max")
        # A rounded GiB figure isn't a byte limit. Supply one only in memory.
        self.assertEqual(planning.plan(m)["prerequisites"]["storage_range"], "unknown")
        m["compatibility"]["gpu"]["limits"]["maxStorageBufferRange"] = (1 << 31) - 1
        first = planning.plan(m)
        self.assertEqual(first["status"], "review_only")
        m["conditions"].update(available_gib=0.5, power="battery", other_cpu_cores=3)
        second = planning.plan(m)
        self.assertEqual(first["compatibility_sha256"], second["compatibility_sha256"])
        self.assertEqual(first["policy_sha256"], second["policy_sha256"])
        self.assertNotEqual(first["machine_sha256"], second["machine_sha256"])
        self.assertIn("headroom", second["blockers"])
        self.assertEqual(second["run_order"], [])
        result = records.not_run(second)
        self.assertEqual(result["plan_sha256"], records.digest(second))
        self.assertIsNone(result["loaded_libraries"])
        self.assertIsNone(result["model_hashes"])
        self.assertIsNone(result["selected_delta"])
        self.assertEqual(result["constraints"]["frames"], "unknown")
        self.assertEqual(result["reason"], "blocked")

    def test_installer_tiers_are_not_fit_proof(self):
        m = saved("m1-max")
        for visible, context in ((7.32, 32768), (11.99, 32768), (12, 32768), (27.99, 32768), (28, 65536)):
            m["compatibility"]["visible_gib"] = visible
            self.assertEqual(planning.plan(m)["baseline"]["context"], context)
            self.assertEqual(planning.plan(m)["baseline"]["lazy"], visible < 12)
        p = planning.plan(m, "mid")
        self.assertEqual(p["prerequisites"]["model_floor"], "met")
        self.assertIn("ram", p["blockers"])
        self.assertEqual(p["baseline"]["placement"], dict(ngl=0, b=4096, ub=4096, t=6, tb=4))

    def test_no_silent_refresh_or_preemption_fallback(self):
        for hz in (None, 90, 59.94):
            m = saved("m1-max")
            m["compatibility"]["display"]["active_refresh_hz"] = hz
            p = planning.plan(m)
            self.assertIn("display", p["blockers"])
            self.assertIsNone(p["workload"]["gate2_bars"])
        for flag in (None, False):
            m = saved("m1-max")
            m["compatibility"]["preemption_arg_present"] = flag
            self.assertIn("preemption", planning.plan(m)["blockers"])

    def test_unknown_records_are_not_consumed_as_machines(self):
        with self.assertRaises(ValueError):
            records.machine({"schema": "a3i.machine.v2"})
        with self.assertRaises(ValueError):
            records.machine(planning.plan(saved("m1-max")))


class Discovery(unittest.TestCase):
    def test_boot_evidence_requires_an_exact_unambiguous_flag(self):
        self.assertTrue(discovery.preemption("quiet asahi.debug_flags=281474976710656 ro"))
        self.assertFalse(discovery.preemption("asahi.debug_flags=2814749767106560"))
        self.assertTrue(discovery.preemption("asahi.debug_flags=281474976972800"))
        self.assertFalse(discovery.preemption("asahi.debug_flags=262144"))
        self.assertIsNone(discovery.preemption("asahi.debug_flags=281474976710656 asahi.debug_flags=0"))
        self.assertIsNone(discovery.preemption(None))

    def test_capacity_classes_and_common_features(self):
        def cpu(capacities):
            raw = discovery.cpu_facts("Features : asimd asimddp\nFeatures : asimd", capacities)
            m = records.machine(dict(schema=records.MACHINE, origin="local", compatibility=dict(cpu=raw)))
            return m["compatibility"]["cpu"]

        measured = cpu(["300", "1024", "1024"])
        self.assertEqual(measured["performance_cores"], 2)
        self.assertEqual(measured["arm_features"], ["asimd"])
        self.assertIsNone(cpu(["1024", None])["performance_cores"])

    def test_selected_mode_not_fastest_or_ambiguous(self):
        panel = dict(enabled=True, connected=True, currentModeId="2",
                     modes=[dict(id="1", refreshRate=120), dict(id="2", refreshRate=60)])
        self.assertEqual(discovery.display(json.dumps(dict(outputs=[panel])))["active_refresh_hz"], 60)
        self.assertIsNone(discovery.display(json.dumps(dict(outputs=[panel, panel])))["active_refresh_hz"])

    def test_verbose_driver_version_matches_summary_only_when_encoding_agrees(self):
        text = "GPU0:\n driverVersion = 26.3.2 (109064194)\n"
        self.assertEqual(discovery.vulkan(text)[1]["version"], "26.3.2")
        changed = text.replace("109064194", "109064195")
        self.assertNotEqual(discovery.vulkan(changed)[1]["version"], "26.3.2")

    def test_vulkan_uses_one_device_and_distinguishes_absence_from_unknown(self):
        gpu, driver = discovery.vulkan("""GPU0:
 deviceName = first
 driverName = Honeykrisp
 driverInfo = Mesa 26.2.8
 maxStorageBufferRange = 0x80000000
 shaderFloat16 = true
Device Extensions: count = 1
 VK_KHR_global_priority : extension revision 1
memoryHeaps[0]:
 size = 4294967296
 flags = MEMORY_HEAP_DEVICE_LOCAL_BIT
memoryTypes: count = 1
GPU1:
 deviceName = second
 driverName = other
 maxMemoryAllocationSize = 1024
 VK_KHR_cooperative_matrix : extension revision 1
""")
        self.assertEqual(driver["name"], "Honeykrisp")
        self.assertEqual(gpu["device_local_heap_gib"], 4)
        self.assertEqual(gpu["limits"]["maxStorageBufferRange"], 1 << 31)
        self.assertIsNone(gpu["limits"]["maxMemoryAllocationSize"])
        self.assertIs(gpu["features"]["VK_KHR_cooperative_matrix"], False)
        self.assertIsNone(discovery.vulkan("")[0]["features"]["VK_KHR_global_priority"])


if __name__ == "__main__":
    unittest.main()
