from __future__ import annotations
import json
import sqlite3
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory

from app.reporting import build_report_html
from app.report_pdf import build_report_pdf
from app.artifact_verify import FILES


def fixture():
    report={
        'generated_utc': '2026-12-01T00:00:00Z',
        'results': {'source_total':2,'destination_total':2,'changes':1,
                    'transformation_verification': {'verified_changed_cells':1},
                    'counts':{'muestra':2},'audit':[{'table':'muestra','column':'fecha','operation':'date_month_name','affected_rows':1}],
                    'approved_rules':[{'table':'muestra','column':'fecha','operation':'date_month_name','affected_rows':1,'status':'applied'}]},
        'schema':{'tables':[],'foreign_keys':[]},
        'quality_summary':{'requires_review':0,'informational':1},
        'quality_evolution':{'resolved_groups':1},
        'source_files':[{'filename':'<archivo>.csv','bytes':10,'sha256':'sha'}],
        'table_sources':[{'table':'muestra','source_name':'muestra','source_metadata':{}}],
    }
    state={'remaining_quality_findings':[{'table':'muestra','column':'fecha','severity':'info','message':'<script>alert(1)</script>','count':1}],
           'review_decisions':[], 'pending_relationships':[]}
    return report,state


def test_html_semantics_and_escape():
    report,state=fixture()
    html=build_report_html(report,state)
    assert 'Normalizar fechas con mes escrito' in html
    assert '<script>alert(1)</script>' not in html
    assert '&lt;script&gt;' in html
    assert 'para archivos Excel' not in html
    assert 'Sin dato' not in html
    assert 'DATE' in html and 'texto ISO' in html


def test_pdf_is_generated_and_complete():
    report,state=fixture()
    with TemporaryDirectory() as tmp:
        dest=Path(tmp)/'report.pdf'
        build_report_pdf(report,state,dest)
        assert dest.read_bytes().startswith(b'%PDF')
        assert dest.stat().st_size>2000


def test_verified_manifest_requires_pdf():
    assert 'report.pdf' in FILES
