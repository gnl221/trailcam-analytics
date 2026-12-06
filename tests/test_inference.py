from PIL import Image
from app.store import connect, init, scan
from app.inference import process_batch, normalize
import pytest


def pred(name, score=0.95):
    return {'prediction': name, 'prediction_score': score, 'model_version': 'fixture'}


def test_normalize():
    assert normalize(pred('id;mammalia;artiodactyla;cervidae;odocoileus;virginianus;white-tailed deer'))[0] == 'Deer unknown'
    assert normalize(pred('coyote', .4))[0] == 'Unknown'
    assert normalize(pred('blank'))[0] == 'Empty'
    assert normalize(pred('id;mammalia;carnivora;canidae;vulpes;vulpes;red fox'))[0] == 'Fox'
    with pytest.raises(ValueError):
        normalize({'failures':['DETECTOR']})


def test_batch_review_and_retry(tmp_path):
    root = tmp_path/'images'; root.mkdir()
    for i in range(3):
        Image.new('RGB',(10+i,10)).save(root/f'{i}.JPG')
    db = tmp_path/'test.db'; init(db); init(db)
    assert scan(root,db,min_age=0)['added']==3
    with connect(db) as con:
        con.execute("UPDATE images SET label='Buck' WHERE id=1")
    def fake(folder, output, data_dir):
        return [dict(pred('coyote'),filepath=str(p)) for p in folder.iterdir() if p.stem!='2']
    assert process_batch(root,db,batch_size=2,runner=fake)['processed']==1
    with connect(db) as con:
        rows=con.execute('SELECT * FROM images ORDER BY id').fetchall()
        assert rows[0]['label']=='Buck' and rows[0]['ai_label']=='Coyote'
        assert rows[1]['ai_state']=='error' and rows[2]['ai_state']=='pending'
    assert process_batch(root,db,runner=fake)['processed']==1
    assert process_batch(root,db,runner=fake)['processed']==0


def test_infrastructure_failure_remains_pending(tmp_path):
    root=tmp_path/'images'; root.mkdir(); Image.new('RGB',(10,10)).save(root/'a.jpg')
    db=tmp_path/'test.db'; init(db); scan(root,db,min_age=0)
    def bad(*args): raise RuntimeError('network failure')
    with pytest.raises(RuntimeError): process_batch(root,db,runner=bad)
    with connect(db) as con: assert con.execute('SELECT ai_state FROM images').fetchone()[0]=='pending'
