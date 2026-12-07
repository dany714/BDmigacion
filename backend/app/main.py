from __future__ import annotations
import copy, json, os, shutil, tempfile, time, uuid, zipfile, hashlib, threading, asyncio
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, File, UploadFile, HTTPException, Header, Body, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from .jobs import jobs
from .quality_progress import quality_evolution, key_candidates, type_candidates
from .readers import read_tabular_file
from .sheet_blocks import inspect_xlsx, extract_selected_xlsx, preview_review_xlsx
from .insights import relation_proposals, quality_findings, migration_preflight
from .engine import (MAX_ROWS, MigrationError, parse_csv,parse_excel,make_tables,profile,suggestions,default_schema,normalized_schema,validate_schema,generate,erd_svg,converted,transform_value,resolve_cell,MAX_CELLS)

ROOT=Path(os.getenv('DATA_DIR','/tmp/databridge_data')).resolve(); ROOT.mkdir(parents=True,exist_ok=True)
MAX_UPLOAD=int(os.getenv('MAX_UPLOAD_MB','100'))*1024*1024
MAX_FILES=int(os.getenv('MAX_FILES','8'))
MAX_TOTAL_UPLOAD=int(os.getenv('MAX_TOTAL_UPLOAD_MB','200'))*1024*1024
TTL=int(os.getenv('RETENTION_HOURS','2'))*3600
LOCK=threading.RLock()
SUGGESTIONS_ENGINE_VERSION='27.0'

def ensure_editable(token):
    if jobs.active(token):
        raise HTTPException(409, 'Hay una generación en curso. Espera a que termine o solicita su cancelación antes de modificar la sesión.')
@asynccontextmanager
async def lifespan(app:FastAPI):
    async def janitor():
        while True:
            await asyncio.sleep(900)
            with LOCK:cleanup()
    task=asyncio.create_task(janitor())
    try:yield
    finally:
        task.cancel()
        try:await task
        except asyncio.CancelledError:pass

APP_ENV=os.getenv('APP_ENV','development').strip().lower()
PRODUCTION=APP_ENV=='production'
MAX_ACTIVE_SESSIONS=max(0,int(os.getenv('MAX_ACTIVE_SESSIONS','0')))
app=FastAPI(title='Migration API',docs_url=None if PRODUCTION else '/api/docs',redoc_url=None,openapi_url=None if PRODUCTION else '/api/openapi.json',lifespan=lifespan)
origins=os.getenv('ALLOWED_ORIGINS','http://localhost:5173,http://127.0.0.1:5173').split(',')
app.add_middleware(CORSMiddleware,allow_origins=origins,allow_methods=['GET','POST','PUT','DELETE'],allow_headers=['Content-Type','X-Session-Token'])

def fail(e):
    if isinstance(e,HTTPException): raise e
    if isinstance(e,(MigrationError, ValueError)): raise HTTPException(422,detail=str(e))
    raise e

def path_for(token):
    try: uuid.UUID(token)
    except (ValueError,TypeError,AttributeError): raise HTTPException(400,'Identificador de sesión inválido.')
    path=ROOT/token
    if not path.is_dir(): raise HTTPException(404,'Sesión no encontrada o caducada.')
    if time.time()-path.stat().st_mtime>TTL:
        shutil.rmtree(path,ignore_errors=True); raise HTTPException(410,'Sesión caducada.')
    return path

def read(token,with_tables=False):
    folder=path_for(token)
    state=json.loads((folder/'state.json').read_text(encoding='utf8'))
    if with_tables:
        data_file=folder/'tables.json'
        state['tables']=json.loads(data_file.read_text(encoding='utf8')) if data_file.exists() else []
    return folder,state

def save(folder,state):
    # Keep heavy source rows separate: editing settings does not rewrite megabytes of data.
    if state.pop('_tables_dirty',False):
        temp_tables=folder/'tables.tmp'
        temp_tables.write_text(json.dumps(state['tables'],ensure_ascii=False),encoding='utf8')
        os.replace(temp_tables,folder/'tables.json')
    metadata={k:v for k,v in state.items() if k!='tables'}
    temp=folder/'state.tmp'
    temp.write_text(json.dumps(metadata,ensure_ascii=False),encoding='utf8')
    os.replace(temp,folder/'state.json'); os.utime(folder,None)

def public(state):
    return {k:v for k,v in state.items() if k not in ('tables','sha256','table_meta','previews')}

def cleanup():
    for folder in ROOT.iterdir():
        if folder.is_dir() and time.time()-folder.stat().st_mtime>TTL: shutil.rmtree(folder,ignore_errors=True)

# Estado informativo de la API. No expone datos temporales de los usuarios.
@app.get('/api/')
def api_home():
    return {
        'status':'ok',
        'service':'API de migración asistida',
        'version':'27.2',
        'endpoints':{
            'health':'/api/health',
            'config':'/api/config',
            'ml_metrics':'/api/ml/metrics',
            'metrics':'/api/metrics',
            'guided_review':'/api/sessions/{session}/review/guide',
            'ai_assistant':'/api/sessions/{session}/assistant/explain'
        },
        'note':'Las métricas describen la evaluación del clasificador de encabezados; no garantizan precisión sobre archivos empresariales externos.'
    }

@app.get('/api/config')
def public_config(): return {'max_upload_mb':MAX_UPLOAD//(1024*1024),'max_files':MAX_FILES,'max_rows':MAX_ROWS,'max_cells':MAX_CELLS,'max_total_upload_mb':MAX_TOTAL_UPLOAD//1048576,'retention_hours':TTL//3600,'generation_jobs_max_pending':int(os.getenv('MAX_PENDING_GENERATIONS','3'))}

@app.get('/api/health')
def health(): return {'status':'ok'}

# La IA explica las decisiones; nunca modifica datos ni propuestas.
class ExplainRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=20)
    consent: bool = False

@app.get('/api/assistant/status')
def assistant_status():
    from .ai_assistant import availability
    return availability()

@app.get('/api/assistant/guide/{topic}')
def automatic_stage_guidance(topic: str):
    from .ai_assistant import stage_guide
    # No session token or data are read. Only the fixed stage identifier is used.
    return stage_guide(topic)

@app.post('/api/sessions/{token}/assistant/explain')
def assistant_explain(token: str, request: ExplainRequest):
    from .ai_assistant import explain
    _, state = read(token)
    if not state.get('profiles'):
        raise HTTPException(422, 'Primero importa los archivos de tu migración.')
    return explain(state, token, request.topic, request.consent)

