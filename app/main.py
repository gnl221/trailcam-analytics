import asyncio
import logging
import os
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path

from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.templating import Jinja2Templates
from openpyxl import Workbook
from .store import connect, init, scan
from .inference import process_batch

ROOT = Path(os.getenv('IMAGE_DIR', '/images')).resolve()
DB = Path(os.getenv('DATA_DIR', '/data')) / 'trailcam.sqlite3'
INTERVAL = max(10, int(os.getenv('SCAN_INTERVAL', '60')))
LABELS = ('Unreviewed', 'Buck', 'Doe', 'Fawn', 'Deer unknown', 'Coyote', 'Fox', 'Raccoon', 'Human', 'Turkey', 'Vehicle', 'Other', 'Empty', 'Unknown')
log = logging.getLogger('uvicorn.error')
BACKEND = os.getenv('INFERENCE_BACKEND', 'speciesnet').lower()
BATCH = max(1, int(os.getenv('INFERENCE_BATCH', '32')))
THRESHOLD = float(os.getenv('AI_THRESHOLD', '0.65'))
status = {'state': 'starting', 'backend': BACKEND}

@asynccontextmanager
async def lifespan(app):
    init(DB)
    stop = asyncio.Event()
    async def loop():
        while not stop.is_set():
            try:
                status.update(state='scanning')
                result = await asyncio.to_thread(scan, ROOT, DB)
                status.update(**result)
                if BACKEND == 'speciesnet':
                    status.update(state='classifying')
                    status.update(**await asyncio.to_thread(process_batch, ROOT, DB, BATCH, THRESHOLD))
                elif BACKEND != 'none':
                    raise ValueError('INFERENCE_BACKEND must be speciesnet or none')
                status.update(state='idle', error=None)
                log.info('Scan: %s', result)
            except Exception as e:
                status.update(state='error', error=str(e))
                log.exception('Scan failed')
            try:
                await asyncio.wait_for(stop.wait(), timeout=INTERVAL)
            except asyncio.TimeoutError:
                pass
    task = asyncio.create_task(loop())
    yield
    stop.set()
    await task

app = FastAPI(title='TrailCam Analytics', version='0.2.0', lifespan=lifespan)
templates = Jinja2Templates(directory=str(Path(__file__).parent / 'templates'))

@app.get('/health')
def health():
    return {'service': 'ok', 'scanner': status}

@app.get('/')
def index(request: Request, camera: str = '', page: int = 1):
    page = max(1, page)
    where = 'WHERE camera=?' if camera else ''
    params = (camera,) if camera else ()
    with connect(DB) as con:
        rows = con.execute(f'SELECT * FROM images {where} ORDER BY id DESC LIMIT 50 OFFSET ?', (*params,(page-1)*50)).fetchall()
        total = con.execute(f'SELECT COUNT(*) FROM images {where}',params).fetchone()[0]
        groups = con.execute('SELECT COALESCE(label,ai_label,\'Unreviewed\') AS label, COUNT(*) AS n FROM images WHERE excluded=0 AND duplicate_of IS NULL GROUP BY 1 ORDER BY n DESC').fetchall()
        queue = dict(con.execute("SELECT ai_state,COUNT(*) FROM images WHERE duplicate_of IS NULL AND excluded=0 GROUP BY ai_state").fetchall())
        cameras = con.execute('SELECT DISTINCT camera FROM images ORDER BY camera').fetchall()
    return templates.TemplateResponse(request=request, name='index.html', context=dict(rows=rows,total=total,groups=groups,cameras=cameras,camera=camera,page=page,labels=LABELS,status=status,queue=queue))

@app.get('/image/{image_id}')
def photo(image_id: int):
    with connect(DB) as con:
        row = con.execute('SELECT path,size,mtime_ns FROM images WHERE id=?',(image_id,)).fetchone()
    if not row:
        raise HTTPException(404)
    path = (ROOT / row['path']).resolve()
    if not path.is_relative_to(ROOT) or not path.is_file():
        raise HTTPException(404)
    st = path.stat()
    if (st.st_size,st.st_mtime_ns) != (row['size'],row['mtime_ns']):
        raise HTTPException(409, 'Source file has changed')
    return FileResponse(path, headers={'X-Content-Type-Options':'nosniff'})

@app.post('/review/{image_id}')
def review(image_id: int, label: str = Form(...), excluded: bool = Form(False), notes: str = Form('')):
    if label not in LABELS or len(notes)>2000:
        raise HTTPException(422, 'Invalid review')
    with connect(DB) as con:
        cur = con.execute('UPDATE images SET label=?,excluded=?,notes=? WHERE id=?',(None if label=='Unreviewed' else label,int(excluded),notes,image_id))
        if not cur.rowcount:
            raise HTTPException(404)
    return RedirectResponse('/',status_code=303)

def excel_safe(value):
    if isinstance(value,str) and value.startswith(('=','+','-','@','\t','\r')):
        return "'" + value
    return value

@app.post('/retry-ai')
def retry_ai():
    with connect(DB) as con:
        con.execute("UPDATE images SET ai_state='pending',ai_error=NULL WHERE ai_state='error'")
    return RedirectResponse('/',status_code=303)

@app.get('/export.xlsx')
def export(include_excluded: bool = False, include_duplicates: bool = False):
    conditions = []
    if not include_excluded: conditions.append('excluded=0')
    if not include_duplicates: conditions.append('duplicate_of IS NULL')
    where = ' WHERE ' + ' AND '.join(conditions) if conditions else ''
    with connect(DB) as con:
        cursor = con.execute('SELECT id,path,camera,captured_local,time_source,label,duplicate_of,excluded,notes,sha256,ai_state,ai_label,ai_score,ai_prediction,ai_model,COALESCE(label,ai_label) AS effective_label FROM images'+where+' ORDER BY id')
        wb = Workbook(write_only=True)
        ws = wb.create_sheet('Image inventory')
        ws.append([d[0] for d in cursor.description])
        for row in cursor:
            ws.append([excel_safe(v) for v in row])
        out = BytesIO()
        wb.save(out)
    out.seek(0)
    return StreamingResponse(out,media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',headers={'Content-Disposition':'attachment; filename=trailcam.xlsx'})
