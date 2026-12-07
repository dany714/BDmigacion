"""Conservative, deterministic, read-only semantic checks for tabular files.

Hints are never used to invent data, delete records, infer business policy,
or silently authorize a relationship. Date comparisons only use unambiguous ISO
calendar values, and never assume a timezone for a naive timestamp.
"""
from __future__ import annotations

from datetime import datetime
import re
import unicodedata


def compact(name: str) -> str:
    ascii_name = unicodedata.normalize('NFKD', str(name)).encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r'[^a-z0-9]', '', ascii_name)


# Signals that the *meaning* of the field is a code, even when every cell
# contains digits. Don't force every generic foreign key/ID to TEXT; existing
# INTEGER relationships must remain compatible with exported table structure.
CODE_NAMES = (
    'postal', 'zipcode', 'zip', 'postcode', 'cp', 'codigopostal',
    'telefono', 'telephone', 'phone', 'celular', 'mobile',
    'sku', 'stockcode', 'productcode', 'barcode', 'codigobarras',
    'ean', 'upc', 'isbn', 'curp', 'rfc', 'nif', 'uuid', 'uniquekey',
)


def semantic_text_column(name: str) -> bool:
    n = compact(name)
    return (n in CODE_NAMES or n.endswith(('zip', 'zipcode', 'postcode', 'postalcode'))
            or any(key in n for key in (
        'codigopostal', 'postalcode', 'zipcode', 'postcode',
        'phonenumber', 'numerotelefono', 'telefonocontacto',
        'stockcode', 'productcode', 'codigobarras', 'barcode',
    )))


def parse_unambiguous_datetime(raw: str):
    """Accept ISO date or datetime, with a valid calendar and optional offset.

    Fail closed for ambiguous locale formats such as 02/03/2026. Keep the
    original string in all cases; this parser is only used for diagnosis.
    """
    value = str(raw).strip()
    if not re.fullmatch(
        r'\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:\d{2})?)?',
        value,
    ):
        return None
    try:
        return datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None


# A small, explicit vocabulary: uncertain business semantics must *not*
# produce automatic date-order claims.
START_FIELDS = (
    'createddate', 'createdat', 'creationdate', 'datecreated',
    'fechacreacion', 'fechadecreacion', 'fechaapertura',
    'openeddate', 'openedat', 'opendate', 'startdate',
    'startat', 'fechainicio', 'fechaalta', 'registeredat',
)
END_FIELDS = (
    'closeddate', 'closedat', 'dateclosed', 'fecha cierre',
    'fechacierre', 'fechadecierre', 'resolveddate',
    'resolvedat', 'completiondate', 'completedat',
    'enddate', 'endat', 'fechafin', 'fechafinalizacion',
)
CLOSING_FIELDS = ('closeddate','closedat','dateclosed','fechacierre','fechadecierre')
STATE_FIELDS = ('status','estado','estadoregistro','situacion','estatus')
CLOSED_VALUES = {'closed','cerrado','cerrada'}


def cross_column_findings(table: dict, max_per_kind: int = 15) -> list[dict]:
    """Check date order and closure-status consistency on *all* rows.

    Incomparable timezone representations are skipped, not mislabelled. These
    observations never become migration blockers or automatic corrections.
    """
    names = {compact(c['name']): c['name'] for c in table['columns']}
    starts = [names[k] for k in START_FIELDS if k in names]
    ends = [names[k] for k in END_FIELDS if k in names]
    results = []
    if not starts or not ends:
        return results
    # One chronological check per clear pair to avoid reporting the same row
    # many times just because a file includes auxiliary timestamp columns.
    first, last = starts[0], ends[0]
    earlier = []
    comparable = 0
    skipped_zones = 0
    for idx, row in enumerate(table['rows'], 1):
        begin = parse_unambiguous_datetime(row[first])
        finish = parse_unambiguous_datetime(row[last])
        if begin is None or finish is None:
            continue
        if (begin.tzinfo is None) != (finish.tzinfo is None):
            skipped_zones += 1
            continue
        comparable += 1
        if finish < begin:
            earlier.append(idx)
    if earlier:
        results.append(dict(
            table=table['name'], column=last, related_columns=[first,last],
            kind='fecha_fin_anterior_inicio', severity='warning',
            count=len(earlier), rows=earlier[:max_per_kind],
            message=(f'La fecha de cierre o finalización es anterior a {first} en '
                     f'{len(earlier)} registro(s). Puede deberse a ajustes del sistema; '
                     'verifica ambos campos antes de decidir.'),
            checked_rows=comparable, skipped_incomparable_timezones=skipped_zones,
        ))
    # Status vs closed timestamp is only meaningful when the dataset itself
    # actually uses 'Closed' (or equivalent) as a status; do not invent a
    # closed/open workflow for arbitrary status vocabularies.
    end_name = next((names[k] for k in CLOSING_FIELDS if k in names), None)
    state_name = next((names[k] for k in STATE_FIELDS if k in names), None)
    if end_name is None or state_name is None:
        return results
    has_closed = any(compact(str(row[state_name])) in CLOSED_VALUES for row in table['rows'])
    if not has_closed:
        return results
    exceptions=[]
    for idx,row in enumerate(table['rows'],1):
        if not str(row[end_name]).strip():
            continue
        # Only report clear, correctly parsed closure timestamps. Malformed
        # cells belong to the ordinary date-format checker.
        if parse_unambiguous_datetime(row[end_name]) is None:
            continue
        status=compact(str(row[state_name]).strip())
        if status and status not in CLOSED_VALUES:
            exceptions.append(idx)
    if exceptions:
        results.append(dict(
            table=table['name'], column=state_name,
            related_columns=[state_name,end_name], kind='estado_fecha_cierre',
            severity='info', count=len(exceptions), rows=exceptions[:max_per_kind],
            message=(f'Existe una fecha en {end_name} aunque el estado no es «Closed» '
                     f'o «Cerrado» en {len(exceptions)} registro(s). Podría tratarse '
                     'de reaperturas u otros estados válidos; revisa su significado.'),
        ))
    return results


def annotate_findings(findings: list[dict]) -> list[dict]:
    """Stable metadata for presentation and reporting; preserves old fields."""
    for finding in findings:
        needs_review = finding.get('severity') == 'warning'
        finding['category'] = 'requiere_revision' if needs_review else 'informativo'
        finding['category_label'] = 'Revisar' if needs_review else 'Informativo'
        finding['automatic_action'] = False
    # Important issues first; retain deterministic row and table order within
    # the same severity class. No findings are dropped or truncated.
    return sorted(findings, key=lambda x: 0 if x['category']=='requiere_revision' else 1)
