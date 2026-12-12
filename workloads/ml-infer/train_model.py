"""Trains the model that ml-infer serves. Runs once at image build time.

The data is synthetic on purpose - we only care about the cost of inference,
not about what the model predicts.
"""
import joblib
from sklearn.datasets import make_classification
from sklearn.ensemble import RandomForestClassifier

X, y = make_classification(n_samples=20_000, n_features=40, n_informative=20, random_state=7)
model = RandomForestClassifier(n_estimators=120, max_depth=14, n_jobs=1, random_state=7)
model.fit(X, y)
joblib.dump(model, "model.joblib")
print("saved model.joblib")
