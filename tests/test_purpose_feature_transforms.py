import importlib
import numpy as np
import pandas as pd
import pytest


def module():
    return importlib.import_module('scripts.purpose_feature_transforms')


def test_test_extreme_cannot_change_training_median():
    m = module()
    fit = m.fit_transforms(pd.DataFrame({'x':[1.,3.]}), ['x'])
    assert fit['medians']['x'] == 2
    result = m.transform(pd.DataFrame({'x':[1000.,np.nan]}), fit)
    assert result.x.iloc[1] == 0
    assert fit['medians']['x'] == 2
    assert result.x_missing.tolist() == [0,1]


def test_future_and_wrong_spatial_unit_rejected():
    m = module()
    with pytest.raises(ValueError):
        m.validate_scope(pd.DataFrame({'quarter':[20261], 'admin_code':[1]}),20253,'administrative_dong')
    with pytest.raises(ValueError):
        m.validate_scope(pd.DataFrame({'quarter':[20253], 'area_code':[1]}),20253,'administrative_dong')


def test_zero_denominator_is_not_observed_zero():
    result = module().safe_ratio(pd.Series([0.,1.,0.]),pd.Series([2.,0.,np.nan]))
    assert result['value'].iloc[0] == 0
    assert result['value'].iloc[1:].isna().all()
    assert result['valid'].tolist() == [True,False,False]


@pytest.mark.parametrize('column',['food_score','movement_2030','discovery_signal_score','relevance'])
def test_final_scores_and_labels_forbidden(column):
    with pytest.raises(ValueError):
        module().fit_transforms(pd.DataFrame({column:[1,2]}),[column])


def test_all_missing_column_not_invented_as_zero():
    m = module()
    fitted = m.fit_transforms(pd.DataFrame({'x':[np.nan,np.nan]}),['x'])
    assert m.transform(pd.DataFrame({'x':[np.nan]}),fitted).x.isna().all()
