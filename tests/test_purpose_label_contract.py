import importlib
import pandas as pd
import pytest


def module():
    return importlib.import_module('scripts.purpose_label_contract')


def labels():
    return pd.DataFrame([dict(rater_id='anon1',purpose='cafe',left_area_code=1,right_area_code=2,
        presentation_order='left_first',choice='left',visit_time_context='14:00',
        evaluated_at='2026-10-07T14:00:00+09:00',evidence_version='pilot1',
        label_source='blind_pairwise_user',consent_recorded=True)])


def test_empty_or_existing_score_is_not_independent_label():
    m=module()
    with pytest.raises(ValueError):
        m.require_independent_labels(pd.DataFrame(columns=m.FIELDS))
    x=labels();x['label_source']='existing_purpose_score'
    with pytest.raises(ValueError):
        m.require_independent_labels(x,allowed_area_codes={1,2})


@pytest.mark.parametrize('left,right',[(1,1),(1,3)])
def test_invalid_polygon_pair_rejected(left,right):
    x=labels();x['left_area_code']=left;x['right_area_code']=right
    assert not module().validate_labels(x,allowed_area_codes={1,2})['valid']


@pytest.mark.parametrize('choice',['tie','unknown'])
def test_tie_unknown_preserved_not_forced_into_binary_label(choice):
    x=labels();x['choice']=choice
    audit=module().validate_labels(x,allowed_area_codes={1,2})
    assert audit['valid']
    assert audit['binary_eligible_rows'] == 0


def test_reversed_pair_conflict_is_flagged_not_majority_voted():
    x=labels()
    reversed_row=x.copy();reversed_row['left_area_code']=2;reversed_row['right_area_code']=1
    # Both choose their left: incompatible canonical winners.
    audit=module().validate_labels(pd.concat([x,reversed_row]),allowed_area_codes={1,2})
    assert audit['conflicting_pairs'] == 1
    assert audit['binary_eligible_rows'] == 0


def test_missing_consent_or_bad_timestamp_cannot_pass():
    x=labels();x['consent_recorded']=False;x['evaluated_at']='not-a-date'
    assert not module().validate_labels(x,allowed_area_codes={1,2})['valid']


def test_tie_preference_conflict_blocks_learning_even_reversed():
    x=labels()
    other=x.copy();other['choice']='tie';other['left_area_code']=2;other['right_area_code']=1
    combined=pd.concat([x,other])
    audit=module().validate_labels(combined,allowed_area_codes={1,2})
    assert audit['conflicting_pairs'] == 1
    assert audit['binary_eligible_rows'] == 0
    with pytest.raises(ValueError):
        module().require_independent_labels(combined,allowed_area_codes={1,2})
