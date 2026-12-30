"""Carrier workbook contract, template, and atomic merge validation."""
import copy
import io
import zipfile

from fastapi import HTTPException
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.workbook.properties import CalcProperties
from openpyxl.workbook.defined_name import DefinedName
from pydantic import ValidationError
from sqlalchemy import select

from .db import Carrier
from .domain import audit, fail
from .schemas import CarrierIn, ServiceIn


FIELDS = {
    'code': '承运商编码', 'name': '承运商名称', 'provider': '接口类型',
    'contact': '联系人', 'phone': '联系电话', 'active': '启用状态', 'notes': '承运商备注',
    'region': '国家地区', 'mode': '物流方式', 'customs': '清关方式',
    'departure_days': '发出时效（天）', 'transit_days': '运输时效（天）',
    'clearance_days': '清关时效（天）', 'delivery_days': '派送时效（天）',
}
META = list(FIELDS)[:7]
SERVICE = list(FIELDS)[7:]
REGIONS = ['美国西部', '美国中部', '美国东部', '墨西哥']
MODES = ['美森快船', '美森加班', '普船', '以星快船', '空运经济', '空运快线', '经济普船', '限时达', '空运']


def template_workbook(config=None):
    from .business_config import active_names
    regions = active_names(config, 'regions') if config else REGIONS
    modes = active_names(config, 'modes') if config else MODES
    wb = Workbook()
    ws = wb.active
    ws.title = '导入数据'
    ws.append(list(FIELDS.values()))
    ws.freeze_panes = 'C2'
    ws.auto_filter.ref = 'A1:N201'
    ws.sheet_view.showGridLines = False
    widths = [20, 24, 16, 16, 22, 14, 32, 18, 18, 20, 20, 20, 20, 20]
    for column, width in zip('ABCDEFGHIJKLMN', widths):
        ws.column_dimensions[column].width = width
    for row in ws.iter_rows(min_row=1, max_row=201, max_col=14):
        for cell in row:
            cell.font = Font(name='Microsoft YaHei', size=10, color='243746')
            cell.alignment = Alignment(vertical='center', horizontal='left')
            if cell.row == 1:
                cell.fill = PatternFill('solid', fgColor='EDF3F6')
                cell.font = Font(name='Microsoft YaHei', size=10, bold=True, color='243746')
                cell.alignment = Alignment(vertical='center', horizontal='center')
            else:
                cell.fill = PatternFill('solid', fgColor='FFF9E8')
                cell.number_format = '0.##' if cell.column >= 11 else '@'
        ws.row_dimensions[row[0].row].height = 22 if row[0].row == 1 else 18
    choices_sheet = wb.create_sheet('下拉选项')
    choices_sheet.sheet_state = 'hidden'
    for column, choices in [('C', ['manual', 'czgj', 'huoxing']), ('F', ['启用', '停用']), ('H', regions), ('I', modes)]:
        for index, value in enumerate(choices, 1):
            choices_sheet[f'{column}{index}'] = value
        name = f'Options_{column}'
        wb.defined_names.add(DefinedName(name, attr_text=f"'下拉选项'!${column}$1:${column}${max(1, len(choices))}"))
        dv = DataValidation(type='list', formula1=name, allow_blank=True)
        dv.errorTitle, dv.error = '选项无效', '请从下拉列表选择'
        dv.showErrorMessage = True
        ws.add_data_validation(dv)
        dv.add(f'{column}2:{column}5001')
    for column in 'KLMN':
        dv = DataValidation(type='decimal', operator='greaterThan', formula1=0, allow_blank=True)
        dv.errorTitle, dv.error = '时效无效', '请输入大于0的天数，可使用小数'
        dv.showErrorMessage = True
        ws.add_data_validation(dv)
        dv.add(f'{column}2:{column}5001')
    instructions = wb.create_sheet('填写说明')
    instructions.append(['项目', '填写要求'])
    for item in [
        ('导入范围', '只读取“导入数据”工作表。模板无业务数据，示例不会导入。请保留表头，从第2行填写。'),
        ('一行含义', '每行填写一个承运商的一条清关时效；同一承运商多条时效使用相同编码分行填写。'),
        ('承运商编码', '每行必填，作为新增或更新的唯一标识。编码、联系电话使用文本格式，保留前导零。'),
        ('承运商名称', '新增必填；同一编码只需在一行填写。重复填写的信息必须一致。'),
        ('接口类型', 'manual=人工维护，czgj=创展，huoxing=火星。新增留空默认manual；更新留空保留原值。'),
        ('启用状态', '启用或停用。新增留空默认启用；更新留空保留原值。'),
        ('可选信息', '联系人、联系电话、承运商备注留空时保留原值；本导入不清空已有资料。'),
        ('地区及物流方式', '选项来自业务配置。物流方式可填内部名称，或已配置映射的承运商服务名称。清关方式必填。'),
        ('时效天数', '填写正数，可使用小数。国家地区、物流方式、清关方式及四段时效必须一起填写。'),
        ('只维护资料', '可将全部7个时效字段留空，仅更新承运商资料。'),
        ('更新时效', '以承运商编码＋国家地区＋物流方式＋清关方式匹配。相同组合更新四段天数，新组合新增。'),
        ('保留数据', '未在文件中列出的时效保留；历史运单及其时效快照不修改。'),
        ('错误处理', '单次最多5000行、文件不超过5MB。不接受公式；任一错误导致整批不保存，按提示行号修正。'),
    ]:
        instructions.append(item)
    example = wb.create_sheet('示例（不导入）')
    example.append(list(FIELDS.values()))
    example.append(['DEMO-CARRIER', '示例承运商', 'manual', '张三', '0013800000000', '启用', '示例资料', '美国西部', '美森快船', '双清包税', 1, 15, 2, 3])
    example.append(['DEMO-CARRIER', None, None, None, None, None, None, '墨西哥', '空运经济', '双清包税', 1, 7, 2, 2])
    for sheet in [instructions, example]:
        sheet.sheet_view.showGridLines = False
        sheet.freeze_panes = 'A2'
        for row in sheet:
            for cell in row:
                cell.font = Font(name='Microsoft YaHei', size=10, bold=cell.row == 1)
                cell.alignment = Alignment(vertical='center', wrap_text=True)
                if cell.row == 1:
                    cell.fill = PatternFill('solid', fgColor='EDF3F6')
            sheet.row_dimensions[row[0].row].height = 38 if sheet == instructions else 24
        for column, width in zip('ABCDEFGHIJKLMN', widths):
            sheet.column_dimensions[column].width = width
    instructions.column_dimensions['A'].width = 22
    instructions.column_dimensions['B'].width = 110
    wb.calculation = CalcProperties(calcMode='autoNoTable', iterate=True, iterateCount=100, iterateDelta=0.001)
    return wb


