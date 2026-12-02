"""Train a demonstration GreenFactory Twin classifier using synthetic arrival events.
Run: python train_model.py
Outputs: greenfactory_model.joblib and model_metadata.json
"""
from pathlib import Path
import json
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import classification_report, confusion_matrix

ROOT = Path(__file__).resolve().parent
FEATURES = ['seconds_since_product_s', 'products_per_min', 'avg_interval_s']
DURATION = 300
HORIZON = 10

def arrival_runs():
    # Separate run IDs and reproducible random generator per run.
    run_id = 0
    for name, lo, hi, base in [('fast',2,5,1000),('slow',8,16,2000),('break',3,7,3000),('irregular',2,21,4000)]:
        for seed in range(base, base+50):
            run_id += 1
            rng = np.random.default_rng(seed)
            arrivals = np.cumsum(rng.integers(lo, hi, size=200))
            arrivals = arrivals[arrivals <= DURATION]
            if name == 'break':
                start = int(rng.integers(80, 141))
                end = start + int(rng.integers(50,101))
                arrivals = arrivals[(arrivals < start) | (arrivals > end)]
            yield run_id, name, arrivals

def features_for_run(run_id, scenario, arrivals):
    timeline = pd.DataFrame({'run_id':run_id,'scenario':scenario,'time_s':np.arange(DURATION+1)})
    timeline['product_arrived'] = timeline.time_s.isin(arrivals).astype(int)
    last_time = timeline.time_s.where(timeline.product_arrived.eq(1)).ffill()
    timeline['seconds_since_product_s'] = timeline.time_s - last_time
    timeline['products_per_min'] = timeline.product_arrived.rolling(60,min_periods=1).sum()
    events = pd.DataFrame({'arrival_time_s':arrivals})
    events['avg_interval_s'] = events.arrival_time_s.diff().expanding().mean()
    timeline = timeline.merge(events[['arrival_time_s','avg_interval_s']],how='left',left_on='time_s',right_on='arrival_time_s')
    timeline['avg_interval_s'] = timeline.avg_interval_s.ffill()
    next_arrival = timeline.product_arrived.shift(-1)
    timeline['product_within_T'] = next_arrival.iloc[::-1].rolling(HORIZON,min_periods=HORIZON).max().iloc[::-1]
    return timeline.dropna(subset=FEATURES+['product_within_T']).copy()

def main():
    data = pd.concat([features_for_run(*args) for args in arrival_runs()],ignore_index=True)
    X, y, groups = data[FEATURES], data['product_within_T'].astype(int), data.run_id
    outer = GroupShuffleSplit(n_splits=1,test_size=.25,random_state=42)
    train_idx, test_idx = next(outer.split(X,y,groups))
    X_train, y_train, g_train = X.iloc[train_idx], y.iloc[train_idx], groups.iloc[train_idx]
    X_test, y_test = X.iloc[test_idx], y.iloc[test_idx]
    inner = GroupShuffleSplit(n_splits=1,test_size=.25,random_state=21)
    tr_idx, val_idx = next(inner.split(X_train,y_train,g_train))
    model_val = RandomForestClassifier(n_estimators=100,max_depth=4,random_state=42)
    model_val.fit(X_train.iloc[tr_idx],y_train.iloc[tr_idx])
    probabilities = model_val.predict_proba(X_train.iloc[val_idx])
    zero_col = list(model_val.classes_).index(0)
    val_zero_probs = probabilities[:,zero_col]
    y_val = y_train.iloc[val_idx]
    # Exploratory validation threshold selection only; 0.5 remains the fallback.
    candidates = []
    for threshold in (.5,.7,.9):
        pred = np.where(val_zero_probs >= threshold, 0, 1)
        cm = confusion_matrix(y_val,pred,labels=[0,1])
        predicted_zero = int(cm[0,0]+cm[1,0])
        if predicted_zero >= 10:
            precision_zero = float(cm[0,0]/predicted_zero)
            recall_zero = float(cm[0,0]/(cm[0,0]+cm[0,1])) if cm[0,0]+cm[0,1] else 0.0
            candidates.append((precision_zero,recall_zero,threshold))
    threshold = max(candidates)[2] if candidates else .5
    final_model = RandomForestClassifier(n_estimators=100,max_depth=4,random_state=42)
    final_model.fit(X_train,y_train)
    test_zero_probs = final_model.predict_proba(X_test)[:,list(final_model.classes_).index(0)]
    test_pred = np.where(test_zero_probs >= threshold,0,1)
    print(f'Rows: {len(data)}, runs: {groups.nunique()}, train: {len(X_train)}, test: {len(X_test)}')
    print(f'Validation-selected threshold: {threshold}')
    print('Held-out test classification report:\n', classification_report(y_test,test_pred,zero_division=0))
    print('Held-out test confusion matrix [0,1]:\n',confusion_matrix(y_test,test_pred,labels=[0,1]))
    joblib.dump(final_model,ROOT/'greenfactory_model.joblib')
    metadata = {'features':FEATURES,'horizon_seconds':HORIZON,'no_product_class':0,'probability_threshold':threshold,'training_source':'synthetic data for demonstration only','n_runs':int(groups.nunique())}
    (ROOT/'model_metadata.json').write_text(json.dumps(metadata,indent=2),encoding='utf-8')
    print('Saved greenfactory_model.joblib and model_metadata.json')

if __name__ == '__main__':
    main()
