"""Controles estáticos previos a compilar; el build real es obligatorio."""
from pathlib import Path
import json
root=Path(__file__).resolve().parents[1]
src=(root/'frontend/src/main.tsx').read_text()
css=(root/'frontend/src/style.css').read_text()
main=(root/'backend/app/main.py').read_text()
version=json.loads((root/'frontend/public/version.json').read_text())
assert version['version']=='27.2' and version['build']=='27.2.0'
assert "const APP_VERSION = '27.2'" in src
assert "const SUGGESTIONS_ENGINE_VERSION = '27.0'" in src
assert "'version':'27.2'" in main
for marker in ('StageGuidance','schema-simple-overview','schema-simple-relations','Herramientas avanzadas','schemaRecommendations'):
    assert marker in src, marker
assert '¿Necesitas ayuda para entender esta etapa?' not in src
assert 'Explicar esta etapa' not in src
assert 'AI_ENABLED' in (root/'compose.yaml').read_text()
assert 'GEMINI_API_KEY' in (root/'compose.yaml').read_text()
assert '.stage-guidance{' in css
assert "@app.get('/api/assistant/guide/{topic}')" in main
print('OK: versión, orientación automática, navegación simplificada y compatibilidad del motor')