@app.post('/api/sessions')
def new_session():
    with LOCK:
        cleanup()
        if MAX_ACTIVE_SESSIONS and sum(1 for folder in ROOT.iterdir() if folder.is_dir()) >= MAX_ACTIVE_SESSIONS:
            raise HTTPException(429,'El servicio ha alcanzado el límite de sesiones temporales. Inténtalo más tarde.')
        token=str(uuid.uuid4()); folder=ROOT/token; folder.mkdir(mode=0o700)
        state={'files':[],'profiles':[],'suggestions':[],'approved':[],'schema':{'tables':[],'foreign_keys':[]},'audit':[],'results':None,'created_at':time.time(),'issues':[],'relationships':[],'quality_findings':[],'table_meta':[],'previews':[],'edits':[],'review_decisions':[],'excluded_source_cells':[],'suggestions_engine_version':SUGGESTIONS_ENGINE_VERSION}
        save(folder,state)
        return {'session':token,'retention_hours':TTL//3600}

@app.post('/api/sessions/{token}/review/refresh-suggestions')
def refresh_suggestions(token:str):
    """Recalcular SOLO propuestas de una sesión importada anteriormente.

    Las aprobaciones, correcciones puntuales, relaciones, originales y archivos
    generados no cambian. Conservar propuestas ya aprobadas permite revertirlas.
    """
    ensure_editable(token)
    with LOCK:
        ensure_editable(token)
        folder,state=read(token,with_tables=True)
        if not state.get('tables'):
            raise HTTPException(422,'Primero importa los archivos de la migración.')
        fresh=suggestions(state['tables'],verified_semantic_hints(state['tables']))
        by_id={item['id']:item for item in fresh}
        for item in state.get('suggestions',[]):
            if item['id'] in state.get('approved',[]) and item['id'] not in by_id:
                by_id[item['id']]=item
        missing=set(state.get('approved',[]))-set(by_id)
        if missing:
            raise HTTPException(409,'No se pudieron conservar todas las aprobaciones anteriores. La sesión sigue intacta.')
        state['suggestions']=list(by_id.values())
        state['suggestions_engine_version']=SUGGESTIONS_ENGINE_VERSION
        save(folder,state)
        return public(state)

@app.get('/api/sessions/{token}')
def get_session(token:str):
    _,state=read(token); return public(state)

@app.delete('/api/sessions/{token}')
def delete_session(token:str):
    ensure_editable(token)
    with LOCK:
        ensure_editable(token)
        folder=path_for(token); shutil.rmtree(folder); return {'deleted':True}

def verified_semantic_hints(tables):
    """Read-only ML hints; an unavailable model must not block importing files.

    Only accepted labels from the validated model can broaden discovery. Value
    transformations remain deterministic, previewable and authorization-only.
    """
    try:
        from .ml import evaluate,predict
        if not evaluate().get('model_validated'):
            return {}
        hints={}
        for t in tables:
            for p in predict([c['name'] for c in t['columns']]):
                if p.get('status')=='suggested' and p.get('suggested_category') in ('date','amount'):
                    hints[(t['name'],p['column'])]=p['suggested_category']
        return hints
    except (OSError,ValueError,RuntimeError,KeyError,ImportError):
        return {}

def _validate_and_commit_upload(token:str, staged:list[dict]):
    """Atomic replacement: every selected source must validate before state changes.

    Errors are per-file so the UI can offer an explicit remove-and-retry action.
    No successfully parsed subset is silently imported.
    """
    with LOCK:
        ensure_editable(token)
        folder,state=read(token)
        all_tables=[]; files_meta=[]; used=set()
        errors=[]; valid=[]; total_rows=0; total_cells=0
        for entry in staged:
            name=entry['filename']
            try:
                parsed=read_tabular_file(entry['path'],entry['ext'])
                next_rows=sum(len(rows) for _,rows,_ in parsed)
                next_cells=sum(len(rows)*len(heads) for heads,rows,_ in parsed)
                if total_rows+next_rows>MAX_ROWS or total_cells+next_cells>MAX_CELLS:
                    raise MigrationError('Se supera el límite conjunto de filas o celdas. Divide la migración en lotes más pequeños.')
                tables=make_tables(parsed,Path(name).stem,used)
                total_rows+=next_rows; total_cells+=next_cells
                all_tables.extend(tables)
                files_meta.append({'filename':name,'bytes':entry['bytes'],'sha256':entry['sha256']})
                valid.append(name)
            except (MigrationError, ValueError, UnicodeError, zipfile.BadZipFile) as exc:
                errors.append({'index':entry['index'],'filename':name,'message':str(exc)})
        if errors:
            first=errors[0]
            message=f'No se importó ningún archivo: «{first["filename"]}» — {first["message"]}'
            if len(errors)>1: message+=f' (y {len(errors)-1} {"archivo" if len(errors)==2 else "archivos"} más con problemas).'
            raise HTTPException(422,detail={'message':message,'invalid_files':errors,'valid_files':valid})
        prof=[profile(t) for t in all_tables]
        state.update({'tables':all_tables,'_tables_dirty':True,'files':files_meta,'profiles':prof,'suggestions':suggestions(all_tables,verified_semantic_hints(all_tables)),'suggestions_engine_version':SUGGESTIONS_ENGINE_VERSION,'approved':[], 'schema':default_schema(all_tables),'audit':[],'results':None,'issues':[],'relationships':relation_proposals(all_tables),'quality_findings':quality_findings(all_tables),'edits':[],'review_decisions':[],'excluded_source_cells':[],'table_meta':[{'name':t['name'],'columns':t['columns'],'source_count':t['source_count'],'source_metadata':t['source_metadata']} for t in all_tables],'previews':[{'table':t['name'],'columns':[c['name'] for c in t['columns']],'sample_rows':t['rows'][:8],'total_rows':t['source_count'],'source_metadata':t['source_metadata']} for t in all_tables]})
        for old in ('result.db','result.zip','erd.svg','report.json','audit.json','report.html','report.pdf','issues.json','exclusions.json','verification.json'):
            (folder/old).unlink(missing_ok=True)
        save(folder,state)
        return public(state)

@app.post('/api/sessions/{token}/upload')
async def upload(token:str,files:list[UploadFile]=File(...)):
    # Do not hold a synchronous global lock while awaiting upload chunks, or
    # another concurrent HTTP request can block the event loop.
    folder=path_for(token)
    ensure_editable(token)
    if not files or len(files)>MAX_FILES:
        raise HTTPException(422,f'Se permiten 1 a {MAX_FILES} archivos por sesión.')
    staged=[]; total_bytes=0
    try:
        for index,item in enumerate(files):
            name=(item.filename or '').replace('\\','/').rsplit('/',1)[-1]
            if not name or len(name)>255 or any(ord(ch)<32 for ch in name):
                raise HTTPException(422,'Un archivo tiene un nombre no permitido.')
            ext=Path(name).suffix.lower()
            if ext not in ('.csv','.xlsx'):
                raise HTTPException(422,f'«{name or "Archivo sin nombre"}»: solo se admiten CSV y XLSX sin macros.')
            temp_path=folder/('upload_'+uuid.uuid4().hex+ext)
            size=0; digest=hashlib.sha256()
            staged.append({'path':temp_path,'index':index,'filename':name,'ext':ext})
            with temp_path.open('xb') as output:
                while True:
                    chunk=await item.read(1024*1024)
                    if not chunk:break
                    size+=len(chunk);total_bytes+=len(chunk)
                    if total_bytes>MAX_TOTAL_UPLOAD:
                        raise HTTPException(413,'Los archivos juntos superan el máximo permitido para una migración.')
                    if size>MAX_UPLOAD:
                        raise HTTPException(413,f'«{name}» supera el máximo de {MAX_UPLOAD//1048576} MB por archivo.')
                    digest.update(chunk);output.write(chunk)
            if size==0:raise HTTPException(422,f'«{name}» está vacío.')
            staged[-1].update({'bytes':size,'sha256':digest.hexdigest()})
        return await asyncio.to_thread(_validate_and_commit_upload,token,staged)
    finally:
        for entry in staged:entry['path'].unlink(missing_ok=True)


def _sha256_file(path:Path):
    digest=hashlib.sha256()
    with path.open('rb') as src:
        for chunk in iter(lambda:src.read(1024*1024),b''):
            digest.update(chunk)
    return digest.hexdigest()

# v11: two-phase upload. The staging area is not a committed migration. All
# detected rectangles are reviewed before SQLite is ever generated.
@app.post('/api/sessions/{token}/inspect')
async def inspect_upload(token: str, files: list[UploadFile] = File(...)):
    folder = path_for(token)
    ensure_editable(token)
    if not files or len(files) > MAX_FILES:
        raise HTTPException(422, f'Se permiten entre 1 y {MAX_FILES} archivos por sesión.')
    staging = folder / ('pending_new_' + uuid.uuid4().hex)
    staging.mkdir(mode=0o700)
    manifest = []
    total = 0
    try:
        for index, item in enumerate(files):
            name = (item.filename or '').replace('\\','/').rsplit('/',1)[-1]
            if not name or len(name) > 255 or any(ord(ch)<32 for ch in name):
                raise HTTPException(422, 'Nombre de archivo no permitido.')
            ext = Path(name).suffix.lower()
            if ext not in ('.csv','.xlsx'):
                raise HTTPException(422, f'«{name}»: solo se admiten CSV y XLSX.')
            dest = staging / f'{index}{ext}'
            size = 0
            digest = hashlib.sha256()
            with dest.open('xb') as output:
                while True:
                    chunk = await item.read(1024*1024)
                    if not chunk: break
                    size += len(chunk); total += len(chunk)
                    if size > MAX_UPLOAD or total > MAX_TOTAL_UPLOAD:
                        raise HTTPException(413, f'«{name}»: se superó el límite de carga.')
                    digest.update(chunk); output.write(chunk)
            if size == 0: raise HTTPException(422, f'«{name}» está vacío.')
            manifest.append({'index':index,'filename':name,'ext':ext,'path':dest.name,
                             'bytes':size,'sha256':digest.hexdigest()})
        previews=[]; failures=[]
        def scan_one(entry):
            path=staging/entry['path']
            if entry['ext']=='.xlsx':
                return {'index':entry['index'],'filename':entry['filename'],'kind':'xlsx',
                        'bytes':entry['bytes'],'sheets':inspect_xlsx(path)}
            parsed=read_tabular_file(path,'.csv')
            return {'index':entry['index'],'filename':entry['filename'],'kind':'csv',
                    'bytes':entry['bytes'],'sheets':[],
                    'csv_rows':sum(len(rows) for _,rows,_ in parsed),
                    'csv_columns':len(parsed[0][0])}
        for entry in manifest:
            try: previews.append(await asyncio.to_thread(scan_one,entry))
            except (MigrationError,ValueError,UnicodeError,zipfile.BadZipFile) as exc:
                failures.append({'index':entry['index'],'filename':entry['filename'],'message':str(exc)})
        if failures:
            raise HTTPException(422,detail={'message':'Algunos archivos no pudieron analizarse.',
                    'invalid_files':failures,'valid_files':[x['filename'] for x in previews]})
        (staging/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False),encoding='utf8')
        with LOCK:
            ensure_editable(token)
            path_for(token)
            pending=folder/'pending'
            if pending.exists(): shutil.rmtree(pending)
            os.replace(staging,pending)
        return {'files':previews,'total_blocks':sum(len(sheet['blocks']) for item in previews for sheet in item['sheets']),
                'requires_confirmation':True}
    finally:
        if staging.exists(): shutil.rmtree(staging,ignore_errors=True)

