#!/usr/bin/env python3
"""Tests for screen 5. Run: python3 -m unittest test_screen5"""
import importlib.util, json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("s5", os.path.join(HERE, "patent_screen", "screen5.py"))
s5 = importlib.util.module_from_spec(spec); spec.loader.exec_module(s5)
_saf = s5._safety()
_coh = s5._coherence()
_prof = _coh.profiles(s5._coadmin(), s5.base_name)
fails = []
def check(name, cond, detail=""):
    print(("  ok   " if cond else "  FAIL ") + name + (("  " + detail) if detail and not cond else ""))
    if not cond: fails.append(name)

print("salt normalisation")
check("hydrochloride stripped", s5.base_name("BUPROPION HYDROCHLORIDE") == "BUPROPION")
check("hydrobromide stripped", s5.base_name("DEXTROMETHORPHAN HYDROBROMIDE") == "DEXTROMETHORPHAN")
check("bare name untouched", s5.base_name("MIRABEGRON") == "MIRABEGRON")
check("short name not eaten", s5.base_name("SODIUM") == "SODIUM")

print("date parsing")
check("approved-prior is None", s5._date("Approved Prior to Jan 1, 1982") is None)
check("real date parses", s5._date("Jul 18, 2032").year == 2032)
check("blank is None", s5._date("") is None)

print("stage outputs exist and chain")
view = s5.stage0()
check("655 free oral components", view["counts"]["free_and_oral_solid"] == 655,
      str(view["counts"]["free_and_oral_solid"]))
check("no drug-substance patent on Auvelity",
      not any(p["substance"] for p in view["patents_by_app"].get("215430", [])))
check("Auvelity has 154 distinct patents",
      len({p["patent"] for p in view["patents_by_app"].get("215430", [])}) == 154,
      str(len({p["patent"] for p in view["patents_by_app"].get("215430", [])})))
s1 = s5.stage1(view); s2 = s5.stage2(s1); s3 = s5.stage3(s2, view); s4 = s5.stage4(s3)
check("funnel never grows", s1["kept"] >= s2["kept"] >= s3["kept"] >= s4["kept"])
check("stage 4 filters nothing", s3["kept"] == s4["kept"])
check("every survivor has a mechanism", all("mechanism" in p for p in s4["pairs"]))
check("every survivor sits in exactly one track",
      all(p.get("track") in ("pk_enzyme", "pk_transporter", "pd_candidate") for p in s4["pairs"]))
check("safety gate removes additive-toxicity pairs",
      s2["removed"].get("2c_additive_toxicity_same_risk_class", 0) > 100,
      str(s2["removed"].get("2c_additive_toxicity_same_risk_class")))
check("no survivor pairs two drugs of one risk class",
      not any(_saf.check(*p["components"])[0] == "drop" for p in s4["pairs"]))
check("the flagged SNRI/SSRI pair is gone",
      not any(p["pair"] == "DULOXETINE+FLUVOXAMINE" for p in s4["pairs"]))
check("safety gate does not kill the benchmarks",
      all(_saf.check(*b.split("+"))[0] == "ok" for b in s5.BENCHMARKS))
check("safety gate says it is not built from labels",
      "NOT_from_labels" in s2["safety_gate"])
check("legitimate dual therapy is kept for review, not lost",
      s2["safety_exceptions_total"] > 0, str(s2["safety_exceptions_total"]))
check("every survivor carries a coherence tier",
      all(p.get("coherence_tier", {}).get("tier") in ("therapeutic", "booster", "unclear")
          for p in s4["pairs"]))
check("coherence calls Auvelity therapeutic",
      _coh.check(_prof, "BUPROPION", "DEXTROMETHORPHAN",
                 inhibitor="BUPROPION", substrate="DEXTROMETHORPHAN")[0] == "therapeutic")
check("coherence calls Nuedexta a booster, which is why it is scored not filtered",
      _coh.check(_prof, "DEXTROMETHORPHAN", "QUINIDINE",
                 inhibitor="QUINIDINE", substrate="DEXTROMETHORPHAN")[0] == "booster")
check("coherence calls a both-approved-for-the-same-condition pair therapeutic",
      _coh.check(_prof, "MIRABEGRON", "TOLTERODINE",
                 inhibitor="MIRABEGRON", substrate="TOLTERODINE")[0] == "therapeutic")
check("healthy-volunteer labels do not count as an indication",
      not _coh._is_disease("healthy subjects") and not _coh._is_disease("drug interaction"))
check("most of the enzyme track is boosters, the defect this gate measures",
      sum(1 for p in s4["pairs"] if p["track"] == "pk_enzyme"
          and p["coherence_tier"]["tier"] == "booster") > 50)
check("coverage names UGT as unscreened", "NO ROWS" in s2["mechanism_coverage"]["ugt_glucuronidation"])
check("transporter track is ungraded",
      all(p["mechanism"]["expected_auc_change"] == "not graded by FDA"
          for p in s4["pairs"] if p["track"] == "pk_transporter"))
check("every survivor has mixed-release headroom",
      all(p["formulation"]["mixed_release_available"] for p in s4["pairs"]))
check("no survivor is an approved US combination",
      not any(p["pair"] in view["us_combos"] for p in s4["pairs"]))

print("benchmark rediscovery")
rep = s5.validate()
check("Auvelity rediscovered", rep["Auvelity"]["rediscovered"])
check("Auvelity ranks in the top 10", (rep["Auvelity"]["rank_after_clinical_scoring"] or 999) <= 10,
      str(rep["Auvelity"]["rank_after_clinical_scoring"]))
check("Nuedexta rediscovered", rep["Nuedexta"]["rediscovered"])
check("Contrave now rediscovered via the pd track", rep["Contrave"]["rediscovered"])
check("but Contrave still ranks poorly, a known weakness",
      (rep["Contrave"]["rank_after_clinical_scoring"] or 0) > 500,
      "the pd track has no effect-size signal, so it cannot prioritise")
check("the screen does not catch only the benchmarks", rep["Auvelity"]["out_of"] > 50,
      str(rep["Auvelity"]["out_of"]))

print("commercial gate is an honest stub")
s5v = s5.stage5(s4)
check("stage 5 passes everything through", s5v["kept"] == s4["kept"])
check("blocked hosts named", "data.cms.gov" in s5v["blocked_hosts"])
check("no fabricated figures", all(p["commercial"]["status"] == "not evaluated" for p in s5v["pairs"]))

print()
print(f"{'ALL PASS' if not fails else str(len(fails)) + ' FAILED: ' + ', '.join(fails)}")
sys.exit(1 if fails else 0)
