"""Train-only numerical transforms and explicit vintage/spatial guards."""
import hashlib
import numpy as np
import pandas as pd


def safe_ratio(numerator: pd.Series, denominator: pd.Series) -> pd.DataFrame:
    valid = numerator.notna() & denominator.notna() & denominator.gt(0) & numerator.ge(0)
    valid &= np.isfinite(numerator) & np.isfinite(denominator)
    return pd.DataFrame({'value':(numerator / denominator).where(valid), 'valid':valid})


def validate_scope(frame: pd.DataFrame, quarter: int, spatial_unit: str) -> None:
    if frame.empty or 'quarter' not in frame or not frame.quarter.eq(quarter).all():
        raise ValueError('all historical inputs must match the specified quarter')
    if spatial_unit != 'administrative_dong' or 'admin_code' not in frame or 'area_code' in frame:
        raise ValueError('polygon-to-dong label/feature duplication is forbidden')
    if 'historical_use_allowed' in frame and not frame.historical_use_allowed.eq(True).all():
        raise ValueError('source not allowed for historical use')
    if 'source_date' in frame:
        limit = pd.Period(f'{quarter//10}Q{quarter%10}',freq='Q').end_time
        dates = pd.to_datetime(frame.source_date,errors='coerce')
        if dates.isna().any() or dates.gt(limit).any():
            raise ValueError('unverified or future source date')


def fit_transforms(train: pd.DataFrame, columns: list[str]) -> dict:
    if train.empty or not columns or len(set(columns)) != len(columns):
        raise ValueError('nonempty unique training inputs required')
    forbidden = ['score','percentile','discovery','movement','2030_cnt','relevance','label','choice']
    if any(any(token in col for token in forbidden) for col in columns):
        raise ValueError('final scores, discovery outputs and labels are forbidden inputs')
    values = train[columns].apply(pd.to_numeric,errors='raise').replace([np.inf,-np.inf],np.nan)
    medians, scales = {}, {}
    for col in columns:
        observed = values[col].dropna()
        medians[col] = None if observed.empty else float(observed.median())
        scale = float(observed.std(ddof=0)) if not observed.empty else 1.
        scales[col] = scale if scale > 0 else 1.
    keys = [c for c in ['date','hour','o_admdong_cd','d_admdong_cd'] if c in train]
    hashed = pd.util.hash_pandas_object(train[keys] if keys else train[columns],index=False).values.tobytes()
    return dict(columns=list(columns), medians=medians, scales=scales, train_rows=len(train),
        train_row_keys=keys, train_row_keys_sha256=hashlib.sha256(hashed).hexdigest(),
        policy='training median and standard deviation; all-missing remains NaN; explicit missing flags')


def transform(frame: pd.DataFrame, fitted: dict) -> pd.DataFrame:
    result = frame.copy()
    for col in fitted['columns']:
        value = pd.to_numeric(result[col],errors='raise').replace([np.inf,-np.inf],np.nan)
        result[col+'_missing'] = value.isna().astype(int)
        median = fitted['medians'][col]
        result[col] = np.nan if median is None else (value.fillna(median)-median)/fitted['scales'][col]
    return result