class Rectangle(BaseModel):
    file_index:int=Field(ge=0)
    sheet:str=Field(min_length=1,max_length=150)
    header_row:int=Field(ge=1)
    end_row:int=Field(ge=1)
    start_col:int=Field(ge=1)
    end_col:int=Field(ge=1)
    allow_summary_rows:bool=False
    column_names:list[str]|None=None
    approve_column_renames:bool=False
    table_name:str|None=None
    approve_table_name:bool=False
    approve_formula_values:bool=False
    approve_merged_cells:bool=False

class ReviewOffset(BaseModel):
    file_index:int=Field(ge=0)
    sheet:str=Field(min_length=1,max_length=150)
    offset:int=Field(ge=0)

class ReviewPlan(BaseModel):
    rectangles:list[Rectangle]=Field(max_length=150)
    acknowledge_exclusions:bool=False
    preview_offsets:list[ReviewOffset]=Field(default_factory=list,max_length=150)


@app.post('/api/sessions/{token}/review-preview')
def preview_selection(token:str, plan:ReviewPlan):
    ensure_editable(token)
    """Read-only recalculation of omitted cells after the reviewer changes ranges."""
    with LOCK:
        folder,_=read(token)
        pending=folder/'pending'
        if not (pending/'manifest.json').is_file():
            raise HTTPException(409,'Primero analiza los archivos.')
        manifest=json.loads((pending/'manifest.json').read_text(encoding='utf8'))
        if any(r.file_index>=len(manifest) or manifest[r.file_index]['ext']!='.xlsx' for r in plan.rectangles):
            raise HTTPException(422,'Selección de archivo inválida.')
        output=[]
        for entry in manifest:
            if entry['ext']!='.xlsx':continue
            rows=[r.model_dump(exclude={'file_index'}) for r in plan.rectangles if r.file_index==entry['index']]
            offsets={o.sheet:o.offset for o in plan.preview_offsets if o.file_index==entry['index']}
            try: sheets=preview_review_xlsx(pending/entry['path'],rows,offsets)
            except MigrationError as exc: raise HTTPException(422,str(exc)) from exc
            output.append({'index':entry['index'],'filename':entry['filename'],'sheets':sheets})
        return {'files':output,'total_unassigned':sum(s['unassigned_count'] for item in output for s in item['sheets'])}

