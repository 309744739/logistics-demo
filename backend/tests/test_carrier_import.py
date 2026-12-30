import copy
import io

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from test_system import env  # noqa: F401
from app.carrier_import import FIELDS, template_workbook
from app.db import Carrier, Audit


def workbook_bytes(rows):
    wb = template_workbook()
    ws = wb['导入数据']
    for line, row in enumerate(rows, 2):
        for column, value in enumerate(row, 1):
            ws.cell(line, column, value)
    buffer = io.BytesIO()
    wb.save(buffer)
    return buffer.getvalue()


def upload(c, t, rows, role='operator'):
    return c.post('/api/carriers/import', files={'file': ('carriers.xlsx', workbook_bytes(rows), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')}, headers=t[role])


def sample(code='IMPORT-01', region='美国西部', mode='美森快船'):
    return [code, '导入承运商', 'manual', '张三', '0013800000000', '启用', '备注', region, mode, '双清包税', 1, 15, 2, 3]


def test_carrier_template_download_and_permissions(env):
    c, t, _ = env
    response = c.get('/api/carriers/import-template', headers=t['operator'])
    assert response.status_code == 200
    wb = load_workbook(io.BytesIO(response.content))
    assert list(next(wb['导入数据'].values)) == list(FIELDS.values())
    assert set(wb.sheetnames) == {'导入数据', '填写说明', '示例（不导入）', '下拉选项'}
    assert wb['下拉选项'].sheet_state == 'hidden'
    assert not any(v is not None for row in list(wb['导入数据'].values)[1:] for v in row)
    assert wb['导入数据'].freeze_panes == 'C2'
    assert len(wb['导入数据'].data_validations.dataValidation) == 8
    assert c.get('/api/carriers/import-template', headers=t['viewer']).status_code == 403
    assert upload(c, t, [sample()], 'finance').status_code == 403
    assert upload(c, t, []).status_code == 400


def test_carrier_import_create_merge_preserve_and_idempotency(env):
    c, t, f = env
    second = sample(region='墨西哥', mode='空运经济')
    second[1:7] = [None]*6
    response = upload(c, t, [sample(), second])
    assert response.status_code == 200, response.text
    assert response.json() == {'created': 1, 'updated': 0, 'services_added': 2, 'services_updated': 0}
    response = upload(c, t, [sample(), second])
    assert response.json() == {'created': 0, 'updated': 1, 'services_added': 0, 'services_updated': 2}
    update = sample()
    update[1:7] = ['新名称', None, None, None, '停用', None]
    update[11] = 21.5
    response = upload(c, t, [update])
    assert response.status_code == 200, response.text
    with f() as db:
        carrier = db.scalar(select(Carrier).where(Carrier.code == 'IMPORT-01'))
        assert carrier.data['name'] == '新名称'
        assert carrier.data['active'] is False
        assert carrier.data['phone'] == '0013800000000'
        assert carrier.data['contact'] == '张三'
        assert len(carrier.data['services']) == 2
        assert carrier.data['services'][0]['transit_days'] == 21.5
        assert carrier.data['services'][1]['region'] == '墨西哥'
        assert db.scalar(select(Audit).where(Audit.action == '导入承运商及清关时效'))
    assert upload(c, t, [['IMPORT-01', None, None, '李四']]).status_code == 200
    assert upload(c, t, [['BASIC-ONLY', '仅资料']]).status_code == 200


@pytest.mark.parametrize('field,value', [(7, '美国'), (8, '未知物流'), (10, 0), (11, -1), (12, '无效'), (9, None), (0, 123), (4, 123), (5, '否'), (1, '=1+1')])
def test_invalid_carrier_rows_are_atomic(env, field, value):
    c, t, f = env
    bad = sample('BAD')
    bad[field] = value
    response = upload(c, t, [sample('GOOD'), bad])
    assert response.status_code == 422, response.text
    assert any(error['line'] == 3 for error in response.json()['errors'])
    with f() as db:
        assert db.scalar(select(Carrier).where(Carrier.code == 'GOOD')) is None


def test_duplicate_service_and_metadata_conflict(env):
    c, t, _ = env
    assert upload(c, t, [sample(), sample()]).status_code == 422
    other = sample(region='墨西哥')
    other[1] = '冲突名称'
    assert upload(c, t, [sample(), other]).status_code == 422
    assert upload(c, t, [['MISSING-NAME']]).status_code == 422


def test_existing_carrier_and_services_unchanged_on_invalid_batch(env):
    c, t, f = env
    with f() as db:
        before = copy.deepcopy(db.get(Carrier, 1).data)
    good = ['CZ', '不应保存的新名称']
    bad = sample('INVALID')
    bad[11] = 0
    assert upload(c, t, [good, bad]).status_code == 422
    with f() as db:
        assert db.get(Carrier, 1).data == before


def test_bad_files_and_headers(env):
    c, t, _ = env
    assert c.post('/api/carriers/import', files={'file': ('bad.xlsx', b'broken')}, headers=t['operator']).status_code == 400
    wb = template_workbook()
    wb['导入数据']['A1'] = '错误表头'
    data = io.BytesIO()
    wb.save(data)
    assert c.post('/api/carriers/import', files={'file': ('bad.xlsx', data.getvalue())}, headers=t['operator']).status_code == 400
