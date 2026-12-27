import hashlib,json,random,subprocess,sys,tempfile,unittest
from datetime import date,timedelta
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SCRIPT=ROOT/".claude/skills/action-accountability-audit/scripts/audit.py"
def o(id="O1",status="active"):return dict(id=id,status=status)
def a(id="A1",status="open",owners=("O1",),history=(),due="2026-02-01",closed=None,evidence="missing",ref=None):
    return dict(id=id,status=status,current_owner_ids=list(owners),historical_owner_ids=list(history),due_on=due,closed_on=closed,closure_evidence=evidence,closure_reference=ref)
def m(owners=None,actions=None,as_of="2026-02-01"):
    return dict(schema="action-accountability-v1",as_of=as_of,owners=[o()] if owners is None else owners,actions=[a()] if actions is None else actions)
class CLI(unittest.TestCase):
    def path(self,p,code):
        proc=subprocess.run([sys.executable,str(SCRIPT),str(p)],capture_output=True,text=True,timeout=10)
        self.assertEqual(proc.returncode,code,proc.stdout+proc.stderr)
        self.assertEqual(proc.stderr,"")
        report=json.loads(proc.stdout)
        self.assertEqual(report["status"],{0:"PASS",1:"FAIL",2:"INVALID",3:"REVIEW"}[code])
        return report,proc.stdout
    def raw(self,data,code):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"manifest.json";p.write_bytes(data)
            before=hashlib.sha256(data).digest()
            report,_=self.path(p,code)
            self.assertEqual(hashlib.sha256(p.read_bytes()).digest(),before)
            return report
    def doc(self,data,code):return self.raw(json.dumps(data).encode(),code)
    def test_clean_fixture(self):
        q,raw=self.path(ROOT/"examples/clean.json",0)
        self.assertEqual(q["due_states"]["due_today"],1)
        self.assertEqual(q["due_states"]["closed_late"],1)
        self.assertEqual(q["due_states"]["canceled"],1)
        self.assertEqual(q["closure_states"]["present"],2)
        self.assertNotIn("synthetic-closure",raw)
        self.assertNotIn("2026-02-01",raw)
    def test_conflicts_fixture(self):
        q,raw=self.path(ROOT/"examples/conflicts.json",1)
        self.assertEqual(q["findings_by_code"],{"duplicate_owner_id":1,"duplicate_action_id":1,
            "unassigned_action":1,"overdue_action":1,"inactive_current_owner":1,"missing_due_date":1,
            "ambiguous_current_owner":1,"unknown_historical_owner":1,"multiple_current_owners":1,
            "missing_closure_date":1,"missing_closure_evidence":1,"future_closure_date":1,
            "closure_reference_state_mismatch":1,"open_action_has_closure_claim":1})
        self.assertEqual(q["due_states"]["unassessed_duplicate_action"],2)
        self.assertNotIn("O3",raw)
    def test_repeat(self):
        p=ROOT/"examples/conflicts.json"
        self.assertEqual(self.path(p,1)[1],self.path(p,1)[1])
    def test_due_on_assessment_date(self):
        q=self.doc(m(),0);self.assertEqual(q["actions"][0]["due_state"],"due_today")
    def test_one_day_overdue(self):
        q=self.doc(m(actions=[a(due="2026-01-31")]),1)
        self.assertEqual(q["findings"][0]["days_overdue"],1)
    def test_future_due(self):
        self.assertEqual(self.doc(m(actions=[a(due="2026-02-02")]),0)["due_states"]["upcoming"],1)
    def test_blocked_not_overdue(self):self.doc(m(actions=[a(status="blocked")]),0)
    def test_blocked_overdue(self):self.doc(m(actions=[a(status="blocked",due="2026-01-31")]),1)
    def test_in_progress_missing_due(self):
        self.assertEqual(self.doc(m(actions=[a(status="in_progress",due=None)]),1)["findings_by_code"],{"missing_due_date":1})
    def test_empty_actions_review(self):self.doc(m(actions=[]),3)
    def test_unassigned(self):
        self.assertEqual(self.doc(m(actions=[a(owners=())]),1)["findings_by_code"],{"unassigned_action":1})
    def test_unknown_owner(self):
        self.assertEqual(self.doc(m(actions=[a(owners=("absent",))]),1)["findings_by_code"],{"unknown_current_owner":1})
    def test_inactive_owner(self):
        self.assertEqual(self.doc(m(owners=[o(status="inactive")]),1)["findings_by_code"],{"inactive_current_owner":1})
    def test_multiple_owners(self):
        self.assertEqual(self.doc(m(owners=[o(),o("O2")],actions=[a(owners=("O1","O2"))]),1)["findings_by_code"],{"multiple_current_owners":1})
    def test_duplicate_owner_reference(self):
        q=self.doc(m(actions=[a(owners=("O1","O1"))]),1)
        self.assertEqual(q["findings_by_code"],{"duplicate_current_owner_reference":1,"multiple_current_owners":1})
    def test_duplicate_owner_id(self):
        q=self.doc(m(owners=[o(),o()]),1)
        self.assertEqual(q["findings_by_code"],{"duplicate_owner_id":1,"ambiguous_current_owner":1})
    def test_duplicate_action_id_not_assessed(self):
        q=self.doc(m(actions=[a(),a(due="2026-01-01")]),1)
        self.assertEqual(q["findings_by_code"],{"duplicate_action_id":1})
        self.assertEqual(q["due_states"]["overdue"],0)
    def test_known_historical_owner_not_current(self):
        self.doc(m(owners=[o(),o("O2","inactive")],actions=[a(history=("O2",))]),0)
    def test_unknown_historical_owner(self):
        self.assertEqual(self.doc(m(actions=[a(history=("unknown",))]),1)["findings_by_code"],{"unknown_historical_owner":1})
    def test_reassigned_back_to_previous_owner_valid(self):
        self.doc(m(actions=[a(history=("O1",))]),0)
    def test_duplicate_historical_reference(self):
        self.assertEqual(self.doc(m(actions=[a(history=("O1","O1"))]),1)["findings_by_code"],{"duplicate_historical_owner_reference":1})
    def test_completed_current_owner_inactive_allowed(self):
        self.doc(m(owners=[o(status="inactive")],actions=[a(status="completed",closed="2026-02-01",evidence="present",ref="closure")]),0)
    def test_completed_late_is_descriptive(self):
        q=self.doc(m(actions=[a(status="completed",due="2026-01-01",closed="2026-01-02",evidence="present",ref="closure")]),0)
        self.assertEqual(q["due_states"]["closed_late"],1)
    def test_completed_on_time(self):
        q=self.doc(m(actions=[a(status="completed",closed="2026-02-01",evidence="present",ref="closure")]),0)
        self.assertEqual(q["due_states"]["closed_on_time"],1)
    def test_completed_due_unknown_review(self):
        q=self.doc(m(actions=[a(status="completed",due=None,closed="2026-01-31",evidence="present",ref="closure")]),3)
        self.assertEqual(q["review_counts"],{"completed_action_due_unknown":1})
    def test_completed_missing_closure_date(self):
        q=self.doc(m(actions=[a(status="completed",evidence="present",ref="closure")]),1)
        self.assertEqual(q["findings_by_code"],{"missing_closure_date":1})
    def test_completed_future_closure(self):
        q=self.doc(m(actions=[a(status="completed",closed="2026-02-02",evidence="present",ref="closure")]),1)
        self.assertEqual(q["findings_by_code"],{"future_closure_date":1})
    def test_closed_unassessed_reference_review(self):
        q=self.doc(m(actions=[a(status="completed",closed="2026-02-01",evidence="unassessed")]),3)
        self.assertEqual(q["review_counts"],{"closure_evidence_unassessed":1})
    def test_closed_missing_evidence(self):
        q=self.doc(m(actions=[a(status="completed",closed="2026-02-01")]),1)
        self.assertEqual(q["findings_by_code"],{"missing_closure_evidence":1})
    def test_closed_present_without_reference(self):
        q=self.doc(m(actions=[a(status="completed",closed="2026-02-01",evidence="present")]),1)
        self.assertEqual(q["findings_by_code"],{"closure_reference_state_mismatch":1})
    def test_closed_missing_with_reference(self):
        q=self.doc(m(actions=[a(status="completed",closed="2026-02-01",ref="closure")]),1)
        self.assertEqual(q["findings_by_code"],{"closure_reference_state_mismatch":1})
    def test_canceled_without_owner_or_due(self):
        self.doc(m(owners=[],actions=[a(status="canceled",owners=(),due=None,closed="2026-02-01",evidence="present",ref="cancel")]),0)
    def test_canceled_missing_closure(self):
        q=self.doc(m(actions=[a(status="canceled",owners=(),due=None)]),1)
        self.assertEqual(q["findings_by_code"],{"missing_closure_date":1,"missing_closure_evidence":1})
    def test_open_with_closure_date(self):
        self.assertEqual(self.doc(m(actions=[a(closed="2026-01-31")]),1)["findings_by_code"],{"open_action_has_closure_claim":1})
    def test_open_with_closure_reference(self):
        self.assertEqual(self.doc(m(actions=[a(ref="closure")]),1)["findings_by_code"],{"open_action_has_closure_claim":1})
    def test_open_with_present_evidence(self):
        self.assertEqual(self.doc(m(actions=[a(evidence="present",ref="closure")]),1)["findings_by_code"],{"open_action_has_closure_claim":1})
    def test_leap_year_exact_dates(self):
        q=self.doc(m(actions=[a(due="2028-02-29")],as_of="2028-03-01"),1)
        self.assertEqual(q["findings"][0]["days_overdue"],1)
    def test_bad_calendar_date(self):self.doc(m(actions=[a(due="2026-02-29")]),2)
    def test_bad_date_format(self):self.doc(m(as_of="2026-2-01"),2)
    def test_unknown_state(self):self.doc(m(actions=[a(status="done")]),2)
    def test_owner_status_invalid(self):self.doc(m(owners=[o(status="unknown")]),2)
    def test_extra_pii_field_rejected(self):
        row=o();row["email"]="synthetic@example.invalid";self.doc(m(owners=[row]),2)
    def test_untrimmed_id(self):self.doc(m(actions=[a(id=" A1")]),2)
    def test_findings_truncated(self):
        q=self.doc(m(actions=[a(str(i),due=None) for i in range(150)]),1)
        self.assertEqual(q["findings_total"],150);self.assertEqual(len(q["findings"]),100);self.assertTrue(q["findings_truncated"])
    def test_duplicate_json_keys(self):self.raw(b'{"schema":"x","schema":"y"}',2)
    def test_nonfinite_json(self):self.raw(b'{"schema":NaN}',2)
    def test_too_large(self):self.raw(b" "*2000001,2)
    def test_invalid_utf8(self):self.raw(b"\xff",2)
    def test_directory(self):
        with tempfile.TemporaryDirectory() as tmp:self.path(Path(tmp),2)
    def test_missing_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            _,raw=self.path(Path(tmp)/"missing",2);self.assertNotIn(tmp,raw)
    def test_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            link=Path(tmp)/"link"
            try:link.symlink_to(ROOT/"examples/clean.json")
            except OSError:self.skipTest("symlink unavailable")
            self.path(link,2)
    def test_seeded_independent_due_oracle(self):
        rng=random.Random(2026);asof=date(2026,2,1)
        for case in range(15):
            offsets=[rng.randrange(-30,31) for _ in range(rng.randrange(1,30))]
            rows=[a(str(i),status=rng.choice(("open","in_progress","blocked")),due=(asof+timedelta(days=k)).isoformat()) for i,k in enumerate(offsets)]
            q=self.doc(m(actions=rows),1 if any(k<0 for k in offsets) else 0)
            self.assertEqual(q["due_states"]["overdue"],sum(k<0 for k in offsets))
            self.assertEqual(q["due_states"]["upcoming"],sum(k>0 for k in offsets))
            self.assertEqual(q["due_states"]["due_today"],sum(k==0 for k in offsets))
            actual={row["action_index"]:row["days_overdue"] for row in q["findings"]}
            self.assertEqual(actual,{i:-k for i,k in enumerate(offsets,1) if k<0})
if __name__=="__main__":unittest.main()
