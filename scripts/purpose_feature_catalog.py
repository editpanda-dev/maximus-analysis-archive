"""Inventory real features without treating existing scores as independent labels."""
from pathlib import Path
import hashlib
import json
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
CURRENT = ROOT / 'data/processed/cafe_study_leisure_integrated_20261006/five_purpose_scorecard_786.csv'
HISTORICAL = ROOT / 'data/processed/purpose_features/purpose_dong_quarter_features.csv'
OUT = ROOT / 'data/processed/purpose_feature_discovery_20261007'
METRICS = ['purpose_store_count', 'purpose_store_share', 'purpose_sales_amount',
           'purpose_sales_share', 'purpose_time_fit_amount', 'purpose_time_fit_share']
PURPOSES = ['food', 'shopping', 'cafe', 'study', 'leisure']


def catalog(current: pd.DataFrame, historical: pd.DataFrame) -> pd.DataFrame:
    rows = []

    def add(name, purpose, definition, status, source, period, unit,
            denominator='', historical_allowed=False, blocked=''):
        rows.append(dict(feature_name=name, purpose=purpose, definition=definition,
            numerator=name, denominator=denominator, source_path=str(source.relative_to(ROOT)),
            source_period=period, publication_date_status='unverified', spatial_unit=unit,
            distance_basis='not_applicable', missing_policy='retain_missing; legacy source zeros may include unavailable disclosure',
            historical_use_allowed=historical_allowed, status=status, blocked_reason=blocked))

    for purpose in sorted(historical.get('purpose', pd.Series(dtype=str)).dropna().unique()):
        for metric in METRICS:
            if metric in historical:
                denominator = {'purpose_store_share':'sum of stores across the five mapped purposes in the same dong-quarter',
                    'purpose_sales_share':'sum of disclosed sales across the five mapped purposes in the same dong-quarter',
                    'purpose_time_fit_share':'purpose disclosed total sales'}.get(metric, '')
                add(f'{purpose}_{metric}', purpose, metric,
                    'available_proxy', HISTORICAL, '2025Q3 (OD experiment); source 2023Q1–2025Q4',
                    'administrative_dong', denominator, True)
                rows[-1]['numerator'] = {'purpose_store_share':'purpose_store_count',
                    'purpose_sales_share':'purpose_sales_amount',
                    'purpose_time_fit_share':'purpose_time_fit_amount'}.get(metric,metric)
                rows[-1]['definition'] = (rows[-1]['numerator']+' / '+denominator) if denominator else metric
    for col in current:
        if any(x in col for x in ['score', 'percentile', 'discovery_signal']):
            add(col, col.split('_')[0], 'existing composite; never target or historical OD input',
                'explanation_only', CURRENT, 'mixed 2025/2026 current snapshot', 'official_area_polygon')
        elif col in ['area_km2', 'total_stores_2025q4'] or col.endswith('_count'):
            add(col, col.split('_')[0], 'current source field; time and operating conditions not independently verified',
                'available_proxy', CURRENT, 'mixed 2025/2026 current snapshot', 'official_area_polygon')
    for purpose in PURPOSES:
        add(f'{purpose}_seoul_lq', purpose, 'local purpose share / Seoul-wide purpose share',
            'blocked_missing_source', HISTORICAL, 'matched vintage required', 'administrative_dong',
            'Seoul-wide industry denominator', blocked='151 candidate dongs are not a Seoul-wide denominator')
    for name, reason in {
        'commercial_floor_productivity':'verified commercial building floor area unavailable',
        'opening_time_fit':'verified opening hours unavailable',
        'seating_capacity':'verified seats and access conditions unavailable',
        'walk_400m_complete':'complete verified walking network joins unavailable',
        'industry_entropy':'fine subindustry counts unavailable in these two inputs',
        'train_fitted_supply_residual':'matched historical area and all-store denominator unverified',
    }.items():
        add(name, 'all', reason, 'blocked_missing_source', CURRENT, 'matched vintage required',
            'official_area_polygon', blocked=reason)
    return pd.DataFrame(rows)


def audit_availability(catalog: pd.DataFrame, sources: dict[str, pd.DataFrame]) -> dict:
    current, historical = sources['current'], sources['historical']
    if 'area_code' in current and (current.area_code.isna().any() or current.area_code.duplicated().any()):
        raise ValueError('invalid or duplicate polygon keys')
    if not historical.empty and historical.duplicated(['quarter','admin_code','purpose']).any():
        raise ValueError('duplicate historical keys')
    return dict(raw_areas=len(current), eligible_areas=int(current.get('recommendation_eligible',pd.Series(False,index=current.index)).eq(True).sum()),
        historical_rows=len(historical), historical_dongs=int(historical.get('admin_code',pd.Series(dtype=int)).nunique()),
        quarters=sorted(historical.get('quarter',pd.Series(dtype=int)).unique().tolist()),
        status_counts=catalog.status.value_counts().to_dict(),
        historical_input_features=int(catalog.historical_use_allowed.sum()),
        source_missing_counts={k:v.isna().sum().to_dict() for k,v in sources.items()},
        source_zero_caveat='Legacy aggregates do not distinguish all withheld values from observed zeros; available_proxy is not verified raw data.',
        independent_purpose_labels=0, polygon_od_labels_created=False,
        historical_publication_date_verified=False)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    current, historical = pd.read_csv(CURRENT), pd.read_csv(HISTORICAL)
    result = catalog(current,historical)
    audit = audit_availability(result, {'current':current,'historical':historical})
    audit['source_sha256'] = {str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [CURRENT,HISTORICAL]}
    result.to_csv(OUT/'feature_catalog.csv', index=False)
    (OUT/'feature_availability_audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2))
    print(json.dumps({k:v for k,v in audit.items() if k != 'source_missing_counts'},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
