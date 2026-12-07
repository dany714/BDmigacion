"""Versioned text features shared by trainer and deployed predictor.
No keyword is itself an auto-change rule. All classifications are probabilistic.
"""
import re
import unicodedata

LABELS = {
    'identifier':'Identificador o código',
    'date':'Fecha o momento',
    'amount':'Cantidad o importe',
    'person':'Nombre de persona',
    'contact':'Dato de contacto',
    'other':'Otro / no determinado',
}
AMBIGUOUS = {'name','number','code','ref','reference','total','count','time','value','text','data','field','id number','rating','year','date','id'}

def normalize(s):
    s=unicodedata.normalize('NFKD',str(s))
    s=''.join(c for c in s if not unicodedata.combining(c))
    s=re.sub(r'([a-z0-9])([A-Z])',r'\1 \2',s)
    return re.sub(r'[^a-zA-Z0-9]+',' ',s).strip().lower()

def features(s):
    n=normalize(s)
    feats=[]
    for word,pat in [('has_id',r'(?:^|\s)(id|identifier|uuid|guid|fid)(?:$|\s)|\wid$'),
                     ('has_date',r'(?:^|\s)(date|fecha|time|timestamp|datum)(?:$|\s)|\bat$'),
                     ('has_person',r'\b(first|last|given|family|surname|name|nombre|apellido)\b'),
                     ('has_contact',r'\b(email|phone|telefono|url|postal|address|correo)\b'),
                     ('has_amount',r'\b(price|amount|cost|importe|cantidad|qty|precio|total|saldo|monto)\b')]:
        if re.search(pat,n):feats.append(word)
    return n+' '+' '.join(feats*2)
