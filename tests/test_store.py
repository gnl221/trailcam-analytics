import shutil
from PIL import Image
from app.store import init, scan, connect
from app.main import excel_safe


def test_scan_duplicates_and_review(tmp_path):
    images = tmp_path / 'images'
    camera = images / 'North'
    camera.mkdir(parents=True)
    a = camera / 'a.jpg'
    Image.new('RGB',(12,12)).save(a)
    shutil.copyfile(a,camera/'b.jpg')
    db = tmp_path/'db.sqlite'
    init(db)
    assert scan(images,db,min_age=0)['added']==2
    assert scan(images,db,min_age=0)['unchanged']==2
    with connect(db) as con:
        rows=con.execute('SELECT * FROM images ORDER BY id').fetchall()
        assert rows[1]['duplicate_of']==rows[0]['id']
        assert rows[0]['camera']=='North'
        assert rows[0]['captured_local'] is None
        con.execute('UPDATE images SET label=?,excluded=1 WHERE id=?',('Buck',rows[0]['id']))
    scan(images,db,min_age=0)
    with connect(db) as con:
        assert con.execute('SELECT label FROM images WHERE id=?',(rows[0]['id'],)).fetchone()[0]=='Buck'
    Image.new('RGB',(24,24)).save(a)
    assert scan(images,db,min_age=0)['changed']==1


def test_excel_formula_escape():
    assert excel_safe('=1+1')=="'=1+1"
    assert excel_safe('Buck')=='Buck'