@app.post('/api/sessions/{token}/import-reviewed')
def commit_reviewed_upload(token:str, plan:ReviewPlan):
    ensure_editable(token)
    with LOCK:
        ensure_editable(token)
        folder,state=read(token)
        pending=folder/'pending'
        if not pending.is_dir() or not (pending/'manifest.json').exists():
            raise HTTPException(409, 'La selección de archivos ha caducado. Vuelve a analizarlos.')
        manifest=json.loads((pending/'manifest.json').read_text(encoding='utf8'))
        all_tables=[];files_meta=[];used=set();total_rows=total_cells=0
        excluded_records=[]
        for entry in manifest:
            path=pending/entry['path']
            if not path.is_file() or path.stat().st_size!=entry['bytes'] or _sha256_file(path)!=entry['sha256']:
                raise HTTPException(409,'Un archivo de carga cambió desde el análisis; repite la importación.')
            try:
                if entry['ext']=='.xlsx':
                    selected=[r.model_dump(exclude={'file_index'}) for r in plan.rectangles if r.file_index==entry['index']]
                    parsed,omitted=extract_selected_xlsx(path,selected,plan.acknowledge_exclusions)
                    if omitted:
                        excluded_records.append({'filename':entry['filename'],'sheets':omitted,'explicitly_approved':True})
                else:
                    parsed=read_tabular_file(path,entry['ext'])
                rows_count=sum(len(rows) for _,rows,_ in parsed)
                cells_count=sum(len(rows)*len(heads) for heads,rows,_ in parsed)
                if total_rows+rows_count>MAX_ROWS or total_cells+cells_count>MAX_CELLS:
                    raise MigrationError('La suma de registros supera los límites de la migración.')
                all_tables.extend(make_tables(parsed,Path(entry['filename']).stem,used))
                total_rows+=rows_count;total_cells+=cells_count
                files_meta.append({key:entry[key] for key in ('filename','bytes','sha256')})
            except (MigrationError,ValueError,UnicodeError,zipfile.BadZipFile) as exc:
                raise HTTPException(422,detail=f'«{entry["filename"]}»: {exc}') from exc
        if any(r.file_index >= len(manifest) or manifest[r.file_index]['ext']!='.xlsx' for r in plan.rectangles):
            raise HTTPException(422,'Se intentó seleccionar un rango de un archivo que no es Excel.')
        if not all_tables:
            raise HTTPException(422,'No se seleccionaron tablas con registros.')
        # Only this final section updates the existing migration; unsuccessful
        # reviews are harmless and may be corrected and retried.
        prof=[profile(t) for t in all_tables]
        state.update({'tables':all_tables,'_tables_dirty':True,'files':files_meta,'profiles':prof,
            'suggestions':suggestions(all_tables,verified_semantic_hints(all_tables)),'suggestions_engine_version':SUGGESTIONS_ENGINE_VERSION,'approved':[], 'schema':default_schema(all_tables),
            'audit':[],'results':None,'issues':[],'relationships':relation_proposals(all_tables),
            'quality_findings':quality_findings(all_tables),'edits':[],'review_decisions':[],
            'excluded_source_cells':excluded_records,
            'table_meta':[{'name':t['name'],'columns':t['columns'],'source_count':t['source_count'],
                           'source_metadata':t['source_metadata']} for t in all_tables],
            'previews':[{'table':t['name'],'columns':[c['name'] for c in t['columns']],
                         'sample_rows':t['rows'][:8],'total_rows':t['source_count'],
                         'source_metadata':t['source_metadata']} for t in all_tables]})
        for old in ('result.db','result.zip','erd.svg','report.json','audit.json','report.html','report.pdf','issues.json','exclusions.json'):
            (folder/old).unlink(missing_ok=True)
        save(folder,state)
        shutil.rmtree(pending,ignore_errors=True)
        return public(state)

# A reviewed observation does not become a validated correction. Its warning
# remains in quality_findings; the reviewer records a separate decision.
class ReviewDecision(BaseModel):
    table:str
    column:str|None=None
    kind:str
    note:str=Field(default='',max_length=500)

class ReviewDecisions(BaseModel):
    decisions:list[ReviewDecision]=Field(max_length=500)

@app.put('/api/sessions/{token}/review-decisions')
def put_review_decisions(token:str,payload:ReviewDecisions):
    ensure_editable(token)
    with LOCK:
        ensure_editable(token)
        folder,state=read(token)
        known={(f['table'],f.get('column'),f['kind']) for f in state.get('quality_findings',[])}
        decisions=[];seen=set()
        for item in payload.decisions:
            key=(item.table,item.column,item.kind)
            if key not in known:
                raise HTTPException(422,'Se intentó reconocer un hallazgo que no existe en la sesión.')
            if key in seen:
                raise HTTPException(422,'Hay decisiones repetidas para el mismo hallazgo.')
            seen.add(key)
            decisions.append({'table':item.table,'column':item.column,'kind':item.kind,
                              'decision':'reviewed_preserved','note':item.note.strip()})
        state['review_decisions']=decisions
        state['results']=None
        save(folder,state)
        for filename in ('result.db','result.zip','report.json','report.html','report.pdf','audit.json','issues.json',
                         'erd.svg','exclusions.json','verification.json'):
            (folder/filename).unlink(missing_ok=True)
        return public(state)

class Approvals(BaseModel):
    approved:list[str]
@app.put('/api/sessions/{token}/approvals')
def approvals(token:str,payload:Approvals):
    ensure_editable(token)
    with LOCK:
        ensure_editable(token)
        folder,state=read(token)
        known={s['id'] for s in state['suggestions']}
        if not set(payload.approved)<=known: raise HTTPException(422,'Aprobaciones desconocidas.')
        by_column={}
        for identifier in payload.approved:
            action,table,column=identifier.split(':',2)
            if action in ('number_eu_grouped','number_us_grouped','decimal_comma'):
                by_column.setdefault((table,column),set()).add(action)
            if action in ('date_dmy','date_mdy'):
                by_column.setdefault((table,column),set()).add(action)
        if any('number_eu_grouped' in actions and 'number_us_grouped' in actions or
               'date_dmy' in actions and 'date_mdy' in actions for actions in by_column.values()):
            raise HTTPException(422,'Se aprobaron convenciones regionales incompatibles para la misma columna.')
        state['approved']=list(dict.fromkeys(payload.approved));state['results']=None
        save(folder,state);return public(state)

