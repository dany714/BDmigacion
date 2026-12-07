#!/usr/bin/env python3
"""Train a semantic header classifier using provenance-bearing real-world headers.

SOURCE: tsegall/semantic-types reference.csv (Apache-2.0); fixed upstream commit
and blob hash.  Only unambiguous semantic annotations are mapped to our six
coarse categories. Numeric "amount" labels come from an explicitly documented
weak lexical filter; metrics MUST say so. No uploaded user data is used.

Groups: CSV-file source is the unit of partition. A normalized header observed
in more than one partition is excluded from every partition (no text leakage).
Test partition is untouched until final evaluation. Model and abstention policy
are selected using the validation partition only. Outputs include provenance.
"""
from __future__ import annotations
import argparse
import collections
import csv
import hashlib
import io
import json
import pathlib
import re
import sys
import urllib.error
import urllib.request
import unicodedata
from dataclasses import dataclass

from joblib import dump
import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import accuracy_score, classification_report, f1_score
from sklearn.pipeline import FeatureUnion, make_pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.svm import LinearSVC

PINNED_COMMIT = '5b7532786101722ad9cd0084da85eab414349009'
BLOB_SHA1 = 'e6dc1a0ca538dbac8711109f47a1682b7f4fb3c7'
URL = f'https://raw.githubusercontent.com/tsegall/semantic-types/{PINNED_COMMIT}/reference.csv'
LABELS = ['identifier', 'date', 'amount', 'person', 'contact', 'other']
NAME = {'identifier': 'Identificador o código', 'date': 'Fecha o momento', 'amount': 'Cantidad o importe', 'person': 'Nombre de persona', 'contact': 'Dato de contacto', 'other': 'Otro / no determinado'}
DATES = {'LocalDateTime','LocalDate','OffsetDateTime','ZonedDateTime','LocalTime'}
NUMERIC = {'Long','Double'}
CONTACT = {'EMAIL','TELEPHONE','URI.URL','STREET_ADDRESS_EN','STREET_ADDRESS2_EN','FULL_ADDRESS_EN','POSTAL_CODE.ZIP5_US','POSTAL_CODE.ZIP5_PLUS4_US','POSTAL_CODE.POSTAL_CODE_NL'}
OTHER = {'CITY','STATE_PROVINCE.STATE_US','STATE_PROVINCE.STATE_NAME_US','STATE_PROVINCE.MUNICIPALITY_NL','STATE_PROVINCE.MUNICIPALITY_CO','STATE_PROVINCE.DEPARTMENT_CO','COMPANY_NAME','GENDER.TEXT_EN','GENDER.TEXT_ES','COORDINATE.LONGITUDE_DECIMAL','COORDINATE.LATITUDE_DECIMAL','COUNTRY.TEXT_EN','COUNTRY.TEXT_ES','FREE_TEXT','SPATIAL.WKT','JOB_TITLE_EN','PERSON.AGE','INDUSTRY_EN'}
# These are weakly labeled using the genuine source's numeric BaseType and a
# conservative domain-word rule; these are NOT human-verified ground truth.
AMOUNT_RE = re.compile(r'(?i)(?:^|[\W_])(?:amount|price|cost|revenue|balance|expense|income|budget|salary|tax|fee|quantity|qty|weight|total|count|stock|units|volume|profit|discount|paid|precio|importe|costo|cantidad|monto|saldo|ventas|salario|ingreso|descuento|peso|total|litros|piezas|unidades)(?:$|[\W_])|(?:amount|price|cost|revenue|quantity|qty|weight|precio|importe|monto|saldo|costo|cantidad|total)$')



# Prevent training-serving skew: use one implementation for all features.
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]))
from app.ml_features import normalize, features, AMBIGUOUS, LABELS as LABEL_NAMES

def classify(row):
    sem=row['SemanticType'].upper().strip()
    base=row['BaseType'].strip()
    name=row['FieldName'].strip()
    if sem in {'IDENTIFIER','GUID'}:return 'identifier','semantic'
    if sem.startswith('NAME.') and sem not in {'NAME.SUFFIX'}:return 'person','semantic'
    if sem in CONTACT:return 'contact','semantic'
    if sem in OTHER:return 'other','semantic'
    if not sem and base in DATES:return 'date','base_type'
    if not sem and base in NUMERIC and AMOUNT_RE.search(name):return 'amount','weak_numeric_name'
    return None,None


def role(dataset):
    h=2166136261
    for byte in dataset.encode('utf-8'):
        h=((h ^ byte)*16777619)&0xffffffff
    h %= 100
    return 'train' if h<70 else ('val' if h<85 else 'test')


