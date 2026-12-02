"""Handoff for Hugo: import GreenFactoryPredictor and call .predict(features).

Input features must be computed from past/current sensor data only, per machine:
- seconds_since_product_s: seconds since last arrival
- products_per_min: arrivals in current plus previous 59 seconds
- avg_interval_s: expanding mean of inter-arrival gaps (requires >=2 arrivals)
Output is a recommendation for simulation, NEVER a physical machine command.
"""
from pathlib import Path
import json
import joblib
import pandas as pd

class GreenFactoryPredictor:
    def __init__(self, folder=None):
        folder = Path(folder) if folder is not None else Path(__file__).resolve().parent
        self.model = joblib.load(folder / 'greenfactory_model.joblib')  # trusted files only
        self.meta = json.loads((folder/'model_metadata.json').read_text(encoding='utf-8'))
        self.features = self.meta['features']
        self.threshold = self.meta['probability_threshold']
        self.zero_idx = list(self.model.classes_).index(0)

    def predict(self, *, seconds_since_product_s, products_per_min, avg_interval_s):
        values = [seconds_since_product_s, products_per_min, avg_interval_s]
        if any(v is None or pd.isna(v) for v in values):
            return {'status': 'insufficient_history', 'recommendation': 'KEEP_RUNNING'}
        if any(not isinstance(v,(int,float)) or not float('-inf') < float(v) < float('inf') or v < 0 for v in values):
            raise ValueError('Features must be finite non-negative numbers')
        row = pd.DataFrame([dict(zip(self.features,values))],columns=self.features)
        no_product_probability = float(self.model.predict_proba(row)[0,self.zero_idx])
        candidate = no_product_probability >= self.threshold
        return {
            'status': 'ok',
            'predicted_class': 0 if candidate else 1,
            'probability_no_product_within_10s': no_product_probability,
            'recommendation': 'ECO_SLEEP_CANDIDATE' if candidate else 'KEEP_RUNNING',
            'threshold': self.threshold,
            'model_type': 'RandomForestClassifier',
        }

if __name__ == '__main__':
    predictor=GreenFactoryPredictor()
    print(predictor.predict(seconds_since_product_s=12,products_per_min=8,avg_interval_s=10))