@app.get('/api/sessions/{token}/cell')
def get_cell(token:str,table:str=Query(...),column:str=Query(...),row:int=Query(...,ge=1)):
    folder,state=read(token,with_tables=True)
    target=next((t for t in state['tables'] if t['name']==table),None)
    if target is None or row>target['source_count'] or column not in {c['name'] for c in target['columns']}:
        raise HTTPException(404,'No existe esa celda en los archivos importados.')
    original=target['rows'][row-1][column]
    proposed,_=resolve_cell(original,table,column,state['approved'])
    saved=next((e['value'] for e in state['edits'] if e['table']==table and e['column']==column and e['row']==row),None)
    effective,operations=resolve_cell(original,table,column,state['approved'],saved)
    return {'table':table,'column':column,'row':row,'original':original,'value':effective if effective is not None else '',
            'automatic_value':proposed,'is_manual_edit':bool(operations and operations[0][0]=='manual_edit')}

class CellEdit(BaseModel):
    table:str
    column:str
    row:int=Field(ge=1)
    value:str=Field(max_length=10000)
class CellEdits(BaseModel):
    edits:list[CellEdit]=Field(max_length=1000)
@app.put('/api/sessions/{token}/edits')
def put_edits(token:str,payload:CellEdits):
    ensure_editable(token)
    with LOCK:
        ensure_editable(token)
        folder,state=read(token,with_tables=True)
        metadata={t['name']:(t['source_count'],{c['name'] for c in t['columns']}) for t in state['table_meta']}
        source={t['name']:t for t in state['tables']}
        seen=set();valid=[]
        for edit in payload.edits:
            if edit.table not in metadata or edit.column not in metadata[edit.table][1] or edit.row>metadata[edit.table][0]:
                raise HTTPException(422,'La fila o columna que quieres editar no existe.')
            key=(edit.table,edit.column,edit.row)
            if key in seen:raise HTTPException(422,'No puedes editar dos veces la misma celda en una sola solicitud.')
            seen.add(key)
            original=source[edit.table]['rows'][edit.row-1][edit.column]
            automatic,_=resolve_cell(original,edit.table,edit.column,state['approved'])
            # Opening a cell and pressing Save must not create a phantom edit.
            # Otherwise it masks previously approved normalizations.
            if edit.value not in (str(original),automatic):
                valid.append(edit.model_dump())
        state['edits']=valid;state['results']=None
        save(folder,state)
        return public(state)

@app.put('/api/sessions/{token}/schema')
def schema_update(token:str,schema:dict=Body(...)):
    ensure_editable(token)
    with LOCK:
        ensure_editable(token)
        folder,state=read(token)
        try: validate_schema(schema,state['table_meta'])
        except Exception as e: fail(e)
        state['schema']=normalized_schema(schema);state['results']=None;save(folder,state)
        return public(state)

@app.post('/api/sessions/{token}/simulate')
def simulate(token:str):
    ensure_editable(token)
    with LOCK:
        ensure_editable(token)
        folder,state=read(token,with_tables=True)
        if not state['tables']: raise HTTPException(422,'Primero carga archivos.')
        try:
            problems=migration_preflight(state['tables'],state['schema'],state['approved'],converted,transform_value,state['edits'])
            if problems:return {'ready':False,'error':problems[0]['message'],'issues':problems,'warnings':[]}
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                results=generate(Path(tmp)/'simulation.db',state['tables'],state['schema'],state['approved'],state['edits'])
            remaining=remaining_quality(state['tables'],state['approved'],state['edits'])
            reviewed={(d['table'],d.get('column'),d['kind']) for d in state.get('review_decisions',[])}
            open_findings=[f for f in remaining if f['severity']=='warning' and (f['table'],f.get('column'),f['kind']) not in reviewed]
            reviewed_still_present=sum(f['severity']=='warning' and (f['table'],f.get('column'),f['kind']) in reviewed for f in remaining)
            pending=pending_relationships(state.get('relationships',[]),state['schema'])
            warnings=[]
            if open_findings:warnings.append(f'{len(open_findings)} {"aviso" if len(open_findings)==1 else "avisos"} de calidad {"pendiente" if len(open_findings)==1 else "pendientes"}. Revisa los datos antes de utilizar la base.')
            if reviewed_still_present:warnings.append(f'{reviewed_still_present} {"hallazgo" if reviewed_still_present==1 else "hallazgos"} marcados como revisados, sin modificar datos. Permanecen documentados en el reporte.')
            if pending:warnings.append(f'Propuestas de relaciones no aplicadas: {len(pending)} con referencias inexistentes. Revisa las sugerencias antes de utilizarlas.')
            unverified=[f for f in remaining if f['kind'] in ('referencia_sin_destino','destino_relacion_no_unico','relacion_ambigua','tipo_relacion_incompatible')]
            if unverified:warnings.append(f'Posibles relaciones sin verificación suficiente: {len(unverified)}. Consulta el reporte antes de utilizarlas.')
            if not warnings:warnings.append('Las comprobaciones técnicas pasaron; no garantizan el significado empresarial de los datos.')
            return {'ready':True,'results':results,'issues':[],'warnings':warnings,
                    'remaining_quality_count':len(open_findings),'reviewed_quality_count':reviewed_still_present,'pending_relation_count':len(pending)}
        except Exception as e:
            if isinstance(e,(MigrationError,ValueError)): return {'ready':False,'error':str(e)}
            raise

def effective_quality_tables(tables,approved,edits,progress=None):
    """Materialize exactly the read-only values that SQLite would receive."""
    override={(e['table'],e['column'],e['row']):e['value'] for e in edits}
    effective=[]
    count=0
    total=sum(len(t['rows']) for t in tables)
    for source in tables:
        rows=[]
        for index,row in enumerate(source['rows'],1):
            if progress and count%512==0:progress('reviewing_quality',count,total)
            count+=1
            changed={}
            for col in source['columns']:
                name=col['name']
                changed[name],_=resolve_cell(row[name],source['name'],name,approved,override.get((source['name'],name,index)))
            rows.append(changed)
        effective.append({**source,'rows':rows})
    if progress:progress('reviewing_quality',count,total)
    return effective

def remaining_quality(tables,approved,edits,progress=None):
    """Recalculate quality findings on actual values after approved rules."""
    return quality_findings(effective_quality_tables(tables,approved,edits,progress))

def pending_relationships(relationships,schema):
    selected={(f['table'],f['column'],f['references_table'],f['references_column']) for f in schema['foreign_keys']}
    return [{**r,'status':'not_applied','message':'Relación no aprobada; sus referencias no son una restricción SQLite.'}
            for r in relationships if r['missing_count']>0 and
            (r['table'],r['column'],r['references_table'],r['references_column']) not in selected]

@app.get('/api/sessions/{token}/quality/current')
def current_quality_review(token:str):
    """Explicit, read-only refresh: no approval, persistence or silent cleanup."""
    _,state=read(token,with_tables=True)
    if not state.get('tables'):
        raise HTTPException(422,'Primero importa los archivos de la migración.')
    try:
        current=remaining_quality(state['tables'],state['approved'],state['edits'])
    except (MigrationError,ValueError) as exc:
        raise HTTPException(422,f'No se pudo actualizar el análisis: {exc}') from exc
    return quality_evolution(state['quality_findings'],current,state.get('review_decisions',[]))

