"""Static packaging audit; Docker/HTTPS are verified separately on EC2."""
from pathlib import Path
import ast
import sys

root=Path(__file__).resolve().parents[1]
required=[
 'compose.yaml','.env.aws.example','backend/Dockerfile','backend/requirements.txt',
 'backend/app/main.py','backend/app/reporting.py','backend/app/report_pdf.py',
 'backend/app/artifact_verify.py','backend/scripts/demo_integral.py',
 'frontend/Dockerfile','frontend/nginx.conf','frontend/src/main.tsx',
 'frontend/public/version.json','docs/INSTALACION_AWS.md',
 'docs/MANUAL_COMPLETO_Y_EXPOSICION.md','docs/CATALOGO_API_Y_FUNCIONES.md',
 'docs/DEMOSTRACIONES_Y_PREGUNTAS.md','docs/OPERACION_AWS_Y_SEGURIDAD.md',
 'docs/INFORMES_Y_VERIFICACION.md',
]
errors=[f'Falta: {rel}' for rel in required if not (root/rel).is_file()]
for name in ['.env','Caddyfile','frontend/node_modules','frontend/dist','frontend/tsconfig.tsbuildinfo']:
    if (root/name).exists(): errors.append(f'Archivo privado o de compilación incluido: {name}')
if not errors:
    text=(root/'compose.yaml').read_text()
    for marker in ('internal: true','APP_ENV: production','BASIC_AUTH_USER','BASIC_AUTH_HASH','AI_PROVIDER','reportlab'):
        hay = (marker in text or marker in (root/'backend/requirements.txt').read_text())
        if not hay: errors.append(f'Falta marcador: {marker}')
    for file in (root/'backend').rglob('*.py'):
        try: ast.parse(file.read_text(encoding='utf8'), filename=str(file))
        except SyntaxError as exc: errors.append(f'Sintaxis Python: {file}: {exc}')
if errors:
    print('NO VERIFICADO:\n'+'\n'.join(errors)); sys.exit(1)
print('OK: distribución sin secretos; estructura y sintaxis Python verificadas.')
print('PENDIENTE: npm/Vite, Docker, HTTPS y navegación externa en EC2.')
