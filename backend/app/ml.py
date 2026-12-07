"""Read-only semantic column suggestions, trained on public labeled column names.

Model is baked into the Docker image during its construction; no training is
performed on incoming user data, and predictions do not apply schema changes.
"""
from __future__ import annotations
import json
from functools import lru_cache
from pathlib import Path

import joblib

from .ml_features import LABELS, normalize, features, AMBIGUOUS

ARTIFACT = Path(__file__).resolve().parent / 'models'

@lru_cache(maxsize=1)
def model_and_metrics():
    metrics_path=ARTIFACT/'metrics.json'
    model_path=ARTIFACT/'classifier.joblib'
    if not metrics_path.is_file() or not model_path.is_file():
        return None, {
            'model':'No entrenado', 'accuracy':0.0, 'macro_f1':0.0,
            'samples':0,'test_samples':0,'accepted_test_samples':0,
            'accepted_precision':0.0,'coverage':0.0,'model_validated':False,
            'source':'No existe un artefacto de entrenamiento validado en esta instalación.',
            'limitations':'No se muestran sugerencias supervisadas hasta completar la construcción del modelo.',
            'policy':{'min_probability':0.9,'min_margin':0.25,'validated':False},
        }
    metrics=json.loads(metrics_path.read_text(encoding='utf-8'))
    # Only load artifacts generated in our own Docker image build. joblib uses
    # Python pickle internally and must never load user-supplied model bytes.
    model=joblib.load(model_path)
    return model,metrics


def evaluate():
    return model_and_metrics()[1]


def predict(names):
    model,metrics=model_and_metrics()
    if model is None or not metrics.get('model_validated'):
        return [_abstained(name,0,'El clasificador no ha superado las pruebas independientes.') for name in names]
    if not names:return []
    probabilities=model.predict_proba([features(n) for n in names])
    classes=list(model.classes_)
    threshold=metrics['policy']['min_probability']
    margin=metrics['policy']['min_margin']
    output=[]
    for name,p in zip(names,probabilities):
        ranked=sorted(range(len(classes)),key=lambda i:float(p[i]),reverse=True)
        best,second=ranked[:2]
        label=classes[best]
        confidence=round(float(p[best]),3)
        accept=(normalize(name) not in AMBIGUOUS and label!='other'
                and confidence>=threshold and float(p[best]-p[second])>=margin)
        if accept:
            output.append({'column':name,'suggested_category':label,
                           'category_label':LABELS[label], 'confidence':confidence,
                           'status':'suggested',
                           'reason':'Clasificación estadística orientativa del encabezado. Debes confirmar su significado y las restricciones.'})
        else:
            output.append(_abstained(name,confidence,'No hay evidencia suficiente en el encabezado para recomendar una categoría.'))
    return output


def _abstained(name,confidence,reason):
    return {'column':name,'suggested_category':None,'category_label':None,
            'confidence':confidence,'status':'abstained','reason':reason}
