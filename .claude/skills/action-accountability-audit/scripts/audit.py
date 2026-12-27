#!/usr/bin/env python3
"""Audit declared action ownership, due dates and closure references without contacts."""
import argparse
from collections import defaultdict
from datetime import date
import json
import os
import re
import stat
import sys

MAX_BYTES=2_000_000
MAX_RECORDS=10000
MAX_REFERENCES=50000
DATE=re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
OPEN_STATES=("open","in_progress","blocked")
CLOSED_STATES=("completed","canceled")

class Invalid(ValueError):
    pass

def unique(pairs):
    result={}
    for key,value in pairs:
        if key in result: raise Invalid("duplicate JSON key")
        result[key]=value
    return result

def nonfinite(_):
    raise Invalid("nonfinite JSON constant")

def load(path):
    if os.path.islink(path): raise Invalid("input must be a regular file, not a symlink")
    flags=os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NONBLOCK",0)|getattr(os,"O_NOFOLLOW",0)
    with os.fdopen(os.open(path,flags),"rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode): raise Invalid("input must be a regular file")
        raw=f.read(MAX_BYTES+1)
    if len(raw)>MAX_BYTES: raise Invalid("input byte limit exceeded")
    return json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=nonfinite)

def shape(obj,keys):
    if type(obj)!=dict or set(obj)!=set(keys.split()): raise Invalid("unsupported or missing fields")

def ident(v,nullable=False):
    if nullable and v is None: return None
    if type(v)!=str or not 1<=len(v)<=200 or v.strip()!=v or not v.strip() or not all(c.isprintable() for c in v):
        raise Invalid("label must be a trimmed printable string (1–200 characters)")
    return v

def enum(v,allowed):
    if type(v)!=str or v not in allowed: raise Invalid("unsupported declared state")
    return v

def day(v,nullable=False):
    if nullable and v is None: return None
    if type(v)!=str or not DATE.fullmatch(v): raise Invalid("date must be YYYY-MM-DD")
    try: return date.fromisoformat(v)
    except ValueError: raise Invalid("invalid Gregorian date") from None

def arr(v,limit=MAX_RECORDS):
    if type(v)!=list or len(v)>limit: raise Invalid("invalid or oversized array")
    return v

