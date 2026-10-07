"""Fixed-spec forward-date ablation of public OD features, not purpose labels.

Run from repository root: python3 -m scripts.run_purpose_feature_ablation
"""
from pathlib import Path
import hashlib
import json
import numpy as np
import pandas as pd
from lightgbm import LGBMRanker
from scripts.purpose_feature_catalog import HISTORICAL, OUT, ROOT, METRICS
from scripts.purpose_feature_transforms import fit_transforms, transform, validate_scope, safe_ratio

OD = ROOT/'data/processed/reanalysis_20261007/model/od_origin_rows.csv.gz'
CONTROLS = ['o_admdong_cd','d_admdong_cd','log_train_move_time','travel_time_bucket','hour_sin','hour_cos']
KEYS = ['date','hour','origin','query_id','destination']


def feature_groups(columns: list[str]) -> dict[str,list[str]]:
    suffixes = {'supply':('purpose_store_count','purpose_store_share'),
        'consumption':('purpose_sales_amount','purpose_sales_share'),
        'temporal_activity':('purpose_time_fit_amount','purpose_time_fit_share')}
    groups = {name:[c for c in columns if any(c.endswith('_'+s) for s in tails)] for name,tails in suffixes.items()}
    groups['controls'] = [c for c in columns if c in CONTROLS]
    recognized = sum(groups.values(),[])
    if set(columns)-set(recognized):
        raise ValueError('unknown or forbidden model inputs')
    return groups


def model_specs(groups: dict[str,list[str]]) -> dict[str,list[str]]:
    full = groups['controls'] + sum([groups[k] for k in ['supply','consumption','temporal_activity']],[])
    return {'ID_time_only':groups['controls'], 'full':full,
        **{'minus_'+g:[c for c in full if c not in groups[g]] for g in ['supply','consumption','temporal_activity']}}


def metrics(actual, predicted, k=5):
    actual, predicted = np.asarray(actual,float), np.asarray(predicted,float)
    if actual.sum() <= 0:
        return np.nan,np.nan
    order = np.argsort(-predicted,kind='stable')[:k]
    discount = np.log2(np.arange(2,len(order)+2))
    recall = (actual[order]>0).sum()/(actual>0).sum()
    dcg = (np.log2(1+actual[order])/discount).sum()
    ideal = (np.log2(1+np.sort(actual)[::-1][:k])/discount).sum()
    return float(recall),float(dcg/ideal)


def compare_predictions(predictions: pd.DataFrame,label_policy: str) -> pd.DataFrame:
    if label_policy not in ['missing_as_zero_legacy','observed_records_only']:
        raise ValueError('unknown label policy')
    if predictions.empty or predictions[KEYS+['model','actual','prediction','label_observed']].isna().any().any():
        raise ValueError('empty or incomplete comparison')
    if predictions.duplicated(KEYS+['model']).any():
        raise ValueError('duplicate prediction keys')
    if not predictions.label_observed.isin([True,False]).all():
        raise ValueError('label_observed must be boolean')
    if predictions.actual.lt(0).any() or not np.isfinite(predictions[['actual','prediction']]).all().all():
        raise ValueError('invalid flow or prediction')
    models = predictions.model.unique()
    membership = predictions.groupby(KEYS).model.nunique()
    if not membership.eq(len(models)).all():
        raise ValueError('models must share identical query and destination keys')
    if predictions.groupby(KEYS)[['actual','label_observed']].nunique().gt(1).any().any():
        raise ValueError('models have conflicting evaluation labels')
    selected = predictions if label_policy == 'missing_as_zero_legacy' else predictions[predictions.label_observed.eq(True)]
    rows = []
    for key,g in selected.sort_values('destination').groupby(['date','hour','origin','query_id','model']):
        recall,ndcg = metrics(g.actual,g.prediction)
        rows.append(dict(zip(['date','hour','origin','query_id','model'],key),
            label_policy=label_policy, candidates=len(g), missing_records=int((~g.label_observed).sum()),
            recall_at_5=recall, ndcg_at_5=ndcg))
    return pd.DataFrame(rows)