@app.get('/api/sessions/{token}/review/guide')
def guided_review(token:str):
    """One consistent server-computed queue, including ML evidence when validated.

    Read-only. It uses effective values (authorized rules + manual edits) and
    does not persist or alter approvals, data, or audit records.
    """
    from .guidance import build_guide
    from .ml import predict, evaluate
    _,state=read(token,with_tables=True)
    if not state.get('tables'):
        raise HTTPException(422,'Primero importa los archivos de la migración.')
    try:
        current=remaining_quality(state['tables'],state['approved'],state['edits'])
        try:
            validated=bool(evaluate().get('model_validated'))
            predictions=({t['name']:predict([c['name'] for c in t['columns']])
                          for t in state.get('table_meta',[])} if validated else {})
        except (OSError,ValueError,RuntimeError,KeyError,ImportError):
            predictions={}
        return build_guide(state,current,predictions)
    except (MigrationError,ValueError) as exc:
        raise HTTPException(422,f'No se pudo preparar la revisión guiada: {exc}') from exc

@app.get('/api/sessions/{token}/schema/key-candidates')
def review_key_candidates(token:str):
    """Evidence only; approving a primary key still requires a schema edit."""
    _,state=read(token,with_tables=True)
    if not state.get('tables'):
        raise HTTPException(422,'Primero importa los archivos de la migración.')
    return key_candidates(state['tables'],state['approved'],state['edits'])

@app.get('/api/sessions/{token}/schema/type-candidates')
def review_type_candidates(token:str):
    """Read-only full-data type evidence after approved changes and edits."""
    _,state=read(token,with_tables=True)
    if not state.get('tables'):
        raise HTTPException(422,'Primero importa los archivos de la migración.')
    return type_candidates(state['tables'],state['approved'],state['edits'],state['schema'])

@app.post('/api/sessions/{token}/generate')
def generate_download(token:str,payload:dict=Body(...)):
    if payload.get('confirmed') is not True: raise HTTPException(422,'Se requiere confirmación explícita.')
    ensure_editable(token)
    return _generate_locked(token)


