import importlib
from app import ai_assistant as ai

def test_gemini_status_requires_consent_and_key(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'gemini')
    monkeypatch.setenv('AI_ENABLED', 'true')
    monkeypatch.delenv('GEMINI_API_KEY', raising=False)
    assert ai.availability()['available'] is False
    monkeypatch.setenv('GEMINI_API_KEY', 'test-placeholder')
    assert ai.availability()['available'] is True
    assert ai.availability()['provider'] == 'Google Gemini'

def test_gemini_payload_uses_counts_not_column_names():
    s={'profiles':[{'rows':10,'columns':['private_col']}], 'approved':[], 'quality_findings':[{'kind':'fecha_ambigua','table':'private_table','value':'private_value'}]}
    context=ai._prepare_context(s,'review')
    assert context['registros']==10
    assert 'private_col' not in str(context)
    assert 'private_table' not in str(context)
    assert 'private_value' not in str(context)


def test_gemini_explain_does_not_include_private_records(monkeypatch):
    """La prueba de Gemini no depende de la configuracion OpenAI del host."""
    import json
    monkeypatch.setenv('AI_ENABLED', 'true')
    monkeypatch.setenv('AI_PROVIDER', 'gemini')
    monkeypatch.setenv('GEMINI_API_KEY', 'placeholder-test-only')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    captured = {}
    class Response:
        def __enter__(self): return self
        def __exit__(self, *args): return None
        def read(self, limit):
            return json.dumps({'candidates': [{'content': {'parts': [
                {'text': 'Comprueba que los identificadores sean unicos antes de confirmar relaciones.'}
            ]}}]}).encode()
    def fake_urlopen(req, timeout):
        captured['url'] = req.full_url
        captured['payload'] = json.loads(req.data)
        return Response()
    monkeypatch.setattr(ai.urllib.request, 'urlopen', fake_urlopen)
    state = {
        'profiles': [{'table': 'clientes_privados', 'rows': 10, 'columns': ['nombre_secreto']}],
        'schema': {'foreign_keys': []},
        'quality_findings': [{'kind': 'fecha_ambigua', 'message': 'mensaje privado'}],
        'edits': [{'value': 'VALOR_PRIVADO'}],
    }
    result = ai.explain(state, 'gemini-regression', 'schema', True)
    assert result['generated'] is True
    assert result['provider'] == 'Google Gemini'
    assert 'generativelanguage.googleapis.com' in captured['url']
    serialized = json.dumps(captured['payload'], ensure_ascii=False)
    for secret in ('clientes_privados', 'nombre_secreto', 'mensaje privado', 'VALOR_PRIVADO'):
        assert secret not in serialized
    assert 'fecha_ambigua' in serialized