def candidate_mart(od,dest,previous):
    observed = od[od.d_admdong_cd.isin(dest.d_admdong_cd)].groupby(
        ['date','hour','o_admdong_cd','d_admdong_cd'],as_index=False).agg(
            movement_2030=('2030_cnt','sum'), observed_move_time=('move_time','mean'))
    observed['label_observed'] = True
    support = observed[observed.date.isin(previous)].groupby(
        ['hour','o_admdong_cd','d_admdong_cd'],as_index=False).observed_move_time.mean().rename(columns={'observed_move_time':'train_move_time'})
    support = support[support.train_move_time.between(0,30)]
    mart = observed[['date','hour','o_admdong_cd']].drop_duplicates().merge(support,on=['hour','o_admdong_cd'])
    mart = mart.merge(observed.drop(columns='observed_move_time'),on=['date','hour','o_admdong_cd','d_admdong_cd'],how='left')
    mart['label_observed'] = mart.label_observed.eq(True)
    mart['movement_2030'] = mart.movement_2030.fillna(0)
    mart = mart.merge(dest,on='d_admdong_cd',validate='many_to_one')
    mart['log_train_move_time'] = np.log1p(mart.train_move_time)
    mart['travel_time_bucket'] = np.select([mart.train_move_time.le(10),mart.train_move_time.le(20)],[0,1],default=2)
    mart['hour_sin'] = np.sin(mart.hour*2*np.pi/24)
    mart['hour_cos'] = np.cos(mart.hour*2*np.pi/24)
    mart['query_id'] = pd.factorize(pd.MultiIndex.from_frame(mart[['date','hour','o_admdong_cd']]))[0]
    mart['relevance'] = np.floor(np.log1p(mart.movement_2030)*2).clip(0,63).astype(int)
    return mart


def paired_effects(query_metrics):
    rows=[]
    for policy,g in query_metrics.groupby('label_policy'):
        wide=g.pivot(index=['date','hour','origin','query_id'],columns='model',values='ndcg_at_5').dropna()
        for model in [c for c in wide if c!='full']:
            delta=wide['full']-wide[model]
            origins=wide.index.get_level_values('origin').unique()
            sums=delta.groupby(level='origin').sum().reindex(origins).to_numpy()
            counts=delta.groupby(level='origin').size().reindex(origins).to_numpy()
            rng=np.random.default_rng(20261007)
            index=rng.integers(0,len(origins),(20000,len(origins)))
            bootstrap=sums[index].sum(axis=1)/counts[index].sum(axis=1)
            low,high=np.quantile(bootstrap,[.025,.975])
            rows.append(dict(label_policy=policy,comparison='full - '+model,
                ndcg_delta=float(delta.mean()),ci_low=float(low),ci_high=float(high),
                queries=len(wide),origins=len(origins),
                ci_scope='query-weighted origin cluster bootstrap conditional on these dates/fitted models; exploratory, no multiple-testing correction'))
    return pd.DataFrame(rows)


def prepare_historical(frame: pd.DataFrame) -> pd.DataFrame:
    """Rebuild the identifiable time ratio; undefined is not observed zero.

    Store/sales shares remain legacy mapped-industry composition proxies.
    Their original disclosure state cannot be recovered from this aggregate.
    """
    validate_scope(frame,20253,'administrative_dong')
    result=frame.copy()
    result['purpose_time_fit_share']=safe_ratio(result.purpose_time_fit_amount,
        result.purpose_sales_amount)['value']
    return result


