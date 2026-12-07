import React, { useEffect, useMemo, useState, useRef } from 'react';
import { createRoot } from 'react-dom/client';
import { ReactFlow, Background, Controls, MarkerType, type Edge, type Node } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import {
  ArrowLeft, ArrowRight, AlertCircle, Check, CheckCircle2, ChevronDown, ChevronUp,
  Database, Download, FileArchive, FileSpreadsheet, FileText, GitFork, Info,
  Link2, LoaderCircle, LockKeyhole, RefreshCcw, Search, ShieldCheck, UploadCloud,
  X, XCircle, Eye, SlidersHorizontal, ClipboardList, Sparkles
} from 'lucide-react';
import './style.css';

const APP_VERSION = '27.2';
const SUGGESTIONS_ENGINE_VERSION = '27.0';
const ACTIVE_SESSION_KEY = 'migration-active-session-v26';
const API = (import.meta.env.VITE_API_URL || '') + '/api';
const STEPS = ['Importar', 'Revisar datos', 'Organizar tablas', 'Validar', 'Descargar'];
type Column = { name:string; source?:string; type:string; nullable:boolean; unique:boolean; nulls?:number; distinct?:number; possible_key?:boolean };
type Table = {name:string;columns:Column[];primary_key:string};
type FK = {table:string;column:string;references_table:string;references_column:string};
type Schema = {tables:Table[];foreign_keys:FK[]};
type Pair = {row_a:number;row_b:number;score:number};
type Profile = {table:string;rows:number;columns:Column[];exact_duplicates:number;potential_duplicate_pairs:Pair[];anomalies:number[]};
type Finding = {table:string;column:string|null;kind:string;severity:string;markers?:Record<string,number>;category?:string;category_label?:string;related_columns?:string[];count:number;rows:number[];message:string};
type ProgressFinding = Finding & {original_count:number;current_count:number;status:'nuevo'|'resuelto'|'disminuido'|'aumentado'|'sin_cambios';reviewed_preserved:boolean;current_severity:string|null;original_severity:string|null};
type QualityEvolution = {summary:{original_groups:number;original_warnings:number;current_groups:number;current_warnings:number;pending_warnings:number;reviewed_warnings:number;resolved_groups:number;decreased_groups:number;new_groups:number;increased_groups:number};findings:ProgressFinding[];note:string};
type GuideAction = {id:string;action:string;reason:string;example_original:string;example_proposed:string;affected_rows?:number;model_linked:boolean};
type GuideItem = {id:string;finding:Finding;status:'pendiente'|'corregido'|'revisado_sin_cambiar';original_count:number;current_count:number;detail:string;actions:GuideAction[];approved_rules:string[];model_hint?:{category:string;label:string;confidence:number}|null};
type GuidedPlan = {quality:QualityEvolution;summary:QualityEvolution['summary'] & {remaining_warning_cases:number;corrected_groups:number;preserved_groups:number;optional_rules:number;approved_rules:number;manual_edits:number;ml_discovered_rules:number};items:GuideItem[];optional:{id:string;table:string;column:string;action:string;reason:string;affected_rows?:number;model_assisted:boolean}[];next_id:string|null;ml_evidence:{enabled:boolean;evaluated?:number;accepted?:number;abstained?:number;linked_actions?:number;influence:string};explanation:string};
type KeyCandidate = {column:string;type:string;total_rows:number;distinct_nonempty:number;missing:number;duplicates:number;eligible:boolean;score:number;reason:string};
type KeyEvidence = {tables:{table:string;candidates:KeyCandidate[];note:string}[];automatically_applied:boolean};
type TypeCandidate = {column:string;current_type:string;suggested_type:string|null;total_rows:number;evaluated_values:number;missing:number;eligible:boolean;blocked_by_relation:boolean;reason:string};
type TypeEvidence = {tables:{table:string;candidates:TypeCandidate[]}[];automatically_applied:boolean;note:string};
type MlColumn = {column:string;suggested_category:string|null;category_label:string|null;confidence:number;status:'suggested'|'abstained';reason:string};
type MlAction = {table:string;column:string;category:string;confidence:number;key?:KeyCandidate;type?:TypeCandidate};
type MlAnalysis = {column_classification_reliable:boolean;supervised_column_suggestions:Record<string,MlColumn[]>;supervised_metrics:{model:string;accuracy:number;macro_f1:number;samples:number;test_samples:number;accepted_precision:number;accepted_test_samples:number;coverage:number;source:string;limitations:string;model_validated:boolean;validation_samples?:number};note:string};

type Relation = FK & {ambiguous?:boolean;matched_rows:number;checked_rows:number;coverage_pct:number;missing_count:number;missing_rows:number[];reason:string;confidence:string};
type Suggestion = {id:string;table:string;column:string;reason:string;action:string;example_original:string;example_proposed:string;marker?:string;affected_rows?:number;suggested_type?:string};
type Results = {source_total:number;destination_total:number;counts:Record<string,number>;integrity:string;changes:number;foreign_key_violations:number};
type CellEdit = {table:string;column:string;row:number;value:string};
type ReviewDecision = {table:string;column:string|null;kind:string;decision:string;note:string};
type SessionState = {suggestions_engine_version?:string;edits:CellEdit[];review_decisions?:ReviewDecision[];files:{filename:string;bytes:number;sha256:string}[];profiles:Profile[];schema:Schema;suggestions:Suggestion[];approved:string[];results:Results|null;relationships:Relation[];quality_findings:Finding[]};
type Preview = {table:string;columns:string[];sample_rows:Record<string,string|null>[];total_rows:number;source_metadata?:{sheet?:string;header_row?:number;skipped_title_rows?:number[];range?:string;excluded_nonempty_cells?:number}};
type Simulation = {ready:boolean;results?:Results;error?:string;warnings?:string[];remaining_quality_count?:number;pending_relation_count?:number;issues?:{table:string;column:string;kind:string;message:string;rows:number[];count?:number}[]};
type GenerationJob = {id:string;status:'queued'|'running'|'cancelled'|'failed'|'completed';stage:string;processed:number;total:number;cancel_requested:boolean;error:string|null;results:Results|null};
type Limits = {max_upload_mb:number;max_files:number;max_rows:number;max_cells:number;max_total_upload_mb:number;retention_hours:number};
type UploadIssue = {index:number;filename:string;message:string};
type RangeFeatures = {formula_count:number;missing_formula_results:number;formula_examples:string[];merged_count:number;merged_examples:string[];partial_merges:string[]};
type SheetBlock = {id:string;sheet:string;header_row:number;start_row:number;end_row:number;start_col:number;end_col:number;range:string;headers:string[];rows:number;sample:string[][];warnings:string[];include:boolean;suggested_table_name?:string;features?:RangeFeatures};
type OmittedCell = {cell:string;value:string;truncated:boolean};
type HeaderDiagnostic = {row:number;columns:string[];start_col?:number;end_col?:number;original_headers?:string[];suggested_column_names?:string[];header:string;message:string};
type ReviewPreviewSheet = {sheet:string;unassigned_count:number;unassigned_preview:OmittedCell[];preview_truncated?:boolean;preview_offset?:number;preview_has_next?:boolean;selected_headers?:{range:string;original_headers:string[];suggested_table_name:string;features?:RangeFeatures}[]};
type ReviewPreview = {files:{index:number;filename:string;sheets:ReviewPreviewSheet[]}[];total_unassigned:number};
type InspectedSheet = {sheet:string;hidden:boolean;blocks:SheetBlock[];unassigned_count:number;unassigned_examples:string[];nonempty_count:number;physical_rows:number;physical_columns:number;unassigned_preview:OmittedCell[];unassigned_preview_truncated?:boolean;header_diagnostics?:HeaderDiagnostic[];formula_count?:number;missing_formula_results?:number;merged_ranges?:string[];merged_count?:number};
type InspectedFile = {index:number;filename:string;kind:'csv'|'xlsx';bytes:number;sheets:InspectedSheet[];csv_rows?:number;csv_columns?:number};
type ImportInspection = {files:InspectedFile[];total_blocks:number;requires_confirmation:boolean};
type ReviewRectangle = {id:string;file_index:number;sheet:string;header_row:number;end_row:number;start_col:number;end_col:number;include:boolean;allow_summary_rows:boolean;column_names?:string[]|null;approve_column_renames:boolean;table_name:string;approve_table_name:boolean;approve_formula_values:boolean;approve_merged_cells:boolean;original_headers?:string[]};
type ReviewedRecord = {row:number;original:Record<string,string>;current:Record<string,string|null>;compare_row?:number;comparison?:ReviewedRecord};
type FindingPage = {table:string;column:string|null;kind:string;message:string;reported_count:number;available_rows:number;rows_sample_only:boolean;columns:string[];offset:number;limit:number;has_next:boolean;records:ReviewedRecord[]};
type ImpactPage = {id:string;table:string;column:string;affected_rows:number;total_rows:number;offset:number;limit:number;has_next:boolean;records:{row:number;original:string;before:string|null;after:string|null}[];already_approved:boolean;note:string};
type RecordComparison = {table:string;columns:string[];record:ReviewedRecord;comparison?:ReviewedRecord};
const reviewLabel=(finding:Finding)=>({
  valor_negativo:'Cantidades negativas',duplicado_exacto:'Filas duplicadas',valor_vacio:'Valores vacíos',
  marcador_ausencia:'Posibles datos no disponibles',
  formato_correo:'Correos con formato inusual',fecha_ambigua:'Fechas ambiguas',
  fecha_no_reconocida:'Fechas que requieren revisión',valor_atipico:'Valores fuera del patrón',
  referencia_sin_destino:'Referencias sin correspondencia',importe_no_numerico:'Importes por revisar',
  separador_numerico_ambiguo:'Números ambiguos',cero_inicial:'Códigos con ceros iniciales',
  fecha_fin_anterior_inicio:'Fechas en orden inesperado',estado_fecha_cierre:'Estados y fechas por comprobar',
  identificador_conservado_texto:'Códigos conservados como texto',
  numero_con_separadores_regionales:'Separadores regionales',
  fecha_regional:'Fechas regionales',fechas_regionales_mezcladas:'Formatos de fecha mezclados',
  relacion_ambigua:'Relaciones ambiguas',tipo_relacion_incompatible:'Tipos de relación diferentes',
  destino_relacion_no_unico:'Identificadores repetidos o vacíos'
} as Record<string,string>)[finding.kind]||finding.message.split('.')[0]||'Hallazgo detectado';

class ApiRequestError extends Error {
  constructor(message:string,public issues:UploadIssue[] = []) {super(message);this.name='ApiRequestError';}
}

async function api<T>(path:string, init?:RequestInit):Promise<T> {
  let response:Response;
  try {response = await fetch(API + path, init);} catch {throw new Error('No fue posible comunicarse con el servidor. Comprueba tu conexión e inténtalo nuevamente.');}
  const data = await response.json().catch(() => ({detail:'Respuesta del servidor no válida.'}));
  if (!response.ok) {
    const detail=data.detail;
    const text=typeof detail==='string' ? detail : typeof detail?.message==='string' ? detail.message : 'Ocurrió un problema al realizar la operación.';
    throw new ApiRequestError(text,Array.isArray(detail?.invalid_files)?detail.invalid_files:[]);
  }
  return data as T;
}
const fmt = (n:number) => new Intl.NumberFormat('es-MX').format(n);
const bytes = (n:number) => n<1024 ? n+' B' : n<1024*1024 ? (n/1024).toFixed(1)+' KB' : (n/(1024*1024)).toFixed(1)+' MB';
const plural = (n:number, singular:string, multiple:string) => n===1?singular:multiple;
// A genuine SQL NULL is different from an empty string or an unchanged source marker.
const shownValue=(value:string|null|undefined)=>value===null?'NULL (sin dato)':value===''||value===undefined?'(vacío)':value;

// In a finding, show the affected field and enough context to identify the record.
// The complete row remains available on demand, without truncating the underlying values.
function focusedColumns(columns:string[], affected:string|null, expanded:boolean):string[] {
  if(expanded||columns.length<=5)return columns;
  const focus=affected&&columns.includes(affected)?[affected]:[];
  const context=columns.filter(c=>!focus.includes(c) && /(^id$|id$|^name$|name$|fecha|date|codigo|code|description|descripcion)/i.test(c)).slice(0,2);
  const rest=columns.filter(c=>!focus.includes(c)&&!context.includes(c)).slice(0,Math.max(0,4-focus.length-context.length));
  return [...focus,...context,...rest];
}
function Pill({children, variant='neutral'}:{children:React.ReactNode;variant?:'neutral'|'positive'|'warning'}){return <span className={'pill '+variant}>{children}</span>}
function Button({children,onClick,disabled=false,variant='default',type='button'}:{children:React.ReactNode;onClick?:()=>void;disabled?:boolean;variant?:'default'|'outline'|'ghost';type?:'button'|'submit'}) {
  return <button type={type} className={'button '+variant} onClick={onClick} disabled={disabled}>{children}</button>;
}
function Empty({title,description}:{title:string;description?:string}){return <div className="empty"><Search size={24}/><strong>{title}</strong>{description&&<p>{description}</p>}</div>}
function ConfirmDialog({title,description,confirmText,onConfirm,onCancel,destructive=false,cancelText='Cancelar'}:{title:string;description:string;confirmText:string;onConfirm:()=>void;onCancel:()=>void;destructive?:boolean;cancelText?:string}) {
  useEffect(()=>{const previous=document.activeElement;return()=>{if(previous instanceof HTMLElement)previous.focus()}},[]);
  return <div className="modal-backdrop" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)onCancel()}} onKeyDown={e=>{
    if(e.key==='Escape'){e.stopPropagation();onCancel();return}
    if(e.key==='Tab'){
      const buttons=Array.from((e.currentTarget as HTMLDivElement).querySelectorAll<HTMLButtonElement>('button:not(:disabled)'));
      const first=buttons[0],last=buttons[buttons.length-1];
      if(e.shiftKey&&document.activeElement===first){e.preventDefault();last?.focus()}
      else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first?.focus()}
    }
  }}>
    <section className="modal confirm-dialog" role="alertdialog" aria-modal="true" aria-labelledby="confirm-dialog-title" aria-describedby="confirm-dialog-description">
      <div className="confirm-heading"><span className={'confirm-icon '+(destructive?'confirm-danger':'')}><AlertCircle size={19}/></span><h2 id="confirm-dialog-title">{title}</h2></div>
      <p id="confirm-dialog-description">{description}</p>
      <div className="modal-buttons"><button type="button" className="button outline" autoFocus onClick={onCancel}>{cancelText}</button><button type="button" className={'button '+(destructive?'danger':'')} onClick={onConfirm}>{confirmText}</button></div>
    </section>
  </div>;
}

function ManualRelation({schema,add}:{schema:Schema;add:(fk:FK)=>void}){
  const [from,setFrom]=useState(schema.tables[0]?.name||'');
  const [to,setTo]=useState(schema.tables[1]?.name||schema.tables[0]?.name||'');
  const [field,setField]=useState('');
  const [target,setTarget]=useState('');
  const source=schema.tables.find(t=>t.name===from);
  const destination=schema.tables.find(t=>t.name===to);
  useEffect(()=>{setField(source?.columns[0]?.name||'')},[from]);
  useEffect(()=>{setTarget(destination?.columns[0]?.name||'')},[to]);
  useEffect(()=>{if(from===to)setTo(schema.tables.find(t=>t.name!==from)?.name||'');},[from,to,schema.tables]);
  if(schema.tables.length<2)return null;
  return <details className="disclosure manual-fk"><summary>Agregar una relación manualmente <ChevronDown size={16}/></summary><p>Úsala si conoces la relación y no aparece entre las sugerencias. El destino debe tener valores únicos.</p><div className="manual-fields">
    <label className="field">Tabla origen<select value={from} onChange={e=>setFrom(e.target.value)}>{schema.tables.map(t=><option key={t.name} value={t.name}>{t.name}</option>)}</select></label>
    <label className="field">Campo origen<select value={field} onChange={e=>setField(e.target.value)}>{source?.columns.map(c=><option key={c.name} value={c.name}>{c.name}</option>)}</select></label>
    <label className="field">Tabla destino<select value={to} onChange={e=>setTo(e.target.value)}>{schema.tables.filter(t=>t.name!==from).map(t=><option key={t.name} value={t.name}>{t.name}</option>)}</select></label>
    <label className="field">Campo destino<select value={target} onChange={e=>setTarget(e.target.value)}>{destination?.columns.map(c=><option key={c.name} value={c.name}>{c.name}</option>)}</select></label>
  </div><Button variant="outline" disabled={!field||!target||from===to} onClick={()=>add({table:from,column:field,references_table:to,references_column:target})}><Link2 size={16}/> Añadir relación manual</Button></details>
}

function ErdGraph({schema}:{schema:Schema}){
  const {nodes,edges}=useMemo(()=>{
    const nodes:Node[]=schema.tables.map((table,index)=>({id:table.name,position:{x:(index%3)*360,y:Math.floor(index/3)*300},data:{label:<div className="erd-node"><strong>{table.name}</strong><div className="erd-fields">{table.columns.map(c=><div key={c.name}><span>{table.primary_key===c.name?'PK ':''}{schema.foreign_keys.some(f=>f.table===table.name&&f.column===c.name)?'FK ':''}{c.name}</span><small>{c.type}</small></div>)}{table.primary_key==='__source_row'&&<div><span>PK __source_row</span><small>INTEGER</small></div>}</div></div>},style:{width:292,padding:0,border:0,background:'transparent'}}));
    const edges:Edge[]=schema.foreign_keys.map((f,i)=>({id:'edge-'+i,source:f.table,target:f.references_table,label:`${f.column} → ${f.references_column}`,markerEnd:{type:MarkerType.ArrowClosed,color:'#138b76'},style:{stroke:'#138b76',strokeWidth:2}}));
    return {nodes,edges};
  },[schema]);
  return <div className="erd-canvas" aria-label="Diagrama interactivo de tablas"><ReactFlow key={JSON.stringify(schema)} defaultNodes={nodes} defaultEdges={edges} fitView fitViewOptions={{padding:.2}} nodesConnectable={false} elementsSelectable panOnDrag zoomOnScroll><Background color="#cbd8e5" gap={18}/><Controls showInteractive={false}/></ReactFlow></div>;
}

type StageGuide = {text:string;generated:boolean;provider:string|null};
const STEP_GUIDANCE:Record<'review'|'schema'|'validation',string>={
  review:'Revisa los cambios sugeridos y aprueba solo los que correspondan a tus datos. Los archivos originales se conservan.',
  schema:'Tus tablas ya pueden convertirse en una base de datos. Revisa las mejoras opcionales y conecta tablas únicamente cuando sus campos representen la misma información.',
  validation:'Comprueba que las decisiones tomadas pueden aplicarse sin romper la estructura. El resultado se generará únicamente después de tu confirmación.'
};
function StageGuidance({topic}:{topic:'review'|'schema'|'validation'}){
  const [content,setContent]=useState<StageGuide|null>(null);
  useEffect(()=>{
    let active=true;
    setContent(null);
    // La petición solo contiene el tipo de etapa. No se envían archivos ni metadatos de la sesión.
    api<StageGuide>(`/assistant/guide/${topic}`).then(data=>{
      if(active && typeof data.text==='string' && data.text.trim())setContent(data);
    }).catch(()=>{});
    return()=>{active=false};
  },[topic]);
  return <aside className="stage-guidance" aria-label="Orientación para esta etapa">
    <span className="stage-guidance-icon"><Sparkles size={17}/></span>
    <p>{content?.text||STEP_GUIDANCE[topic]}</p>
    {content?.generated&&<span className="stage-guidance-label" title="Explicación general generada por IA. No analiza ni modifica tus archivos.">Asistencia con IA</span>}
  </aside>;
}

