import importlib
import pandas as pd
import pytest


def module():
    return importlib.import_module('scripts.run_purpose_feature_ablation')


def test_groups_do_not_conflate_controls_and_purpose_features():
    m = module()
    g = m.feature_groups(['o_admdong_cd','food_purpose_store_count','food_purpose_store_share',
        'cafe_purpose_sales_amount','cafe_purpose_sales_share','study_purpose_time_fit_amount','study_purpose_time_fit_share'])
    assert g['supply'] == ['food_purpose_store_count','food_purpose_store_share']
    assert len(g['consumption']) == 2
    assert len(g['temporal_activity']) == 2
    s = m.model_specs(g)
    assert 'food_purpose_store_count' not in s['minus_supply']
    assert s['ID_time_only'] == ['o_admdong_cd']


def predictions():
    return pd.DataFrame({'date':['2025-10-08']*6,'hour':[8]*6,'origin':[1]*6,
        'query_id':[1]*6,'destination':[1,2,3]*2,'model':['a']*3+['b']*3,
        'prediction':[3,2,1]*2,'actual':[2.,0.,0.]*2,'label_observed':[True,True,False]*2})


def test_mismatched_candidates_fail_instead_of_unpaired_comparison():
    x = predictions().iloc[:-1]
    with pytest.raises(ValueError):
        module().compare_predictions(x,'missing_as_zero_legacy')


def test_observed_zero_retained_and_missing_record_excluded():
    out = module().compare_predictions(predictions(),'observed_records_only')
    assert out.candidates.tolist() == [2,2]
    assert out.recall_at_5.tolist() == [1.,1.]
    assert out.ndcg_at_5.tolist() == [1.,1.]


def test_conflicting_labels_across_models_rejected():
    x=predictions()
    x.loc[3,'actual']=9
    with pytest.raises(ValueError):
        module().compare_predictions(x,'missing_as_zero_legacy')


def test_experiment_invalidates_zero_and_missing_time_denominators():
    h=pd.DataFrame({'quarter':[20253]*5,'admin_code':[1]*5,
        'purpose':['food','cafe','study','shopping','leisure'],
        'purpose_store_count':[1,0,0,0,0], 'purpose_store_share':[1,0,0,0,0],
        'purpose_sales_amount':[10.,0.,float('nan'),0.,0.], 'purpose_sales_share':[1,0,0,0,0],
        'purpose_time_fit_amount':[0.,0.,0.,0.,0.], 'purpose_time_fit_share':[0.]*5})
    result=module().prepare_historical(h)
    assert result.purpose_time_fit_share.iloc[0] == 0  # observed numerator0, positive denominator
    assert result.purpose_time_fit_share.iloc[1:].isna().all()
