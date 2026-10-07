import importlib
import pandas as pd


def module():
    return importlib.import_module('scripts.purpose_feature_catalog')


def test_lq_cannot_use_candidate_mean_as_seoul_denominator():
    c = module().catalog(pd.DataFrame({'area_code':[1], 'food_score':[80]}),
                         pd.DataFrame({'quarter':[20253], 'admin_code':[2], 'purpose':['food'], 'purpose_store_share':[.3]}))
    assert c.loc[c.feature_name.eq('food_seoul_lq'), 'status'].item() == 'blocked_missing_source'


def test_current_scores_are_explanation_only():
    c = module().catalog(pd.DataFrame({'area_code':[1], 'food_score':[80]}), pd.DataFrame())
    row = c[c.feature_name.eq('food_score')].iloc[0]
    assert row.status == 'explanation_only'
    assert not row.historical_use_allowed


def test_source_preserved_and_tourism_excluded_from_eligibility():
    current = pd.DataFrame({'area_code':range(786), 'recommendation_eligible':[True]*780+[False]*6})
    audit = module().audit_availability(module().catalog(current, pd.DataFrame()), {'current':current, 'historical':pd.DataFrame()})
    assert audit['raw_areas'] == 786
    assert audit['eligible_areas'] == 780


def test_duplicate_area_keys_rejected():
    import pytest
    x = pd.DataFrame({'area_code':[1,1]})
    with pytest.raises(ValueError):
        module().audit_availability(module().catalog(x,pd.DataFrame()), {'current':x,'historical':pd.DataFrame()})
