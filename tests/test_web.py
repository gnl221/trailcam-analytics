from io import BytesIO
from fastapi.testclient import TestClient
from openpyxl import load_workbook
from PIL import Image
from app import main
from app.store import init, scan


def test_dashboard_review_export(tmp_path, monkeypatch):
    root = tmp_path/'images'
    root.mkdir()
    Image.new('RGB',(8,8)).save(root/'photo.jpg')
    db = tmp_path/'test.sqlite'
    monkeypatch.setattr(main,'ROOT',root)
    monkeypatch.setattr(main,'DB',db)
    init(db)
    scan(root,db,min_age=0)
    client=TestClient(main.app)
    assert client.get('/').status_code == 200
    assert 'photo.jpg' in client.get('/').text
    assert client.get('/image/1').status_code==200
    assert client.post('/review/1',data={'label':'Coyote','notes':'=1+1'},follow_redirects=False).status_code==303
    response=client.get('/export.xlsx')
    rows=list(load_workbook(BytesIO(response.content)).active.values)
    assert rows[1][5]=='Coyote'
    assert rows[1][8]=="'=1+1"
    client.post('/review/1',data={'label':'Coyote','excluded':'true'})
    assert len(list(load_workbook(BytesIO(client.get('/export.xlsx').content)).active.values))==1