function App(){
  const [step,setStep]=useState(0);
  const [session,setSession]=useState('');
  const [state,setState]=useState<SessionState|null>(null);
  const [files,setFiles]=useState<File[]>([]);
  const [fileIssues,setFileIssues]=useState<UploadIssue[]>([]);
  const [filesChanged,setFilesChanged]=useState(false);
  const [inspection,setInspection]=useState<ImportInspection|null>(null);
  const [rectangles,setRectangles]=useState<ReviewRectangle[]>([]);
  const [ackExclusions,setAckExclusions]=useState(false);
  const [reviewPreview,setReviewPreview]=useState<ReviewPreview|null>(null);
  const [preview,setPreview]=useState<Preview[]>([]);
  const [consent,setConsent]=useState(false);
  const [limits,setLimits]=useState<Limits>({max_upload_mb:100,max_files:8,max_rows:100000,max_cells:5000000,max_total_upload_mb:200,retention_hours:2});
  const [busy,setBusy]=useState('');
  const [generationJob,setGenerationJob]=useState<GenerationJob|null>(null);
  const [error,setError]=useState('');
  const [message,setMessage]=useState('');
  const [messageKind,setMessageKind]=useState<'success'|'info'>('success');
  const [generationOutcome,setGenerationOutcome]=useState<'cancelled'|null>(null);
  const [confirmNewMigration,setConfirmNewMigration]=useState(false);
  const [pendingRelation,setPendingRelation]=useState<FK|null>(null);
  const [confirmSingleRelation,setConfirmSingleRelation]=useState<FK|null>(null);
  const [simulation,setSimulation]=useState<Simulation|null>(null);
  const [generated,setGenerated]=useState(false);
  const [confirm,setConfirm]=useState(false);
  const [focusTable,setFocusTable]=useState('');
  const [qualityNow,setQualityNow]=useState<QualityEvolution|null>(null);
  const [guide,setGuide]=useState<GuidedPlan|null>(null);
  const [apiVersion,setApiVersion]=useState<string|null>(null);
  const [apiVersionError,setApiVersionError]=useState('');
  const [legacyRefreshBusy,setLegacyRefreshBusy]=useState(false);
  const [legacyRefreshError,setLegacyRefreshError]=useState('');
  const [legacyRetry,setLegacyRetry]=useState(0);
  const legacyAttempt=useRef('');
  const initialRestore=useRef(false);
  const [reviewFocus,setReviewFocus]=useState(0);
  const [qualityLoading,setQualityLoading]=useState(false);
  const [qualityError,setQualityError]=useState('');
  const [keyEvidence,setKeyEvidence]=useState<KeyEvidence|null>(null);
  const [typeEvidence,setTypeEvidence]=useState<TypeEvidence|null>(null);
  const [typeError,setTypeError]=useState('');
  const [mlAnalysis,setMlAnalysis]=useState<MlAnalysis|null>(null);
  const [mlError,setMlError]=useState('');
  const [mlLoading,setMlLoading]=useState(false);
  const [keyError,setKeyError]=useState('');
  const [pendingPK,setPendingPK]=useState<{table:string;column:string}|null>(null);
  const [confirmKeyBundle,setConfirmKeyBundle]=useState(false);
  const [confirmRelationBundle,setConfirmRelationBundle]=useState(false);
  const [pendingType,setPendingType]=useState<{table:string;candidate:TypeCandidate}|null>(null);
  const [findingMode,setFindingMode]=useState<'origin'|'current'>('origin');
  const [findingFilter,setFindingFilter]=useState<'all'|'review'|'reviewed'|'info'>('review');
  const [findingTableFilter,setFindingTableFilter]=useState('all');
  const [findingSearch,setFindingSearch]=useState('');
  const [activeFinding,setActiveFinding]=useState<Finding|null>(null);
  const [findingPage,setFindingPage]=useState(0);
  const [findingData,setFindingData]=useState<FindingPage|null>(null);
  const [findingLoading,setFindingLoading]=useState(false);
  const [findingError,setFindingError]=useState('');
  const [selectedSuggestion,setSelectedSuggestion]=useState<Suggestion|null>(null);
  const [impactPage,setImpactPage]=useState(0);
  const [impactData,setImpactData]=useState<ImpactPage|null>(null);
  const [impactLoading,setImpactLoading]=useState(false);
  const [impactError,setImpactError]=useState('');
  const [comparison,setComparison]=useState<RecordComparison|null>(null);
  const [comparisonLoading,setComparisonLoading]=useState(false);
  const [showAllValidationIssues,setShowAllValidationIssues]=useState(false);
  const [bulkMissingOpen,setBulkMissingOpen]=useState(false);
  const [selectedMissing,setSelectedMissing]=useState<string[]>([]);
  const [confirmMissingBulk,setConfirmMissingBulk]=useState(false);
  const [reviewNote,setReviewNote]=useState('');
  const [fullReviewColumns,setFullReviewColumns]=useState(false);


  const [graphOpen,setGraphOpen]=useState(false);
  const [drag,setDrag]=useState(false);
  const [editing,setEditing]=useState<{table:string;column:string;row:number;original:string;value:string;automatic_value?:string}|null>(null);
  useEffect(()=>{setFullReviewColumns(false)},[activeFinding?.table,activeFinding?.column,activeFinding?.kind]);
  useEffect(()=>{if(activeFinding&&step===1)window.requestAnimationFrame(()=>document.getElementById('record-review')?.scrollIntoView({behavior:'smooth',block:'start'}))},[activeFinding?.table,activeFinding?.column,activeFinding?.kind]);
  useEffect(()=>{if(selectedSuggestion&&step===1)window.requestAnimationFrame(()=>document.getElementById('suggestion-impact')?.scrollIntoView({behavior:'smooth',block:'start'}))},[selectedSuggestion?.id]);
  useEffect(()=>{if(comparison)window.requestAnimationFrame(()=>document.getElementById('comparison-view')?.scrollIntoView({behavior:'smooth',block:'start'}))},[comparison]);

  useEffect(()=>{api<Limits>('/config').then(setLimits).catch(()=>{});},[]);
  useEffect(()=>{if(!message)return;const timer=window.setTimeout(()=>setMessage(''),5500);return()=>window.clearTimeout(timer)},[message]);
  useEffect(()=>{
    if (!generationJob?.id || !session) return;
    let alive=true;
    let timer:number|undefined;
    async function poll(){
      try {
        const update=await api<GenerationJob>(`/sessions/${session}/generation-jobs/${generationJob!.id}`);
        if(!alive)return;
        if(update.status==='completed'){
          if(update.results){setState(previous=>previous?{...previous,results:update.results}:previous);setGenerated(true);setGenerationOutcome(null);setStep(4);setMessageKind('success');setMessage('Base SQLite generada y verificada.');}
          setGenerationJob(null);return;
        }
        if(update.status==='cancelled'||update.status==='failed'){
          setGenerationJob(null);
          if(update.status==='cancelled'){
            setGenerationOutcome('cancelled');
            setMessageKind('info');
            setMessage(update.error||'La generación se canceló. No se publicó una nueva base de datos.');
          }else{setError(update.error||'No se pudo completar la generación.');}
          return;
        }
        setGenerationJob(update);
      } catch(e){if(!alive)return;setError(e instanceof Error?e.message:'No se pudo consultar la generación.');setGenerationJob(null);return;}
      if(alive)timer=window.setTimeout(poll,800);
    }
    void poll();
    return()=>{alive=false;if(timer!==undefined)window.clearTimeout(timer)};
  },[generationJob?.id,session]);

  // Reloading the frontend must not silently discard a large in-progress migration.
  // Only a random, short-lived session identifier is stored in this tab, never file data.
  useEffect(()=>{
    if(initialRestore.current)return;
    initialRestore.current=true;
    const raw=sessionStorage.getItem(ACTIVE_SESSION_KEY);
    if(!raw)return;
    try{
      const saved=JSON.parse(raw) as {token:string;step:number;timestamp:number};
      if(!saved.token||Date.now()-saved.timestamp>2*60*60*1000){sessionStorage.removeItem(ACTIVE_SESSION_KEY);return;}
      api<SessionState>(`/sessions/${saved.token}`).then(async recovered=>{
        setSession(saved.token);setState(recovered);
        setGenerated(Boolean(recovered.results));
        setStep(Math.min(Number(saved.step)||1,recovered.results?4:3));
        try{const p=await api<Preview[]>(`/sessions/${saved.token}/preview`);setPreview(p);setFocusTable(p[0]?.table||'');}
        catch{ /* previews can be missing on older sessions */ }
        setMessageKind('info');setMessage('Se recuperó la migración temporal de esta pestaña. Comprueba el estado antes de continuar.');
      }).catch(()=>sessionStorage.removeItem(ACTIVE_SESSION_KEY));
    }catch{sessionStorage.removeItem(ACTIVE_SESSION_KEY);}
  },[]);
  useEffect(()=>{
    if(session&&state)sessionStorage.setItem(ACTIVE_SESSION_KEY,JSON.stringify({token:session,step,timestamp:Date.now()}));
  },[session,step,state?.approved,state?.edits,state?.results]);
  useEffect(()=>{
    let active=true;
    api<{version:string}>('/').then(result=>{if(active){setApiVersion(result.version);setApiVersionError('')}})
      .catch(err=>{if(active)setApiVersionError(err instanceof Error?err.message:String(err))});
    return()=>{active=false};
  },[]);
  // Older sessions may contain old suggestions even when the new images are running.
  // Rebuild suggestions once, without changing approvals, original uploads or edits.
  useEffect(()=>{
    if(step!==1||!session||!state||state.suggestions_engine_version===SUGGESTIONS_ENGINE_VERSION)return;
    const key=`${session}:${legacyRetry}`;
    if(legacyAttempt.current===key)return;
    legacyAttempt.current=key;
    let active=true;
    setLegacyRefreshBusy(true);setLegacyRefreshError('');
    api<SessionState>(`/sessions/${session}/review/refresh-suggestions`,{method:'POST'})
      .then(data=>{if(active){setState(data);setMessage('Se actualizaron las propuestas de esta migración. No se modificó ni aprobó ningún valor.')}})
      .catch(err=>{if(active)setLegacyRefreshError(err instanceof Error?err.message:String(err))})
      .finally(()=>{if(active)setLegacyRefreshBusy(false)});
    return()=>{active=false};
  },[session,step,state?.suggestions_engine_version,legacyRetry]);
  // The quality comparison is intentionally calculated only when requested:
  // doing it after every keystroke would be expensive for large files.
  const analysisRevision=JSON.stringify([session,state?.approved,state?.edits,state?.review_decisions,state?.suggestions_engine_version]);
  useEffect(()=>{setQualityNow(null);setGuide(null);setReviewFocus(0);setQualityError('');setKeyEvidence(null);setKeyError('');setTypeEvidence(null);setTypeError('');setActiveFinding(null);setFindingMode('origin')},[analysisRevision]);
  // El usuario no debe solicitar manualmente una comprobación después de
  // aprobar, revertir o documentar una decisión: siempre refleja el estado real.
  useEffect(()=>{
    if(step!==1||!session||!state||state.suggestions_engine_version!==SUGGESTIONS_ENGINE_VERSION){setQualityLoading(false);return;}
    let alive=true;
    setQualityLoading(true);setQualityError('');
    api<GuidedPlan>(`/sessions/${session}/review/guide`)
      .then(data=>{if(alive){setGuide(data);setQualityNow(data.quality)}})
      .catch(e=>{if(alive)setQualityError(e instanceof Error?e.message:String(e))})
      .finally(()=>{if(alive)setQualityLoading(false)});
    return()=>{alive=false};
  },[session,step,analysisRevision]);
  useEffect(()=>{
    if(step!==2||!session||!state){setKeyEvidence(null);return}
    let alive=true;setKeyEvidence(null);setKeyError('');
    api<KeyEvidence>(`/sessions/${session}/schema/key-candidates`).then(result=>{if(alive)setKeyEvidence(result)}).catch(error=>{if(alive)setKeyError(error instanceof Error?error.message:String(error))});
    return()=>{alive=false};
  },[session,step,analysisRevision]);
  // The type adviser is read-only. Recheck after transformations, cell edits,
  // or schema changes, but never choose a column type automatically.
  const schemaRevision=JSON.stringify(state?.schema);
  useEffect(()=>{
    if(step!==2||!session||!state){setTypeEvidence(null);return}
    let alive=true;setTypeEvidence(null);setTypeError('');
    api<TypeEvidence>(`/sessions/${session}/schema/type-candidates`)
      .then(result=>{if(alive)setTypeEvidence(result)})
      .catch(error=>{if(alive)setTypeError(error instanceof Error?error.message:String(error))});
    return()=>{alive=false};
  },[session,step,analysisRevision,schemaRevision]);
  // ML is now part of the real organization step.  It provides only semantic
  // hints: verified key/type advisers remain the sole source of actionable edits.
  useEffect(()=>{
    if((step!==1&&step!==2)||!session||!state){setMlAnalysis(null);setMlError('');setMlLoading(false);return;}
    let alive=true;
    setMlAnalysis(null);setMlError('');setMlLoading(true);
    api<MlAnalysis>(`/sessions/${session}/ml`)
      .then(data=>{if(alive)setMlAnalysis(data)})
      .catch(e=>{if(alive)setMlError(e instanceof Error?e.message:String(e))})
      .finally(()=>{if(alive)setMlLoading(false)});
    return()=>{alive=false};
  },[session,step,state?.files.map(f=>f.sha256).join(',')]);
  const guidedPending=(guide?.items||[]).filter(item=>item.status==='pendiente');
  const focusedGuide=guidedPending[Math.min(reviewFocus,Math.max(0,guidedPending.length-1))];
  const missingSuggestions=(state?.suggestions||[]).filter(s=>s.action==='null_marker');
  const selectedMissingSuggestions=missingSuggestions.filter(s=>selectedMissing.includes(s.id) && !state?.approved.includes(s.id));
  const selectedMissingCount=selectedMissingSuggestions.reduce((n,s)=>n+(s.affected_rows||0),0);
  const pendingMissingSuggestions=missingSuggestions.filter(s=>!state?.approved.includes(s.id));
  const approvedMissingSuggestions=missingSuggestions.filter(s=>state?.approved.includes(s.id));
  const approvedMissingCount=approvedMissingSuggestions.reduce((n,s)=>n+(s.affected_rows||0),0);
  const pendingOtherSuggestions=(state?.suggestions||[]).filter(s=>s.action!=='null_marker'&&!state?.approved.includes(s.id));
  const dateSuggestions=(state?.suggestions||[]).filter(s=>s.action==='date_month_name'||s.action==='date_dmy'||s.action==='date_mdy');
  const nonDateCorrections=(state?.suggestions||[]).filter(s=>s.action!=='null_marker'&&!['date_month_name','date_dmy','date_mdy'].includes(s.action));
  const outstandingDates=dateSuggestions.filter(s=>!state?.approved.includes(s.id));
  const mlDateLabels=new Set(Object.entries(mlAnalysis?.supervised_column_suggestions||{}).flatMap(([table,columns])=>
    columns.filter(c=>c.status==='suggested'&&c.suggested_category==='date').map(c=>`${table}:${c.column}`)));

  const newCurrentWarnings=qualityNow?.findings.filter(f=>f.status==='nuevo'&&f.current_severity==='warning').length||0;
  const newCurrentInfo=qualityNow?.findings.filter(f=>f.status==='nuevo'&&f.current_severity!=='warning'&&f.current_count>0).length||0;
  const currentInfoCount=qualityNow?.findings.filter(f=>f.current_count>0&&f.current_severity!=='warning').length;

  const schema=state?.schema;
  const total=state?.profiles.reduce((n,p)=>n+p.rows,0)||0;
  // Group only verified suggestions; nothing changes without a separate explicit confirmation.
  // Keep choices optional and avoid presenting unusual non-ID columns as automatic keys.
  const keyBundle=(schema?.tables||[]).flatMap(table=>{
    if(table.primary_key!=='__source_row')return [];
    const options=keyEvidence?.tables.find(item=>item.table===table.name)?.candidates||[];
    const candidate=options.find(item=>item.eligible&&item.missing===0&&item.duplicates===0&&/id$/i.test(item.column));
    return candidate?[{table:table.name,column:candidate.column}]:[];
  });
  const mlActions=(schema?.tables||[]).flatMap(table=>(mlAnalysis?.supervised_column_suggestions[table.name]||[]).filter(pred=>pred.status==='suggested').flatMap((pred):MlAction[]=>{
    const key=keyEvidence?.tables.find(t=>t.table===table.name)?.candidates.find(c=>c.column===pred.column&&c.eligible&&c.missing===0&&c.duplicates===0);
    const type=typeEvidence?.tables.find(t=>t.table===table.name)?.candidates.find(c=>c.column===pred.column&&c.eligible&&c.suggested_type&&c.current_type!==c.suggested_type);
    if(pred.suggested_category==='identifier'&&key&&table.primary_key!==pred.column)return [{table:table.name,column:pred.column,category:'identifier',confidence:pred.confidence,key,type}];
    if((pred.suggested_category==='date'||pred.suggested_category==='amount')&&type)return [{table:table.name,column:pred.column,category:pred.suggested_category,confidence:pred.confidence,key,type}];
    return [];
  }));
  // Una propuesta aparece una sola vez. El ML puede apoyarla, pero la elegibilidad
  // procede de la comprobación independiente de los datos y exige confirmación.
  const schemaRecommendations=(schema?.tables||[]).flatMap(table=>{
    const suggestions:{kind:'identifier'|'format';table:string;column:string;type?:TypeCandidate;fromMl:boolean}[]=[];
    const key=keyBundle.find(item=>item.table===table.name);
    if(key)suggestions.push({kind:'identifier',table:table.name,column:key.column,fromMl:mlActions.some(x=>x.table===table.name&&x.column===key.column&&x.category==='identifier')});
    const formats=typeEvidence?.tables.find(t=>t.table===table.name)?.candidates.filter(c=>c.eligible&&c.suggested_type&&c.current_type!==c.suggested_type)||[];
    for(const candidate of formats){
      suggestions.push({kind:'format',table:table.name,column:candidate.column,type:candidate,fromMl:mlActions.some(x=>x.table===table.name&&x.column===candidate.column&&x.category!=='identifier')});
    }
    return suggestions;
  });
  const sameRelation=(a:FK,b:FK)=>a.table===b.table&&a.column===b.column&&a.references_table===b.references_table&&a.references_column===b.references_column;
  const relationBundle=(state?.relationships||[]).filter(rel=>{
    if(rel.ambiguous||rel.missing_count!==0||rel.checked_rows===0||rel.coverage_pct!==100||schema?.foreign_keys.some(f=>sameRelation(f,rel)))return false;
    const parent=schema?.tables.find(table=>table.name===rel.references_table);
    const destination=parent?.columns.find(col=>col.name===rel.references_column);
    return !!parent&&!!destination&&(parent.primary_key===rel.references_column||destination.unique);
  });
  const applyKeyBundle=()=>{
    if(!schema||!keyBundle.length)return;
    const next=structuredClone(schema);
    for(const item of keyBundle){const table=next.tables.find(t=>t.name===item.table);if(table&&table.primary_key==='__source_row')table.primary_key=item.column;}
    void updateSchema(next);
  };
  const applyRelationBundle=()=>{
    if(!schema||!relationBundle.length)return;
    const next=structuredClone(schema);
    for(const rel of relationBundle){
      const parent=next.tables.find(t=>t.name===rel.references_table);
      const target=parent?.columns.find(c=>c.name===rel.references_column);
      if(!parent||!target||(parent.primary_key!==rel.references_column&&!target.unique))continue;
      if(!next.foreign_keys.some(f=>sameRelation(f,rel)))next.foreign_keys.push({table:rel.table,column:rel.column,references_table:rel.references_table,references_column:rel.references_column});
    }
    void updateSchema(next);
  };
  const isReviewed=(f:Finding)=>(state?.review_decisions||[]).some(d=>d.table===f.table&&d.column===f.column&&d.kind===f.kind);
  const reviewedFindings=state?.quality_findings.filter(f=>isReviewed(f)).length||0;
  const reviewFindings=state?.quality_findings.filter(f=>f.severity==='warning'&&!isReviewed(f)).length||0;
  const infoFindings=state?.quality_findings.filter(f=>f.severity!=='warning').length||0;
  const priorityFindings=(state?.quality_findings||[]).filter(f=>f.severity==='warning'&&!isReviewed(f)&&!(f.kind==='marcador_ausencia'&&missingSuggestions.some(s=>s.table===f.table&&s.column===f.column&&!state?.approved.includes(s.id))));
  const originalUnresolved=priorityFindings.filter(f=>f.kind!=='marcador_ausencia'||!missingSuggestions.some(s=>s.table===f.table&&s.column===f.column&&state?.approved.includes(s.id)));

  const isResolved=(finding:Finding)=>qualityNow?.findings.some(f=>f.table===finding.table&&f.column===finding.column&&f.kind===finding.kind&&f.status==='resuelto')||false;
  const visibleFindings=(state?.quality_findings||[]).filter(f=>
    (findingFilter==='all'||(findingFilter==='review'?f.severity==='warning'&&!isReviewed(f):findingFilter==='reviewed'?isReviewed(f):f.severity!=='warning'&&!isReviewed(f)))&&
    (findingTableFilter==='all'||f.table===findingTableFilter)&&
    (!findingSearch.trim()||`${f.table} ${f.column||''} ${f.kind} ${f.message} ${reviewLabel(f)}`.toLocaleLowerCase('es').includes(findingSearch.trim().toLocaleLowerCase('es'))));
  useEffect(()=>{
    if(!activeFinding||!session||step!==1){setFindingData(null);return}
    let alive=true;setFindingLoading(true);setFindingError('');setFindingData(null);
    const query=new URLSearchParams({table:activeFinding.table,kind:activeFinding.kind,offset:String(findingPage*20),limit:'20',mode:findingMode});
    if(activeFinding.column!==null)query.set('column',activeFinding.column);
    api<FindingPage>(`/sessions/${session}/review/findings?${query}`).then(data=>{if(alive)setFindingData(data)}).catch(e=>{if(alive)setFindingError(e instanceof Error?e.message:String(e))}).finally(()=>{if(alive)setFindingLoading(false)});
    return()=>{alive=false};
  },[session,step,activeFinding?.table,activeFinding?.kind,activeFinding?.column,findingPage,findingMode,state?.approved,state?.edits]);
  useEffect(()=>{
    if(!selectedSuggestion||!session||step!==1){setImpactData(null);return}
    let alive=true;setImpactLoading(true);setImpactError('');setImpactData(null);
    const query=new URLSearchParams({identifier:selectedSuggestion.id,offset:String(impactPage*12),limit:'12'});
    api<ImpactPage>(`/sessions/${session}/review/suggestion-impact?${query}`).then(data=>{if(alive)setImpactData(data)}).catch(e=>{if(alive)setImpactError(e instanceof Error?e.message:String(e))}).finally(()=>{if(alive)setImpactLoading(false)});
    return()=>{alive=false};
  },[session,step,selectedSuggestion?.id,impactPage,state?.approved,state?.edits]);
  const currentPreview=preview.find(p=>p.table===focusTable)||preview[0];
  const csvInspections=inspection?.files.filter(file=>file.kind==='csv')||[];
  const excelInspections=inspection?.files.filter(file=>file.kind==='xlsx')||[];
  const perform=async(label:string,action:()=>Promise<void>)=>{setBusy(label);setError('');setMessage('');setMessageKind('success');try{await action();}catch(e){if(e instanceof ApiRequestError && e.issues.length){setFileIssues(e.issues);setError('');}else{setError(e instanceof Error?e.message:String(e));}}finally{setBusy('');}};
  const clearValidation=()=>{setSimulation(null);setGenerated(false);setConfirm(false);setGenerationOutcome(null)};
  const reset=()=>{sessionStorage.removeItem(ACTIVE_SESSION_KEY);setFullReviewColumns(false);setQualityNow(null);setGuide(null);setReviewFocus(0);setQualityError('');setKeyEvidence(null);setKeyError('');setTypeEvidence(null);setTypeError('');setMlAnalysis(null);setMlError('');setMlLoading(false);setPendingPK(null);setPendingType(null);setFindingMode('origin');setBulkMissingOpen(false);setSelectedMissing([]);setConfirmMissingBulk(false);setReviewNote('');setActiveFinding(null);setSelectedSuggestion(null);setComparison(null);setFindingFilter('review');setFindingTableFilter('all');setFindingSearch('');setShowAllValidationIssues(false);setGenerationOutcome(null);setGenerationJob(null);setStep(0);setSession('');setState(null);setFiles([]);setFileIssues([]);setFilesChanged(false);setInspection(null);setRectangles([]);setAckExclusions(false);setReviewPreview(null);setPreview([]);setConsent(false);setSimulation(null);setGenerated(false);setConfirm(false);setFocusTable('');setGraphOpen(false);setEditing(null);setError('');setMessage('');};
  const newMigration=()=>{if(generationJob){setError('La generación sigue activa. Solicita su cancelación y espera a que termine.');return;}setConfirmNewMigration(true);};
  const proceedNewMigration=()=>{setConfirmNewMigration(false);void perform('Eliminando sesión',async()=>{if(session)await api(`/sessions/${session}`,{method:'DELETE'});reset();});};
  const handleFiles=(incoming:File[])=>{
    // Add new files rather than unexpectedly dropping an earlier selection.
    setFiles(current=>{
      const selected=[...current];
      for(const file of incoming){
        if(!selected.some(old=>old.name===file.name && old.size===file.size && old.lastModified===file.lastModified))selected.push(file);
      }
      return selected;
    });
    setInspection(null);setRectangles([]);setAckExclusions(false);setReviewPreview(null);
    setFileIssues([]);setFilesChanged(true);setError('');
    if(state){setMessage('Selecciona «Analizar archivos» para sustituir la migración anterior.')}
  };
  const removeSelected=(indices:number[])=>{
    const remove=new Set(indices);
    setFiles(current=>current.filter((_,i)=>!remove.has(i)));
    setInspection(null);setRectangles([]);setAckExclusions(false);setReviewPreview(null);
    setFileIssues([]);setFilesChanged(true);setError('');
  };
  const upload=()=>perform('Inspeccionando archivos',async()=>{
    if(!consent)throw new Error('Antes de cargar archivos, acepta las condiciones de tratamiento temporal.');
    if(files.length===0)throw new Error('Selecciona al menos un archivo CSV o Excel.');
    if(files.length>limits.max_files)throw new Error(`Se permiten como máximo ${limits.max_files} archivos por migración.`);
    if(files.reduce((n,f)=>n+f.size,0)>limits.max_total_upload_mb*1024*1024)throw new Error(`Los archivos juntos superan ${limits.max_total_upload_mb} MB.`);
    const localIssues:UploadIssue[]=[];
    files.forEach((file,index)=>{
      if(!/\.(csv|xlsx)$/i.test(file.name))localIssues.push({index,filename:file.name,message:'Formato incompatible: utiliza CSV o XLSX.'});
      else if(file.size===0)localIssues.push({index,filename:file.name,message:'El archivo está vacío.'});
      else if(file.size>limits.max_upload_mb*1024*1024)localIssues.push({index,filename:file.name,message:`Supera el máximo de ${limits.max_upload_mb} MB.`});
    });
    if(localIssues.length)throw new ApiRequestError('Corrige los archivos marcados.',localIssues);
    let id=session;
    if(!id){const newOne=await api<{session:string}>('/sessions',{method:'POST'});id=newOne.session;setSession(id)}
    const form=new FormData();files.forEach(file=>form.append('files',file));
    const review=await api<ImportInspection>(`/sessions/${id}/inspect`,{method:'POST',body:form});
    const suggested=review.files.flatMap(file=>file.sheets.flatMap(sheet=>sheet.blocks.map(block=>({
      id:`${file.index}:${block.id}`,file_index:file.index,sheet:sheet.sheet,
      header_row:block.header_row,end_row:block.end_row,start_col:block.start_col,end_col:block.end_col,include:true,allow_summary_rows:false,approve_column_renames:false,table_name:'',approve_table_name:false,approve_formula_values:false,approve_merged_cells:false
    }))));
    setInspection(review);setRectangles(suggested);setAckExclusions(false);setFileIssues([]);
    setReviewPreview({files:review.files.filter(f=>f.kind==='xlsx').map(f=>({index:f.index,filename:f.filename,sheets:f.sheets.map(sh=>({sheet:sh.sheet,unassigned_count:sh.unassigned_count,unassigned_preview:sh.unassigned_preview||[],preview_truncated:sh.unassigned_preview_truncated,preview_has_next:sh.unassigned_count>30,preview_offset:0,selected_headers:sh.blocks.map(b=>({range:b.range,original_headers:b.headers,suggested_table_name:b.suggested_table_name||'',features:b.features}))}))})),total_unassigned:review.files.reduce((n,f)=>n+f.sheets.reduce((a,sh)=>a+sh.unassigned_count,0),0)});
    setMessage(review.files.every(file=>file.kind==='csv')?'Archivos analizados. Comprueba los registros y columnas detectados antes de importar.':'Revisa los rangos de Excel antes de importar. Ningún dato se ha modificado.');
  });
  const editRange=(id:string,patch:Partial<ReviewRectangle>)=>{
    const geometryChanged = 'header_row' in patch || 'end_row' in patch || 'start_col' in patch || 'end_col' in patch;
    setRectangles(current=>current.map(r=>r.id!==id?r:{...r,...patch,...(geometryChanged?{column_names:null,original_headers:undefined,approve_column_renames:false,approve_formula_values:false,approve_merged_cells:false}:{})}));
    setAckExclusions(false);
    if (geometryChanged || 'include' in patch) setReviewPreview(null);
  };
  const addRange=(file:InspectedFile,sheet:InspectedSheet,problem?:HeaderDiagnostic)=>{
    const diagnostic=problem||sheet.header_diagnostics?.[0];
    const startCol=diagnostic?.start_col||1;
    const endCol=diagnostic?.end_col||Math.max(1,Math.min(sheet.physical_columns,4));
    const id=`manual-${file.index}-${sheet.sheet}-${Date.now()}-${Math.random().toString(36).slice(2,7)}`;
    setRectangles(current=>[...current,{id,file_index:file.index,sheet:sheet.sheet,header_row:diagnostic?.row||1,
      end_row:Math.max(2,Math.min(sheet.physical_rows,diagnostic?diagnostic.row+10:10)),start_col:startCol,
      end_col:endCol,include:true,allow_summary_rows:false,
      original_headers:diagnostic?.original_headers,
      column_names:diagnostic?.suggested_column_names?[...diagnostic.suggested_column_names]:null,
      approve_column_renames:false,table_name:'',approve_table_name:false,approve_formula_values:false,approve_merged_cells:false}]);
    setAckExclusions(false);setReviewPreview(null);
    setError('');
  };
  const selectedRectangles=()=>rectangles.filter(r=>r.include).map(({file_index,sheet,header_row,end_row,start_col,end_col,allow_summary_rows,column_names,approve_column_renames,table_name,approve_table_name,approve_formula_values,approve_merged_cells})=>({file_index,sheet,header_row,end_row,start_col,end_col,allow_summary_rows,column_names:column_names||null,approve_column_renames,table_name:table_name||null,approve_table_name,approve_formula_values,approve_merged_cells}));
  const recalcPreview=(fileIndex?:number,sheetName?:string,offset=0)=>perform('Actualizando revisión de Excel',async()=>{
    if(!session)throw new Error('Analiza primero los archivos.');
    const result=await api<ReviewPreview>(`/sessions/${session}/review-preview`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({rectangles:selectedRectangles(),preview_offsets:fileIndex===undefined||!sheetName?[]:[{file_index:fileIndex,sheet:sheetName,offset}]})});
    setReviewPreview(result);setAckExclusions(false);
    setMessage('Revisión actualizada. Comprueba las celdas que quedarían fuera antes de autorizar.');
  });
  const confirmImport=()=>perform('Importando rangos aprobados',async()=>{
    if(!inspection||!session)throw new Error('Analiza primero los archivos.');
    if(inspection.files.some(f=>f.kind==='xlsx')&&!reviewPreview)throw new Error('Primero actualiza y revisa las celdas excluidas y los encabezados de los rangos seleccionados.');
    const selected=selectedRectangles();
    if(inspection.files.some(f=>f.kind==='xlsx')&&!selected.length)
      throw new Error('No hay tablas seleccionadas. Si se detectaron encabezados repetidos, utiliza «Revisar y corregir encabezados» para definir y aprobar sus nombres.');
    if(selected.some(r=>r.column_names!==null&&!r.approve_column_renames))
      throw new Error('Confirma los nombres de columna propuestos antes de importar. El Excel original permanecerá intacto.');
    const data=await api<SessionState>(`/sessions/${session}/import-reviewed`,{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({rectangles:selected,acknowledge_exclusions:ackExclusions})});
    const prev=await api<Preview[]>(`/sessions/${session}/preview`);
    setState(data);setPreview(prev);setFocusTable(prev[0]?.table||'');setSelectedMissing([]);setBulkMissingOpen(false);
    setInspection(null);setRectangles([]);setReviewPreview(null);setFilesChanged(false);setFileIssues([]);clearValidation();setStep(1);
    setMessage(`${fmt(data.profiles.reduce((n,p)=>n+p.rows,0))} registros importados. Puedes revisar su contenido y decidir qué corregir.`);
  });
  const updateApprovals=(approved:string[])=>perform('Guardando cambios',async()=>{
    const data=await api<SessionState>(`/sessions/${session}/approvals`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({approved})});
    setState(data);setPreview(await api<Preview[]>(`/sessions/${session}/preview`));clearValidation();setMessage('Corrección registrada. El estado de los avisos se comprobará automáticamente.');
  });
  const updateSchema=(next:Schema)=>perform('Guardando estructura',async()=>{
    const data=await api<SessionState>(`/sessions/${session}/schema`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify(next)});
    setState(data);clearValidation();setMessage('Estructura actualizada.');
  });
  const editColumn=(table:string,column:string,patch:Partial<Column>)=>{if(!schema)return;const next=structuredClone(schema);const col=next.tables.find(t=>t.name===table)?.columns.find(c=>c.name===column);if(col)Object.assign(col,patch);updateSchema(next)};
  const editPK=(table:string,pk:string)=>{if(!schema)return;const next=structuredClone(schema);const tab=next.tables.find(t=>t.name===table);if(tab)tab.primary_key=pk;updateSchema(next)};
  const addRelation=(rel:FK)=>{if(!schema)return;const next=structuredClone(schema);const reference=next.tables.find(t=>t.name===rel.references_table);
    if(!reference)return;
    const target=reference.columns.find(c=>c.name===rel.references_column);
    if(target && reference.primary_key!==rel.references_column && !target.unique){
      setPendingRelation(rel);return;
    }
    if(next.foreign_keys.some(f=>f.table===rel.table&&f.column===rel.column&&f.references_table===rel.references_table&&f.references_column===rel.references_column))return;
    next.foreign_keys.push({table:rel.table,column:rel.column,references_table:rel.references_table,references_column:rel.references_column});updateSchema(next);
  };
  const reviewSuggestedRelation=(rel:FK)=>{
    const reference=schema?.tables.find(t=>t.name===rel.references_table);
    const destination=reference?.columns.find(c=>c.name===rel.references_column);
    if(!reference||!destination)return;
    if(reference.primary_key!==rel.references_column&&!destination.unique){setPendingRelation(rel);return}
    setConfirmSingleRelation(rel);
  };
  const confirmRelation=()=>{
    if(!schema||!pendingRelation)return;
    const rel=pendingRelation;const next=structuredClone(schema);
    const reference=next.tables.find(t=>t.name===rel.references_table);
    if(!reference)return;
    reference.primary_key=rel.references_column;
    if(!next.foreign_keys.some(f=>f.table===rel.table&&f.column===rel.column&&f.references_table===rel.references_table&&f.references_column===rel.references_column))
      next.foreign_keys.push({table:rel.table,column:rel.column,references_table:rel.references_table,references_column:rel.references_column});
    setPendingRelation(null);void updateSchema(next);
  };
  const removeRelation=(index:number)=>{if(!schema)return;const next=structuredClone(schema);next.foreign_keys.splice(index,1);updateSchema(next)};
  const simulate=()=>perform('Verificando datos',async()=>{const response=await api<Simulation>(`/sessions/${session}/simulate`,{method:'POST'});setSimulation(response);if(response.ready)setMessage('Validación correcta. Ya puedes crear la base de datos.');else setError(response.error||'Hay datos que requieren revisión.');});
  const generate=()=>perform('Iniciando generación',async()=>{
    if(!simulation?.ready)throw new Error('Ejecuta primero una validación correcta.');
    if(!confirm)throw new Error('Confirma que autorizas la creación de la base.');
    const job=await api<GenerationJob>(`/sessions/${session}/generation-jobs`,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirmed:true})});
    setGenerationOutcome(null);
    setGenerationJob(job);
  });
  const cancelGeneration=async()=>{
    if(!generationJob)return;
    try{
      const status=await api<GenerationJob>(`/sessions/${session}/generation-jobs/${generationJob.id}/cancel`,{method:'POST'});
      setGenerationJob(status);setMessageKind('info');setMessage('Cancelación solicitada. El sistema detendrá la generación en un punto seguro.');
    }catch(e){setError(e instanceof Error?e.message:'No se pudo solicitar la cancelación.');}
  };
  const download=async(filename:string)=>{
    try{const response=await fetch(`${API}/sessions/${session}/downloads/${filename}`);if(!response.ok)throw new Error('No se pudo obtener el archivo.');
      const url=URL.createObjectURL(await response.blob());const anchor=document.createElement('a');anchor.href=url;anchor.download=filename;anchor.click();window.setTimeout(()=>URL.revokeObjectURL(url),2500);
    }catch(e){setError(e instanceof Error?e.message:'No se pudo descargar el archivo.');}
  };
  const refreshQuality=()=>perform('Actualizando el análisis',async()=>{
    setQualityError('');
    const updated=await api<GuidedPlan>(`/sessions/${session}/review/guide`);
    setGuide(updated);setQualityNow(updated.quality);setReviewFocus(0);
    setMessageKind('info');
    setMessage('Análisis actualizado. Los originales permanecen intactos y solo se consideran las decisiones aprobadas.');
  });
  const openFinding=(finding:Finding,mode:'origin'|'current'='origin')=>{
    setFindingMode(mode);

    setReviewNote((state?.review_decisions||[]).find(d=>d.table===finding.table&&d.column===finding.column&&d.kind===finding.kind)?.note||'');
    setActiveFinding(finding);setFindingPage(0);setComparison(null);
  };
  const saveReviewDecision=(finding:Finding,remove=false)=>perform('Guardando decisión sobre el hallazgo',async()=>{
    const current=(state?.review_decisions||[]).filter(d=>!(d.table===finding.table&&d.column===finding.column&&d.kind===finding.kind));
    const decisions=remove?current:[...current,{table:finding.table,column:finding.column,kind:finding.kind,decision:'reviewed_preserved',note:reviewNote.trim()}];
    const updated=await api<SessionState>(`/sessions/${session}/review-decisions`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({decisions})});
    setState(updated);clearValidation();setMessage(remove?'Hallazgo devuelto a revisión.':'Decisión registrada: los valores se conservarán sin cambios.');
  });
  const openImpact=(suggestion:Suggestion)=>{setActiveFinding(null);setSelectedSuggestion(suggestion);setImpactPage(0);};
  const openComparison=async(table:string,row:number,compareRow?:number)=>{
    document.getElementById('comparison-fold')?.setAttribute('open','');
    setComparisonLoading(true);setComparison(null);setError('');
    const params=new URLSearchParams({table,row:String(row)});
    if(compareRow!==undefined)params.set('compare_row',String(compareRow));
    try{setComparison(await api<RecordComparison>(`/sessions/${session}/review/record?${params}`))}
    catch(e){setError(e instanceof Error?e.message:String(e))}
    finally{setComparisonLoading(false)}
  };
  const openEdit=(table:string,column:string,row:number)=>perform('Consultando registro',async()=>{
    const cell=await api<{table:string;column:string;row:number;original:string;value:string;automatic_value?:string}>(`/sessions/${session}/cell?table=${encodeURIComponent(table)}&column=${encodeURIComponent(column)}&row=${row}`);
    setEditing(cell);
  });
  const saveEdit=()=>{if(!editing||!state)return;const changes=[...state.edits.filter(e=>!(e.table===editing.table&&e.column===editing.column&&e.row===editing.row)),{table:editing.table,column:editing.column,row:editing.row,value:editing.value}];
    perform('Guardando corrección',async()=>{
      const data=await api<SessionState>(`/sessions/${session}/edits`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({edits:changes})});
      setState(data);clearValidation();setEditing(null);setMessage('Decisión guardada. Solo se contabilizarán cambios reales en la base generada.');
      setPreview(await api<Preview[]>(`/sessions/${session}/preview`));setComparison(null);
    });
  };
  const go=(n:number)=>{if(busy||generationJob)return;if(step===0&&filesChanged&&n>0){setError('Analiza primero la nueva selección o descártala para volver a los resultados anteriores.');return;}if(n>step){if(n===1&&!state)return;if(n===2&&!state)return;if(n>=4&&!generated)return;}setStep(n);setError('');setMessage('')};

  const rangeLabel=(r:ReviewRectangle)=>{
    const letter=(n:number)=>{let s='';while(n>0){n--;s=String.fromCharCode(65+n%26)+s;n=Math.floor(n/26)}return s};
    return `${letter(r.start_col)}${r.header_row}:${letter(r.end_col)}${r.end_row}`;
  };
  const renderRangeOptions=(r:ReviewRectangle,originalHeaders:string[],suggestion:string,features?:RangeFeatures)=>{
    return <div className="range-options">
      {!!features?.formula_count&&<div className="review-feature"><strong>Fórmulas en el rango: {features.formula_count}</strong>
        <p>Solo se importan los resultados guardados en el archivo; La aplicación no calcula fórmulas. Revisa que Excel haya sido actualizado antes de cargarlo.</p>
        {!!features.missing_formula_results?<p role="alert" className="range-warning">{features.missing_formula_results} {plural(features.missing_formula_results,"fórmula","fórmulas")} sin resultado guardado. Debes recalcular y guardar una copia del Excel para importar este rango.</p>:
        <label className="consent"><input type="checkbox" checked={r.approve_formula_values} onChange={e=>editRange(r.id,{approve_formula_values:e.target.checked})}/> Apruebo importar los valores guardados de estas fórmulas, sin ejecutar los cálculos.</label>}</div>}
      {!!features?.merged_count&&<div className="review-feature"><strong>Celdas combinadas: {features.merged_count}</strong>
        <p>Rangos: {features.merged_examples.join(', ')}. En SQLite solo quedará el valor de la celda principal; las demás posiciones se conservarán vacías.</p>
        {!!features.partial_merges.length&&<p role="alert" className="range-warning">El rango corta una celda combinada. Ajusta las coordenadas para incluirla completamente.</p>}
        <label className="consent"><input type="checkbox" checked={r.approve_merged_cells} onChange={e=>editRange(r.id,{approve_merged_cells:e.target.checked})}/> He revisado las celdas combinadas y apruebo conservar sus posiciones vacías.</label></div>}
      <label className="field">Nombre de tabla en SQLite (opcional)
        <input type="text" placeholder={suggestion?`Sugerencia: ${suggestion}`:'Se utilizará el nombre de la hoja'} maxLength={60} value={r.table_name} onChange={e=>editRange(r.id,{table_name:e.target.value,approve_table_name:false})}/>
      </label>
      {suggestion&&!r.table_name&&<button type="button" className="inline-link" onClick={()=>editRange(r.id,{table_name:suggestion,approve_table_name:false})}>Usar «{suggestion}»</button>}
      {!!r.table_name&&<label className="consent"><input type="checkbox" checked={r.approve_table_name} onChange={e=>editRange(r.id,{approve_table_name:e.target.checked})}/> Confirmo el nombre de esta tabla</label>}
      {r.column_names===undefined||r.column_names===null? <button type="button" className="inline-link" disabled={!originalHeaders.length} onClick={()=>editRange(r.id,{column_names:[...originalHeaders],approve_column_renames:false})}>Revisar o renombrar encabezados</button>:
        <div className="rename-panel"><div className="review-sheet-head"><strong>Encabezados de esta tabla</strong><button type="button" className="inline-link" onClick={()=>editRange(r.id,{column_names:null,approve_column_renames:false})}>Cancelar edición</button></div>
        <p className="rename-help">Puedes modificar los nombres propuestos. Comprueba que cada columna tenga un nombre distinto; los encabezados originales se conservarán en la auditoría.</p>
        <div className="rename-grid">{r.column_names.map((h,i)=><label key={i}>Columna {i+1} <small>Origen: {originalHeaders[i]??'(vacío)'}</small><input aria-label={'Nuevo nombre para columna '+(i+1)} value={h} maxLength={120} onChange={e=>editRange(r.id,{column_names:r.column_names!.map((x,j)=>j===i?e.target.value:x),approve_column_renames:false})}/></label>)}</div>
        <label className="consent"><input type="checkbox" checked={r.approve_column_renames} onChange={e=>editRange(r.id,{approve_column_renames:e.target.checked})}/> Apruebo los nombres de columna para la base de datos. El Excel original no se modificará.</label>
        {!r.approve_column_renames&&<p className="review-approval-required"><AlertCircle size={15}/> Debes aprobar estos encabezados antes de importar.</p>}
        </div>}
    </div>
  };
    return <div className="app-shell">
    <div className="app-content">
      <header className="app-top"><div className="context"><span className="context-dot"/> Migración de datos <span className="app-version">v27.2 · migración asistida</span></div><div className="top-actions">{state&&<span className="context-count">{fmt(total)} registros · {state.profiles.length} tablas</span>}<button className="text-button" disabled={!!busy} onClick={newMigration}><RefreshCcw size={15}/> Nueva migración</button></div></header>
      <nav className="steps" aria-label="Etapas de la migración">{STEPS.map((name,index)=><button key={name} className={'step-item '+(index===step?'active':'')+(index<step?' complete':'')} onClick={()=>go(index)} disabled={!!busy||(index>0&&(!state||(step===0&&filesChanged)))||(index>3&&!generated)} aria-current={step===index?'step':undefined}><span className="step-number">{index<step?<Check size={14}/>:index+1}</span><span>{name}</span></button>)}</nav>
      <main>
        <div className="stage-header"><div><div className="eyebrow">ETAPA {step+1} DE 5</div><h1>{['Importa tus archivos','Revisa tus datos','Organiza las tablas','Verifica los resultados','Descarga tu base'][step]}</h1>{(step===0||step===4)&&<p>{step===0?'Carga archivos CSV o Excel para iniciar la migración.':'Descarga tu base SQLite y el informe de resultados.'}</p>}</div>{busy&&<span className="working"><LoaderCircle size={17} className="spin"/>{busy}…</span>}</div>
        {state&&step>=1&&step<=3&&<StageGuidance topic={step===1?'review':step===2?'schema':'validation'}/>}
        {apiVersion!==null&&apiVersion!==APP_VERSION&&<div className="notice error deployment-mismatch" role="alert"><AlertCircle size={20}/><span><strong>La actualización no está completa.</strong> El navegador carga v27.1, pero la API responde v{apiVersion}. No apruebes correcciones hasta completar el despliegue y verificar ambos servicios.</span></div>}
        {apiVersionError&&<div className="notice info deployment-mismatch" role="status"><Info size={18}/><span>No fue posible comprobar la versión de la API: {apiVersionError}. Comprueba tu conexión antes de modificar datos.</span></div>}
        {error&&<div role="alert" className="notice error"><AlertCircle size={22}/><span><strong>Revisa esta operación</strong><br/>{error}</span><button aria-label="Cerrar aviso" onClick={()=>setError('')}><X size={19}/></button></div>}
        {step===3&&generationOutcome==='cancelled'&&!generationJob&&<div role="status" className="notice info"><Info size={20}/><span><strong>Generación cancelada.</strong> No se publicó una nueva base de datos. Puedes volver a generar sin repetir la importación ni perder las decisiones aprobadas.</span><button aria-label="Cerrar aviso de cancelación" onClick={()=>setGenerationOutcome(null)}><X size={17}/></button></div>}
        {step===0&&<div className="layout-upload">
          <section className="surface">
            <div className={'drop-zone '+(drag?'drag':'')+(files.length?' compact':'')} onDragOver={e=>{e.preventDefault();setDrag(true)}} onDragLeave={()=>setDrag(false)} onDrop={e=>{e.preventDefault();setDrag(false);handleFiles(Array.from(e.dataTransfer.files))}}>
              <span className="drop-icon"><UploadCloud size={30}/></span><strong>Selecciona tus archivos</strong><p>Arrástralos aquí o elígelos desde tu equipo.</p><label className="button outline file-select">Elegir archivos<input type="file" accept=".csv,.xlsx" multiple onChange={e=>{handleFiles(Array.from(e.target.files||[]));e.target.value=''}} /></label><small>CSV y XLSX · Hasta {limits.max_upload_mb} MB por archivo · Máximo {limits.max_files} archivos · {limits.max_total_upload_mb} MB en conjunto</small>
            </div>
            {fileIssues.length>0&&<div className="upload-issues" role="alert" aria-live="assertive">
              <div className="upload-issues-heading"><AlertCircle size={21}/><div><strong>{fileIssues.length} {plural(fileIssues.length,"archivo requiere","archivos requieren")} revisión</strong><p>No se importó ninguno. Los demás archivos siguen seleccionados.</p></div></div>
              <ul>{fileIssues.map((problem,i)=><li key={problem.index+'-'+i}><strong>{problem.filename}</strong><span>{problem.message}</span><button type="button" onClick={()=>removeSelected([problem.index])}>Quitar archivo</button></li>)}</ul>
              <div className="upload-issues-footer"><p>Retira los archivos incompatibles o corrígelos en tu equipo antes de volver a analizarlos.</p>{fileIssues.length>1&&<Button variant="outline" onClick={()=>removeSelected(fileIssues.map(item=>item.index))}>Quitar todos los archivos con problemas</Button>}</div>
            </div>}
            {state&&filesChanged&&<button type="button" className="inline-link discard-files" onClick={()=>{setFiles([]);setFileIssues([]);setFilesChanged(false);setError('');setStep(1);}}>Descartar nueva selección y volver a la migración anterior</button>}
            {files.length>0&&<div className="picked"><h3>Archivos seleccionados <span>{files.length}</span></h3>{files.map((f,i)=><div className={'picked-item '+(fileIssues.some(x=>x.index===i)?'picked-error':'')} key={f.name+i}><FileSpreadsheet size={19}/><span title={f.name}>{f.name}</span><small>{bytes(f.size)}</small><button aria-label={'Quitar '+f.name} onClick={()=>removeSelected([i])}><X size={16}/></button></div>)}</div>}
            {csvInspections.length>0&&<div className="csv-summary" role="status" aria-live="polite">
              <div className="csv-summary-head"><CheckCircle2 size={23}/><div><strong>{csvInspections.length===1?'CSV analizado correctamente':'Archivos CSV analizados'}</strong><p>Los archivos tienen una estructura tabular directa. No necesitas configurar rangos ni bloques.</p></div></div>
              {csvInspections.map(file=><div className="csv-summary-file" key={file.index}><FileText size={19}/><span title={file.filename}>{file.filename}</span><strong>{fmt(file.csv_rows||0)} registros · {fmt(file.csv_columns||0)} columnas</strong></div>)}
              <p className="csv-next"><ArrowRight size={17}/> Comprueba el resumen y selecciona <strong>«Importar y continuar»</strong>.</p>
            </div>}
            {excelInspections.length>0&&<div className="review-ranges" role="region" aria-label="Revisión de rangos Excel">
              <div className="section-heading"><div><h2>Revisa las tablas de Excel</h2><p>Comprueba los rangos detectados. Solo necesitas ajustarlos si la estructura lo requiere.</p></div><Pill>{excelInspections.reduce((n,file)=>n+file.sheets.reduce((a,sheet)=>a+sheet.blocks.length,0),0)} rangos detectados</Pill></div>
              {excelInspections.map(file=><div className="review-file" key={file.index}>
                <h3><FileSpreadsheet size={17}/> {file.filename}</h3>
                {file.sheets.map(sheet=><div className="review-sheet" key={sheet.sheet}>
                  <div className="review-sheet-head"><strong>Hoja: {sheet.sheet}</strong>{sheet.hidden&&<Pill variant="warning">Oculta</Pill>}<small>{fmt(sheet.nonempty_count)} celdas con contenido</small></div>
                  {!!sheet.formula_count&&<p className="range-warning"><AlertCircle size={15}/> Hay {sheet.formula_count} {plural(sheet.formula_count,"fórmula","fórmulas")} en la hoja; {sheet.missing_formula_results||0} sin valor guardado. Revisa los rangos antes de importarlos.</p>}
                  {!!sheet.merged_count&&<p className="range-warning"><AlertCircle size={15}/> La hoja contiene {sheet.merged_count} {plural(sheet.merged_count,"rango","rangos")} de celdas combinadas. Requieren revisión si pertenecen a una tabla.</p>}
                  {sheet.blocks.map(block=>{
                    const id=`${file.index}:${block.id}`;
                    const range=rectangles.find(r=>r.id===id);
                    if(!range)return null;
                    return <div className="review-block" key={id}>
                      <label className="review-toggle"><input type="checkbox" checked={range.include} onChange={e=>editRange(id,{include:e.target.checked})}/><span><strong>{block.headers.join(' · ')}</strong><small>Rango propuesto: {block.range} · {fmt(block.rows)} filas</small></span></label>
                      {range.include&&<><details className="range-advanced" open={Boolean(block.warnings.length||block.features?.formula_count||block.features?.merged_count)}><summary>Revisar o cambiar el rango y sus opciones <ChevronDown size={16}/></summary><div className="range-fields">
                        {([['header_row','Fila encabezado'],['end_row','Última fila'],['start_col','Columna inicial'],['end_col','Columna final']] as const).map(([field,label])=><label key={field}>{label}<input type="number" min="1" max={field==='header_row'||field==='end_row'?Math.max(1,sheet.physical_rows):Math.max(1,sheet.physical_columns)} value={range[field]} onChange={e=>editRange(id,{[field]:Number(e.target.value)} as Partial<ReviewRectangle>)}/></label>)}
                      </div>{renderRangeOptions(range,reviewPreview?.files.find(x=>x.index===file.index)?.sheets.find(x=>x.sheet===sheet.sheet)?.selected_headers?.find(x=>x.range===rangeLabel(range))?.original_headers||block.headers,reviewPreview?.files.find(x=>x.index===file.index)?.sheets.find(x=>x.sheet===sheet.sheet)?.selected_headers?.find(x=>x.range===rangeLabel(range))?.suggested_table_name||block.suggested_table_name||'',reviewPreview?.files.find(x=>x.index===file.index)?.sheets.find(x=>x.sheet===sheet.sheet)?.selected_headers?.find(x=>x.range===rangeLabel(range))?.features||block.features)}<label className="consent summary-option"><input type="checkbox" checked={range.allow_summary_rows} onChange={e=>editRange(id,{allow_summary_rows:e.target.checked})}/><span>Incluir filas que parezcan totales o notas como registros (requiere revisión).</span></label><p className="range-example">Muestra: {block.sample.map(row=>row.join(' | ')).join(' / ').slice(0,200)}</p></details></>}
                      {block.warnings.map((w,i)=><p key={i} className="range-warning"><AlertCircle size={14}/>{w}</p>)}
                    </div>;
                  })}
                  {rectangles.filter(r=>r.file_index===file.index&&r.sheet===sheet.sheet&&r.id.startsWith('manual-')).map(r=><div className="review-block" key={r.id}>
                    <div className="review-sheet-head"><strong>Rango manual</strong><button className="inline-link" onClick={()=>{setRectangles(current=>current.filter(x=>x.id!==r.id));setReviewPreview(null);setAckExclusions(false)}}>Quitar rango</button></div>
                    <div className="range-fields">{([['header_row','Fila encabezado'],['end_row','Última fila'],['start_col','Columna inicial'],['end_col','Columna final']] as const).map(([field,label])=><label key={field}>{label}<input type="number" min="1" max={field==='header_row'||field==='end_row'?Math.max(1,sheet.physical_rows):Math.max(1,sheet.physical_columns)} value={r[field]} onChange={e=>editRange(r.id,{[field]:Number(e.target.value)} as Partial<ReviewRectangle>)}/></label>)}</div>{renderRangeOptions(r,reviewPreview?.files.find(x=>x.index===file.index)?.sheets.find(x=>x.sheet===sheet.sheet)?.selected_headers?.find(x=>x.range===rangeLabel(r))?.original_headers||r.original_headers||sheet.header_diagnostics?.find(d=>d.row===r.header_row)?.original_headers||[],reviewPreview?.files.find(x=>x.index===file.index)?.sheets.find(x=>x.sheet===sheet.sheet)?.selected_headers?.find(x=>x.range===rangeLabel(r))?.suggested_table_name||'',reviewPreview?.files.find(x=>x.index===file.index)?.sheets.find(x=>x.sheet===sheet.sheet)?.selected_headers?.find(x=>x.range===rangeLabel(r))?.features)}<label className="consent summary-option"><input type="checkbox" checked={r.allow_summary_rows} onChange={e=>editRange(r.id,{allow_summary_rows:e.target.checked})}/><span>Incluir filas que parezcan totales o notas, tras revisarlas.</span></label>
                  </div>)}
                  {sheet.header_diagnostics?.map((d,i)=><div className="header-diagnostic" role="alert" key={i}>
                    <div className="header-diagnostic-copy"><AlertCircle size={20}/><div><strong>Encabezados duplicados o incompatibles</strong><p>{d.message} No se importarán ni modificarán automáticamente. Puedes elegir nuevos nombres sin editar el Excel.</p></div></div>
                    <Button variant="outline" disabled={!!busy} onClick={()=>addRange(file,sheet,d)}><FileSpreadsheet size={16}/> Revisar y corregir encabezados</Button>
                  </div>)}
                  {(()=>{const current=reviewPreview?.files.find(f=>f.index===file.index)?.sheets.find(s=>s.sheet===sheet.sheet);if(!current)return <p className="range-warning">Los rangos cambiaron. Actualiza la revisión para comprobar las exclusiones.</p>;return current.unassigned_count>0?<div className="unassigned-preview"><div className="unassigned"><AlertCircle size={17}/><p><strong>{fmt(current.unassigned_count)} {plural(current.unassigned_count,"celda","celdas")} con contenido fuera de los rangos.</strong> Revisa sus valores antes de autorizar su exclusión.</p></div><div className="table-scroll"><table><thead><tr><th>Celda</th><th>Contenido original (vista abreviada)</th></tr></thead><tbody>{current.unassigned_preview.map((c,i)=><tr key={i}><td>{c.cell}</td><td>{c.value}{c.truncated?'…':''}</td></tr>)}</tbody></table></div>{current.preview_truncated&&<div className="review-pagination"><Button variant="outline" disabled={!current.preview_offset||!!busy} onClick={()=>recalcPreview(file.index,sheet.sheet,Math.max(0,(current.preview_offset||0)-30))}>Anterior</Button><span>Mostrando {Math.min(current.unassigned_count,(current.preview_offset||0)+1)}–{Math.min(current.unassigned_count,(current.preview_offset||0)+current.unassigned_preview.length)} de {fmt(current.unassigned_count)}</span><Button variant="outline" disabled={!current.preview_has_next||!!busy} onClick={()=>recalcPreview(file.index,sheet.sheet,(current.preview_offset||0)+30)}>Siguientes 30</Button></div>}</div>:<p className="muted">No hay celdas con contenido fuera de los rangos seleccionados.</p>})()}
                  <button type="button" className="inline-link" onClick={()=>addRange(file,sheet)}>+ Añadir rango manual en esta hoja</button>
                </div>)}
              </div>)}
              <div className="review-refresh"><Button variant="outline" onClick={()=>recalcPreview()} disabled={!!busy}><Search size={16}/> Actualizar revisión</Button><small>Vuelve a revisar después de modificar un rango. Los valores se muestran solo en tu sesión.</small></div>
              {reviewPreview&&reviewPreview.total_unassigned>0&&<label className="consent review-exclusions"><input type="checkbox" checked={ackExclusions} onChange={e=>setAckExclusions(e.target.checked)}/><span>Confirmo que el contenido fuera de los rangos aprobados no debe importarse. Su ubicación quedará registrada en el reporte. Puedo ajustar los rangos antes de continuar.</span></label>}
              <p className="muted">No se alterará el Excel original. Las exclusiones se contabilizan por separado de los registros importados.</p>
            </div>}
          </section>
          <aside className="surface side-note"><div className="side-note-title"><span className="side-icon"><ShieldCheck size={22}/></span><div><h2>Privacidad y continuación</h2><p>Los archivos originales no se modifican ni se envían a bases de datos externas.</p></div></div>
            <details className="privacy-details"><summary>Cómo se utilizan tus archivos <ChevronDown size={17}/></summary><p>Se procesan temporalmente para crear una base SQLite descargable. No se corrigen valores sin tu aprobación. La sesión caduca a las {limits.retention_hours} horas y también puedes eliminarla al iniciar una nueva migración.</p><p>No cargues información sensible en servidores públicos que no estén protegidos.</p></details>
            <label className="consent"><input type="checkbox" checked={consent} onChange={e=>setConsent(e.target.checked)}/><span>Autorizo el procesamiento temporal de los archivos seleccionados.</span></label>
            <Button onClick={inspection?confirmImport:upload} disabled={!!busy||!files.length||!consent}><UploadCloud size={19}/> {inspection?(excelInspections.length?'Confirmar e importar tablas':'Importar y continuar'):'Analizar archivos'} <ArrowRight size={19}/></Button>
            {!files.length&&<p className="action-help">Selecciona un archivo para comenzar.</p>}{files.length&&!consent&&<p className="action-help">Marca la autorización para habilitar el siguiente paso.</p>}
          </aside>
        </div>}
        {step===1&&state&&<div className="stack">
          <div className="stats-bar"><div><strong>{fmt(total)}</strong><small>Registros importados</small></div><div><strong>{state.profiles.length}</strong><small>Tablas</small></div><div><strong>{fmt(state.profiles.reduce((n,p)=>n+p.exact_duplicates,0))}</strong><small>Duplicados exactos</small></div><div><strong>{qualityNow?fmt(qualityNow.summary.pending_warnings):qualityLoading?'…':fmt(reviewFindings)}</strong><small>{qualityNow?'Decisiones pendientes':qualityLoading?'Actualizando':'Advertencias del origen'}</small></div></div>
          {state.suggestions_engine_version!==SUGGESTIONS_ENGINE_VERSION&&<section className="surface review-update-banner" role="status">
            <div><strong>{legacyRefreshBusy?'Actualizando propuestas de tu migración…':'La migración requiere actualizar sus propuestas'}</strong>
              <p>La actualización conserva los datos y las decisiones anteriores. Las fechas como «01-Jan-1995» podrán presentar una corrección comprobable.</p>
              {legacyRefreshError&&<p className="upgrade-error" role="alert">No se pudieron actualizar las propuestas: {legacyRefreshError}</p>}
            </div>
            <Button disabled={!!busy||legacyRefreshBusy} onClick={()=>setLegacyRetry(n=>n+1)}><RefreshCcw size={17}/>{legacyRefreshBusy?'Actualizando':'Reintentar actualización'}</Button>
          </section>}
          <section className="surface guided-home" aria-label="Asistente de revisión">
            <div className="guided-heading">
              <div><span className="eyebrow">ASISTENTE DE CORRECCIÓN</span><h2>Revisión de calidad</h2><p>Mostramos primero los cambios que requieren tu aprobación. Puedes ver su impacto antes de aplicarlos y consultar los detalles cuando los necesites.</p></div>
              <span className="guided-auto-status"><CheckCircle2 size={16}/> Revisión actualizada</span>
            </div>
            <div className="guided-stats" aria-live="polite">
              <div><strong>{qualityLoading?'…':fmt(guide?.summary.pending_warnings??reviewFindings)}</strong><span>Pendientes</span></div>
              <div><strong>{qualityLoading?'…':fmt(guide?.summary.corrected_groups??0)}</strong><span>Corregidos</span></div>
              <div><strong>{qualityLoading?'…':fmt(guide?.summary.preserved_groups??0)}</strong><span>Sin modificar</span></div>
            </div>
            {qualityError&&<div className="notice error" role="alert"><AlertCircle size={18}/>{qualityError}</div>}
            {qualityLoading&&<p className="muted" role="status"><LoaderCircle size={16} className="spin"/> Comprobando las decisiones con los valores reales…</p>}
            {!qualityLoading&&guide&&focusedGuide&&<div className="guided-task" key={focusedGuide.id}>
              <div className="guided-task-top"><span className="guided-step-count">Decisión {Math.min(reviewFocus+1,guidedPending.length)} de {guidedPending.length}</span><Pill variant="warning">Pendiente</Pill></div>
              <h3>{reviewLabel(focusedGuide.finding)}</h3>
              <p className="guided-location"><Database size={16}/> {focusedGuide.finding.table}{focusedGuide.finding.column?' · '+focusedGuide.finding.column:''} · {fmt(focusedGuide.current_count)} {plural(focusedGuide.current_count,'caso','casos')}</p>
              <p>{focusedGuide.finding.message}</p>
              {focusedGuide.actions.length>0&&<div className="guided-practical"><strong>Corrección verificable disponible</strong><p><code>{focusedGuide.actions[0].example_original}</code> → <code>{focusedGuide.actions[0].example_proposed}</code>{focusedGuide.actions[0].affected_rows?` · ${fmt(focusedGuide.actions[0].affected_rows)} valores compatibles`:''}</p><small>Los valores solo se modificarán en la salida si apruebas la regla.</small></div>}
              {focusedGuide.actions.length===0&&<p className="guided-no-action">No hay una conversión comprobable para este hallazgo. Puedes examinar las filas y corregirlas individualmente o conservarlas sin cambios.</p>}
              {focusedGuide.model_hint&&<p className="guided-ml-hint"><CheckCircle2 size={16}/> El análisis de columnas detectó «{focusedGuide.model_hint.label||focusedGuide.model_hint.category}» en el encabezado. Esta pista solo prioriza la revisión; la corrección se determina y verifica por reglas independientes.</p>}
              {focusedGuide.approved_rules.length>0&&<p className="guided-partial"><Info size={16}/> Se autorizaron cambios en esta columna, pero todavía quedan casos por revisar.</p>}
              <div className="guided-task-actions">
                {focusedGuide.actions.length>0?<Button disabled={!!busy} onClick={()=>{const id=focusedGuide.actions[0].id;const suggestion=state.suggestions.find(s=>s.id===id);if(suggestion)openImpact(suggestion)}}><Eye size={16}/> Comparar antes y después</Button>:<Button disabled={!!busy} onClick={()=>openFinding(focusedGuide.finding,'current')}><Eye size={16}/> Ver registros para decidir</Button>}
                <Button variant="outline" disabled={!!busy} onClick={()=>openFinding(focusedGuide.finding,'current')}>Ver registros</Button>
                {focusedGuide.actions.length>1&&<details className="guided-alternatives"><summary>Otras {focusedGuide.actions.length-1} opciones de corrección</summary>{focusedGuide.actions.slice(1).map(action=><button key={action.id} className="inline-link" onClick={()=>{const suggestion=state.suggestions.find(s=>s.id===action.id);if(suggestion)openImpact(suggestion)}}>{action.example_original} → {action.example_proposed}</button>)}</details>}
              </div>
              <div className="guided-nav"><button type="button" disabled={reviewFocus===0} onClick={()=>setReviewFocus(x=>Math.max(0,x-1))}><ArrowLeft size={16}/> Anterior decisión</button><span>{fmt(guidedPending.length)} grupos pendientes en total</span><button type="button" disabled={reviewFocus>=guidedPending.length-1} onClick={()=>setReviewFocus(x=>Math.min(guidedPending.length-1,x+1))}>Siguiente decisión <ArrowRight size={16}/></button></div>
            </div>}
          {selectedSuggestion&&<div className="impact-review" id="suggestion-impact"><div className="section-heading"><div><div className="detail-kicker">VISTA PREVIA · SIN CAMBIOS</div><h3>{selectedSuggestion.table} · {selectedSuggestion.column}</h3><p>{selectedSuggestion.reason}</p></div><button className="button outline" onClick={()=>setSelectedSuggestion(null)}><X size={16}/> Cerrar</button></div>{impactLoading&&<p role="status">Calculando el efecto sobre todos los registros…</p>}{impactError&&<div className="notice error" role="alert"><AlertCircle size={18}/>{impactError}</div>}{impactData&&<><div className="review-detail-count"><strong>{fmt(impactData.affected_rows)} valores cambiarían</strong><span>De {fmt(impactData.total_rows)} filas examinadas</span></div>{impactData.affected_rows>0?<><div className="table-scroll"><table><thead><tr><th>Fila</th><th>Valor actual</th><th>Valor propuesto</th></tr></thead><tbody>{impactData.records.map(r=><tr key={r.row}><td className="row-index">{r.row}</td><td><code>{shownValue(r.before)}</code></td><td className="review-highlight"><code className={r.after===null?'sql-null':''}>{shownValue(r.after)}</code></td></tr>)}</tbody></table></div><div className="review-pages"><span>Ejemplos {fmt(impactPage*12+1)}–{fmt(impactPage*12+impactData.records.length)} de {fmt(impactData.affected_rows)}</span><div><Button variant="outline" disabled={impactPage===0||impactLoading} onClick={()=>setImpactPage(n=>Math.max(0,n-1))}><ArrowLeft size={16}/> Anteriores</Button><Button variant="outline" disabled={!impactData.has_next||impactLoading} onClick={()=>setImpactPage(n=>n+1)}>Siguientes <ArrowRight size={16}/></Button></div></div></>:<p>No se detectaron cambios adicionales con las decisiones actuales.</p>}{selectedSuggestion.action==='null_marker'&&<div className="null-clarification"><ShieldCheck size={19}/><div><strong>Esta conversión no crea información.</strong><p>El texto «{selectedSuggestion.marker}» se guardaría como un valor SQL NULL real, no como la palabra «NULL». Los archivos originales permanecen intactos.{selectedSuggestion.suggested_type && selectedSuggestion.suggested_type!=='TEXT'?` Después, si procede, podrás elegir el tipo ${selectedSuggestion.suggested_type} en Organizar tablas.`:''}</p></div></div>}
                <p className="review-help"><Info size={18}/>{impactData.note}</p><div className="review-decision"><Button variant="outline" onClick={()=>setSelectedSuggestion(null)}>Volver sin modificar</Button><Button disabled={!!busy||!impactData.affected_rows&&!impactData.already_approved} onClick={()=>{const approved=state.approved.includes(selectedSuggestion.id)?state.approved.filter(id=>id!==selectedSuggestion.id):[...state.approved,selectedSuggestion.id];void updateApprovals(approved);setSelectedSuggestion(null)}}>{impactData.already_approved?'Revertir autorización':'Autorizar estos cambios'} <Check size={17}/></Button></div></>}</div>}
            {!qualityLoading&&guide&&guidedPending.length===0&&<div className="guided-clear"><CheckCircle2 size={24}/><div><strong>No quedan cambios pendientes de aprobación.</strong><p>{guide.summary.preserved_groups?`${guide.summary.preserved_groups} grupos se conservaron sin modificar y seguirán documentados. `:''}Puedes continuar. La validación final revisará todas las restricciones.</p></div></div>}
            {guide&&guide.optional.length>0&&<section className="guided-optional" aria-label="Mejoras opcionales" >
              {guide.optional.some(x=>x.model_assisted)&&<div className="guided-optional-ml"><Info size={18}/><div><strong>Hay mejoras opcionales para tus datos</strong><p>Estas propuestas se comprobaron con los valores disponibles. Revisa el resultado antes de aprobarlas.</p></div></div>}
              {guide.optional.filter(x=>x.model_assisted).slice(0,3).map(item=><div className="guided-optional-item" key={item.id}><div><strong>{item.table} · {item.column}</strong><p>{item.reason}</p>{item.affected_rows!==undefined&&<small>{fmt(item.affected_rows)} coincidencias detectadas</small>}</div><Button variant="outline" disabled={!!busy} onClick={()=>{const suggestion=state.suggestions.find(s=>s.id===item.id);if(suggestion)openImpact(suggestion)}}>Comparar propuesta</Button></div>)}
              <details className="guided-history"><summary>Ver otras {fmt(guide.optional.length)} sugerencias <ChevronDown size={16}/></summary><div className="guided-optional-list">{guide.optional.filter(x=>!x.model_assisted).map(item=><div key={item.id} className="guided-optional-item"><div><strong>{item.table} · {item.column}</strong><small>{item.reason}</small></div><Button variant="outline" disabled={!!busy} onClick={()=>{const suggestion=state.suggestions.find(s=>s.id===item.id);if(suggestion)openImpact(suggestion)}}>Revisar impacto</Button></div>)}</div></details>
            </section>}
            {guide&&<details className="guided-history"><summary>Ver el estado de todas las decisiones ({guide.items.length}) <ChevronDown size={16}/></summary><div className="guided-history-list">{guide.items.map(item=><div key={item.id}><span><strong>{reviewLabel(item.finding)}</strong><small>{item.finding.table}{item.finding.column?' · '+item.finding.column:''} · {fmt(item.current_count)} casos actuales</small></span><Pill variant={item.status==='corregido'?'positive':item.status==='pendiente'?'warning':'neutral'}>{item.status==='corregido'?'Corregido':item.status==='pendiente'?'Pendiente':'Conservado sin corregir'}</Pill>{item.current_count>0&&<button type="button" className="inline-link" onClick={()=>openFinding(item.finding,'current')}>Examinar</button>}</div>)}</div></details>}
            {guide&&<p className="guided-footnote"><ShieldCheck size={16}/> Las revisiones quedan registradas; los archivos originales no se modifican.</p>}
          </section>
          <details className="v27-advanced" id="review-advanced">
            <summary><span><SlidersHorizontal size={18}/> Herramientas avanzadas y registros</span><ChevronDown size={18}/></summary>
            <p className="v27-advanced-intro">Muestras, historial, análisis estadístico y correcciones adicionales. No necesitas abrirlas para continuar si la revisión principal está completa.</p>
            <div className="v27-advanced-body">
          {dateSuggestions.length>0&&<details className="section-fold optional-analysis"><summary><span><SlidersHorizontal size={17}/> Otras opciones para fechas</span><span>{fmt(dateSuggestions.length)} reglas · opcional <ChevronDown size={17}/></span></summary><div className="section-fold-body">
          {dateSuggestions.length>0&&<section className="surface date-actions" aria-label="Correcciones de fecha disponibles">
            <div className="section-heading"><div><h2><CheckCircle2 size={21}/> Fechas: correcciones que sí puedes autorizar</h2><p>El sistema reconoce patrones de fecha verificables, pero no cambia ningún valor sin mostrarte antes el resultado.</p></div><Pill variant={outstandingDates.length?'warning':'positive'}>{outstandingDates.length?`${outstandingDates.length} por decidir`:'Decisiones autorizadas'}</Pill></div>
            <div className="date-action-list">{dateSuggestions.map(s=><div className="date-action" key={s.id}><div><div className="date-action-title"><strong>{s.table} · {s.column}</strong><Pill variant={state.approved.includes(s.id)?'positive':'warning'}>{state.approved.includes(s.id)?'Autorizada':'Sin autorizar'}</Pill>{mlDateLabels.has(`${s.table}:${s.column}`)&&<span className="ml-mini">ML reconoció la columna como fecha</span>}</div><p>{s.action==='date_month_name'?'Conversión de día-mes en letras a ISO sin inventar valores.':s.reason}</p><div className="before-after"><code>{s.example_original}</code><ArrowRight size={16}/><code>{s.example_proposed}</code></div>{s.affected_rows&&<small>{fmt(s.affected_rows)} valores compatibles en el archivo original</small>}</div><Button variant={state.approved.includes(s.id)?'outline':'default'} disabled={!!busy} onClick={()=>openImpact(s)}>{state.approved.includes(s.id)?'Ver / revertir':'Ver cambios y decidir'}</Button></div>)}</div>
          </section>}
          </div></details>}
          <details className="section-fold optional-analysis"><summary><span><ClipboardList size={17}/> Avisos y opciones adicionales</span><span>Consulta opcional <ChevronDown size={17}/></span></summary><div className="section-fold-body">
          {(!qualityNow||qualityNow.summary.pending_warnings>0||pendingOtherSuggestions.filter(s=>!dateSuggestions.some(d=>d.id===s.id)).length>0)&&<section className="surface attention-section" aria-label="Acciones por revisar"><div className="section-heading"><div><h2>Qué conviene revisar</h2><p>Primero las decisiones pendientes. Las que ya aprobaste se muestran resumidas y siguen disponibles en el historial.</p></div></div>
            <div className="attention-list">
              {pendingMissingSuggestions.length>0&&<div className="attention-item"><span className="attention-indicator"><AlertCircle size={18}/></span><div><strong>{fmt(pendingMissingSuggestions.length)} columnas con valores posiblemente ausentes</strong><p>{fmt(pendingMissingSuggestions.reduce((n,s)=>n+(s.affected_rows||0),0))} apariciones requieren confirmar su significado antes de convertirlas en NULL.</p></div><button type="button" className="inline-link" onClick={()=>{setBulkMissingOpen(true);document.getElementById('missing-review')?.setAttribute('open','');document.getElementById('missing-review')?.scrollIntoView({behavior:'smooth',block:'start'})}}>Revisar columnas</button></div>}
              {pendingOtherSuggestions.filter(s=>!dateSuggestions.some(d=>d.id===s.id)).length>0&&<div className="attention-item"><span className="attention-indicator"><Info size={18}/></span><div><strong>{fmt(pendingOtherSuggestions.filter(s=>!dateSuggestions.some(d=>d.id===s.id)).length)} otras correcciones opcionales</strong><p>Comprueba la vista previa y autoriza solo las transformaciones que correspondan a tus datos.</p></div><button className="inline-link" type="button" onClick={()=>{document.getElementById('suggestions-fold')?.setAttribute('open','');document.getElementById('suggestions-fold')?.scrollIntoView({behavior:'smooth',block:'start'})}}>Revisar sugerencias</button></div>}
              {(!qualityNow?originalUnresolved:qualityNow.findings.filter(f=>f.current_severity==='warning'&&f.current_count>0&&!f.reviewed_preserved)).slice(0,4).map((f,i)=><div className="attention-item" key={`${f.table}-${f.column}-${f.kind}-${i}`}><span className="attention-indicator"><AlertCircle size={18}/></span><div><strong>{reviewLabel(f)}</strong><p>{f.table}{f.column?' · '+f.column:''} · {fmt(qualityNow?(f as ProgressFinding).current_count:f.count)} casos. Conviene confirmar su significado.</p></div><Button variant="outline" disabled={!!busy} onClick={()=>openFinding(f,qualityNow?'current':'origin')}>Revisar</Button></div>)}
              {pendingMissingSuggestions.length===0&&pendingOtherSuggestions.length===0&&(!qualityNow?originalUnresolved.length===0:qualityNow.summary.pending_warnings===0)&&<div className="attention-clear"><CheckCircle2 size={21}/><span>No hay más acciones propuestas en esta vista. Las observaciones siguen disponibles y la validación final comprobará la estructura.</span></div>}
              {((!qualityNow?originalUnresolved.length:qualityNow.findings.filter(f=>f.current_severity==='warning'&&f.current_count>0&&!f.reviewed_preserved).length)>4)&&<p className="attention-footnote">Se muestran los cuatro primeros grupos. El historial y la comparación actual permiten consultar todos los hallazgos.</p>}
            </div>
          </section>}
          </div></details>
          <details className="section-fold quality-progress" aria-label="Evolución de la calidad de datos">
            <summary><span><ClipboardList size={18}/> Historial de la revisión</span><span>Detalle técnico de antes y después <ChevronDown size={17}/></span></summary>
            <section className="surface">
            <div className="section-heading"><div><h2>¿Qué cambió después de tus decisiones?</h2><p>Comprueba qué advertencias siguen vigentes después de tus decisiones. El análisis no modifica archivos ni autoriza correcciones.</p></div>
              <Button variant="outline" disabled={!!busy} onClick={refreshQuality}><RefreshCcw size={17}/> {qualityNow?'Volver a analizar':'Actualizar análisis'}</Button></div>
            {qualityError&&<div className="notice error" role="alert"><AlertCircle size={18}/>{qualityError}</div>}
            {!qualityNow?<div className="quality-empty"><Info size={20}/><span>Los avisos de origen permanecen visibles. Después de aprobar o revertir correcciones, pulsa <strong>Actualizar análisis</strong> para conocer cuáles siguen presentes.</span></div>:
              <><div className="quality-summary-grid">
                <div><strong>{fmt(qualityNow.summary.resolved_groups)}</strong><span>Grupos resueltos</span></div>
                <div><strong>{fmt(qualityNow.summary.pending_warnings)}</strong><span>Advertencias pendientes</span></div>
                <div><strong>{fmt(currentInfoCount||0)}</strong><span>Observaciones informativas</span></div>
                <div><strong>{fmt(qualityNow.summary.reviewed_warnings)}</strong><span>Revisados y conservados</span></div>
              </div>
              {(qualityNow.summary.new_groups>0||qualityNow.summary.increased_groups>0)&&<div className={'quality-new-notice '+(newCurrentWarnings?'quality-warning':'quality-information')} role="note">{newCurrentWarnings?<AlertCircle size={19}/>:<Info size={19}/>}<span>{newCurrentWarnings>0?`${fmt(newCurrentWarnings)} advertencias nuevas requieren comprobación. `:''}{newCurrentInfo>0?`${fmt(newCurrentInfo)} observaciones informativas nuevas reflejan los datos actuales; no equivalen a errores. `:''}{qualityNow.summary.increased_groups>0?`${fmt(qualityNow.summary.increased_groups)} grupos aumentaron en casos.`:''}</span></div>}
              <details className="disclosure quality-details"><summary>Consultar el estado de todos los hallazgos <ChevronDown size={16}/></summary>
                <div className="quality-progress-list">{qualityNow.findings.map(f=><div className="quality-progress-item" key={`${f.table}:${f.column}:${f.kind}`}><div><strong>{reviewLabel(f)}</strong><small>{f.table}{f.column?' · '+f.column:''}</small><span className="quality-change">Origen: {fmt(f.original_count)} · Actual: {fmt(f.current_count)} · {f.status==='resuelto'?'Resuelto':f.status==='disminuido'?'Disminuyó':f.status==='aumentado'?'Aumentó':f.status==='nuevo'?'Nuevo':'Sin cambios'}{f.reviewed_preserved?' · Revisado sin modificar':''}</span></div>{f.current_count>0&&f.rows.length>0&&<Button variant="outline" disabled={!!busy} onClick={()=>openFinding(f,'current')}><Eye size={16}/> Revisar filas actuales</Button>}</div>)}</div>
              </details>
              <p className="quality-disclaimer">{qualityNow.note}</p></>}
            </section>
          </details>
          {pendingMissingSuggestions.length>0&&<details className="section-fold optional-analysis" id="missing-review"><summary><span><ShieldCheck size={17}/> Campos con posibles datos ausentes</span><span>{fmt(pendingMissingSuggestions.length)} reglas por decidir <ChevronDown size={17}/></span></summary><div className="section-fold-body"><section className="surface missing-review" aria-label="Revisión de datos no disponibles">
            <div className="section-heading"><div><h2><ShieldCheck size={23}/> {pendingMissingSuggestions.length?'Valores ausentes por revisar':'Valores ausentes: decisiones aprobadas'}</h2><p>{pendingMissingSuggestions.length?'Encontramos marcadores especiales que podrían indicar ausencia de datos. Confirma su significado antes de autorizar la conversión.':'Estas conversiones fueron autorizadas por ti. Los originales se conservan y cada decisión puede consultarse o revertirse.'}</p></div><Pill variant={pendingMissingSuggestions.length?'warning':'positive'}>{pendingMissingSuggestions.length?`${pendingMissingSuggestions.length} ${plural(pendingMissingSuggestions.length,'columna pendiente','columnas pendientes')}`:`${approvedMissingSuggestions.length} reglas aprobadas`}</Pill></div>
            <div className="missing-stats"><div><strong>{fmt(pendingMissingSuggestions.reduce((n,x)=>n+(x.affected_rows||0),0))}</strong><span>Valores por revisar</span></div><div><strong>{fmt(approvedMissingCount)}</strong><span>Valores con decisión aprobada</span></div></div>
            <div className="missing-actions">{pendingMissingSuggestions.length>0&&<Button variant="outline" onClick={()=>{setBulkMissingOpen(v=>!v);setSelectedMissing([])}}><SlidersHorizontal size={17}/>{bulkMissingOpen?'Cerrar selección por columnas':'Revisar columnas pendientes'}</Button>}<small>{pendingMissingSuggestions.length?'Las conversiones son opcionales y requieren autorización.':'Las conversiones aprobadas se mantienen. Puedes consultar cada regla o revertirla.'}</small></div>
            {approvedMissingSuggestions.length>0&&<details className="approved-missing"><summary>{fmt(approvedMissingSuggestions.length)} reglas aprobadas · Ver decisiones y revertir si es necesario <ChevronDown size={17}/></summary><div className="approved-missing-list">{approvedMissingSuggestions.map(s=><div key={s.id} className="approved-missing-entry"><span><strong>{s.table} · {s.column}</strong><small>{fmt(s.affected_rows||0)} valores · <code>{s.marker}</code> a SQL NULL</small></span><Button variant="outline" disabled={!!busy} onClick={()=>openImpact(s)}>Ver o revertir</Button></div>)}</div></details>}
            {bulkMissingOpen&&<div className="missing-bulk"><h3>Selecciona dónde utilizar NULL</h3><p>Confirma que el marcador significa «dato no disponible» en cada columna seleccionada. Las columnas no marcadas conservarán el texto original.</p>
              <div className="missing-selection-actions"><button type="button" className="inline-link" disabled={!!busy} onClick={()=>setSelectedMissing(missingSuggestions.filter(s=>!state.approved.includes(s.id)).map(s=>s.id))}>Seleccionar todos los pendientes</button><button type="button" className="inline-link" disabled={!!busy} onClick={()=>setSelectedMissing([])}>Quitar selección</button></div>
              <div className="missing-list">{pendingMissingSuggestions.map(s=><label className="missing-item" key={s.id}><input type="checkbox" disabled={!!busy||state.approved.includes(s.id)} checked={state.approved.includes(s.id)||selectedMissing.includes(s.id)} onChange={e=>setSelectedMissing(current=>e.target.checked?[...current,s.id]:current.filter(x=>x!==s.id))}/><span><strong>{s.table} · {s.column}</strong><small><code>{s.marker}</code> → <span className="sql-null">SQL NULL</span> · {fmt(s.affected_rows||0)} valores{state.approved.includes(s.id)?' · Regla ya aprobada':''}</small></span></label>)}</div>
              <div className="missing-bulk-footer"><p><strong>{fmt(selectedMissingCount)} valores</strong> de {selectedMissingSuggestions.length} reglas nuevas pasarían a NULL, previa autorización. No se modifica el origen.</p><Button disabled={!selectedMissingSuggestions.length||!!busy} onClick={()=>setConfirmMissingBulk(true)}><Eye size={17}/> Confirmar selección</Button></div>
            </div>}
          </section></div></details>}
          {missingSuggestions.length>0&&pendingMissingSuggestions.length===0&&<details className="section-fold resolved-missing-fold"><summary><span><CheckCircle2 size={19}/> Valores ausentes: {fmt(approvedMissingSuggestions.length)} reglas aprobadas</span><span>{fmt(approvedMissingCount)} conversiones previstas · Ver decisiones <ChevronDown size={17}/></span></summary><div className="section-fold-body"><p className="resolved-missing-note">Los marcadores seleccionados se tratarán como SQL NULL. Los archivos originales se mantienen intactos; cada aprobación puede consultarse o revertirse.</p><div className="approved-missing-list">{approvedMissingSuggestions.map(s=><div key={s.id} className="approved-missing-entry"><span><strong>{s.table} · {s.column}</strong><small>{fmt(s.affected_rows||0)} valores · <code>{s.marker}</code> a SQL NULL</small></span><Button variant="outline" disabled={!!busy} onClick={()=>openImpact(s)}>Ver o revertir</Button></div>)}</div></div></details>}
          <details className="section-fold preview-fold"><summary><span><Eye size={18}/> Consultar muestra de registros</span><span>8 filas por tabla <ChevronDown size={17}/></span></summary><div className="section-fold-body">
          <section className="surface preview-surface"><div className="section-heading"><div><h2>Muestra de registros</h2><p>Consulta las primeras ocho filas de cada tabla. La investigación de cada hallazgo muestra las filas afectadas, aunque no aparezcan en esta muestra.</p></div><label className="select-label"><span>Tabla</span><select value={currentPreview?.table||''} onChange={e=>setFocusTable(e.target.value)}>{preview.map(p=><option key={p.table} value={p.table}>{p.table}</option>)}</select></label></div>
            {currentPreview&&<><div className="meta-row"><Pill>{fmt(currentPreview.total_rows)} filas</Pill><Pill>{currentPreview.columns.length} columnas</Pill><Pill>Valores actuales</Pill>{currentPreview.source_metadata?.range&&<Pill>{currentPreview.source_metadata.sheet} · {currentPreview.source_metadata.range}</Pill>}</div><div className="table-scroll"><table><thead><tr><th>#</th>{currentPreview.columns.map(c=><th key={c}>{c}</th>)}</tr></thead><tbody>{currentPreview.sample_rows.map((row,i)=><tr key={i}><td className="row-index">{i+1}</td>{currentPreview.columns.map(c=><td key={c}><button className="cell-button" title={'Editar '+c+' de la fila '+(i+1)} disabled={!!busy} onClick={()=>openEdit(currentPreview.table,c,i+1)}>{row[c]===null?<span className="sql-null">NULL (sin dato)</span>:String(row[c]??'')||<span className="blank">Vacío</span>}</button></td>)}</tr>)}</tbody></table></div></>}
          </section>
          </div></details>
          <details className="findings-history"><summary><span><ClipboardList size={19}/><strong>Historial de hallazgos del origen</strong></span><span>{fmt(state.quality_findings.length)} grupos · Consultar detalles <ChevronDown size={17}/></span></summary>
          <section className="surface findings-section"><div className="section-heading"><div><h2>Hallazgos del archivo original</h2><p>Registro de lo detectado al importar. Estos casos pueden estar resueltos; consulta el estado actual antes de tomar decisiones.</p></div><Pill variant={reviewFindings?'warning':'positive'}>{reviewFindings?`${reviewFindings} advertencias al importar · ${reviewedFindings} revisadas`:reviewedFindings?'Historial revisado':'Sin advertencias al importar'}</Pill></div>
            <div className="review-filters"><label className="select-label"><span>Importancia</span><select aria-label="Filtrar hallazgos por importancia" value={findingFilter} onChange={e=>{setFindingFilter(e.target.value as 'all'|'review'|'reviewed'|'info');setActiveFinding(null)}}><option value="all">Todos ({state.quality_findings.length})</option><option value="review">Pendientes de revisión ({reviewFindings})</option><option value="reviewed">Revisados ({reviewedFindings})</option><option value="info">Informativos ({infoFindings})</option></select></label><label className="select-label"><span>Tabla</span><select aria-label="Filtrar hallazgos por tabla" value={findingTableFilter} onChange={e=>{setFindingTableFilter(e.target.value);setActiveFinding(null)}}><option value="all">Todas las tablas</option>{state.profiles.map(p=><option key={p.table} value={p.table}>{p.table}</option>)}</select></label><label className="select-label review-search"><span>Buscar hallazgo</span><input type="search" aria-label="Buscar hallazgo" placeholder="Ej. duplicados, fechas, cantidad" value={findingSearch} onChange={e=>setFindingSearch(e.target.value)}/></label></div>
            {visibleFindings.length? <div className="finding-list">{visibleFindings.map((finding,i)=><article className={'finding '+(finding.severity==='warning'?'finding-review':'finding-information')} key={`${finding.table}:${finding.column}:${finding.kind}:${i}`}><div className="finding-icon">{finding.severity==='warning'?<AlertCircle size={20}/>:<Info size={20}/>}</div><div className="finding-content"><div className="finding-title-row"><h3>{reviewLabel(finding)}</h3><Pill variant={isResolved(finding)||isReviewed(finding)?'positive':finding.severity==='warning'?'warning':'neutral'}>{isResolved(finding)?'Corregido':isReviewed(finding)?'Revisado sin cambios':finding.severity==='warning'?'Pendiente':'Informativo'}</Pill></div><div className="finding-meta"><strong>{fmt(finding.count)} {plural(finding.count,'caso','casos')}</strong><span>{finding.table}{finding.column?' · '+finding.column:''}</span></div><p>{finding.message}</p>{finding.kind==='marcador_ausencia'&&<button type="button" className="button missing-action" disabled={!!busy} onClick={()=>{
                    const matching=missingSuggestions.filter(s=>s.table===finding.table&&s.column===finding.column);
                    if(matching.length===1)openImpact(matching[0]);
                    else {setSelectedMissing(matching.map(s=>s.id));setBulkMissingOpen(true);window.requestAnimationFrame(()=>{document.getElementById('missing-review')?.setAttribute('open','');document.getElementById('missing-review')?.scrollIntoView({behavior:'smooth',block:'center'});});}
                  }}><CheckCircle2 size={17}/> Revisar solución</button>}
                  {finding.kind==='fecha_no_reconocida'&&dateSuggestions.filter(s=>s.table===finding.table&&s.column===finding.column).map(s=><Button key={s.id} variant="outline" disabled={!!busy} onClick={()=>openImpact(s)}><Check size={16}/> {state.approved.includes(s.id)?'Consultar normalización':'Revisar normalización'}</Button>)}
                  <button type="button" className="button outline review-open" disabled={!!busy} onClick={()=>openFinding(finding)}><Eye size={17}/> {isResolved(finding)?'Ver valores originales':finding.rows.length?'Ver registros afectados':'Ver detalle del hallazgo'}</button></div></article>)}</div>:<Empty title={state.quality_findings.length?'No hay hallazgos con estos filtros':'Sin hallazgos según las comprobaciones disponibles'} description={state.quality_findings.length?'Prueba con otra búsqueda o vuelve a mostrar todos.':'Esto no garantiza que los valores sean correctos.'}/>}
          </section>
          </details>
          <details className="section-fold optional-analysis" id="comparison-fold"><summary><span><Search size={18}/> Registros parecidos o inusuales</span><span>Análisis complementario <ChevronDown size={17}/></span></summary><div className="section-fold-body">
          <section className="surface"><div className="section-heading"><div><h2>Comparar registros similares e inusuales</h2><p>Esta exploración usa una muestra de hasta 3,000 filas para señalar diferencias estadísticas, que no necesariamente son errores. No elimina ni modifica registros.</p></div></div>
            <div className="comparisons-grid">{state.profiles.map(profile=><div key={profile.table} className="comparison-card"><h3>{profile.table}</h3><p>{fmt(profile.exact_duplicates)} filas exactamente repetidas · {profile.potential_duplicate_pairs.length} pares parecidos · {profile.anomalies.length} registros estadísticamente distintos (no necesariamente incorrectos)</p>{profile.potential_duplicate_pairs.length>0&&<details className="disclosure compact"><summary>Comparar pares parecidos <ChevronDown size={16}/></summary><div className="compare-links">{profile.potential_duplicate_pairs.map((pair,i)=><button key={i} type="button" className="inline-link" onClick={()=>openComparison(profile.table,pair.row_a,pair.row_b)}>Filas {pair.row_a} y {pair.row_b} · similitud {pair.score}%</button>)}</div></details>}{profile.anomalies.length>0&&<details className="disclosure compact"><summary>Revisar valores inusuales <ChevronDown size={16}/></summary><div className="compare-links">{profile.anomalies.map(row=><button key={row} type="button" className="inline-link" onClick={()=>openComparison(profile.table,row)}>Ver fila {row}</button>)}</div></details>}{!profile.potential_duplicate_pairs.length&&!profile.anomalies.length&&<span className="muted">Sin candidatos adicionales en la muestra.</span>}</div>)}</div>
            {comparisonLoading&&<p role="status">Consultando registros…</p>}
            {comparison&&<div className="comparison-view" id="comparison-view" role="region" aria-label="Comparación de registros"><div className="section-heading"><div><h3>{comparison.comparison?'Comparación de dos registros':'Detalle del registro'}</h3><p>{comparison.table}</p></div><button className="button outline" onClick={()=>setComparison(null)}><X size={16}/> Cerrar</button></div><div className="table-scroll"><table><thead><tr><th>Columna</th><th>Fila {comparison.record.row}</th>{comparison.comparison&&<th>Fila {comparison.comparison.row}</th>}<th>Revisar</th></tr></thead><tbody>{comparison.columns.map(c=><tr key={c}><th>{c}</th><td>{shownValue(comparison.record.current[c])}</td>{comparison.comparison&&<td className={comparison.record.current[c]===comparison.comparison.current[c]?'':'compare-different'}>{shownValue(comparison.comparison.current[c])}</td>}<td><button className="inline-link" disabled={!!busy} onClick={()=>openEdit(comparison.table,c,comparison.record.row)}>Editar fila {comparison.record.row}</button>{comparison.comparison&&<> · <button className="inline-link" disabled={!!busy} onClick={()=>openEdit(comparison.table,c,comparison.comparison!.row)}>Editar fila {comparison.comparison.row}</button></>}</td></tr>)}</tbody></table></div><p className="review-help">Comparar no fusiona, borra ni cambia registros.</p></div>}
          </section>
          </div></details>
          <details className="section-fold optional-analysis" id="suggestions-fold">
            <summary><span><SlidersHorizontal size={18}/> Correcciones opcionales</span><span>{fmt(nonDateCorrections.filter(s=>!state.approved.includes(s.id)).length)} por revisar · {fmt(nonDateCorrections.filter(s=>state.approved.includes(s.id)).length)} aprobadas <ChevronDown size={17}/></span></summary><div className="section-fold-body">
          <section className="surface"><div className="section-heading"><div><h2>Correcciones opcionales</h2><p>Antes de aprobar cada regla, comprueba cuántos valores cambiaría y revisa los ejemplos reales. Las correcciones puntuales tienen prioridad.</p></div><Pill>{state.approved.length} reglas aprobadas · {state.edits.length} valores editados</Pill></div>
            {nonDateCorrections.length>0?<div className="suggestions-grid">{nonDateCorrections.map(s=><div className="suggestion-review" key={s.id}><div className="finding-title-row"><h3>{s.table} · {s.column}</h3><Pill variant={state.approved.includes(s.id)?'positive':'neutral'}>{state.approved.includes(s.id)?'Aprobada':'Sin aprobar'}</Pill></div><p>{s.reason}</p><div className="before-after"><span>Antes: <code>{s.example_original}</code></span><ArrowRight size={16}/><span>Después: <code>{s.example_proposed}</code></span></div><Button variant="outline" onClick={()=>openImpact(s)} disabled={!!busy}><Eye size={17}/> {state.approved.includes(s.id)?'Ver y ajustar aprobación':'Revisar impacto antes de aprobar'}</Button></div>)}</div>:<Empty title="No hay otras correcciones sugeridas" description="Los posibles datos ausentes se pueden resolver desde el panel superior. También puedes editar celdas individualmente."/>}
            {state.edits.length>0&&<div className="saved-edits"><h3>Correcciones puntuales guardadas</h3>{state.edits.map((e,i)=><div className="saved-edit" key={i}><span>{e.table} · {e.column} · fila {e.row}</span><button disabled={!!busy} onClick={()=>perform('Revirtiendo corrección',async()=>{const data=await api<SessionState>(`/sessions/${session}/edits`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({edits:state.edits.filter((_,j)=>j!==i)})});setState(data);clearValidation();setPreview(await api<Preview[]>(`/sessions/${session}/preview`));setMessage('Corrección revertida.');})}>Revertir</button></div>)}</div>}
          </section>
          </div></details>
          </div></details>
          {activeFinding&&<section className="surface review-details" id="record-review" aria-label="Revisión detallada del hallazgo"><div className="section-heading"><div><div className="detail-kicker">REVISIÓN DETALLADA</div><h2>{reviewLabel(activeFinding)}</h2><p>{activeFinding.table}{activeFinding.column?' · '+activeFinding.column:''}</p></div><button className="button outline" type="button" onClick={()=>setActiveFinding(null)}><X size={17}/> Cerrar revisión</button></div>
            <p>{activeFinding.message}</p>{findingLoading&&<p role="status"><LoaderCircle size={17} className="spin"/> Buscando registros afectados…</p>}{findingError&&<div className="notice error" role="alert"><AlertCircle size={18}/>{findingError}</div>}
            {findingData&&<><div className="review-detail-count"><strong>{fmt(findingData.reported_count)} casos comunicados</strong><span>{fmt(findingData.available_rows)} filas identificadas para inspección{findingData.available_rows!==findingData.reported_count?' (un registro puede representar más de un caso)':''}</span></div>{findingData.records.length>0?<><div className="focused-review-toolbar"><span>Campo investigado: <strong>{findingData.column||'Registro completo'}</strong> · {focusedColumns(findingData.columns,findingData.column,fullReviewColumns).length} de {findingData.columns.length} columnas visibles</span>{findingData.columns.length>5&&<Button variant="outline" onClick={()=>setFullReviewColumns(v=>!v)}>{fullReviewColumns?'Mostrar solo lo relevante':'Ver todas las columnas'}</Button>}</div><div className="table-scroll review-data-table"><table><thead><tr><th>Fila</th>{focusedColumns(findingData.columns,findingData.column,fullReviewColumns).map(c=><th key={c} scope="col">{c}{c===findingData.column?' · revisado':''}</th>)}<th>Acción</th></tr></thead><tbody>{findingData.records.map(rec=><tr key={rec.row}><td className="row-index"><strong>{rec.row}</strong>{findingData.columns.some(c=>rec.original[c]!==rec.current[c])&&<small className="row-changed-badge">Con cambios</small>}</td>{focusedColumns(findingData.columns,findingData.column,fullReviewColumns).map(c=><td className={(c===findingData.column?'review-highlight ':'')+(rec.original[c]!==rec.current[c]?'review-changed':'')} key={c}><button type="button" className="cell-button" disabled={!!busy} title={rec.original[c]!==rec.current[c]?`Valor anterior: ${rec.original[c]||'(vacío)'}. Revisar y corregir ${c} de fila ${rec.row}`:`Revisar y corregir ${c} de fila ${rec.row}`} onClick={()=>openEdit(findingData.table,c,rec.row)}>{rec.current[c]===null?<span className="sql-null">NULL (sin dato)</span>:rec.current[c]||<span className="blank">Vacío</span>}</button></td>)}<td><button type="button" className="inline-link" onClick={()=>openComparison(findingData.table,rec.row,rec.compare_row)}>{rec.compare_row?'Comparar':'Ver fila completa'}</button></td></tr>)}</tbody></table></div><div className="review-pages"><span>Filas {fmt(findingPage*20+1)}–{fmt(findingPage*20+findingData.records.length)} de {fmt(findingData.available_rows)}</span><div><Button variant="outline" disabled={findingPage===0||findingLoading} onClick={()=>setFindingPage(n=>Math.max(0,n-1))}><ArrowLeft size={16}/> Anteriores</Button><Button variant="outline" disabled={!findingData.has_next||findingLoading} onClick={()=>setFindingPage(n=>n+1)}>Siguientes <ArrowRight size={16}/></Button></div></div></>:<p className="muted">Este aviso describe una condición general y no señala filas individuales.</p>}<p className="review-help"><ShieldCheck size={17}/> Abrir o editar una fila no autoriza cambios en las demás. Los originales se conservan.</p></>}
            {activeFinding.kind==='fecha_no_reconocida'&&dateSuggestions.filter(s=>s.table===activeFinding.table&&s.column===activeFinding.column).map(s=><div className="date-in-review" key={s.id}><strong>Existe una corrección verificable para este formato.</strong><p>En lugar de limitarte a una nota, puedes comparar las fechas antes y después y autorizar la normalización de los valores compatibles.</p><Button disabled={!!busy} onClick={()=>openImpact(s)}><Eye size={17}/> Comparar y decidir la corrección</Button></div>)}
            {activeFinding.severity==='warning'&&!isResolved(activeFinding)&&<div className="reviewed-decision-panel"><div><strong>{isReviewed(activeFinding)?'Se conservan los valores sin corregir':'Alternativa: conservar los datos originales'}</strong><p>Esta opción no corrige datos ni descarta la advertencia del reporte. Solo documenta que revisaste el hallazgo y decidiste conservar los valores originales.</p></div><label className="field">Nota de revisión (opcional)<textarea value={reviewNote} maxLength={500} rows={2} placeholder="Por ejemplo: son devoluciones válidas según el archivo de origen" onChange={e=>setReviewNote(e.target.value)}/></label><div className="reviewed-decision-actions"><Button disabled={!!busy} onClick={()=>saveReviewDecision(activeFinding)}><ShieldCheck size={17}/>{isReviewed(activeFinding)?'Actualizar decisión y nota':'Conservar tal cual (no corregir)'}</Button>{isReviewed(activeFinding)&&<Button variant="outline" disabled={!!busy} onClick={()=>saveReviewDecision(activeFinding,true)}>Volver a dejar pendiente</Button>}</div></div>}
          </section>}
        </div>}
        {step===2&&schema&&state&&<div className="stack schema-step schema-v271">
          <section className="surface schema-simple-overview">
            <div className="section-heading"><div><h2>Tu estructura actual</h2><p>La base está preparada. Los cambios que aparecen a continuación son opcionales y requieren tu confirmación.</p></div></div>
            <div className="schema-simple-stats"><span><strong>{schema.tables.length}</strong> tablas</span><span><strong>{fmt(schema.foreign_keys.length)}</strong> conexiones confirmadas</span></div>
            <div className="schema-simple-table-list">{schema.tables.map(table=>{
              const profile=state.profiles.find(p=>p.table===table.name);
              return <details key={table.name} className="schema-simple-table">
                <summary><span><Database size={17}/><strong>{table.name}</strong><small>{fmt(profile?.rows||0)} registros</small></span><span className="schema-simple-identification">{table.primary_key==='__source_row'?'Identificación por fila':`Identificador: ${table.primary_key}`}</span><ChevronDown size={17}/></summary>
                <div className="schema-simple-table-detail"><p>{table.primary_key==='__source_row'?'Cada registro se identificará por su número de fila, sin alterar los datos originales.':`El campo ${table.primary_key} identifica los registros de esta tabla.`}</p><small>Campos: {table.columns.map(c=>c.name).join(' · ')}</small></div>
              </details>;
            })}</div>
          </section>

          {(schemaRecommendations.length>0||mlLoading||keyError||typeError)&&<section className="surface schema-simple-suggestions">
            <div className="section-heading"><div><h2>Mejoras recomendadas</h2><p>Solo se muestran propuestas comprobadas. Puedes mantener la estructura actual.</p></div></div>
            {mlLoading&&<p className="muted">Analizando columnas…</p>}
            {keyError&&<p role="status" className="muted">No se pudieron comprobar algunos identificadores. Puedes continuar sin cambios.</p>}
            {typeError&&<p role="status" className="muted">No se pudieron comprobar algunos formatos. Puedes conservar los actuales.</p>}
            <div className="v27-recommendations-list">{schemaRecommendations.map(item=>{
              const type=item.type;
              return <div className="v27-recommendation" key={`${item.kind}:${item.table}:${item.column}`}>
                <div><strong>{item.kind==='identifier'?`Identificar los registros de ${item.table} usando ${item.column}`:`Guardar ${item.table}.${item.column} como ${type?.suggested_type==='DATE'?'fecha':type?.suggested_type==='DATETIME'?'fecha y hora':type?.suggested_type==='INTEGER'?'número entero':'dato '+type?.suggested_type}`}</strong>
                  <p>{item.kind==='identifier'?'Sus valores son únicos y están completos. Confirma que ese campo representa cada registro.':`${fmt(type?.evaluated_values||0)} valores compatibles comprobados${type?.missing?` y ${fmt(type.missing)} sin dato`:''}. Se conserva el contenido; cambia la forma de almacenarlo.`}</p>
                  {item.fromMl&&<small>Identificado con ayuda del modelo y confirmado mediante comprobaciones de datos.</small>}
                </div>
                <Button variant="outline" disabled={!!busy} onClick={()=>item.kind==='identifier'?setPendingPK({table:item.table,column:item.column}):type&&setPendingType({table:item.table,candidate:type})}>Revisar cambio</Button>
              </div>;
            })}</div>
          </section>}

          <section className="surface schema-simple-relations">
            <div className="section-heading"><div><h2>Conecta tus tablas</h2><p>Una conexión permite consultar información relacionada entre archivos. Comprueba que ambos campos representen lo mismo antes de aprobarla.</p></div></div>
            {schema.foreign_keys.length>0&&<div className="schema-approved-summary"><CheckCircle2 size={18}/><strong>{fmt(schema.foreign_keys.length)} {plural(schema.foreign_keys.length,'conexión confirmada','conexiones confirmadas')}</strong><span>Se comprobarán en la validación final.</span></div>}
            {state.relationships.filter(rel=>!schema.foreign_keys.some(f=>sameRelation(f,rel))).length>0?<div className="relations">{state.relationships.filter(rel=>!schema.foreign_keys.some(f=>sameRelation(f,rel))).map((rel,i)=><div className="relation" key={`${rel.table}:${rel.column}:${rel.references_table}:${rel.references_column}:${i}`}>
              <span className="relation-symbol"><Link2 size={19}/></span>
              <div className="relation-content"><strong>{rel.table}.{rel.column} <ArrowRight size={14}/> {rel.references_table}.{rel.references_column}</strong>
                <p>{rel.ambiguous?'Existen varias interpretaciones posibles. Revisa los datos antes de conectarlos.':rel.missing_count?`${fmt(rel.missing_count)} referencias no encontraron coincidencia; esta relación requiere revisión.`:`${fmt(rel.checked_rows)} referencias comprobadas. Los valores coinciden, pero debes confirmar su significado.`}</p></div>
              <Button variant="outline" disabled={!!busy||!!rel.ambiguous} onClick={()=>reviewSuggestedRelation(rel)}>{rel.ambiguous?'No verificable':'Revisar conexión'}</Button>
            </div>)}</div>:<p className="schema-no-pending"><CheckCircle2 size={17}/> {schema.foreign_keys.length?'No quedan conexiones sugeridas por revisar.':'No hay conexiones verificables. Las tablas pueden permanecer separadas.'}</p>}
          </section>

          <section className="surface graph-section"><div className="section-heading"><div><h2>Vista de tu base</h2><p>Visualiza las tablas y las conexiones que hayas confirmado.</p></div><Button variant="outline" onClick={()=>setGraphOpen(!graphOpen)}>{graphOpen?<><ChevronUp size={17}/> Ocultar diagrama</>:<><GitFork size={17}/> Ver diagrama</>}</Button></div>{graphOpen&&<ErdGraph schema={schema}/>}</section>

          <details className="v27-advanced schema-v271-technical"><summary><span><SlidersHorizontal size={18}/> Herramientas avanzadas</span><ChevronDown size={18}/></summary>
            <div className="v27-advanced-body"><p className="v27-advanced-intro">Opciones para quienes necesitan configurar manualmente identificadores, tipos de datos y relaciones, o consultar los resultados del modelo.</p>
              <section className="surface"><h2>Editar tablas y campos</h2>
                {schema.tables.map(table=>{
                  const profile=state.profiles.find(p=>p.table===table.name);
                  return <details key={table.name} className="disclosure compact schema-v271-edit-table"><summary>{table.name} · editar campos <ChevronDown size={16}/></summary>
                    <label className="field">Identificador<select disabled={!!busy} value={table.primary_key} onChange={e=>editPK(table.name,e.target.value)}><option value="__source_row">Número de fila</option>{table.columns.map(c=><option key={c.name} value={c.name}>{c.name}{profile?.columns.find(p=>p.name===c.name)?.possible_key?' · único':''}</option>)}</select></label>
                    <div className="table-scroll"><table className="editable-table"><thead><tr><th>Columna</th><th>Tipo</th><th>Obligatoria</th><th>Única</th></tr></thead><tbody>{table.columns.map(c=><tr key={c.name}><td><strong>{c.name}</strong></td><td><select aria-label={'Tipo '+c.name} value={c.type} disabled={!!busy} onChange={e=>editColumn(table.name,c.name,{type:e.target.value})}>{['TEXT','INTEGER','REAL','DECIMAL_TEXT','DATE','DATETIME'].map(t=><option value={t} key={t}>{t}</option>)}</select></td><td><input aria-label={'Obligatoria '+c.name} disabled={!!busy} type="checkbox" checked={!c.nullable} onChange={e=>editColumn(table.name,c.name,{nullable:!e.target.checked})}/></td><td><input aria-label={'Única '+c.name} disabled={!!busy} type="checkbox" checked={c.unique} onChange={e=>editColumn(table.name,c.name,{unique:e.target.checked})}/></td></tr>)}</tbody></table></div>
                  </details>;
                })}
              </section>
              <section className="surface"><h2>Relaciones manuales</h2><p>Configúralas solo cuando conozcas la correspondencia entre campos.</p><ManualRelation schema={schema} add={addRelation}/>
                {schema.foreign_keys.length>0&&<details className="disclosure compact"><summary>Quitar conexiones aprobadas <ChevronDown size={16}/></summary><div className="approved-relations">{schema.foreign_keys.map((f,i)=><div className="approved-relation" key={i}><span>{f.table}.{f.column} <ArrowRight size={14}/> {f.references_table}.{f.references_column}</span><button disabled={!!busy} onClick={()=>removeRelation(i)} aria-label={`Quitar conexión ${f.table}.${f.column}`}><X size={17}/></button></div>)}</div></details>}
              </section>
                        <details className="v27-advanced schema-advanced-ml"><summary><span><Info size={18}/> Evaluación del modelo de clasificación</span><ChevronDown size={18}/></summary><div className="v27-advanced-body">
          <section className="surface ml-adviser" aria-label="Asistencia supervisada para interpretar columnas">
            <div className="section-heading"><div><h2>Modelo supervisado: información técnica</h2><p>Clasifica encabezados con datos de entrenamiento públicos. Solo propone acciones cuando los valores reales también superan pruebas independientes; requiere tu autorización.</p></div></div>
            {mlLoading&&<p role="status"><LoaderCircle size={16} className="spin"/> Evaluando los nombres de tus columnas…</p>}
            {mlError&&<div className="notice info" role="status"><Info size={18}/><span>No se pudieron cargar las sugerencias del modelo. Puedes continuar organizando las tablas. {mlError}</span></div>}
            {mlAnalysis&&<>
              {mlAnalysis.column_classification_reliable&&<div className="ml-workflow"><div className="ml-workflow-lead"><strong>{fmt(mlActions.length)} acciones respaldadas por ML y comprobaciones de datos</strong><p>Encabezados reconocidos: {fmt(Object.values(mlAnalysis.supervised_column_suggestions).flat().filter(x=>x.status==='suggested').length)} · sin confianza suficiente: {fmt(Object.values(mlAnalysis.supervised_column_suggestions).flat().filter(x=>x.status!=='suggested').length)}. {mlActions.length?'Revisa cada recomendación antes de aplicarla.':'No hay acciones adicionales verificadas: el modelo puede abstenerse y no cambia nada automáticamente.'}</p></div>{mlActions.length>0&&<div className="ml-priority-actions">{mlActions.map(item=><div className="ml-priority-action" key={`${item.table}:${item.column}`}><span><strong>{item.table} · {item.column}</strong><small>{item.category==='identifier'?'Posible identificador':'Posible '+(item.category==='date'?'fecha':'importe')} · señal ML {Math.round(item.confidence*100)}% (no es certeza)</small></span>{item.category==='identifier'?<Button variant="outline" disabled={!!busy} onClick={()=>setPendingPK({table:item.table,column:item.column})}>Revisar identificador</Button>:item.type?.suggested_type?<Button variant="outline" disabled={!!busy} onClick={()=>setPendingType({table:item.table,candidate:item.type!})}>Revisar tipo</Button>:null}</div>)}</div>}</div>}
              <p className="ml-metrics-link"><a href={`${API}/ml/metrics`} target="_blank" rel="noopener noreferrer">Ver evaluación técnica del modelo</a></p>
              <details className="disclosure compact ml-technical"><summary>Ver métricas y límites de la evaluación <ChevronDown size={17}/></summary>
              <div className="ml-summary"><div><strong>{Math.round(mlAnalysis.supervised_metrics.accuracy*100)}%</strong><span>Exactitud de prueba por archivos</span></div><div><strong>{Math.round(mlAnalysis.supervised_metrics.accepted_precision*100)}%</strong><span>Precisión de sugerencias seleccionadas</span></div><div><strong>{fmt(mlAnalysis.supervised_metrics.test_samples)}</strong><span>Ejemplos de evaluación</span></div></div>
              <p className="ml-disclaimer">Modelo: {mlAnalysis.supervised_metrics.model}. Evaluado con archivos de origen distintos y encabezados sin duplicaciones entre grupos; algunas etiquetas del corpus y los importes son aproximados. No equivale a precisión validada con empresas ni asegura el significado de cada columna.</p></details>
              {mlAnalysis.column_classification_reliable?(
                <details className="disclosure compact ml-all-classifications"><summary>Ver clasificaciones detalladas <ChevronDown size={17}/></summary><div className="ml-tables">{schema.tables.map(table=>{
                  const predictions=(mlAnalysis.supervised_column_suggestions[table.name]||[]).filter(p=>p.status==='suggested');
                  return <details className="ml-table" key={table.name}><summary><span><strong>{table.name}</strong> · {predictions.length} {plural(predictions.length,'columna reconocida','columnas reconocidas')} de {table.columns.length}</span><ChevronDown size={17}/></summary>
                    {predictions.length? <div className="ml-prediction-list">{predictions.map(p=>{
                      const eligibleKey=keyEvidence?.tables.find(t=>t.table===table.name)?.candidates.find(k=>k.column===p.column&&k.eligible&&k.missing===0&&k.duplicates===0);
                      const eligibleType=typeEvidence?.tables.find(t=>t.table===table.name)?.candidates.find(t=>t.column===p.column&&t.eligible&&t.suggested_type&&t.current_type!==t.suggested_type);
                      return <div className="ml-prediction" key={p.column}><div className="ml-prediction-details"><strong>{p.column}</strong><span>{p.category_label} · confianza del modelo {Math.round(p.confidence*100)}%</span></div>
                        {p.suggested_category==='identifier'&&eligibleKey&&table.primary_key!==p.column&&<Button variant="outline" disabled={!!busy} onClick={()=>setPendingPK({table:table.name,column:p.column})}>Revisar identificador</Button>}
                        {(p.suggested_category==='date'||p.suggested_category==='amount')&&eligibleType&&<Button variant="outline" disabled={!!busy} onClick={()=>setPendingType({table:table.name,candidate:eligibleType})}>Revisar tipo</Button>}
                      </div>;
                    })}</div>:<p className="ml-disclaimer">El modelo prefirió no proponer categorías para esta tabla.</p>}
                    <p className="ml-disclaimer">Cualquier cambio exige pruebas sobre los valores y tu confirmación. Una categoría no equivale a un tipo SQLite.</p>
                  </details>;
                })}</div></details>
              ) : <div className="notice info" role="status"><Info size={18}/><span>El modelo no superó los criterios de evaluación con archivos de prueba separados. Por seguridad no se habilitan sugerencias supervisadas; las validaciones normales siguen disponibles.</span></div>}
            </>}
          </section>
          </div></details>


            </div>
          </details>
        </div>}

        {step===3&&state&&<div className="validation-layout"><section className="surface"><div className="section-heading"><div><h2>Validación antes de crear</h2><p>Comprobaremos tipos de datos, claves y relaciones sobre todos los registros.</p></div></div><div className="decision-summary"><strong>Resumen de decisiones</strong><span>{fmt(total)} registros · {state.approved.length} reglas aprobadas · {state.edits.length} correcciones puntuales · {schema?.foreign_keys.length||0} relaciones añadidas</span><p>Los avisos que no hayas resuelto se conservarán en el reporte. Validar no corrige ni elimina información.</p></div><div className="verification-items"><div><CheckCircle2 size={19}/><span>Conservar las filas de origen</span></div><div><CheckCircle2 size={19}/><span>Aplicar únicamente los cambios autorizados</span></div><div><CheckCircle2 size={19}/><span>Comprobar relaciones entre tablas</span></div></div><Button disabled={!!busy} onClick={simulate}><Search size={17}/> Ejecutar validación</Button>
          {simulation?.ready&&<><div className="validation-pass"><CheckCircle2 size={22}/><div><strong>Integridad técnica comprobada</strong><p>{fmt(simulation.results?.destination_total||0)} registros preparados. La validación no resuelve automáticamente los problemas de los datos.</p></div></div>{!!simulation.warnings?.length&&<div className="pending-notices" role="note"><strong>Avisos que conviene revisar</strong>{simulation.warnings.map((w,i)=><p key={i}>{w}</p>)}<button type="button" className="inline-link" onClick={()=>setStep(1)}>Volver a revisar datos</button></div>}</>}
          {simulation&&!simulation.ready&&<div className="issues"><h3><XCircle size={18}/> Corrige estos problemas antes de generar</h3>{(showAllValidationIssues?(simulation.issues||[]):(simulation.issues||[]).slice(0,30)).map((x,i)=><div className="issue" key={i}><strong>{x.table} · {x.column}</strong><p>{x.message}</p><small>Fila(s): {x.rows.join(', ')}</small>{x.rows.length>0&&<button className="inline-link" onClick={()=>openEdit(x.table,x.column,x.rows[0])}>Corregir valor de la fila {x.rows[0]}</button>}</div>)}{(simulation.issues?.length||0)>30&&!showAllValidationIssues&&<button className="inline-link" onClick={()=>setShowAllValidationIssues(true)}>Ver todos los {fmt(simulation.issues!.length)} problemas detectados</button>}{!simulation.issues?.length&&<p>{simulation.error}</p>}<Button variant="outline" onClick={()=>setStep(2)}><ArrowLeft size={16}/> Revisar estructura</Button></div>}
          </section><aside className="surface confirm-surface"><div className="side-icon"><LockKeyhole size={23}/></div><h2>Crear base SQLite</h2><p>El resultado será un archivo <code>.db</code> descargable. No se modifican las bases de datos de otras empresas.</p><label className="consent"><input type="checkbox" checked={confirm} disabled={!simulation?.ready} onChange={e=>setConfirm(e.target.checked)}/><span>He revisado el resultado y autorizo la generación.</span></label><Button disabled={!simulation?.ready||!confirm||!!busy||!!generationJob} onClick={generate}><Database size={17}/> Generar SQLite</Button>
          {generationJob&&<div className="generation-progress" role="status" aria-live="polite">
            <strong>{generationJob.cancel_requested?'Cancelación solicitada':generationJob.status==='queued'?'Generación en cola':'Generación en curso'}</strong>
            <small>{generationJob.stage==='writing_sqlite'?`Guardando registros: ${fmt(generationJob.processed)} de ${fmt(generationJob.total)}`:generationJob.stage==='preflight'?'Comprobando condiciones y restricciones':generationJob.stage==='verifying_sqlite'?'Verificando integridad':generationJob.stage==='reviewing_quality'?'Revisando avisos de calidad':generationJob.stage==='verifying_package'?'Comprobando el paquete descargable':generationJob.stage==='preparing_reports'?'Preparando reportes':generationJob.stage==='publishing'?'Publicando archivos verificados':'Preparando el proceso'}</small>
            <progress max={generationJob.total||1} value={generationJob.stage==='writing_sqlite'?generationJob.processed:undefined} aria-label={generationJob.stage==='writing_sqlite'?'Registros guardados':'Proceso de generación en curso'} />
            <small className="progress-help">{generationJob.cancel_requested?'El proceso se detendrá después de completar la operación segura en curso.':'Durante la preparación y la verificación, el avance puede mostrarse sin porcentaje.'}</small>
            <Button variant="outline" disabled={generationJob.cancel_requested} onClick={()=>void cancelGeneration()}>Solicitar cancelación</Button>
          </div>}
          <small>Solo disponible cuando la validación sea correcta.</small></aside></div>}
        {step===4&&state?.results&&<div className="stack"><div className="verified"><span className="verified-icon"><Check size={24}/></span><div><strong>Base de datos verificada</strong><p>Conservamos {fmt(state.results.destination_total)} de {fmt(state.results.source_total)} registros. Las restricciones aprobadas pasaron la comprobación.</p></div></div><div className="downloads"><section className="download-main"><span className="download-symbol"><FileArchive size={28}/></span><Pill variant="positive">Completo</Pill><h2>Descarga tu migración</h2><p>Incluye SQLite, el diagrama, reportes, auditoría y el manifiesto de verificación.</p><Button onClick={()=>download('result.zip')}><Download size={18}/> Descargar ZIP completo <ArrowRight size={16}/></Button></section><section className="surface downloads-list"><h2>Descargas principales</h2><p>Obtén la base de datos y el informe de las verificaciones.</p>{[
          ['result.db','Base de datos SQLite','El archivo que contiene tus tablas'],
          ['report.pdf','Informe de migración (PDF)','Resumen profesional listo para compartir'],
          ['report.html','Informe de migración (HTML)','Versión detallada con anexos técnicos'],
        ].map(([file,title,detail])=><button key={file} className="download-entry" onClick={()=>download(file)}><FileText size={19}/><span><strong>{title}</strong><small>{detail}</small></span><Download size={18}/></button>)}
        <details className="v27-extra-downloads"><summary>Otros archivos y registros técnicos <ChevronDown size={16}/></summary>{[
          ['erd.svg','Diagrama relacional','Tablas y relaciones aprobadas'],
          ['report.json','Reporte técnico','Datos estructurados'],
          ['audit.json','Registro de cambios','Transformaciones autorizadas'],
          ['issues.json','Hallazgos y sugerencias','Revisiones pendientes'],
          ['exclusions.json','Celdas excluidas','Coordenadas autorizadas, sin valores'],
          ['verification.json','Manifiesto de verificación','Huellas SHA-256 de los archivos y recuentos reales']
        ].map(([file,title,detail])=><button key={file} className="download-entry" onClick={()=>download(file)}><FileText size={19}/><span><strong>{title}</strong><small>{detail}</small></span><Download size={18}/></button>)}</details></section></div><p className="final-note"><Info size={16}/> {simulation?.remaining_quality_count?`${fmt(simulation.remaining_quality_count)} avisos de calidad permanecen tras las correcciones. `:''}{simulation?.pending_relation_count?`${fmt(simulation.pending_relation_count)} relaciones problemáticas no fueron aplicadas. `:''}La integridad técnica no asegura que todos los datos sean correctos. Consulta el informe PDF o HTML y, para más detalle, issues.json.</p></div>}
        
      </main>
      <footer className="bottom-nav"><div>{step>0&&<Button variant="outline" disabled={!!busy||!!generationJob} onClick={()=>go(step-1)}><ArrowLeft size={17}/> Anterior</Button>}</div><span>{step+1} / 5</span><div>{step===1||step===2?<Button disabled={!!busy||!!generationJob||!state} onClick={()=>go(step+1)}>Continuar <ArrowRight size={17}/></Button>:step===0?null:step===3?null:<Button variant="outline" onClick={newMigration}><RefreshCcw size={15}/> Nueva migración</Button>}</div></footer>
    </div>
    {editing&&<div className="modal-backdrop" role="presentation" onMouseDown={e=>{if(e.target===e.currentTarget)setEditing(null)}}><div className="modal" role="dialog" aria-modal="true" aria-labelledby="edit-title"><div className="modal-top"><div><h2 id="edit-title">Corregir un valor</h2><p>El archivo original se conserva. Guardar un valor sin cambios no anula las correcciones aprobadas.</p></div><button aria-label="Cerrar" onClick={()=>setEditing(null)}><X size={20}/></button></div><div className="meta-row"><Pill>{editing.table}</Pill><Pill>Fila {editing.row}</Pill><Pill>{editing.column}</Pill></div><div className="original-value"><small>Valor original</small><code>{editing.original||'(vacío)'}</code></div><label className="field">Valor corregido<input autoFocus value={editing.value} maxLength={10000} onChange={e=>setEditing({...editing,value:e.target.value})}/></label><div className="modal-buttons"><Button variant="outline" onClick={()=>setEditing(null)}>Cancelar</Button><Button disabled={!!busy} onClick={saveEdit}>Guardar corrección</Button></div></div></div>}
    {confirmKeyBundle&&<ConfirmDialog title="¿Usar los identificadores propuestos?" description={`Se establecerá un identificador propio en ${keyBundle.length} tablas: ${keyBundle.map(x=>`${x.table} → ${x.column}`).join('; ')}. Se comprobaron sus valores, pero debes confirmar que representan la identidad de cada registro. Puedes revertir cada decisión desde la edición avanzada.`} confirmText="Aplicar identificadores" cancelText="Revisar por separado" onCancel={()=>setConfirmKeyBundle(false)} onConfirm={()=>{setConfirmKeyBundle(false);applyKeyBundle()}}/>}
    {confirmSingleRelation&&<ConfirmDialog title="¿Añadir esta conexión?" description={`Se conectará ${confirmSingleRelation.table}.${confirmSingleRelation.column} con ${confirmSingleRelation.references_table}.${confirmSingleRelation.references_column}. La coincidencia técnica no garantiza que representen la misma relación en tu negocio. La validación volverá a comprobarla.`} confirmText="Añadir conexión" cancelText="Conservar por separado" onCancel={()=>setConfirmSingleRelation(null)} onConfirm={()=>{const relation=confirmSingleRelation;setConfirmSingleRelation(null);addRelation(relation)}}/>}
    {confirmRelationBundle&&<ConfirmDialog title="¿Confirmar estas conexiones entre tablas?" description={`Se añadirán ${relationBundle.length} relaciones: ${relationBundle.map(r=>`${r.table}.${r.column} → ${r.references_table}.${r.references_column}`).join('; ')}. Las coincidencias y la unicidad se comprobaron, pero debes confirmar que tienen sentido en tus datos. La validación volverá a comprobarlas.`} confirmText="Añadir conexiones" cancelText="Revisar por separado" onCancel={()=>setConfirmRelationBundle(false)} onConfirm={()=>{setConfirmRelationBundle(false);applyRelationBundle()}}/>}
    {pendingType&&<ConfirmDialog title="¿Cambiar el tipo de esta columna?" description={`En «${pendingType.table}.${pendingType.candidate.column}» se comprobaron ${fmt(pendingType.candidate.evaluated_values)} valores disponibles y ${fmt(pendingType.candidate.missing)} ausentes. Tipo actual: ${pendingType.candidate.current_type}; propuesto: ${pendingType.candidate.suggested_type}. ${pendingType.candidate.reason} La validación volverá a comprobar la conversión antes de generar SQLite.`} confirmText="Confirmar tipo" cancelText="Mantener tipo actual" onCancel={()=>setPendingType(null)} onConfirm={()=>{const selection=pendingType;setPendingType(null);if(selection.candidate.suggested_type)editColumn(selection.table,selection.candidate.column,{type:selection.candidate.suggested_type})}}/>}
    {pendingPK&&<ConfirmDialog title="¿Usar este campo para identificar los registros?" description={`En «${pendingPK.table}», «${pendingPK.column}» tiene valores únicos y presentes con las decisiones actuales. La unicidad técnica no demuestra que el campo represente la identidad del registro. La validación volverá a comprobarlo. Esta elección puede revertirse.`} confirmText="Confirmar identificador" cancelText="Conservar número de fila" onCancel={()=>setPendingPK(null)} onConfirm={()=>{const selection=pendingPK;setPendingPK(null);editPK(selection.table,selection.column)}}/>}
    {confirmMissingBulk&&<ConfirmDialog title="¿Convertir estos marcadores a datos ausentes?" description={`Has seleccionado ${fmt(selectedMissingCount)} valores en ${selectedMissingSuggestions.length} reglas de columnas. Solo se cambiarán los marcadores exactos elegidos a SQL NULL. No se eliminarán filas, no se inventarán datos y tus archivos originales se conservarán. La validación comprobará las restricciones antes de crear SQLite.`} confirmText="Autorizar estas conversiones" cancelText="Seguir revisando" onCancel={()=>setConfirmMissingBulk(false)} onConfirm={()=>{const ids=selectedMissingSuggestions.map(s=>s.id);setConfirmMissingBulk(false);setBulkMissingOpen(false);void updateApprovals([...state!.approved,...ids]);}}/>}
    {confirmNewMigration&&<ConfirmDialog title="¿Iniciar una nueva migración?" description="Se cerrará la sesión actual y se eliminarán sus archivos temporales y resultados. Descarga lo que necesites antes de continuar. Tus archivos originales no se modificarán." confirmText="Iniciar nueva migración" cancelText="Conservar migración" destructive onCancel={()=>setConfirmNewMigration(false)} onConfirm={proceedNewMigration}/>}
    {pendingRelation&&<ConfirmDialog title="¿Cambiar la clave principal?" description={`Para crear la relación, «${pendingRelation.references_table}.${pendingRelation.references_column}» debe tener valores únicos. Se establecerá como clave principal y la validación comprobará los registros antes de generar la base.`} confirmText="Confirmar cambio y relación" onCancel={()=>setPendingRelation(null)} onConfirm={confirmRelation}/>}
    {message&&<div className={'toast '+(messageKind==='info'?'toast-info':'')} role="status" aria-live="polite">{messageKind==='info'?<Info size={22}/>:<CheckCircle2 size={22}/>}<span><strong>{messageKind==='info'?'Información':'Operación completada'}</strong>{message}</span><button onClick={()=>setMessage('')} aria-label="Cerrar notificación"><X size={19}/></button></div>}
  </div>;
}
createRoot(document.getElementById('root')!).render(<React.StrictMode><App/></React.StrictMode>);