def audit(doc):
    shape(doc,"schema as_of owners actions")
    if doc["schema"]!="action-accountability-v1": raise Invalid("unsupported schema")
    asof=day(doc["as_of"])
    owners=arr(doc["owners"])
    actions=arr(doc["actions"])
    op,ap=defaultdict(list),defaultdict(list)
    parsed_owners,parsed_actions=[],[]
    findings,counts=[],{}
    references=0
    def issue(code,**fields):
        counts[code]=counts.get(code,0)+1
        if len(findings)<100: findings.append(dict(code=code,**fields))
    for i,row in enumerate(owners,1):
        shape(row,"id status")
        key=ident(row["id"])
        op[key].append(i)
        if len(op[key])>1: issue("duplicate_owner_id",owner_index=i,first_index=op[key][0])
        parsed_owners.append((key,enum(row["status"],("active","inactive"))))
    for i,row in enumerate(actions,1):
        shape(row,"id status current_owner_ids historical_owner_ids due_on closed_on closure_evidence closure_reference")
        key=ident(row["id"])
        ap[key].append(i)
        if len(ap[key])>1: issue("duplicate_action_id",action_index=i,first_index=ap[key][0])
        status=enum(row["status"],OPEN_STATES+CLOSED_STATES)
        current=[ident(v) for v in arr(row["current_owner_ids"],MAX_REFERENCES)]
        history=[ident(v) for v in arr(row["historical_owner_ids"],MAX_REFERENCES)]
        references+=len(current)+len(history)
        if references>MAX_REFERENCES: raise Invalid("total owner reference limit exceeded")
        due=day(row["due_on"],nullable=True)
        closed=day(row["closed_on"],nullable=True)
        evidence=enum(row["closure_evidence"],("present","missing","unassessed"))
        reference=ident(row["closure_reference"],nullable=True)
        parsed_actions.append((key,status,current,history,due,closed,evidence,reference))

    statuses=dict.fromkeys(OPEN_STATES+CLOSED_STATES,0)
    ownership_states={"assigned":0,"unassigned":0,"ambiguous":0,"unknown":0,"inactive":0,"not_required_canceled":0,"unassessed_duplicate_action":0}
    due_states={"overdue":0,"due_today":0,"upcoming":0,"missing_due_date":0,
                "closed_on_time":0,"closed_late":0,"closed_due_unknown":0,
                "closure_date_unassessed":0,"canceled":0,"unassessed_duplicate_action":0}
    closure_states={"open":0,"present":0,"missing":0,"unassessed":0,"inconsistent":0,"duplicate_action":0}
    review=[]
    results=[]
    for i,(key,status,current,history,due,closed,evidence,reference) in enumerate(parsed_actions,1):
        statuses[status]+=1
        if len(ap[key])!=1:
            ownership_states["unassessed_duplicate_action"]+=1
            due_states["unassessed_duplicate_action"]+=1
            closure_states["duplicate_action"]+=1
            results.append(dict(action_index=i,ownership="unassessed_duplicate_action",due_state="unassessed_duplicate_action",closure_state="duplicate_action"))
            continue
        for labels,kind in ((current,"current"),(history,"historical")):
            seen=set()
            for j,name in enumerate(labels,1):
                if name in seen:
                    issue("duplicate_"+kind+"_owner_reference",action_index=i,reference_index=j)
                    continue
                seen.add(name)
                candidates=op.get(name,[])
                if not candidates: issue("unknown_"+kind+"_owner",action_index=i,reference_index=j)
                elif len(candidates)!=1: issue("ambiguous_"+kind+"_owner",action_index=i,reference_index=j)
        # Current ownership is separate from historical assignments.
        owner_index=None
        if not current:
            ownership="not_required_canceled" if status=="canceled" else "unassigned"
            if status!="canceled": issue("unassigned_action",action_index=i)
        elif len(current)!=1:
            ownership="ambiguous"
            issue("multiple_current_owners",action_index=i,owner_reference_count=len(current))
        elif not op.get(current[0],[]):
            ownership="unknown"
        elif len(op[current[0]])!=1:
            ownership="ambiguous"
        else:
            owner_index=op[current[0]][0]
            ownership="assigned"
            if status in OPEN_STATES and parsed_owners[owner_index-1][1]=="inactive":
                ownership="inactive"
                issue("inactive_current_owner",action_index=i,owner_index=owner_index)
        ownership_states[ownership]+=1

        if status in OPEN_STATES:
            if due is None:
                due_state="missing_due_date"
                issue("missing_due_date",action_index=i)
            elif due<asof:
                due_state="overdue"
                issue("overdue_action",action_index=i,days_overdue=(asof-due).days)
            elif due==asof: due_state="due_today"
            else: due_state="upcoming"
        elif status=="canceled":
            due_state="canceled"
        elif due is None:
            due_state="closed_due_unknown"
            review.append(("completed_action_due_unknown",i))
        elif closed is None or closed>asof:
            due_state="closure_date_unassessed"
        else:
            due_state="closed_late" if closed>due else "closed_on_time"
        due_states[due_state]+=1

        if status in OPEN_STATES:
            if closed is not None or evidence=="present" or reference is not None:
                closure="inconsistent"
                issue("open_action_has_closure_claim",action_index=i)
            else:
                closure="open"
        else:
            if closed is None:
                issue("missing_closure_date",action_index=i)
            elif closed>asof:
                issue("future_closure_date",action_index=i)
            if (evidence=="present") != (reference is not None):
                closure="inconsistent"
                issue("closure_reference_state_mismatch",action_index=i)
            elif evidence=="missing":
                closure="missing"
                issue("missing_closure_evidence",action_index=i)
            elif evidence=="unassessed":
                closure="unassessed"
                review.append(("closure_evidence_unassessed",i))
            else:
                closure="present"
        closure_states[closure]+=1
        summary=dict(action_index=i,ownership=ownership,due_state=due_state,closure_state=closure,
                     historical_owner_count=len(set(history)))
        if owner_index is not None: summary["owner_index"]=owner_index
        results.append(summary)
    n=sum(counts.values())
    review_counts={}
    for code,_ in review:
        review_counts[code]=review_counts.get(code,0)+1
    if not actions: review_counts["no_action_records"]=1
    return {
        "status":"FAIL" if n else ("REVIEW" if review_counts else "PASS"),
        "scope":"declared action inventory only; not verification of work or ownership",
        "owner_records":len(owners),"action_records":len(actions),"action_status_counts":statuses,
        "ownership_states":ownership_states,"due_states":due_states,"closure_states":closure_states,
        "actions":results,"review_counts":review_counts,
        "review_records":[dict(code=code,action_index=i) for code,i in review[:100]],
        "review_records_truncated":len(review)>100,
        "findings_total":n,"findings_by_code":counts,"findings_truncated":n>len(findings),"findings":findings,
    }

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("manifest",help="caller-selected normalized local JSON")
    args=p.parse_args()
    try:r=audit(load(args.manifest))
    except (Invalid,OSError,ValueError,RecursionError) as exc:
        print(json.dumps({"status":"INVALID","reason":str(exc) if isinstance(exc,Invalid) else "cannot read or parse input"},sort_keys=True))
        return 2
    print(json.dumps(r,sort_keys=True,indent=2))
    return {"PASS":0,"FAIL":1,"REVIEW":3}[r["status"]]
if __name__=="__main__":sys.exit(main())