def parse_workbook(content):
    if len(content) > 5*1024*1024:
        fail('Excel文件不可超过5MB')
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as z:
            if sum(i.file_size for i in z.infolist()) > 50*1024*1024:
                fail('Excel解压内容过大')
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
    except HTTPException:
        raise
    except Exception:
        fail('Excel文件无效，请使用提供的xlsx模板')
    try:
        if '导入数据' not in wb.sheetnames:
            fail('缺少“导入数据”工作表，请下载最新模板')
        rows = wb['导入数据'].iter_rows(values_only=True)
        headers = next(rows, ())
        if list(headers[:len(FIELDS)]) != list(FIELDS.values()) or any(v is not None for v in headers[len(FIELDS):]):
            fail('表头不正确，请下载最新模板')
        groups, errors = {}, []
        for line, row in enumerate(rows, 2):
            if line > 5001:
                fail('单次最多导入5000行')
            if not any(v is not None and str(v).strip() for v in row):
                continue
            try:
                if any(isinstance(v, str) and v.startswith('=') for v in row):
                    raise ValueError('不接受公式，请粘贴为数值或文本')
                if any(v is not None for v in row[len(FIELDS):]):
                    raise ValueError('存在模板以外的字段')
                d = {k: v.strip() if isinstance(v, str) else v for k, v in zip(FIELDS, row) if v is not None and str(v).strip()}
                code = d.get('code')
                if not isinstance(code, str):
                    raise ValueError('承运商编码必填且必须为文本格式')
                if 'phone' in d:
                    if not isinstance(d['phone'], str):
                        raise ValueError('联系电话请使用文本格式，以保留前导零')
                if 'active' in d:
                    if d['active'] not in ('启用', '停用'):
                        raise ValueError('启用状态只能填写启用或停用')
                    d['active'] = d['active'] == '启用'
                service = None
                if any(k in d for k in SERVICE):
                    if any(k not in d for k in SERVICE):
                        raise ValueError('请完整填写国家地区、物流方式、清关方式及四段时效')
                    service = ServiceIn.model_validate({k: d[k] for k in SERVICE}).model_dump()
                group = groups.setdefault(code, {'line': line, 'meta': {'code': code}, 'services': {}})
                for key in META:
                    if key in d and key in group['meta'] and group['meta'][key] != d[key]:
                        raise ValueError(f'同一承运商的{FIELDS[key]}不一致')
                if service:
                    key = (service['region'], service['mode'], service['customs'])
                    if key in group['services']:
                        raise ValueError('文件内国家地区、物流方式和清关方式组合重复')
                    group['services'][key] = service
                group['meta'].update({k: d[k] for k in META if k in d})
            except (ValueError, ValidationError) as exc:
                errors.append({'line': line, 'message': str(exc).split('For further')[0][:500]})
        if not groups and not errors:
            fail('没有可导入的数据，请在“导入数据”工作表填写资料')
        return groups, errors
    except HTTPException:
        raise
    except Exception:
        fail('Excel内容无法读取，请使用提供的xlsx模板')
    finally:
        wb.close()