def main():
    OUT.mkdir(parents=True,exist_ok=True)
    raw = pd.read_csv(HISTORICAL)
    historical = prepare_historical(raw[raw.quarter.eq(20253)].copy())
    dest = historical.pivot(index='admin_code',columns='purpose',values=METRICS)
    dest.columns=[f'{purpose}_{metric}' for metric,purpose in dest.columns]
    dest=dest.reset_index().rename(columns={'admin_code':'d_admdong_cd'})
    features=[c for c in dest if c!='d_admdong_cd']
    if dest[features].lt(0).any().any():
        raise ValueError('negative input aggregate')
    dest[features]=np.log1p(dest[features])  # Preserve inherited transform; not a second log.
    specs=model_specs(feature_groups(CONTROLS+features))
    od=pd.read_csv(OD,parse_dates=['date'])
    if od['2030_cnt'].isna().any() or od['2030_cnt'].lt(0).any():
        raise ValueError('unknown source flow must not become observed zero')
    dates=sorted(od.date.unique())
    if len(dates)!=7:
        raise ValueError('approved experiment expects seven dates')
    predictions, manifests=[],[]
    for i in range(2,len(dates)):
        previous=set(dates[:i]);day=pd.Timestamp(dates[i])
        mart=candidate_mart(od,dest,previous)
        train=mart[mart.date.isin(previous)].copy()
        test=mart[mart.date.eq(day)].copy()
        if train.date.max()>=test.date.min():
            raise ValueError('non-forward split')
        fitted=fit_transforms(train,features)
        train,test=transform(train,fitted),transform(test,fitted)
        train=train.sort_values('query_id')
        local=train.groupby(['hour','o_admdong_cd','d_admdong_cd']).movement_2030.mean()
        index=pd.MultiIndex.from_frame(test[['hour','o_admdong_cd','d_admdong_cd']])
        test['prior_od_popularity']=local.reindex(index).fillna(0).to_numpy()
        for name,cols in specs.items():
            # Missing indicators travel with their group, never with controls-only.
            columns=cols+[c+'_missing' for c in cols if c in features]
            model=LGBMRanker(objective='lambdarank',n_estimators=300,learning_rate=.06,
                num_leaves=24,min_child_samples=30,random_state=20261007,n_jobs=4,
                verbosity=-1,label_gain=list(range(64)))
            model.fit(train[columns],train.relevance,group=train.groupby('query_id',sort=False).size().tolist())
            test[name]=model.predict(test[columns])
        key_frame=test[['date','hour','o_admdong_cd','query_id','d_admdong_cd','movement_2030','label_observed']].rename(
            columns={'o_admdong_cd':'origin','d_admdong_cd':'destination','movement_2030':'actual'})
        for name in [*specs,'prior_od_popularity']:
            predictions.append(key_frame.assign(model=name,prediction=test[name].to_numpy()))
        manifests.append(dict(train_dates=[str(pd.Timestamp(d).date()) for d in sorted(previous)],test_date=str(day.date()),
            transforms=fitted,feature_columns=specs,train_rows=len(train),test_rows=len(test),
            test_key_sha256=hashlib.sha256(pd.util.hash_pandas_object(key_frame[KEYS],index=False).values.tobytes()).hexdigest()))
        print('Evaluated',day.date(),'train',len(train),'test',len(test),flush=True)
    prediction=pd.concat(predictions,ignore_index=True)
    query=pd.concat([compare_predictions(prediction,p) for p in ['missing_as_zero_legacy','observed_records_only']],ignore_index=True)
    comparison=query.groupby(['label_policy','model']).agg(queries=('query_id','size'),
        valid_queries=('ndcg_at_5','count'),recall_at_5=('recall_at_5','mean'),ndcg_at_5=('ndcg_at_5','mean')).reset_index()
    effects=paired_effects(query)
    prediction.to_csv(OUT/'predictions.csv.gz',index=False)
    query.to_csv(OUT/'query_metrics.csv',index=False)
    comparison.to_csv(OUT/'model_comparison.csv',index=False)
    effects.to_csv(OUT/'feature_group_ablation.csv',index=False)
    query.groupby(['label_policy','date','origin','model'])[['recall_at_5','ndcg_at_5']].mean().to_csv(OUT/'date_origin_metrics.csv')
    (OUT/'split_manifest.json').write_text(json.dumps(manifests,ensure_ascii=False,indent=2))
    audit=dict(evaluation='retrospective forward-date public all-purpose 2030 flow',purpose_labels=False,quarter=20253,
        source_sha256={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [HISTORICAL,OD]},
        source_publication_date_verified=False,current_2026_poi_used=False,folds=len(manifests),
        invalid_time_ratio_rows=int(historical.purpose_time_fit_share.isna().sum()),
        training_label_policy='absent public OD records filled zero (legacy); no observed-only retraining',
        candidate_policy='training-period observed hour-origin-destination mean travel time <=30, not verified transit graph',
        all_missing_feature_policy='remains NaN; unavailable value never inferred from label',
        taxonomy_caveat='inherited study proxy and mixed leisure/night activity; not verified individual-purpose relevance',
        confidence_interval_scope='origin clusters, fixed week and models; exploratory not confirmatory')
    (OUT/'audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2))
    lines=['# 목적 피처 발굴: 현재 실행 결과 (2026-10-07)',
        '\n## 무엇을 검증했는가\n공급·소비·시간활동 피처 묶음이 **행정동 전체 2030 이동량** 예측에 주는 추가 정보를 비교했다. 식사·카페·공부의 실제 선택 라벨은 없으므로 목적별 추천 정확도나 저인지 소규모 상권 발굴을 입증한 실험은 아니다.',
        f'\n## 고정 설계\n2025-10-06~12의 7일 원천 중 10-08~12를 하루씩 평가한다. 매 평가일 이전 날짜만 학습한다. 2025Q3 151개 행정동의 30개 대리지표를 사용하며, ID·이동시간·시간구간·시각을 통제한다. 시간비율의 분모가 0 또는 미확인인 {audit["invalid_time_ratio_rows"]}건은 NaN으로 정정하고 결측 표시를 만든다. 피처값은 기존 log1p 후 학습 중앙값·척도로 변환한다. 제거 모형은 매번 재학습한다. 목적별 결측 표시도 해당 묶음과 함께 제거한다. 점포·매출 비중의 분모는 모든 업종이 아니라 원천에서 5목적에 매핑된 업종의 합이다.',
        '\n## 동일 조건 성능\n|공개기록 평가정책|모형|유효 쿼리|Recall@5|NDCG@5|\n|---|---|---:|---:|---:|']
    for r in comparison.itertuples():
        lines.append(f'|{r.label_policy}|{r.model}|{r.valid_queries}|{r.recall_at_5:.4f}|{r.ndcg_at_5:.4f}|')
    lines.extend(['\nRecall@5는 상위5 안의 양의 이동 목적지 수 / 모든 양의 이동 목적지 수다. 목적 라벨 없이도 이동량을 관련도로 사용해 계산할 수 있으나 목적 적합성 지표는 아니다. NDCG@5는 log₂(1+이동량)을 순위별 log₂(순위+1)로 할인한 합을 이상적 이동량 순서의 합으로 나눈다. 동점은 목적지 코드 순으로 고정하며 영합 쿼리는 평가값을 NaN으로 남긴다.',
        '\n## 묶음을 제거했을 때\n양의 차이는 해당 묶음을 포함한 full 모형이 더 높다는 뜻이다. 음수는 제거 모형이 더 높다는 뜻이며 숨기지 않는다. 공급과 소비처럼 상관된 묶음의 단독 제거를 개별 변수의 인과효과나 무용성으로 해석하지 않는다.\n\n|정책|full − 비교모형|NDCG 차이|출발지 군집 95% 구간|\n|---|---|---:|---|'])
    for r in effects.itertuples():
        lines.append(f'|{r.label_policy}|{r.comparison}|{r.ndcg_delta:.5f}|[{r.ci_low:.5f}, {r.ci_high:.5f}]|')
    lines.extend(['\n## 해석 경계\n- 관측기록만 평가는 미공개 후보를 제거하므로 전체 후보 적합성 평가가 아니며 두 정책의 점수를 그대로 비교해 성능 개선이라 할 수 없다. 학습의 누락=0 가정은 아직 남아 있다.\n- 군집 구간은 동일 주·고정 모형에서 출발지 간 변동만 반영한다. 다른 주·공간 일반화, 반복 학습 불확실성, 다중비교 보정은 아니다.\n- 후보는 학습 통행의 관측 평균시간 조건이다. 대중교통 경로의 실제30분 가능성·모든 서울 목적지를 검증한 결과가 아니다.\n- Q3 기준기간은 맞췄지만 당시 공개일은 미확인이다. 회고적 실험이지 실제 배포 시점 누수차단을 완전히 증명한 것은 아니다.\n- 서울 전체 업종 분모·상업용 연면적·완전 보행권·좌석·영업시간 피처는 미확보로 차단했다. 과거 원천의 공부·여가 정의도 목적 라벨이 아니다.\n- EBM, 독립 목적 라벨 학습, 안정성 선택, SHAP 재분석 및 폴리곤 저평가 검증은 이번 실행에 포함하지 않았다.',
        '\n## 다음 검증\n780개 하위 상권에서 블라인드 목적 쌍대평가를 수집한다. 기존 점수를 라벨로 쓰지 않고, 목적 적합성·인지도·실제 방문을 별도 측정한다. 이 라벨로 Elastic Net·EBM·LightGBM을 비교하고 소규모 후보의 적합성이 외부 상권에서도 유지되는지 검증한다.',
        '\n## 재실행과 산출물\n`python3 -m scripts.purpose_feature_catalog` 및 `python3 -m scripts.run_purpose_feature_ablation`. 출력은 `data/processed/purpose_feature_discovery_20261007/`의 카탈로그·예측·분할 명세·평가표·감사 파일이다. 두 입력 CSV는 별도 로컬 원천이며 저장소의 생성 스크립트만으로 원천 배포권한이 생기지 않는다.'])
    (ROOT/'docs/purpose_feature_discovery_results_20261007.md').write_text('\n'.join(lines))
    print(comparison.to_string(index=False),flush=True)


if __name__=='__main__':
    main()
