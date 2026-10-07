"""Independent pairwise responses: preserve uncertainty and block circular labels."""
import json
import pandas as pd
from scripts.purpose_feature_catalog import CURRENT, OUT, PURPOSES

FIELDS = ['rater_id','purpose','left_area_code','right_area_code','presentation_order','choice',
          'visit_time_context','evaluated_at','evidence_version','label_source','consent_recorded']


def validate_labels(frame: pd.DataFrame, *, allowed_area_codes=None) -> dict:
    audit = dict(rows=len(frame),valid=True,errors=[],conflicting_pairs=0,binary_eligible_rows=0,
                 status='blocked_no_independent_labels')
    missing = sorted(set(FIELDS)-set(frame.columns))
    if missing:
        audit.update(valid=False,errors=['missing fields: '+', '.join(missing)])
        return audit
    if frame.empty:
        return audit
    if allowed_area_codes is None:
        current = pd.read_csv(CURRENT)
        allowed_area_codes=set(current.loc[current.recommendation_eligible.eq(True),'area_code'])
    x=frame.copy()
    for col in FIELDS:
        if x[col].isna().any() or x[col].astype(str).str.strip().eq('').any():
            audit['errors'].append('missing values: '+col)
    for col in ['left_area_code','right_area_code']:
        value=pd.to_numeric(x[col],errors='coerce')
        if value.isna().any() or value.mod(1).ne(0).any() or not value.isin(allowed_area_codes).all():
            audit['errors'].append('outside eligible polygon keys: '+col)
        x[col]=value
    if x.left_area_code.eq(x.right_area_code).any():
        audit['errors'].append('same polygon on both sides')
    for col,allowed in [('purpose',PURPOSES),('choice',['left','right','tie','unknown']),
        ('presentation_order',['left_first','right_first']),('label_source',['blind_pairwise_user'])]:
        if not x[col].isin(allowed).all():
            audit['errors'].append('invalid '+col)
    consent=x.consent_recorded.map(lambda v: v is True or str(v).strip().lower()=='true')
    if not consent.all():
        audit['errors'].append('informed consent required')
    dates=pd.to_datetime(x.evaluated_at,errors='coerce',utc=True,format='mixed')
    if dates.isna().any():
        audit['errors'].append('invalid evaluation timestamp')
    if audit['errors']:
        audit.update(valid=False,status='blocked_invalid_labels')
        return audit
    x['low']=x[['left_area_code','right_area_code']].min(axis=1)
    x['high']=x[['left_area_code','right_area_code']].max(axis=1)
    # A tie is a substantive judgment, not abstention; unknown is abstention.
    x['winner']=x.apply(lambda r: str(r.left_area_code) if r.choice=='left' else str(r.right_area_code) if r.choice=='right' else 'tie' if r.choice=='tie' else None,axis=1)
    groups=['rater_id','purpose','low','high','visit_time_context','evidence_version']
    conflicting=x.groupby(groups).winner.nunique().gt(1)
    audit['conflicting_pairs']=int(conflicting.sum())
    conflict_keys=set(conflicting[conflicting].index)
    binary=x[x.choice.isin(['left','right'])].copy()
    binary=binary[~binary[groups].apply(tuple,axis=1).isin(conflict_keys)]
    audit['binary_eligible_rows']=len(binary.drop_duplicates(groups))
    audit['nonbinary_rows']=int(x.choice.isin(['tie','unknown']).sum())
    audit['status']='independent_labels_available' if audit['binary_eligible_rows'] else 'blocked_no_independent_labels'
    return audit


def require_independent_labels(frame: pd.DataFrame, *, allowed_area_codes=None) -> None:
    audit=validate_labels(frame,allowed_area_codes=allowed_area_codes)
    if not audit['valid'] or audit['status']!='independent_labels_available' or audit['conflicting_pairs']:
        raise ValueError('independent purpose learning blocked: '+json.dumps(audit,ensure_ascii=False))


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    path=OUT/'purpose_pairwise_labels.csv'
    # Never overwrite user responses on rerun.
    if not path.exists():
        pd.DataFrame(columns=FIELDS).to_csv(path,index=False)
    audit=validate_labels(pd.read_csv(path))
    (OUT/'purpose_label_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2))
    print(json.dumps(audit,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
