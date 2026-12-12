import json
from datetime import date
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from regulatory.regen_judge import GATES
from regulatory.regen_program import scope_token, decide

CUT=date(2026,12,12)
SRC=dict(verified=True,available_on="2026-01-01",sources=["https://example.org/source"])
A=dict(generic_id="a", formulation_id="tablet",route_id="oral",dose_schedule_id="a1")
B=dict(A,generic_id="b",dose_schedule_id="b1")
P=dict(program_id="p",indication_id="x",population_id="y",background_id="soc",
       comparator_id="b_plus_placebo",endpoint_id="symptom_change_12w",
       regimen=[A,B],minimum_worthwhile_effect=3,effect_scale_id="difference_in_points")
TOKEN=scope_token(P)
P.update(regen_review=dict(scope=TOKEN,gates={k:dict(SRC,scope=TOKEN,state="pass") for k in GATES}),
         development_evidence={k:dict(SRC,scope=TOKEN,state="supported")
            for k in ("safety","exposure","component_contribution")})
def trial(n,**kwargs):
    t={**P,**SRC,"study_id":f"s{n}","cohort_id":f"c{n}","design":"randomized","status":"reported",
       "outcome_kind":"clinical","prespecified":True,"credible_for_decision":True,"effect":5,"ci_low":4,"ci_high":6}
    return {**t,**kwargs}
def screen(rows,p=P):
    return decide(p,rows,{}, {}, [],CUT)
class ProgramTests(unittest.TestCase):
    def test_missing_does_not_count_negative(self):
        r=screen([trial(1,status="not_reported")])
        self.assertEqual((r["decision"],r["randomized_negative"]),("retrieve_results",0))
    def test_duplicate_cohorts_not_replication(self):
        self.assertEqual(screen([trial(1),trial(2,cohort_id="c1")])["randomized_positive"],1)
    def test_same_cohort_conflict(self):
        self.assertEqual(screen([trial(1),trial(2,cohort_id="c1",effect=0,ci_low=-1,ci_high=1)])["decision"],"resolve_conflict")
    def test_precise_null_and_no_false_futility(self):
        negative=[trial(n,effect=1,ci_low=-1,ci_high=2) for n in (1,2)]
        self.assertEqual(screen(negative)["decision"],"stop_for_futility")
        self.assertEqual(screen(negative+[trial(3)])["decision"],"resolve_conflict")
        small=[trial(n,effect=1,ci_low=-1,ci_high=5) for n in (1,2)]
        self.assertEqual(screen(small)["decision"],"resolve_clinical_signal")
    def test_regen_gate_and_component_not_inferred(self):
        self.assertEqual(screen([trial(1)],{**P,"regen_review":{}})["decision"],"resolve_regen_rules")
        self.assertEqual(screen([trial(1)],{**P,"development_evidence":{k:v for k,v in P["development_evidence"].items() if k!="component_contribution"}})["decision"],"resolve_component_contribution")
    def test_future_and_surrogate_do_not_advance(self):
        self.assertNotEqual(screen([trial(1,outcome_kind="surrogate"),trial(2,available_on="2027-01-01")])["decision"],"advance_package_review")
    def test_cli_exact_scope_and_manifest(self):
        with tempfile.TemporaryDirectory() as directory:
            d=Path(directory)
            cmd=[sys.executable,"-m","regulatory.regen_program","--as-of",str(CUT),"--out",str(d/"out")]
            for key,rows in {"programs":[P],"trials":[trial(1,regimen=[B,A]),trial(2,regimen=[A]),trial(3,population_id="other"),trial(4,effect_scale_id="different")],
                    "generics":[dict(SRC,generic_id=k) for k in ("a","b")],
                    "indications":[dict(SRC,indication_id="x")],"enhancers":[dict(SRC,generic_ids=["b","a"])]}.items():
                path=d/f"{key}.jsonl"
                path.write_text("".join(json.dumps(x)+"\n" for x in rows))
                cmd.extend(["--"+key,str(path)])
            subprocess.run(cmd,check=True)
            s=json.loads((d/"out/shortlist.json").read_text())
            self.assertEqual(len(s),1)
            self.assertEqual(s[0]["randomized_positive"],1)
            self.assertEqual(len(s[0]["related_nonmatching_human_studies"]),2)
            self.assertEqual(s[0]["verified_generic_profiles"],2)
            self.assertEqual(s[0]["sourced_exact_partner_context_count"],1)
            self.assertEqual(len(json.loads((d/"out/manifest.json").read_text())["input_sha256"]),5)