def import_carriers(db, content, actor):
    from .business_config import normalize_services, get_config, active_names
    groups, errors = parse_workbook(content)
    prepared = []
    for code, group in groups.items():
        try:
            existing = db.scalar(select(Carrier).where(Carrier.code == code).with_for_update())
            before = copy.deepcopy(existing.data) if existing else {}
            incoming_services = list(group['services'].values())
            config = get_config(db)
            if any(s['region'] not in active_names(config, 'regions') for s in incoming_services):
                raise ValueError('国家地区未在业务配置中启用')
            incoming_services = normalize_services(db, incoming_services, existing.id if existing else None, before.get('services', []))
            data = {**before, **group['meta']}
            data.setdefault('services', [])
            services = copy.deepcopy(data['services'])
            added, updated = 0, 0
            for incoming in incoming_services:
                key = (incoming['region'], incoming['mode'], incoming['customs'])
                found = [i for i, s in enumerate(services) if (s.get('region', ''), s['mode'], s['customs']) == key]
                if len(found) > 1:
                    raise ValueError('已有时效组合重复，请先在承运商资料中核对')
                if found:
                    services[found[0]] = incoming
                    updated += 1
                else:
                    services.append(incoming)
                    added += 1
            # Validate metadata independently, preserving legacy service names and snapshots.
            body = CarrierIn.model_validate({k: v for k, v in {**data, 'services': []}.items() if k in CarrierIn.model_fields})
            data = {**before, **body.model_dump(exclude={'code', 'services'}), 'services': services}
            prepared.append((code, existing, before, data, added, updated))
        except (ValueError, ValidationError, HTTPException) as exc:
            errors.append({'line': group['line'], 'message': str(exc.detail if isinstance(exc, HTTPException) else exc).split('For further')[0][:500]})
    if errors:
        return None, errors
    result = {'created': 0, 'updated': 0, 'services_added': 0, 'services_updated': 0}
    for code, existing, before, data, added, updated in prepared:
        carrier = existing or Carrier(code=code, data=data)
        carrier.data = data
        db.add(carrier)
        db.flush()
        result['updated' if existing else 'created'] += 1
        result['services_added'] += added
        result['services_updated'] += updated
        audit(db, actor, '导入承运商及清关时效', f'carrier:{carrier.id}', before or None, data)
    return result, []