def obtain(reference=None):
    if reference:
        raw=pathlib.Path(reference).read_bytes()
    else:
        headers={'User-Agent':'public-header-ML-training/1.0'}
        request=urllib.request.Request(URL,headers=headers)
        err=None
        for attempt in range(3):
            try:
                with urllib.request.urlopen(request,timeout=90) as response:
                    raw=response.read(50_000_000)
                break
            except (TimeoutError,urllib.error.URLError) as ex:
                err=ex
        else:raise RuntimeError('No se pudo descargar el corpus público fijado') from err
    if not reference:
        blob=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        if blob!=BLOB_SHA1:raise RuntimeError('El corpus descargado no coincide con el hash Git esperado')
    return raw


def rows_for_training(raw, min_per_partition=20):
    reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if not {'File','FieldName','BaseType','SemanticType'}<=set(reader.fieldnames or []):
        raise ValueError('Cabeceras inesperadas en el dataset público')
    total=0
    candidates={}
    for row in reader:
        total+=1
        dataset=row['File'].strip()
        name=row['FieldName'].strip()
        if not dataset or not name or len(name)>100:continue
        norm=normalize(name)
        if len(norm)<3 or len(norm)>80 or norm.isnumeric():continue
        label,method=classify(row)
        if not label:continue
        candidates.setdefault(norm,[]).append((name,label,method,role(dataset),dataset))
    # Any identical header present across splits or with differing annotation
    # is excluded entirely, rather than secretly copied into both partitions.
    splits={'train':[],'val':[],'test':[]}
    conflicts=0
    for n,records in candidates.items():
        labels={x[1] for x in records}
        parts={x[3] for x in records}
        if len(labels)!=1 or len(parts)!=1:
            conflicts+=1;continue
        chosen=sorted(records,key=lambda x: (x[2]=='weak_numeric_name',x[4]))[0]
        splits[chosen[3]].append(chosen)
    for part in splits:
        splits[part].sort(key=lambda x:hashlib.sha256((x[0]+'|'+x[4]).encode()).hexdigest())
        grouped=collections.defaultdict(list)
        for row in splits[part]:grouped[row[1]].append(row)
        # Limit largest categories to bound production build latency while
        # preserving real source variety, not inventing synthetic samples.
        splits[part]=[x for cls in LABELS for x in grouped[cls][:{'train':1300,'val':350,'test':450}[part]]]
        counts=collections.Counter(x[1] for x in splits[part])
        if any(counts[cat]<min_per_partition for cat in LABELS):
            raise ValueError(f'Corpus insuficiente en {part}: {dict(counts)}')
    return total,splits,conflicts


def vectorizer():
    return FeatureUnion([
        ('char',TfidfVectorizer(analyzer='char_wb',ngram_range=(2,5),min_df=2,sublinear_tf=True)),
        ('word',TfidfVectorizer(ngram_range=(1,2),token_pattern=r'(?u)\b\w+\b',sublinear_tf=True))
    ])


def score(model,sample):
    x=[features(row[0]) for row in sample]
    y=[row[1] for row in sample]
    probs=model.predict_proba(x)
    classes=list(model.classes_)
    predictions=[classes[int(np.argmax(p))] for p in probs]
    return y,predictions,probs,classes


def accepted(y,probs,classes,names,minp,margin):
    a=[]
    for i,p in enumerate(probs):
        ranks=np.argsort(p)[::-1]
        k,j=ranks[:2]
        if (classes[k]!='other' and normalize(names[i]) not in AMBIGUOUS and
                p[k]>=minp and p[k]-p[j]>=margin): a.append(i)
    right=sum(classes[int(np.argmax(probs[i]))]==y[i] for i in a)
    return a,right/len(a) if a else 0.0