def _generate_locked(token:str,progress=None):
    with LOCK:
        folder,state=read(token,with_tables=True)
        if progress: progress('preflight',0,sum(t['source_count'] for t in state['tables']))
        try:
            problems=migration_preflight(state['tables'],state['schema'],state['approved'],converted,transform_value,state['edits'],progress=progress)
            if problems:raise MigrationError(problems[0]['message'])
            with tempfile.TemporaryDirectory(dir=folder) as tmp:
                temp=Path(tmp); results=generate(temp/'result.db',state['tables'],state['schema'],state['approved'],state['edits'],progress=progress)
                if progress:progress('preparing_reports',results['destination_total'],results['source_total'])
                svg=erd_svg(state['schema']); (temp/'erd.svg').write_text(svg,encoding='utf8')
                remaining=remaining_quality(state['tables'],state['approved'],state['edits'],progress=progress)
                evolution=quality_evolution(state.get('quality_findings',[]),remaining,state.get('review_decisions',[]))
                pending=pending_relationships(state.get('relationships',[]),state['schema'])
                reviewed={(d['table'],d.get('column'),d['kind']) for d in state.get('review_decisions',[])}
                quality_review=sum(f.get('category')=='requiere_revision' and
                                   (f['table'],f.get('column'),f['kind']) not in reviewed for f in remaining)
                quality_information=sum(f.get('category')!='requiere_revision' for f in remaining)
                reviewed_still_present=sum((f['table'],f.get('column'),f['kind']) in reviewed for f in remaining)
                excluded_cells_count=sum(x['cells'] for entry in state.get('excluded_source_cells',[])
                    for x in entry.get('sheets',{}).values())
                report={'status':'verified','verification_scope':'technical_sqlite_only',
                        'decimal_storage_policy':'DECIMAL_TEXT conserva el decimal exacto en SQLite TEXT validado; no es un tipo numérico de precisión fija. REAL puede perder precisión binaria.',
                        'data_quality_status':'requiere_revision' if quality_review else ('revisado_con_advertencias' if reviewed_still_present else 'sin_bloqueos_de_calidad_deterministas'),
                        'source_files':state['files'],'results':results,'schema':normalized_schema(state['schema']),
                        'review_decisions':state.get('review_decisions',[]),
                        'excluded_source_cells':state.get('excluded_source_cells',[]),
                        'exclusion_summary':{'cells_excluded_with_approval':excluded_cells_count,
                            'source_rows_outside_selected_ranges_not_counted_as_records':True},
                        'table_sources':[{'table':t['name'],'source_name':t['source_name'],
                            'source_metadata':t['source_metadata'],
                            'column_mapping':[{'original':c['source'],'destination':c['name']} for c in t['columns']]}
                            for t in state['tables']],
                        'quality_evolution':evolution['summary'],
                        'quality_summary':{'original_findings':len(state.get('quality_findings',[])),
                                           'reviewed_preserved_findings':len(state.get('review_decisions',[])),
                                           'reviewed_still_present':reviewed_still_present,
                                           'remaining_findings':len(remaining),
                                           'remaining_unreviewed_findings':sum((f['table'],f.get('column'),f['kind']) not in reviewed for f in remaining),
                                           'requires_review':quality_review,
                                           'informational':quality_information,
                                           'cross_column_findings':sum(f['kind'] in ('fecha_fin_anterior_inicio','estado_fecha_cierre') for f in remaining),
                                           'preserved_code_fields':sum(f['kind']=='identificador_conservado_texto' for f in remaining),
                                           'unapproved_invalid_relationships':len(pending),
                                           'unverified_reference_findings':sum(f['kind'] in ('referencia_sin_destino','destino_relacion_no_unico','relacion_ambigua','tipo_relacion_incompatible') for f in remaining)},
                        'notes':('Se conservaron los registros de los rangos aprobados; ' + ('se excluyeron celdas con contenido mediante autorización expresa. ' if excluded_cells_count else 'no se excluyeron celdas con contenido. ') + 'Los originales no se modificaron; las relaciones no aprobadas no se verificaron.'),
                        'generated_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}
                (temp/'report.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
                from .reporting import build_report_html
                report_state={**state,'remaining_quality_findings':remaining,'pending_relationships':pending}
                (temp/'report.html').write_text(build_report_html(report,report_state),encoding='utf8')
                from .report_pdf import build_report_pdf
                build_report_pdf(report,report_state,temp/'report.pdf')
                (temp/'exclusions.json').write_text(json.dumps({
                    'source_files':[{key:e[key] for key in ('filename','sha256')} for e in state['files']],
                    'authorized':state.get('excluded_source_cells',[]),
                    'note':'Contiene exclusivamente coordenadas y recuentos, no valores empresariales.'},
                    ensure_ascii=False,indent=2),encoding='utf8')
                (temp/'issues.json').write_text(json.dumps({
                    'quality_findings':state.get('quality_findings',[]),
                    'quality_findings_remaining':remaining,
                    'quality_evolution':evolution,
                    'review_decisions':state.get('review_decisions',[]),
                    'pending_relationships':pending,
                    'excluded_source_cells':state.get('excluded_source_cells',[]),
                    'relation_proposals':state.get('relationships',[]),
                    'analysis_limitations':{'similarity_sample_max':3000,'anomalies_sample_max':3000,
                      'date_comparison':'Solo formatos ISO no ambiguos; se omiten zonas horarias incomparables.',
                      'relational_semantics':'Las relaciones solo se exigen mediante restricciones SQLite cuando se aprueban expresamente.'}},
                    ensure_ascii=False,indent=2),encoding='utf8')
                (temp/'audit.json').write_text(json.dumps({
                    'approved_rules':results['approved_rules'],
                    'review_decisions':state.get('review_decisions',[]),
                    'manual_edit_count_effective':sum(x['affected_rows'] for x in results['audit'] if x['operation']=='manual_edit'),
                    'manual_edits_saved':len(state['edits']),
                    'executed':results['audit'],
                    'changes_verified':results['transformation_verification'],
                    'note':'Cada cambio registrado se verificó en SQLite. Las reglas aprobadas sin efecto se informan por separado. No se registran valores empresariales.'},
                    ensure_ascii=False,indent=2),encoding='utf8')
                # Verify the actual SQLite database and its reports *before*
                # creating the bundle, then embed this immutable manifest.
                # The ZIP hash itself is shown by the independent checker;
                # embedding it in its own archive would be circular.
                from .artifact_verify import FILES, verify_payload, verify_directory
                manifest=verify_payload(temp)
                (temp/'verification.json').write_text(
                    json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
                with zipfile.ZipFile(temp/'result.zip','w',compression=zipfile.ZIP_DEFLATED) as z:
                    for filename in FILES:z.write(temp/filename,filename)
                if progress:progress('verifying_package',results['destination_total'],results['source_total'])
                verify_directory(temp)
                if progress:progress('publishing',results['destination_total'],results['source_total'])
                total_on_disk=sum(p.stat().st_size for p in folder.rglob('*') if p.is_file())
                disk_limit=max(100,int(os.getenv('MAX_SESSION_DISK_MB','1200')))*1048576
                if total_on_disk>disk_limit:
                    raise MigrationError('La migración supera el presupuesto de almacenamiento temporal. No se publicó un nuevo resultado.')
                for filename in ['result.db','erd.svg','report.json','audit.json','report.html','report.pdf','issues.json','exclusions.json','result.zip','verification.json']: os.replace(temp/filename,folder/filename)
            state['results']=results;state['audit']=results['audit'];save(folder,state)
            return {'status':'verified','results':results,'downloads':['result.db','erd.svg','report.json','audit.json','report.html','report.pdf','issues.json','exclusions.json','result.zip','verification.json']}
        except Exception as e: fail(e)



@app.post('/api/sessions/{token}/generation-jobs')
def start_generation(token:str,payload:dict=Body(...)):
    if payload.get('confirmed') is not True:
        raise HTTPException(422,'Se requiere confirmación explícita.')
    ensure_editable(token)
    if jobs.at_capacity():
        raise HTTPException(429,'El servidor tiene el máximo de generaciones pendientes. Inténtalo más tarde.')
    # Capture revision without taking the heavy generation lock. This permits
    # bounded queueing across sessions while protecting against a concurrent
    # edit between enqueue and actual execution.
    folder,state=read(token)
    if not state.get('table_meta'):
        raise HTTPException(422,'Primero importa tus archivos.')
    revision=_sha256_file(folder/'state.json')
    def run(check):
        with LOCK:
            current_folder=path_for(token)
            if _sha256_file(current_folder/'state.json')!=revision:
                raise ValueError('La sesión cambió después de solicitar la generación. Valida e inicia una nueva generación.')
            return _generate_locked(token,progress=check)
    try:job=jobs.submit(token,run)
    except ValueError as exc:raise HTTPException(409,str(exc)) from exc
    except OverflowError as exc:raise HTTPException(429,str(exc)) from exc
    return job


@app.get('/api/sessions/{token}/generation-jobs/{job_id}')
def generation_status(token:str,job_id:str):
    path_for(token)
    job=jobs.status(token,job_id)
    if job is None:raise HTTPException(404,'Trabajo no encontrado para esta sesión.')
    return job


@app.post('/api/sessions/{token}/generation-jobs/{job_id}/cancel')
def cancel_generation(token:str,job_id:str):
    path_for(token)
    job=jobs.cancel(token,job_id)
    if job is None:raise HTTPException(404,'Trabajo no encontrado para esta sesión.')
    return job

@app.get('/api/sessions/{token}/downloads/{filename}')
def download(token:str,filename:str):
    if filename not in ('result.db','erd.svg','report.json','audit.json','report.html','report.pdf','issues.json','exclusions.json','result.zip','verification.json'):raise HTTPException(404,'Archivo no permitido.')
    folder,state=read(token)
    if not state.get('results') or not (folder/filename).is_file():raise HTTPException(404,'Primero genere y verifique la migración.')
    return FileResponse(folder/filename,filename=filename,media_type='application/octet-stream')

@app.get('/api/sessions/{token}/erd')
def erd(token:str):
    _,state=read(token)
    return Response(erd_svg(state['schema']),media_type='image/svg+xml')

@app.get('/api/metrics')
@app.get('/api/ml/metrics')
def ml_metrics():
    from .ml import evaluate
    return evaluate()
@app.get('/api/sessions/{token}/ml')
def ml_analysis(token:str):
    from .ml import predict,evaluate
    _,state=read(token)
    metrics=evaluate()
    # Gate is derived from the immutable independent-test receipt emitted at
    # image build; it must not be overridden by session data.
    reliable=bool(metrics.get('model_validated',False))
    return {
        'supervised_column_suggestions':({t['name']:predict([c['name'] for c in t['columns']])
                                          for t in state['table_meta']} if reliable else {}),
        'column_classification_reliable':reliable,
        'supervised_metrics':metrics,
        'unsupervised_anomalies':{p['table']:p['anomalies'] for p in state['profiles']},
        'note':'El ML solo clasifica de forma orientativa el nombre de cada columna. '
               'No aplica tipos, cambios, claves ni relaciones sin decisiones y validaciones separadas.'
    }
# v17 — Lectura paginada y no destructiva para revisar a fondo los datos.
# Los índices se obtienen con las MISMAS reglas que generan los hallazgos
# originales. No se interpretan ni cambian registros en estos endpoints.
def review_table(state:dict, table_name:str):
    table=next((t for t in state['tables'] if t['name']==table_name),None)
    if table is None:raise HTTPException(404,'No se encontró la tabla solicitada.')
    return table

def review_row_values(state:dict,table:dict,row_number:int):
    if row_number<1 or row_number>len(table['rows']):
        raise HTTPException(404,'No se encontró el registro solicitado.')
    original=table['rows'][row_number-1]
    edits={(e['column'],e['row']):e['value'] for e in state['edits'] if e['table']==table['name']}
    effective={}
    for col in table['columns']:
        name=col['name']
        effective[name],_=resolve_cell(original[name],table['name'],name,state['approved'],edits.get((name,row_number)))
    return {'row':row_number,'original':original,'current':effective}

@app.get('/api/sessions/{token}/review/record')
def review_record(token:str,table:str=Query(...),row:int=Query(...,ge=1),compare_row:int|None=Query(None,ge=1)):
    _,state=read(token,with_tables=True)
    source=review_table(state,table)
    result={'table':table,'columns':[c['name'] for c in source['columns']],
            'record':review_row_values(state,source,row)}
    if compare_row is not None:
        result['comparison']=review_row_values(state,source,compare_row)
    return result

@app.get('/api/sessions/{token}/review/findings')
def review_finding_records(token:str,table:str=Query(...),kind:str=Query(...),
                           column:str|None=Query(None),offset:int=Query(0,ge=0),
                           limit:int=Query(20,ge=1,le=50),mode:str=Query('origin')):
    folder,state=read(token,with_tables=True)
    source=review_table(state,table)
    if mode not in ('origin','current'):
        raise HTTPException(422,'Modo de revisión inválido.')
    # The cache is scoped to the uploaded source + explicit correction choices.
    # A new decision generates a new digest; old indices cannot be reused.
    signature=json.dumps([table,kind,column,mode,(folder/'tables.json').stat().st_mtime_ns,
                         state['approved'] if mode=='current' else [],
                         state['edits'] if mode=='current' else []],ensure_ascii=False,sort_keys=True)
    digest=hashlib.sha256(signature.encode('utf8')).hexdigest()[:24]
    cache=folder/f'review_rows_{digest}.json'
    known=next((f for f in state['quality_findings'] if f['table']==table and
                f['kind']==kind and f.get('column')==column),None) if mode=='origin' else None
    if cache.is_file():
        stored=json.loads(cache.read_text(encoding='utf8'))
        if isinstance(stored,list):
            indexes=stored  # v17/v18 cache format
        else:
            indexes=stored['indexes']
            if mode=='current':known=stored['finding']
    else:
        relation_kinds={'referencia_sin_destino','destino_relacion_no_unico',
                        'relacion_ambigua','tipo_relacion_incompatible'}
        sources=state['tables'] if kind in relation_kinds else [source]
        if mode=='current':
            sources=effective_quality_tables(sources,state['approved'],state['edits'])
        # Scan once per revision: a page turn reads only the cached row indexes.
        full=quality_findings(sources,max_per_kind=max(len(t['rows']) for t in sources))
        match=next((f for f in full if f['table']==table and f['kind']==kind and
                    f.get('column')==column),None)
        if match is None:
            raise HTTPException(404,'Ese hallazgo ya no aparece en la revisión seleccionada.')
        known=match
        indexes=list(dict.fromkeys(match['rows']))
        temporary=cache.with_suffix('.tmp')
        temporary.write_text(json.dumps({'indexes':indexes,'finding':match},ensure_ascii=False),encoding='utf8')
        os.replace(temporary,cache)
    if known is None:
        raise HTTPException(404,'No se encontró el hallazgo para el análisis solicitado.')
    page=indexes[offset:offset+limit]
    comparisons={}
    if kind=='duplicado_exacto' and page and mode=='origin':
        names=[c['name'] for c in source['columns']]
        seen={}
        for index,entry in enumerate(source['rows'],1):
            signature=tuple(entry[name] for name in names)
            if signature in seen and index in page:comparisons[index]=seen[signature]
            elif signature not in seen:seen[signature]=index
    entries=[]
    for index in page:
        rec=review_row_values(state,source,index)
        if index in comparisons:
            rec['compare_row']=comparisons[index]
            rec['comparison']=review_row_values(state,source,comparisons[index])
        entries.append(rec)
    return {'table':table,'column':column,'kind':kind,'mode':mode,'message':known['message'],
            'reported_count':known['count'],'available_rows':len(indexes),
            'rows_sample_only':False,'columns':[c['name'] for c in source['columns']],
            'offset':offset,'limit':limit,'has_next':offset+limit<len(indexes),'records':entries}

@app.get('/api/sessions/{token}/review/suggestion-impact')
def review_suggestion_impact(token:str,identifier:str=Query(...),offset:int=Query(0,ge=0),
                             limit:int=Query(12,ge=1,le=50)):
    _,state=read(token,with_tables=True)
    suggestion=next((s for s in state['suggestions'] if s['id']==identifier),None)
    if suggestion is None:raise HTTPException(404,'La corrección propuesta no existe.')
    table=review_table(state,suggestion['table'])
    field=suggestion['column']
    without=[a for a in state['approved'] if a!=identifier]
    with_rule=without+[identifier]
    manual={(e['column'],e['row']):e['value'] for e in state['edits'] if e['table']==table['name']}
    total=0;entries=[]
    for index,record in enumerate(table['rows'],1):
        original=record[field]
        manual_value=manual.get((field,index))
        try:
            before,_=resolve_cell(original,table['name'],field,without,manual_value)
            after,_=resolve_cell(original,table['name'],field,with_rule,manual_value)
        except (MigrationError,ValueError) as exc:
            raise HTTPException(422,f'No se puede simular esta corrección: {exc}') from exc
        if before!=after:
            if offset<=total<offset+limit:
                entries.append({'row':index,'original':original,'before':before,'after':after})
            total+=1
    return {'id':identifier,'table':table['name'],'column':field,'affected_rows':total,
            'total_rows':len(table['rows']),'offset':offset,'limit':limit,
            'has_next':offset+limit<total,'records':entries,
            'already_approved':identifier in state['approved'],
            'note':'Vista previa calculada con las reglas activas y las correcciones puntuales guardadas; no modifica los datos.'}

@app.get('/api/sessions/{token}/preview')
def preview(token:str):
    _,state=read(token)
    previews=copy.deepcopy(state['previews'])
    override={(e['table'],e['column'],e['row']):e['value'] for e in state['edits']}
    for sample in previews:
        for i,row in enumerate(sample['sample_rows'],1):
            for col in sample['columns']:
                row[col],_=resolve_cell(row[col],sample['table'],col,state['approved'],override.get((sample['table'],col,i)))
    return previews