def validation_policy(y,p,classes,names):
    # Choose a policy using validation only. Evaluation remains untouched.
    opts=[]
    for prob in [0.55,0.6,0.65,0.7,0.75,0.8,0.85,0.9]:
        for margin in [0.1,0.15,0.2,0.25]:
            idx,precision=accepted(y,p,classes,names,prob,margin)
            if len(idx)>=max(20,len(y)//25) and precision>=0.87:
                opts.append((len(idx),precision,prob,margin))
    if not opts:return {'min_probability':0.9,'min_margin':0.25,'validated':False}
    _,_,prob,margin=max(opts,key=lambda x:(x[0],x[1],x[2]))
    return {'min_probability':prob,'min_margin':margin,'validated':True}


def run(reference,output,min_per_partition=20):
    raw=obtain(reference)
    total,splits,conflicts=rows_for_training(raw,min_per_partition)
    train,valid,test=(splits[x] for x in ('train','val','test'))
    x=[features(t[0]) for t in train];y=[t[1] for t in train]
    # Both competitors are trained only on source-separated training rows.
    models={
        'LogisticRegression':make_pipeline(vectorizer(),LogisticRegression(max_iter=1400,C=3.0,class_weight='balanced',random_state=42)),
        'LinearSVC_calibrado':make_pipeline(vectorizer(),CalibratedClassifierCV(LinearSVC(class_weight='balanced',random_state=42),method='sigmoid',cv=3)),
    }
    selections=[]
    for name,m in models.items():
        m.fit(x,y)
        truth,pred,p,classes=score(m,valid)
        macro=f1_score(truth,pred,labels=LABELS,average='macro',zero_division=0)
        policy=validation_policy(truth,p,classes,[r[0] for r in valid])
        a,ap=accepted(truth,p,classes,[r[0] for r in valid],policy['min_probability'],policy['min_margin'])
        selections.append((macro,ap,len(a),name,m,policy))
    macro,ap,ac,name,model,policy=max(selections,key=lambda row:(row[5]['validated'],row[0],row[1],row[2]))
    # Test is evaluated ONE time AFTER model and thresholds are chosen.
    t,p,probs,classes=score(model,test)
    keep,keep_correct=accepted(t,probs,classes,[r[0] for r in test],policy['min_probability'],policy['min_margin'])
    test_macro=float(f1_score(t,p,labels=LABELS,average='macro',zero_division=0))
    # Conservative release gate; remains false if model cannot generalize.
    gate=bool(policy['validated'] and test_macro>=0.65 and len(test)>=90 and len(keep)>=30 and keep_correct>=0.85)
    metrics={
        'model':name+' + TF-IDF por palabras y caracteres',
        'accuracy':round(float(accuracy_score(t,p)),4),
        'macro_f1':round(test_macro,4),
        'samples':len(train),'validation_samples':len(valid),'test_samples':len(test),
        'accepted_test_samples':len(keep),
        'accepted_precision':round(float(keep_correct),4),
        'coverage':round(len(keep)/len(test),4),
        'per_class':classification_report(t,p,labels=LABELS,output_dict=True,zero_division=0),
        'source':'Nombres originales de columnas de archivos públicos; etiquetas semánticas de un corpus abierto. Importe: etiquetas débiles por tipo numérico y nombre. No se usaron archivos de usuarios.',
        'limitations':'Prueba separada por archivo de origen y sin encabezados idénticos. Etiquetas automáticas/semánticas no son verdad empresarial. La clasificación de un encabezado no demuestra unicidad, tipo SQL ni significado.',
        'policy':policy, 'model_validated':gate,
        'training_provenance':{'dataset':'tsegall/semantic-types reference.csv', 'url':URL,'commit':PINNED_COMMIT,
            'blob_sha1':BLOB_SHA1,'sha256':hashlib.sha256(raw).hexdigest(),
            'license':'Apache-2.0','source_rows':total,'removed_overlapping_or_conflicting_names':conflicts,
            'split':'Por ruta del archivo de origen, FNV-1a 70/15/15; nombres normalizados repetidos entre grupos excluidos.',
            'class_counts':{part:dict(collections.Counter(x[1] for x in rows)) for part,rows in splits.items()},
            'label_origins':dict(collections.Counter(x[2] for row in train for x in [row]))},
        'validation_selection':{'macro_f1':round(float(macro),4),'accepted_precision':round(float(ap),4),'accepted_count':ac},
    }
    folder=pathlib.Path(output);folder.mkdir(parents=True,exist_ok=True)
    dump(model,folder/'classifier.joblib',compress=3)
    (folder/'metrics.json').write_text(json.dumps(metrics,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:metrics[k] for k in ('model','accuracy','macro_f1','samples','validation_samples','test_samples','accepted_test_samples','accepted_precision','coverage','model_validated')},ensure_ascii=False))
    if not gate:print('AVISO: Prueba externa insuficiente, sugerencias automáticas desactivadas; modelo y métricas guardados.',file=sys.stderr)
    return metrics

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--reference',help='CSV local original para una repetición sin descargar; pruebas con fixtures requieren --allow-fixture')
    ap.add_argument('--output',default='app/models')
    ap.add_argument('--allow-fixture',action='store_true',help='Solo uso en pruebas locales; no para liberar producción')
    args=ap.parse_args()
    if args.reference and not args.allow_fixture:
        raw=pathlib.Path(args.reference).read_bytes()
        actual=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\0'+raw).hexdigest()
        if actual!=BLOB_SHA1:ap.error('El archivo local no coincide con el corpus público fijado; no se entrenará producción')
    run(args.reference,args.output,min_per_partition=1 if args.allow_fixture else 20)
