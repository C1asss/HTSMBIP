import os, uuid, sys, mimetypes, json, hashlib, re
from xml.sax.saxutils import escape as xml_escape
from datetime import datetime, date
from collections import defaultdict
from flask import (Flask, render_template, request, redirect, url_for, jsonify,
                   send_from_directory, flash, abort, session, g, Response, has_request_context, make_response)
from werkzeug.security import generate_password_hash, check_password_hash
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.exc import IntegrityError
from upload_optimizer import save_optimized_upload as _save_optimized_upload, DEFAULT_COMPRESSION, COMPRESSION_RANGES, validate_compression, ghostscript_executable

BASE = os.path.abspath(os.path.dirname(__file__))
app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get('SECRET_KEY', 'change-me'),
    SQLALCHEMY_DATABASE_URI='sqlite:///' + os.path.join(BASE, 'trade.db'),
    UPLOAD_DIR=os.path.join(BASE, 'uploads'),
    MAX_CONTENT_LENGTH=100 * 1024 * 1024)
os.makedirs(app.config['UPLOAD_DIR'], exist_ok=True)
db = SQLAlchemy(app)

STATUS = ['草稿', '执行中', '已完成', '已终止']
CATS = ['合同正本', '发票', '提单/运单', '报关单', '付款凭证', '质检报告', '其他']
KIND = {'supplier': '供应商', 'customer': '客户'}  # 服务商（仓储/运输）已并入供应商
DIR = {'purchase': '采购', 'sales': '销售', 'warehouse': '仓储', 'transport': '运输'}
INV_STATUS = ['待开票', '已开票', '已作废']
STAGES = ['预付款', '进度款', '尾款', '全款']
METHODS = ['电汇T/T', '信用证L/C', '银行承兑', '现金', '其他']
ROLES = {'admin': '管理员', 'manager': '管理人员', 'staff': '业务员', 'viewer': '只读'}
REFUND_REASONS = ['质量原因', '实际吨数差异', '价格调整', '运输损耗', '合同变更或取消', '其他']
CODE_DATES = {'': '不含日期', 'YYYY': '年（2026）', 'YYYYMM': '年月（202611）', 'YYYYMMDD': '年月日（20261120）'}
LOGO_W, LOGO_H, LOGO_SHOW_W, LOGO_SHOW_H = 240, 80, 96, 34
REGION_DATA = 'cn-division 2026.0.1（2026-09 发布，npm 上的最新版本），县级单位 2935 个'
IMG_EXT = ('.png', '.jpg', '.jpeg', '.gif', '.webp')
VERSION = '2.8.13'
DEFAULT_COMPANY = '新疆鸿途商贸物流有限责任公司'
MENUS = [  # (key, href, 名称, 上级key)
    ('dashboard', '/', '仪表盘', None), ('graph', '/graph', '购销关系图', None), ('projects', '/projects', '项目管理', None),
    ('contracts', '/contracts', '合同管理', None),
    ('master', None, '主数据', None), ('customer', '/partners/customer', '客户', 'master'), ('supplier', '/partners/supplier', '供应商', 'master'),
    ('cargos', '/cargos', '货物', 'master'),
    ('assets', '/assets', '资产管理', None), ('bi', None, '企业信息系统', None), ('bi-overview', '/enterprise', '经营分析中心', 'bi'), ('bi-annual', '/enterprise/annual', '年度经营总结', 'bi'), ('bi-projects', '/enterprise/projects', '项目盈利分析', 'bi'), ('bi-partners', '/enterprise/partners', '客户供应商分析', 'bi'), ('bi-cash', '/enterprise/cash', '资金与账款分析', 'bi'), ('bi-assets', '/enterprise/assets', '资产分析报表', 'bi'), ('shipments', '/shipments', '物流运输', None), ('express', '/expresses', '快递记录', None),
    ('finance', None, '财务管理', None), ('ar', '/finance-module/ar', '应收管理', 'finance'), ('ap', '/finance-module/ap', '应付管理', 'finance'), ('invoices', '/invoices', '发票管理', 'finance'), ('finance-analysis', '/finance-analysis', '财务分析', 'finance'),
    ('archive', None, '档案管理', None), ('files', '/files', '业务档案', 'archive'),
    ('vouchers', '/vouchers', '业务凭证', 'archive'), ('categories', '/categories', '档案类别', 'archive'), ('help', '/help', '帮助中心', None), ('screen', '/screen', '数据大屏', None)]
CITIES = {  # 数据大屏地图可用的城市库（经度, 纬度）
    '乌鲁木齐': (87.62, 43.82), '喀什': (75.99, 39.47), '伊宁': (81.33, 43.92), '霍尔果斯': (80.42, 44.21), '阿拉山口': (82.57, 45.17),
    '塔城': (82.98, 46.75), '库尔勒': (86.15, 41.77), '哈密': (93.51, 42.83), '吐鲁番': (89.19, 42.95), '阿克苏': (80.26, 41.17),
    '和田': (79.92, 37.11), '昌吉': (87.31, 44.01), '石河子': (86.08, 44.31), '克拉玛依': (84.89, 45.58), '博乐': (82.07, 44.90),
    '阿勒泰': (88.14, 47.85), '阿图什': (76.17, 39.72), '吐尔尕特': (75.35, 40.52), '红其拉甫': (75.42, 37.00),
    '兰州': (103.83, 36.06), '敦煌': (94.66, 40.14), '酒泉': (98.49, 39.73), '西安': (108.94, 34.34), '郑州': (113.62, 34.75),
    '北京': (116.41, 39.90), '天津': (117.20, 39.08), '上海': (121.47, 31.23), '广州': (113.26, 23.13), '深圳': (114.06, 22.54),
    '杭州': (120.15, 30.27), '南京': (118.80, 32.06), '成都': (104.07, 30.57), '重庆': (106.55, 29.56), '武汉': (114.31, 30.59),
    '青岛': (120.38, 36.07), '大连': (121.62, 38.92), '宁波': (121.55, 29.87), '厦门': (118.09, 24.48), '义乌': (120.07, 29.31),
    '满洲里': (117.38, 49.60), '二连浩特': (111.98, 43.65), '哈尔滨': (126.63, 45.75), '沈阳': (123.43, 41.80),
    '济南': (117.00, 36.65), '合肥': (117.28, 31.86), '长沙': (112.94, 28.23), '南昌': (115.86, 28.68), '福州': (119.30, 26.07),
    '昆明': (102.83, 25.02), '贵阳': (106.63, 26.65), '南宁': (108.37, 22.82), '石家庄': (114.51, 38.04), '太原': (112.55, 37.87),
    '呼和浩特': (111.67, 40.82), '银川': (106.23, 38.49), '西宁': (101.78, 36.62), '拉萨': (91.13, 29.65), '海口': (110.35, 20.02),
    '长春': (125.32, 43.88), '无锡': (120.31, 31.49), '苏州': (120.58, 31.30), '东莞': (113.75, 23.02), '烟台': (121.45, 37.46),
    '连云港': (119.22, 34.60)}
REGIONS, NAME_IDX, CITY_NAMES = {}, {}, []  # 全国行政区划（省/市/县）及中心坐标，来自 static/vendor/regions.json
try:
    for _pv in json.load(open(os.path.join(BASE, 'static', 'vendor', 'regions.json'), encoding='utf-8')):
        NAME_IDX.setdefault(_pv[1], (_pv[2], _pv[3]))
        for _ct in _pv[4]:
            NAME_IDX.setdefault(_ct[1], (_ct[2], _ct[3])); CITY_NAMES.append(_ct[1])
            for _ar in _ct[4]:
                REGIONS[_ar[0]] = {'p': _pv[1], 'c': _ct[1], 'a': _ar[1], 'lng': _ar[2], 'lat': _ar[3], 'clng': _ct[2], 'clat': _ct[3]}
                NAME_IDX.setdefault(_ar[1], (_ar[2], _ar[3]))
except (OSError, ValueError):
    pass
CITY_LIST = list(dict.fromkeys(list(CITIES) + CITY_NAMES))


def find_coord(name):
    return CITIES.get(name) or NAME_IDX.get(name)


def apply_region(p, code):
    r = REGIONS.get(code)
    if not r:
        return False
    p.province, p.city, p.county, p.region_code, p.lng, p.lat = r['p'], r['c'], r['a'], code, r['lng'], r['lat']
    return True
SHIP_STATUS = ['待发运', '运输中', '已到达', '异常']
PSTATUS = ['筹备中', '进行中', '已完成', '已终止']


class Partner(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    kind = db.Column(db.String(10), nullable=False)  # supplier / customer
    name = db.Column(db.String(120), nullable=False)
    contact = db.Column(db.String(60)); phone = db.Column(db.String(40))
    email = db.Column(db.String(80)); country = db.Column(db.String(40))
    address = db.Column(db.String(200)); note = db.Column(db.Text)
    city = db.Column(db.String(30)); logo = db.Column(db.String(80))
    province = db.Column(db.String(30)); county = db.Column(db.String(40)); region_code = db.Column(db.String(12))
    lng = db.Column(db.Float); lat = db.Column(db.Float)
    credit_code = db.Column(db.String(30)); code = db.Column(db.String(12)); mail_address = db.Column(db.String(200))
    bank_name = db.Column(db.String(255))
    bank_account = db.Column(db.String(255))
    bank_branch = db.Column(db.String(255))
    taxpayer_type = db.Column(db.String(255))
    invoice_title = db.Column(db.String(255))
    invoice_tax_no = db.Column(db.String(255))
    invoice_address = db.Column(db.String(255))
    invoice_phone = db.Column(db.String(255))
    invoice_bank = db.Column(db.String(255))
    invoice_account = db.Column(db.String(255))
    settlement_currency = db.Column(db.String(255))
    payment_terms = db.Column(db.String(255))
    credit_limit = db.Column(db.Numeric(18, 2))
    opening_balance = db.Column(db.Numeric(18, 2))
    finance_note = db.Column(db.Text)
    docs = db.relationship('PartnerDoc', backref='partner', cascade='all, delete-orphan')
    contracts = db.relationship('Contract', backref='partner')

    def to_dict(self):
        r = {k: getattr(self, k) or '' for k in ('id', 'name', 'contact', 'phone', 'email', 'country', 'city', 'province', 'county', 'region_code', 'credit_code', 'code', 'address', 'mail_address', 'note', 'bank_name', 'bank_account', 'bank_branch', 'taxpayer_type', 'invoice_title', 'invoice_tax_no', 'invoice_address', 'invoice_phone', 'invoice_bank', 'invoice_account', 'settlement_currency', 'payment_terms', 'credit_limit', 'opening_balance', 'finance_note')}
        r['docs'] = [{'id': x.id, 'title': x.title, 'name': x.name} for x in self.docs]
        return r

    @property
    def full_address(self):
        parts = []
        for x in (self.province, self.city, self.county, self.address):
            if x and x not in parts:
                parts.append(x)
        return ''.join(parts)

    @property
    def mains(self):
        return scope([c for c in self.contracts if not c.parent_id])

    @property
    def total(self):
        return sum(c.eff for c in self.mains)


class Contract(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    no = db.Column(db.String(60), unique=True, nullable=False)
    title = db.Column(db.String(160), nullable=False)
    direction = db.Column(db.String(10), nullable=False)  # purchase / sales
    partner_id = db.Column(db.Integer, db.ForeignKey('partner.id'))
    parent_id = db.Column(db.Integer, db.ForeignKey('contract.id'))  # 主合同
    link_id = db.Column(db.Integer, db.ForeignKey('contract.id'))    # 销售合同对应的采购合同
    amount = db.Column(db.Float, default=0)
    currency = db.Column(db.String(8), default='CNY')
    rate = db.Column(db.Float, default=1)  # 折人民币汇率
    due_date = db.Column(db.Date)
    sign_date = db.Column(db.Date)
    status = db.Column(db.String(10), default='执行中')
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'))
    cargo_id = db.Column(db.Integer, db.ForeignKey('cargo.id'))
    logo = db.Column(db.String(80))
    sys_code = db.Column(db.String(40)); created_by = db.Column(db.Integer); qty = db.Column(db.Float, default=0)  # 合同数量（吨）
    note = db.Column(db.Text)
    children = db.relationship('Contract', foreign_keys=[parent_id],
                               backref=db.backref('parent', remote_side=[id]))
    link = db.relationship('Contract', foreign_keys=[link_id], remote_side=[id])
    files = db.relationship('Attachment', backref='contract', cascade='all, delete-orphan')
    invoices = db.relationship('Invoice', backref='contract', cascade='all, delete-orphan')
    payments = db.relationship('Payment', backref='contract', cascade='all, delete-orphan')
    shipments = db.relationship('Shipment', backref='contract', cascade='all, delete-orphan')
    expresses = db.relationship('Express', backref='contract', cascade='all, delete-orphan')
    refunds = db.relationship('Refund', backref='contract', cascade='all, delete-orphan')
    project = db.relationship('Project', backref='contracts')
    cargo = db.relationship('Cargo')
    items = db.relationship('ContractItem', backref='contract', cascade='all, delete-orphan', order_by='ContractItem.position')

    @property
    def cny(self):
        return (self.amount or 0) * (self.rate or 1)

    @property
    def eff(self):  # 有子合同时按子合同汇总，避免重复计算
        return sum(c.cny for c in self.children) if self.children else self.cny

    @property
    def eff_qty(self):  # 有子合同时按子合同汇总
        return sum(c.qty or 0 for c in self.children) if self.children else (self.qty or 0)

    @property
    def is_out(self):  # 采购/仓储/运输为付款方向，销售为回款方向
        return self.direction != 'sales'

    @property
    def paid_gross(self):  # 累计付款(采购)/回款(销售)毛额，含子合同，折人民币
        return sum(p.amount * (x.rate or 1) for x in [self] + list(self.children) for p in x.payments)

    @property
    def refunded(self):  # 累计退款，含子合同，折人民币
        return sum(r.amount * (x.rate or 1) for x in [self] + list(self.children) for r in x.refunds)

    @property
    def paid(self):  # 净额 = 付款/回款 - 退款
        return self.paid_gross - self.refunded

    @property
    def invoiced(self):  # 累计已开票金额，含子合同
        return sum(i.amount * (x.rate or 1) for x in [self] + list(self.children) for i in x.invoices if i.status == '已开票')


class Attachment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'))
    name = db.Column(db.String(255)); stored = db.Column(db.String(80))
    size = db.Column(db.Integer); category = db.Column(db.String(20))
    uploaded = db.Column(db.DateTime, default=datetime.now)


class Invoice(db.Model):  # 采购合同=进项发票，销售合同=销项发票
    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'))
    no = db.Column(db.String(60)); amount = db.Column(db.Float, default=0); tax = db.Column(db.Float, default=0); tax_rate = db.Column(db.Float)
    file_name = db.Column(db.String(255)); file_stored = db.Column(db.String(80))
    issue_date = db.Column(db.Date); status = db.Column(db.String(10), default='已开票'); note = db.Column(db.String(200))

    @property
    def cny(self):
        return (self.amount or 0) * (self.contract.rate or 1)

    def to_dict(self):
        return {'id': self.id, 'no': self.no or '', 'amount': self.amount or 0, 'tax_rate': 13 if self.tax_rate is None else self.tax_rate,
                'issue_date': self.issue_date.isoformat() if self.issue_date else '', 'status': self.status or '已开票'}


class Payment(db.Model):  # 采购合同=付款，销售合同=回款
    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'))
    pay_date = db.Column(db.Date); amount = db.Column(db.Float, default=0)
    stage = db.Column(db.String(10)); method = db.Column(db.String(20)); ref = db.Column(db.String(80)); note = db.Column(db.String(200))

    @property
    def cny(self):
        return (self.amount or 0) * (self.contract.rate or 1)

    def to_dict(self):
        return {'id': self.id, 'pay_date': self.pay_date.isoformat() if self.pay_date else '', 'amount': self.amount or 0, 'stage': self.stage or '', 'method': self.method or '', 'ref': self.ref or ''}


class Refund(db.Model):  # 退款：采购类合同=对方退还给我们，销售合同=我们退还给客户
    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'))
    refund_date = db.Column(db.Date); amount = db.Column(db.Float, default=0)
    reason = db.Column(db.String(30)); method = db.Column(db.String(20)); ref = db.Column(db.String(80)); note = db.Column(db.String(200))

    @property
    def cny(self):
        return (self.amount or 0) * (self.contract.rate or 1)

    def to_dict(self):
        return {'id': self.id, 'refund_date': self.refund_date.isoformat() if self.refund_date else '', 'amount': self.amount or 0, 'reason': self.reason or '', 'method': self.method or '',
                'ref': self.ref or '', 'note': self.note or ''}


class HsCode(db.Model):  # 海关商品编码库
    code = db.Column(db.String(12), primary_key=True)
    name = db.Column(db.String(300))


class Express(db.Model):  # 合同快递（邮寄）记录
    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'))
    company = db.Column(db.String(40)); tracking_no = db.Column(db.String(40)); receiver = db.Column(db.String(40))
    destination = db.Column(db.String(120)); fee = db.Column(db.Float, default=0); days = db.Column(db.Integer, default=0)
    sent_date = db.Column(db.Date); content = db.Column(db.String(200)); note = db.Column(db.String(200))
    expect_return = db.Column(db.Boolean, default=False)
    return_tracking_no = db.Column(db.String(100))
    attachment_name = db.Column(db.String(255))
    attachment_stored = db.Column(db.String(80))

    def to_dict(self):
        return {'id': self.id, 'contract_id': self.contract_id, 'company': self.company or '', 'tracking_no': self.tracking_no or '',
                'receiver': self.receiver or '', 'destination': self.destination or '', 'fee': self.fee or 0, 'days': self.days or 0,
                'sent_date': self.sent_date.isoformat() if self.sent_date else '', 'content': self.content or '', 'note': self.note or '', 'expect_return': bool(self.expect_return), 'return_tracking_no': self.return_tracking_no or '', 'attachment_name': self.attachment_name or ''}


class PartnerDoc(db.Model):  # 客户/供应商尽职资料
    id = db.Column(db.Integer, primary_key=True)
    partner_id = db.Column(db.Integer, db.ForeignKey('partner.id'))
    title = db.Column(db.String(60)); name = db.Column(db.String(255)); stored = db.Column(db.String(80))
    size = db.Column(db.Integer); uploaded = db.Column(db.DateTime, default=datetime.now)


class Cargo(db.Model):  # 货物
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30)); name = db.Column(db.String(60), nullable=False); spec = db.Column(db.String(80))
    unit = db.Column(db.String(8), default='吨'); hs_code = db.Column(db.String(20)); origin = db.Column(db.String(40))
    price = db.Column(db.Float, default=0); image = db.Column(db.String(80)); note = db.Column(db.String(200))
    hs_name = db.Column(db.String(300))


class ContractItem(db.Model):
    __tablename__ = 'contract_item'
    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), nullable=False, index=True)
    position = db.Column(db.Integer, default=0)
    cargo_id = db.Column(db.Integer, db.ForeignKey('cargo.id'))
    name = db.Column(db.String(160), nullable=False)
    spec = db.Column(db.String(120))
    quantity = db.Column(db.Numeric(18, 3), default=0)
    unit = db.Column(db.String(24), default='吨')
    unit_price = db.Column(db.Numeric(18, 4), default=0)
    cargo = db.relationship('Cargo')


class Setting(db.Model):
    key = db.Column(db.String(40), primary_key=True)
    value = db.Column(db.Text)


class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(40)); role = db.Column(db.String(10), default='staff')
    pw = db.Column(db.String(200)); active = db.Column(db.Boolean, default=True)


class ArchiveCategory(db.Model):  # 自定义业务档案类别
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(30), unique=True, nullable=False)


class Voucher(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    no = db.Column(db.String(64), unique=True, nullable=False)
    voucher_date = db.Column(db.Date, nullable=False)
    kind = db.Column(db.String(30), default='业务凭证')
    summary = db.Column(db.String(240), nullable=False)
    amount = db.Column(db.Numeric(18, 2), default=0)
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'))
    note = db.Column(db.Text)
    created_by = db.Column(db.Integer)
    created_at = db.Column(db.DateTime, default=datetime.now)
    contracts = db.relationship('Contract', secondary='voucher_contract', lazy='select')
    invoices = db.relationship('Invoice', secondary='voucher_invoice', lazy='select')
    files = db.relationship('VoucherFile', backref='voucher', cascade='all, delete-orphan')

class VoucherContract(db.Model):
    __tablename__ = 'voucher_contract'
    voucher_id = db.Column(db.Integer, db.ForeignKey('voucher.id', ondelete='CASCADE'), primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'), primary_key=True)

class VoucherInvoice(db.Model):
    __tablename__ = 'voucher_invoice'
    voucher_id = db.Column(db.Integer, db.ForeignKey('voucher.id', ondelete='CASCADE'), primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey('invoice.id'), primary_key=True)

class VoucherFile(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    voucher_id = db.Column(db.Integer, db.ForeignKey('voucher.id'), nullable=False)
    name = db.Column(db.String(255), nullable=False)
    stored = db.Column(db.String(80), nullable=False)
    uploaded = db.Column(db.DateTime, default=datetime.now)

class FixedAsset(db.Model):
    __tablename__ = 'fixed_asset'
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(60), unique=True, nullable=False)
    name = db.Column(db.String(160), nullable=False)
    category = db.Column(db.String(60), default='办公设备')
    department = db.Column(db.String(80))
    custodian = db.Column(db.String(80))
    location = db.Column(db.String(160))
    purchase_date = db.Column(db.Date)
    original_value = db.Column(db.Numeric(18, 2), default=0)
    residual_rate = db.Column(db.Float, default=5)
    useful_life = db.Column(db.Integer, default=60)  # months
    status = db.Column(db.String(20), default='在用')
    project_id = db.Column(db.Integer, db.ForeignKey('project.id'))
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'))
    note = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.now)

    def depreciation(self, at=None):
        at = at or date.today()
        if not self.purchase_date or self.purchase_date > at:
            return 0.0
        months = (at.year - self.purchase_date.year)*12 + at.month - self.purchase_date.month
        # 次月开始折旧；停用/处置不自动判断历史停用日期，需由财务复核
        months = max(0, min(months, self.useful_life or 1))
        return round(float(self.original_value or 0) * (1-min(max(self.residual_rate or 0,0),100)/100) * months/max(self.useful_life or 1,1), 2)

class Project(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(40), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False); manager = db.Column(db.String(40))
    status = db.Column(db.String(10), default='进行中'); start_date = db.Column(db.Date); end_date = db.Column(db.Date)
    note = db.Column(db.Text)

    @property
    def mains(self):
        return scope([c for c in self.contracts if not c.parent_id])

    def stats(self):
        m = self.mains
        f = lambda ds: sum(c.eff for c in m if c.direction in ds)
        sales, pur, wh, tr = f(['sales']), f(['purchase']), f(['warehouse']), f(['transport'])
        return dict(sales=sales, purchase=pur, warehouse=wh, transport=tr, cost=pur + wh + tr, margin=sales - pur - wh - tr,
                    recv=sum(c.paid for c in m if not c.is_out), out=sum(c.paid for c in m if c.is_out))


class Shipment(db.Model):  # 物流运输记录
    id = db.Column(db.Integer, primary_key=True)
    contract_id = db.Column(db.Integer, db.ForeignKey('contract.id'))
    waybill = db.Column(db.String(40)); plate = db.Column(db.String(20)); driver = db.Column(db.String(30)); phone = db.Column(db.String(30))
    carrier = db.Column(db.String(80)); origin = db.Column(db.String(80)); destination = db.Column(db.String(80))
    cargo = db.Column(db.String(60)); qty = db.Column(db.Float, default=0); unit = db.Column(db.String(8), default='吨')
    depart_date = db.Column(db.Date); arrive_date = db.Column(db.Date); status = db.Column(db.String(10), default='待发运'); note = db.Column(db.String(200))

    def to_dict(self):
        return {'id': self.id, 'waybill': self.waybill or '', 'plate': self.plate or '', 'driver': self.driver or '', 'phone': self.phone or '', 'carrier': self.carrier or '',
                'origin': self.origin or '', 'destination': self.destination or '', 'cargo': self.cargo or '', 'qty': self.qty or 0, 'unit': self.unit or '吨',
                'depart_date': self.depart_date.isoformat() if self.depart_date else '', 'arrive_date': self.arrive_date.isoformat() if self.arrive_date else '', 'status': self.status or '待发运', 'note': self.note or ''}


with app.app_context():
    db.create_all()
    for tbl, col, typ in (('contract', 'due_date', 'DATE'), ('contract', 'project_id', 'INTEGER'), ('contract', 'cargo_id', 'INTEGER'),
                          ('partner', 'city', 'VARCHAR(30)'), ('partner', 'logo', 'VARCHAR(80)'), ('partner', 'province', 'VARCHAR(30)'),
                          ('partner', 'county', 'VARCHAR(40)'), ('partner', 'region_code', 'VARCHAR(12)'), ('partner', 'lng', 'FLOAT'), ('partner', 'lat', 'FLOAT'),
                          ('partner', 'credit_code', 'VARCHAR(30)'), ('contract', 'logo', 'VARCHAR(80)'),
                          ('partner', 'code', 'VARCHAR(12)'), ('contract', 'sys_code', 'VARCHAR(40)'), ('contract', 'created_by', 'INTEGER'),
                          ('invoice', 'tax_rate', 'FLOAT'), ('partner', 'mail_address', 'VARCHAR(200)'), ('invoice', 'file_name', 'VARCHAR(255)'), ('contract', 'qty', 'FLOAT'), ('invoice', 'file_stored', 'VARCHAR(80)'), ('cargo', 'hs_name', 'VARCHAR(300)'),
                          ('partner', 'bank_name', 'VARCHAR(255)'), ('partner', 'bank_account', 'VARCHAR(255)'), ('partner', 'bank_branch', 'VARCHAR(255)'), ('partner', 'taxpayer_type', 'VARCHAR(255)'), ('partner', 'invoice_title', 'VARCHAR(255)'), ('partner', 'invoice_tax_no', 'VARCHAR(255)'), ('partner', 'invoice_address', 'VARCHAR(255)'), ('partner', 'invoice_phone', 'VARCHAR(255)'), ('partner', 'invoice_bank', 'VARCHAR(255)'), ('partner', 'invoice_account', 'VARCHAR(255)'), ('partner', 'settlement_currency', 'VARCHAR(255)'), ('partner', 'payment_terms', 'VARCHAR(255)'), ('partner', 'credit_limit', 'NUMERIC(18,2)'), ('partner', 'opening_balance', 'NUMERIC(18,2)'), ('partner', 'finance_note', 'TEXT'), ('express', 'expect_return', 'BOOLEAN'), ('express', 'return_tracking_no', 'VARCHAR(100)'), ('express', 'attachment_name', 'VARCHAR(255)'), ('express', 'attachment_stored', 'VARCHAR(80)')):
        if col not in [r[1] for r in db.session.execute(db.text(f'PRAGMA table_info({tbl})'))]:
            db.session.execute(db.text(f'ALTER TABLE {tbl} ADD COLUMN {col} {typ}'))
    if not User.query.count():  # 默认管理员，首次登录后请立即修改密码
        db.session.add(User(username='admin', name='管理员', role='admin', pw=generate_password_hash('admin123')))
    if not ArchiveCategory.query.count():
        db.session.add_all([ArchiveCategory(name=n) for n in CATS])
    db.session.commit()


def get_setting(k, default=''):
    s = db.session.get(Setting, k)
    return s.value if s and s.value is not None else default


def set_setting(k, v):
    s = db.session.get(Setting, k)
    if s:
        s.value = v
    else:
        db.session.add(Setting(key=k, value=v))
    db.session.commit()


def scope(items):
    """业务员只能看到自己创建的合同；管理员/管理人员/只读可看全部。"""
    u = getattr(g, 'me', None) if has_request_context() else None
    if u is not None and u.role == 'staff':
        return [c for c in items if c.created_by == u.id]
    return list(items)


def can_see(c):
    return bool(scope([c]))


def get_contract(cid):
    c = db.get_or_404(Contract, cid)
    if not can_see(c):
        abort(403)
    return c


def own(c):
    if c is not None and not can_see(c):
        abort(403)
    return c


def next_partner_code(kind):
    pre = 'K' if kind == 'customer' else 'G'  # 客户 K；供应商（含仓储、运输服务商）G
    mx = 0
    for (c,) in db.session.query(Partner.code).filter(Partner.code.like(pre + '%')):
        try:
            mx = max(mx, int(c[1:]))
        except (ValueError, TypeError):
            pass
    return '%s%05d' % (pre, mx + 1)


DEFAULT_RULES = {'purchase': 'CG', 'sales': 'XS', 'warehouse': 'CC', 'transport': 'YS'}


def code_rules():
    try:
        saved = json.loads(get_setting('code_rules', '{}'))
    except ValueError:
        saved = {}
    out = {}
    for k, pre in DEFAULT_RULES.items():
        r = dict(prefix=pre, date='YYYYMM', digits=4, sep='-'); r.update(saved.get(k, {})); out[k] = r
    return out


def gen_sys_code(direction, when=None):
    r = code_rules().get(direction) or dict(prefix='HT', date='YYYYMM', digits=4, sep='-')
    when = when or datetime.now().date()
    ds = when.strftime({'YYYY': '%Y', 'YYYYMM': '%Y%m', 'YYYYMMDD': '%Y%m%d'}.get(r['date'], '')) if r['date'] else ''
    stem = r['prefix'] + (r['sep'] if r['prefix'] and (ds or True) else '') + (ds + r['sep'] if ds else '')
    mx = 0
    for (c,) in db.session.query(Contract.sys_code).filter(Contract.sys_code.like(stem + '%')):
        try:
            mx = max(mx, int(c[len(stem):]))
        except (ValueError, TypeError):
            pass
    return '%s%0*d' % (stem, int(r['digits']), mx + 1)


def seed_hs():
    if HsCode.query.count() == 0:
        try:
            for c, n in json.load(open(os.path.join(BASE, 'static', 'vendor', 'hs_codes.json'), encoding='utf-8')):
                db.session.add(HsCode(code=c, name=n))
            db.session.commit()
        except (OSError, ValueError):
            db.session.rollback()


def backfill():
    """幂等：补齐往来单位编码、合同系统编码、合同创建人、HS 库。"""
    adm = User.query.filter_by(role='admin').order_by(User.id).first()
    Partner.query.filter_by(kind='provider').update({'kind': 'supplier'})  # 服务商并入供应商
    for p in Partner.query.filter(Partner.code.is_(None)).order_by(Partner.id):
        p.code = next_partner_code(p.kind); db.session.flush()
    for c in Contract.query.filter(Contract.sys_code.is_(None)).order_by(Contract.id):
        c.sys_code = gen_sys_code(c.direction, c.sign_date); db.session.flush()
    if adm:
        Contract.query.filter(Contract.created_by.is_(None)).update({'created_by': adm.id})
    db.session.commit()
    seed_hs()


with app.app_context():
    backfill()


def hidden_menus():
    try:
        return set(json.loads(get_setting('hidden_menus', '[]')))
    except ValueError:
        return set()


def visible_nav():
    h = hidden_menus(); out = []
    for k, href, label, par in MENUS:
        if par or k in h:
            continue
        item = dict(key=k, href=href, label=label, children=[])
        if href is None:
            item['children'] = [dict(href=h2, label=l2) for k2, h2, l2, p2 in MENUS if p2 == k and k2 not in h]
            if not item['children']:
                continue
        out.append(item)
    return out


def menu_hidden(path):
    if path.endswith(('/image', '/logo', '/raw')) or path.startswith('/api/'):
        return False
    h = hidden_menus()
    for k, href, _, par in MENUS:
        if href and k != 'dashboard' and (k in h or par in h) and (path == href or path.startswith(href + '/')):
            return True
    return False


def d(s):
    return datetime.strptime(s, '%Y-%m-%d').date() if s else None


FONTS = {'sans': '"PingFang SC","Microsoft YaHei",system-ui,sans-serif', 'song': '"Songti SC","SimSun","Noto Serif CJK SC",serif', 'kai': '"KaiTi","Kaiti SC","STKaiti",serif', 'hei': '"SimHei","Heiti SC","Noto Sans CJK SC",sans-serif'}


def ui_conf():
    def n(k, dv, lo, hi):
        try:
            return max(lo, min(hi, int(get_setting(k, dv))))
        except ValueError:
            return dv
    f = get_setting('ui_font', 'sans')
    ff = get_setting('ui_font_file', '')
    custom = bool(ff) and os.path.exists(os.path.join(app.config['UPLOAD_DIR'], ff))
    fmt = {'.ttf': 'truetype', '.otf': 'opentype', '.woff': 'woff', '.woff2': 'woff2'}.get(os.path.splitext(ff)[1], 'truetype') if custom else ''
    base = FONTS.get(f, FONTS['sans'])
    zh = get_setting('ui_font_zh', '')
    west = get_setting('ui_font_west', '')
    mix = ','.join('\"' + x.replace('\"', '') + '\"' for x in (west, zh) if x)
    if mix: base = mix + ',' + base
    return dict(menu_layout='portal' if get_setting('ui_menu_layout', 'classic') == 'portal' else 'classic', code=n('ui_code', 13, 10, 28), name=n('ui_name', 14, 10, 28), value=n('ui_value', 14, 10, 28), font_zh=zh, font_west=west, side=n('ui_side', 14, 12, 24), title=n('ui_title', 22, 16, 36), body=n('ui_body', 14, 12, 20), label=n('ui_label', 13, 11, 22), th=n('ui_th', 13, 11, 22), font=('"CustomUI",' + base) if custom else base, font_key=f,
                font_url=('/ui-font?v=' + ff[:8]) if custom else '', font_fmt=fmt, font_name=get_setting('ui_font_name', '') if custom else '')


def refund_reasons():
    lst = [x.strip() for x in get_setting('refund_reasons', '').splitlines() if x.strip()]
    return lst or REFUND_REASONS


@app.context_processor
def inject():
    return dict(STATUS=STATUS, CATS=([x.name for x in ArchiveCategory.query.order_by(ArchiveCategory.id)] or CATS), me=getattr(g, 'me', None), nav=visible_nav(), COMPANY=get_setting('company_name', DEFAULT_COMPANY), CITY_LIST=CITY_LIST, APP_VERSION=VERSION, ROLES=ROLES, REFUND_REASONS=refund_reasons(), UI=ui_conf(), SYS_TITLE=get_setting('sys_title', '') or (get_setting('company_name', DEFAULT_COMPANY) + '贸易管理系统'), LOGO_W=LOGO_W, LOGO_H=LOGO_H, LOGO_SHOW_W=LOGO_SHOW_W, LOGO_SHOW_H=LOGO_SHOW_H, SHIP_STATUS=SHIP_STATUS, PSTATUS=PSTATUS, DIR=DIR, KIND=KIND, INV_STATUS=INV_STATUS, STAGES=STAGES, METHODS=METHODS)


@app.template_filter('money')
def money(v):
    return f'{v:,.0f}'


@app.template_filter('size')
def size(n):
    n = n or 0
    return f'{n/1024:.0f} KB' if n < 1048576 else f'{n/1048576:.1f} MB'


# ---------- 登录 / 用户 ----------
ADMIN_EP = {'ui_reset', 'menu_layout_save', 'compression_save', 'font_upload', 'font_delete', 'users', 'user_save', 'user_delete', 'settings', 'settings_save', 'settings_bg_add', 'settings_bg_delete', 'archive_order_save', 'hs_import'}


@app.before_request
def guard():
    ep = request.endpoint
    if ep in (None, 'static', 'login', 'login_bg', 'ui_font'):
        return
    u = db.session.get(User, session['uid']) if session.get('uid') else None
    if not u or not u.active:
        session.clear()
        return redirect(url_for('login', next=request.path if request.method == 'GET' else '/'))
    g.me = u
    if ep in ADMIN_EP and u.role != 'admin':
        abort(403)
    if request.method == 'GET' and ep not in ('settings', 'users', 'profile', 'logout') and menu_hidden(request.path):
        flash('该功能已被管理员隐藏')
        return redirect('/')
    if request.method == 'POST' and u.role == 'viewer' and ep != 'profile':
        flash('只读账号不能修改数据')
        return redirect(request.referrer or '/')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        u = User.query.filter_by(username=request.form['username'].strip()).first()
        if u and u.active and check_password_hash(u.pw, request.form['password']):
            session['uid'] = u.id
            nxt = request.args.get('next') or '/'
            return redirect(nxt if nxt.startswith('/') and not nxt.startswith('//') else '/')
        flash('用户名或密码错误，或账号已停用')
    return render_template('login.html', nbg=len(login_bgs()), foot=dict(
        copyright=get_setting('login_copyright', '版权所有 © %d %s' % (datetime.now().year, get_setting('company_name', DEFAULT_COMPANY))),
        icp=get_setting('login_icp', ''), phone=get_setting('login_phone', '')))


@app.route('/logout')
def logout():
    session.clear()
    return redirect(url_for('login'))


def _admins_left(excl=0):
    return User.query.filter(User.role == 'admin', User.active == True, User.id != excl).count()  # noqa: E712


@app.route('/users')
def users():
    return render_template('users.html', items=User.query.order_by(User.id).all())


@app.route('/users/save', methods=['POST'])
def user_save():
    f = request.form; uid = f.get('id', type=int)
    u = db.session.get(User, uid) if uid else User()
    un = f['username'].strip(); role = f.get('role', 'staff'); active = bool(f.get('active'))
    role = role if role in ROLES else 'staff'
    pw = f.get('password', '')
    if (not uid and len(pw) < 6) or (pw and len(pw) < 6):
        flash('密码至少 6 位'); return redirect(url_for('users'))
    if User.query.filter(User.username == un, User.id != (uid or 0)).first():
        flash('用户名已存在'); return redirect(url_for('users'))
    if uid and u.role == 'admin' and (role != 'admin' or not active) and _admins_left(uid) == 0:
        flash('至少要保留一个启用的管理员'); return redirect(url_for('users'))
    u.username = un; u.name = f.get('name', '').strip(); u.role = role; u.active = active
    if pw:
        u.pw = generate_password_hash(pw)
    if not uid:
        db.session.add(u)
    db.session.commit()
    return redirect(url_for('users'))


@app.route('/users/<int:uid>/delete', methods=['POST'])
def user_delete(uid):
    u = db.get_or_404(User, uid)
    if u.id == g.me.id:
        flash('不能删除当前登录的账号')
    elif u.role == 'admin' and _admins_left(uid) == 0:
        flash('至少要保留一个启用的管理员')
    else:
        db.session.delete(u); db.session.commit()
    return redirect(url_for('users'))


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if request.method == 'POST':
        f = request.form
        if not check_password_hash(g.me.pw, f['old']):
            flash('原密码不正确')
        elif len(f['new']) < 6 or f['new'] != f['again']:
            flash('新密码至少 6 位，且两次输入需一致')
        else:
            g.me.pw = generate_password_hash(f['new']); db.session.commit(); flash('密码已更新')
        return redirect(url_for('profile'))
    return render_template('profile.html')


# ---------- 页面 ----------
@app.route('/')
def index():
    recent = scope(Contract.query.order_by(Contract.id.desc()).limit(60).all())[:8]
    pays = [p for p in Payment.query.order_by(Payment.id.desc()).limit(60).all() if can_see(p.contract)][:8]
    ships = [s for s in Shipment.query.order_by(Shipment.id.desc()).limit(60).all() if can_see(s.contract)][:8]
    return render_template('index.html', recent=recent, pays=pays, ships=ships)


@app.route('/screen')
def screen():
    theme = request.args.get('theme', 'command')
    if theme not in ('command','finance','logistics','classic'):
        theme = 'command'
    if theme == 'finance':
        return redirect(url_for('finance_screen'))
    return render_template('screen.html', screen_theme=theme)


@app.route('/screen/finance')
def finance_screen():
    if menu_hidden('/screen') or menu_hidden('/finance-analysis'): abort(403)
    return render_template('finance_screen.html', report=finance_report())


@app.route('/screen/templates')
def screen_templates():
    return render_template('screen_templates.html')


@app.route('/graph')
def graph():
    return render_template('graph.html')


@app.route('/partners/<kind>')
def partners(kind):
    if kind not in KIND:
        abort(404)
    q = request.args.get('q', '').strip()
    qs = Partner.query.filter_by(kind=kind)
    if q:
        qs = qs.filter(db.or_(Partner.name.contains(q), Partner.contact.contains(q), Partner.code.contains(q), Partner.credit_code.contains(q)))
    order = request.args.get('sort', get_setting('sort_partners', 'name_asc'))
    opts = {'name_asc': Partner.name.asc(), 'name_desc': Partner.name.desc(), 'code_asc': Partner.code.asc(), 'code_desc': Partner.code.desc(), 'id_desc': Partner.id.desc(), 'id_asc': Partner.id.asc()}
    if order not in opts: order = 'name_asc'
    return render_template('partners.html', kind=kind, items=qs.order_by(opts[order], Partner.id).all(), q=q, sort=order, partner_json=[p.to_dict() for p in qs.order_by(opts[order], Partner.id).all()])


@app.route('/partners/<int:pid>/detail')
def partner_detail(pid):
    p = db.get_or_404(Partner, pid)
    contracts = scope([c for c in p.contracts if not c.parent_id])
    return render_template('partner_detail.html', p=p, contracts=contracts)


@app.route('/partners/save', methods=['POST'])
def partner_save():
    f = request.form
    pid = f.get('id', type=int)
    p = db.session.get(Partner, pid) if pid else Partner(kind=f['kind'])
    if p is None or p.kind != f.get('kind'): abort(404)
    for k in ('name', 'credit_code', 'contact', 'phone', 'email', 'country', 'address', 'mail_address', 'note', 'bank_name', 'bank_account', 'bank_branch', 'taxpayer_type', 'invoice_title', 'invoice_tax_no', 'invoice_address', 'invoice_phone', 'invoice_bank', 'invoice_account', 'settlement_currency', 'payment_terms', 'finance_note'):
        if k in f:
            setattr(p, k, f.get(k, '').strip())
    from decimal import Decimal, InvalidOperation
    for k in ('credit_limit', 'opening_balance'):
        try:
            setattr(p, k, Decimal(f.get(k) or '0'))
        except InvalidOperation:
            flash('财务金额格式不正确'); return redirect(url_for('partners', kind=p.kind))
    code = f.get('region_code', '').strip()
    if code:
        if not apply_region(p, code):
            flash('所选地区无效，地址区划未保存')
    elif p.region_code:  # 清空了所在地区
        p.province = p.county = p.region_code = p.city = None; p.lng = p.lat = None
    if not pid:
        p.code = next_partner_code(p.kind)
        db.session.add(p)
    db.session.flush()
    lf = request.files.get('logo')
    if lf and lf.filename:
        ext = os.path.splitext(lf.filename)[1].lower()
        if ext in IMG_EXT:
            rm_stored(p.logo); p.logo = save_upload(lf, ext)
        else:
            flash('Logo 仅支持 png / jpg / gif / webp')
    if f.get('clear_logo'):
        rm_stored(p.logo); p.logo = None
    for t, fl in zip(request.form.getlist('doc_title'), request.files.getlist('doc_file')):
        if fl and fl.filename:
            stored = save_upload(fl, os.path.splitext(fl.filename)[1].lower())
            db.session.add(PartnerDoc(partner_id=p.id, title=t.strip() or os.path.splitext(fl.filename)[0], name=fl.filename,
                                      stored=stored, size=os.path.getsize(os.path.join(app.config['UPLOAD_DIR'], stored))))
    db.session.commit()
    flash('已保存')
    return redirect(url_for('partners', kind=p.kind))


@app.route('/partners/<int:pid>/delete', methods=['POST'])
def partner_delete(pid):
    p = db.get_or_404(Partner, pid)
    if p.contracts:
        flash('该往来单位下仍有合同，无法删除')
        return redirect(url_for('partners', kind=p.kind))
    kind = p.kind
    rm_stored(p.logo)
    for x in p.docs:
        rm_stored(x.stored)
    db.session.delete(p); db.session.commit()
    return redirect(url_for('partners', kind=kind))


@app.route('/contracts')
def contracts():
    dr = request.args.get('dir', ''); q = request.args.get('q', '').strip()
    qs = Contract.query
    if dr in DIR:
        qs = qs.filter_by(direction=dr)
    if q:
        qs = qs.filter(db.or_(Contract.no.contains(q), Contract.title.contains(q), Contract.sys_code.contains(q)))
    items = scope(qs.all())
    items.sort(key=lambda c: (c.sign_date is not None, c.sign_date or date.min, c.id), reverse=True)
    return render_template('contracts.html', items=items, dr=dr, q=q)


@app.route('/contracts/new')
@app.route('/contracts/<int:cid>/edit')
def contract_form(cid=None):
    c = get_contract(cid) if cid else None
    pid = request.args.get('parent', type=int)
    parent = db.session.get(Contract, pid) if pid else None
    cp = request.args.get('copy', type=int)
    src = get_contract(cp) if (cp and not cid) else None  # 复制已有合同：带入内容，编号/系统编码/签订日期留空，不复制附件与子合同
    base = c or src
    pre_parent = base.parent_id if base else (parent.id if parent else None)
    link = db.session.get(Contract, base.link_id) if base and base.direction == 'sales' and base.link_id else None
    if link and not can_see(link):
        link = None
    purchases = contract_tree('purchase'); saleses = contract_tree('sales')
    pch = {str(m.id): [[s.id, '%s %s' % (s.no, s.title)] for s, sub in purchases if sub and s.parent_id == m.id] for m, sub in purchases if not sub}
    sal = {}  # 销售主合同 → 自身及其子合同，供采购合同侧“先选主合同再勾选子合同”
    for m, sub in saleses:
        mid = m.parent_id if sub else m.id
        e = sal.setdefault(str(mid), {'label': '', 'items': [], 'here': False})
        if not sub:
            e['label'] = '%s %s' % (m.no, m.title)
        here = bool(c and c.direction == 'purchase' and m.link_id == c.id)
        other = ''
        if m.link_id and not here and m.link:
            other = '已关联 %s' % m.link.no
        e['items'].append([m.id, ('└ 子合同 ' if sub else '主合同 ') + '%s %s' % (m.no, m.title), here, other]); e['here'] = e['here'] or here
    sal = {k: v for k, v in sal.items() if v['label']}
    return render_template('contract_form.html', c=c, parent=parent, src=src, pre_parent=pre_parent, pre_main=(link.parent_id or link.id) if link else None,
                           pre_sub=link.id if link and link.parent_id else None, pch=pch, sal=sal,
                           copy_list=sorted(scope(Contract.query.all()), key=lambda x: (x.sign_date or date.min, x.id), reverse=True) if not cid else [], projects=Project.query.order_by(Project.name).all(), cargos=Cargo.query.order_by(Cargo.name).all(),
                           pre_dir=request.args.get('dir', ''), pre_proj=request.args.get('project', type=int),
                           partners=Partner.query.order_by(Partner.name).all(),
                           cargo_options=[dict(id=g.id,name=g.name,spec=g.spec or '',unit=g.unit or '吨') for g in Cargo.query.order_by(Cargo.name).all()],
                           item_rows=[dict(cargo_id=i.cargo_id,name=i.name,spec=i.spec or '',quantity=str(i.quantity or 0),unit=i.unit or '吨',price=str(i.unit_price or 0)) for i in (c.items if c else [])],
                           mains=scope(Contract.query.filter_by(parent_id=None).order_by(Contract.no).all()), rules=code_rules(),
                           purchases=purchases, saleses=saleses)


def back_url(default):
    ref = request.referrer or ''
    return re.sub(r'[?&]embed=1', '', ref) if ref else url_for(default)


@app.route('/contracts/save', methods=['POST'])
def contract_save():
    f = request.form
    cid = f.get('id', type=int)
    c = get_contract(cid) if cid else Contract(created_by=g.me.id)
    c.no = f['no'].strip(); c.title = f['title'].strip(); c.direction = f['direction']
    c.partner_id = f.get('partner_id', type=int)
    c.parent_id = f.get('parent_id', type=int) or None
    c.link_id = (f.get('link_id', type=int) or None) if c.direction == 'sales' else None
    c.project_id = f.get('project_id', type=int) or None
    c.cargo_id = f.get('cargo_id', type=int) or None
    par = own(db.session.get(Contract, c.parent_id)) if c.parent_id else None
    if c.link_id:
        own(db.session.get(Contract, c.link_id))
    if par:
        c.project_id = par.project_id
    if cid and cid in (c.parent_id, c.link_id):
        c.parent_id = c.link_id = None
    # 先校验货物明细，再写入合同，避免校验失败留下空合同。
    # 只有主数据货物必选；未填写数量/单价按零处理。
    from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
    ids = f.getlist('item_cargo_id')
    quantities = f.getlist('item_qty')
    prices = f.getlist('item_price')
    if not ids or len(ids) != len(quantities) or len(ids) != len(prices):
        flash('请至少添加一条货物明细，并选择货物主数据')
        return redirect(request.referrer or url_for('contracts'))
    prepared = []
    total = Decimal('0.00')
    try:
        for i, raw_id in enumerate(ids):
            cargo = db.session.get(Cargo, int(raw_id)) if raw_id.isdigit() else None
            if cargo is None:
                raise ValueError('第 %d 行请选择有效的主数据货物' % (i + 1))
            qty = Decimal((quantities[i] or '').strip() or '0')
            price = Decimal((prices[i] or '').strip() or '0')
            if not qty.is_finite() or not price.is_finite() or qty < 0 or price < 0:
                raise ValueError('数量及单价不能为负数或无效数字')
            total += (qty * price).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
            prepared.append((i, cargo, qty, price))
    except (ValueError, InvalidOperation, OverflowError) as ex:
        flash('货物明细不正确：' + str(ex))
        return redirect(request.referrer or url_for('contracts'))
    c.amount = float(total)
    c.qty = 0
    c.currency = 'CNY'; c.rate = 1
    c.sign_date = d(f.get('sign_date')); c.status = f.get('status'); c.note = f.get('note')
    sc = f.get('sys_code', '').strip()
    if sc:
        if Contract.query.filter(Contract.sys_code == sc, Contract.id != (cid or 0)).first():
            flash('系统合同编码已存在，请换一个或留空自动生成')
            return redirect(request.referrer or url_for('contracts'))
        c.sys_code = sc
    elif not c.sys_code:
        c.sys_code = gen_sys_code(c.direction, c.sign_date)
    if not cid:
        db.session.add(c)
    try:
        db.session.flush()
        if c.direction == 'purchase' and f.get('sales_present'):
            want = set(f.getlist('sales_ids', type=int)); shown = set(f.getlist('shown_ids', type=int))
            for yid in shown - want:
                y = db.session.get(Contract, yid)
                if y and y.link_id == c.id and can_see(y):
                    y.link_id = None
            for yid in want:
                y = db.session.get(Contract, yid)
                if y and y.direction == 'sales' and y.id != c.id and can_see(y):
                    y.link_id = c.id
        for old in list(c.items):
            db.session.delete(old)
        for i, cargo, qty, price in prepared:
            db.session.add(ContractItem(contract_id=c.id, position=i, cargo_id=cargo.id,
                           name=cargo.name, spec=cargo.spec or '', quantity=qty,
                           unit=cargo.unit or '吨', unit_price=price))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash('合同编号已存在，或合同数据存在约束冲突')
        return redirect(request.referrer or url_for('contracts'))
    if attach_files(c.id):
        db.session.commit()
    return redirect(url_for('contract_detail', cid=c.id))


def contract_tree(direction):
    """某类合同按“主合同 → 子合同”排列，用于关联选择。"""
    out = []
    for m in scope(Contract.query.filter_by(parent_id=None, direction=direction).order_by(Contract.no).all()):
        out.append((m, False))
        out += [(s, True) for s in sorted(scope(list(m.children)), key=lambda x: x.no)]
    return out


def contract_timeline(c):
    """合同时间线：签订、收付款、退款、开票、发运、邮寄等事件，按日期自动汇总。"""
    ev = []
    out = c.is_out
    for x in [c] + sorted(c.children, key=lambda y: y.no):
        tag = '' if x is c else x.no
        if x is not c and x.sign_date:
            ev.append((x.sign_date, 'sign', '子合同签订', '%s %s' % (x.no, x.title), tag))
        elif x.sign_date:
            ev.append((x.sign_date, 'sign', '合同签订', '%s %s%s' % (x.no, x.title, '' if not x.amount else '，金额 %s %s' % (f'{x.amount:,.0f}', x.currency)), ''))
        for p in x.payments:
            ev.append((p.pay_date, 'pay' if out else 'recv', '付款' if out else '回款', '%s %s · %s' % (f'{p.amount:,.0f}', x.currency, p.stage or p.method or ''), tag))
        for r in x.refunds:
            ev.append((r.refund_date, 'refund', '退款', '%s %s · %s' % (f'{r.amount:,.0f}', x.currency, r.reason or ''), tag))
        for i in x.invoices:
            ev.append((i.issue_date, 'inv', '收到进项发票' if out else '开具销项发票', '%s · %s %s' % (i.no, f'{i.amount:,.0f}', x.currency), tag))
        for s in x.shipments:
            if s.depart_date:
                ev.append((s.depart_date, 'ship', '发车', '%s %s → %s' % (s.plate or '', s.origin or '', s.destination or ''), tag))
            if s.arrive_date:
                ev.append((s.arrive_date, 'ship', '到达', '%s %s' % (s.plate or '', s.destination or ''), tag))
        for e in x.expresses:
            ev.append((e.sent_date, 'exp', '邮寄', '%s %s · %s' % (e.company or '', e.tracking_no or '', e.content or ''), tag))
    ev = sorted([e for e in ev if e[0]], key=lambda e: e[0])
    return [dict(date=e[0].isoformat(), kind=e[1], title=e[2], detail=e[3].strip(' ·'), sub=e[4]) for e in ev]


@app.route('/contracts/<int:cid>')
def contract_detail(cid):
    c = get_contract(cid)
    back = Contract.query.filter_by(link_id=cid).all()
    tl = contract_timeline(c)
    span = (date.fromisoformat(tl[-1]['date']) - date.fromisoformat(tl[0]['date'])).days if len(tl) > 1 else 0
    recs = {'express': {e.id: e.to_dict() for e in c.expresses}, 'invoice': {x.id: x.to_dict() for x in c.invoices}, 'payment': {x.id: x.to_dict() for x in c.payments},
            'refund': {x.id: x.to_dict() for x in c.refunds}, 'shipment': {x.id: x.to_dict() for x in c.shipments}}
    return render_template('contract_detail.html', c=c, back=back, tl=tl, span=span, exp=recs['express'], recs=recs)


@app.route('/contracts/<int:cid>/items/delete', methods=['POST'])
def contract_items_delete(cid):
    c = get_contract(cid)
    if not c:
        abort(404)
    ids = set(request.form.getlist('item_ids', type=int))
    if not ids:
        flash('请先勾选要删除的货物')
        return redirect(url_for('contract_detail', cid=cid))
    for item in list(c.items):
        if item.id in ids:
            db.session.delete(item)
    db.session.commit()
    flash('已删除选中的货物明细')
    return redirect(url_for('contract_detail', cid=cid))


@app.route('/contracts/<int:cid>/delete', methods=['POST'])
def contract_delete(cid):
    c = get_contract(cid)
    for a in c.files:
        _rm(a)
    for i in c.invoices:
        rm_stored(i.file_stored)
    for ch in c.children:
        ch.parent_id = None
    Contract.query.filter_by(link_id=cid).update({'link_id': None})
    db.session.delete(c); db.session.commit()
    return redirect(url_for('contracts'))


# ---------- 档案 ----------
def _rm(a):
    try:
        os.remove(os.path.join(app.config['UPLOAD_DIR'], a.stored))
    except OSError:
        pass


def attach_files(cid):
    n = 0
    for f in request.files.getlist('files'):
        if not f.filename:
            continue
        stored = uuid.uuid4().hex + os.path.splitext(f.filename)[1].lower()
        path = os.path.join(app.config['UPLOAD_DIR'], stored)
        save_optimized_upload(f, path)
        db.session.add(Attachment(contract_id=cid, name=f.filename, stored=stored,
                                  size=os.path.getsize(path), category=request.form.get('category')))
        n += 1
    return n


@app.route('/contracts/<int:cid>/upload', methods=['POST'])
def upload(cid):
    get_contract(cid)
    attach_files(cid)
    db.session.commit()
    return redirect(url_for('contract_detail', cid=cid))


# ---------- 发票 / 收付款 ----------
def edit_target(model, f, cid):
    """表单带 id 时为编辑：返回属于该合同的原记录（否则 404），无 id 返回 None。"""
    rid = f.get('id', type=int)
    if not rid:
        return None
    x = db.get_or_404(model, rid)
    if x.contract_id != cid:
        abort(404)
    return x


@app.route('/contracts/<int:cid>/invoice', methods=['POST'])
def invoice_add(cid):
    get_contract(cid); f = request.form
    total = f.get('amount', type=float) or 0
    rate = f.get('tax_rate', type=float)
    rate = 13.0 if rate is None else max(rate, 0)
    tax = round(total - total / (1 + rate / 100), 2) if rate > 0 else 0.0  # 价税合计 → 税额
    iv = edit_target(Invoice, f, cid) or Invoice(contract_id=cid)
    iv.no = f['no'].strip(); iv.amount = total; iv.tax = tax; iv.tax_rate = rate; iv.issue_date = d(f.get('issue_date'))
    iv.status = f.get('status') or '已开票'
    fl = request.files.get('file')
    if fl and fl.filename:  # 发票文件（pdf / 图片 / ofd / xml 等均可）；编辑时上传新文件会替换原文件
        rm_stored(iv.file_stored)
        iv.file_name = fl.filename; iv.file_stored = save_upload(fl, os.path.splitext(fl.filename)[1].lower())
    if not iv.id:
        db.session.add(iv)
    db.session.commit()
    return redirect(url_for('contract_detail', cid=cid))


@app.route('/contracts/<int:cid>/payment', methods=['POST'])
def payment_add(cid):
    get_contract(cid); f = request.form
    p = edit_target(Payment, f, cid) or Payment(contract_id=cid)
    p.pay_date = d(f.get('pay_date')); p.amount = f.get('amount', type=float) or 0
    p.stage = f.get('stage'); p.method = f.get('method'); p.ref = f.get('ref', '')
    if not p.id:
        db.session.add(p)
    db.session.commit()
    return redirect(url_for('contract_detail', cid=cid))


@app.route('/contracts/<int:cid>/refund', methods=['POST'])
def refund_add(cid):
    c = get_contract(cid); f = request.form
    amt = f.get('amount', type=float) or 0
    if amt <= 0:
        flash('退款金额必须大于 0')
    else:
        r = edit_target(Refund, f, cid) or Refund(contract_id=cid)
        room = c.paid + (r.cny if r.id else 0)  # 编辑时，原退款金额可被重新分配
        if amt * (c.rate or 1) > room + 0.01:
            flash('退款金额不能超过该合同已%s净额（¥%s）' % ('付款' if c.is_out else '回款', f'{room:,.0f}'))
        else:
            r.refund_date = d(f.get('refund_date')); r.amount = amt; r.reason = f.get('reason') or '其他'
            r.method = f.get('method'); r.ref = f.get('ref', ''); r.note = f.get('note', '')
            if not r.id:
                db.session.add(r)
            db.session.commit()
    return redirect(url_for('contract_detail', cid=cid))


@app.route('/refunds/<int:rid>/delete', methods=['POST'])
def refund_delete(rid):
    x = db.get_or_404(Refund, rid); own(x.contract)
    db.session.delete(x); db.session.commit()
    return redirect(request.referrer or url_for('refunds'))


@app.route('/refunds')
def refunds():
    dr = request.args.get('dir', ''); rs = request.args.get('reason', '')
    allv = [x for x in Refund.query.order_by(Refund.refund_date.desc(), Refund.id.desc()).all() if can_see(x.contract)]
    items = [x for x in allv if (not dr or (dr == 'purchase') == x.contract.is_out) and (not rs or x.reason == rs)]
    by = defaultdict(float)
    for x in items:
        by[x.reason or '其他'] += x.cny
    return render_template('refunds.html', items=items, dr=dr, rs=rs, by=sorted(by.items(), key=lambda kv: -kv[1]),
                           tot={'purchase': sum(x.cny for x in allv if x.contract.is_out), 'sales': sum(x.cny for x in allv if not x.contract.is_out)})


@app.route('/invoicefiles/<int:iid>/raw')
def invoice_file(iid):
    x = db.get_or_404(Invoice, iid); own(x.contract)
    if not x.file_stored:
        abort(404)
    return send_from_directory(app.config['UPLOAD_DIR'], x.file_stored, mimetype=mimetypes.guess_type(x.file_name or '')[0] or 'application/octet-stream',
                               download_name=x.file_name, as_attachment=bool(request.args.get('dl')))


@app.route('/invoices/<int:iid>/delete', methods=['POST'])
def invoice_delete(iid):
    x = db.get_or_404(Invoice, iid); own(x.contract)
    rm_stored(x.file_stored)
    db.session.delete(x); db.session.commit()
    return redirect(request.referrer or url_for('invoices'))


@app.route('/payments/<int:pid>/delete', methods=['POST'])
def payment_delete(pid):
    x = db.get_or_404(Payment, pid); own(x.contract)
    db.session.delete(x); db.session.commit()
    return redirect(request.referrer or url_for('payments'))


@app.route('/finance')
def finance():
    """财务工作台：以合同为主线汇总应收应付、收付款及发票情况。"""
    contracts = [c for c in Contract.query.order_by(Contract.sign_date.desc(), Contract.id.desc()).all()
                 if can_see(c) and c.parent_id is None and c.status not in ('已终止',)]
    invoices_all = [x for x in Invoice.query.all() if can_see(x.contract)]
    payments_all = [x for x in Payment.query.all() if can_see(x.contract)]
    refunds_all = [x for x in Refund.query.all() if can_see(x.contract)]
    payable = sum(max(0, c.eff - c.paid) for c in contracts if c.is_out)
    receivable = sum(max(0, c.eff - c.paid) for c in contracts if not c.is_out)
    context = {
        'payable': payable, 'receivable': receivable,
        'paid': sum(x.cny for x in payments_all if x.contract.is_out),
        'received': sum(x.cny for x in payments_all if not x.contract.is_out),
        'input_invoice': sum(x.cny for x in invoices_all if x.contract.is_out and x.status == '已开票'),
        'output_invoice': sum(x.cny for x in invoices_all if not x.contract.is_out and x.status == '已开票'),
        'refund_total': sum(x.cny for x in refunds_all),
        'recent_payments': sorted(payments_all, key=lambda x: (x.pay_date or date.min, x.id), reverse=True)[:8],
        'pending': sorted([c for c in contracts if max(0, c.eff-c.paid) > 0.01],
                          key=lambda c: (c.sign_date or date.min, c.id), reverse=True)[:8]
    }
    return render_template('finance.html', **context)


@app.route('/finance-module/<module>')
def finance_module(module):
    if module not in ('ar','ap'): abort(404)
    report=finance_report()
    return render_template('finance_module.html', module=module, report=report, rows=[r for r in report['rows'] if r['side']==module])

@app.post('/finance-due/<int:cid>')
def finance_due(cid):
    c=get_contract(cid)
    if menu_hidden('/finance-module/'+('ap' if c.is_out else 'ar')): abort(403)
    if c.children: abort(400)
    try: c.due_date=d(request.form.get('due_date',''))
    except ValueError: abort(400)
    db.session.commit()
    return redirect('/finance-module/'+('ap' if c.is_out else 'ar'))

@app.post('/finance-policy')
def finance_policy():
    if g.me.role!='admin' or menu_hidden('/finance-analysis'): abort(403)
    try:
        rate=float(request.form['rate']); days=int(request.form['days'])
        if not 0<=rate<=100 or not 0<=days<=365: raise ValueError()
    except (ValueError, KeyError): abort(400)
    set_setting('finance_rate',str(rate)); set_setting('finance_warn_days',str(days))
    return redirect('/finance-analysis')

def finance_report():
    from finance_analysis import calculate
    return calculate(scope(Contract.query.all()), float(get_setting('finance_rate','5')), int(get_setting('finance_warn_days','7')), date.today(), hidden_ar=menu_hidden('/finance-module/ar'), hidden_ap=menu_hidden('/finance-module/ap'))

@app.route('/finance-analysis')
def finance_analysis():
    return render_template('finance_analysis.html', report=finance_report())

@app.route('/api/finance-analysis')
def finance_analysis_api():
    if menu_hidden('/finance-analysis'): abort(403)
    report=finance_report(); return jsonify({k:v for k,v in report.items() if k!='rows'})

@app.route('/invoices')
def invoices():
    dr = request.args.get('dir', ''); allv = [x for x in Invoice.query.order_by(Invoice.id.desc()).all() if can_see(x.contract)]
    tot = {'purchase': sum(i.cny for i in allv if i.contract.is_out and i.status == '已开票'), 'sales': sum(i.cny for i in allv if not i.contract.is_out and i.status == '已开票')}
    return render_template('invoices.html', items=[i for i in allv if not dr or (dr == 'purchase') == i.contract.is_out], dr=dr, tot=tot)


@app.route('/payments')
def payments():
    dr = request.args.get('dir', ''); allv = [x for x in Payment.query.order_by(Payment.pay_date.desc()).all() if can_see(x.contract)]
    tot = {'purchase': sum(p.cny for p in allv if p.contract.is_out), 'sales': sum(p.cny for p in allv if not p.contract.is_out)}
    return render_template('payments.html', items=[p for p in allv if not dr or (dr == 'purchase') == p.contract.is_out], dr=dr, tot=tot)


@app.route('/files')
def files():
    """业务档案全局搜索：合同档案 + 客户/供应商尽职资料，可按关键词（多个词空格分隔）、类别、来源筛选。"""
    q = request.args.get('q', '').strip().lower(); cat = request.args.get('cat', ''); typ = request.args.get('type', '')
    rows = []
    if typ in ('', 'contract'):
        for a in Attachment.query.order_by(Attachment.id.desc()).all():
            c = a.contract
            if c is None or not can_see(c):
                continue
            hay = [a.name, a.category, c.no, c.title, DIR.get(c.direction, ''), c.partner.name if c.partner else '', c.project.name if c.project else '', c.cargo.name if c.cargo else ''] if c else [a.name, a.category]
            rows.append(dict(kind='合同档案', name=a.name, cat=a.category or '', owner=c.no if c else '', href='/contracts/%d' % c.id if c else '', sub=c.title if c else '',
                             id=a.id, base='/files/', pname=a.name, size=a.size, at=a.uploaded, hay=' '.join(x or '' for x in hay).lower()))
    if typ in ('', 'partner'):
        for x in PartnerDoc.query.order_by(PartnerDoc.id.desc()).all():
            p = x.partner; ext = os.path.splitext(x.name or '')[1]
            rows.append(dict(kind='尽职资料', name=x.title, cat='尽职资料', owner=p.name if p else '', href='/partners/%s' % (p.kind if p else 'customer'), sub=KIND.get(p.kind, '') if p else '',
                             id=x.id, base='/partnerdocs/', pname=(x.title or '') + ext, size=x.size, at=x.uploaded,
                             hay=' '.join([x.title or '', x.name or '', p.name if p else '', (p.credit_code or '') if p else '', '尽职资料']).lower()))
    for t in q.split():
        rows = [r for r in rows if t in r['hay']]
    if cat:
        rows = [r for r in rows if r['cat'] == cat]
    rows.sort(key=lambda r: r['at'] or datetime.min, reverse=True)
    return render_template('files.html', items=rows, q=request.args.get('q', ''), cat=cat, typ=typ)


# ---------- 快递记录 ----------
@app.route('/expresses/save', methods=['POST'])
def express_save():
    f = request.form; eid = f.get('id', type=int)
    x = db.session.get(Express, eid) if eid else Express(contract_id=f.get('contract_id', type=int))
    get_contract(x.contract_id)
    t = lambda k: f.get(k, '').strip()
    x.company, x.tracking_no, x.receiver, x.destination, x.content, x.note = t('company'), t('tracking_no'), t('receiver'), t('destination'), t('content'), t('note')
    x.fee = f.get('fee', type=float) or 0; x.days = f.get('days', type=int) or 0; x.sent_date = d(f.get('sent_date'))
    x.expect_return = f.get('expect_return') == '1'
    x.return_tracking_no = t('return_tracking_no') if x.expect_return else ''
    upload = request.files.get('attachment')
    if upload and upload.filename:
        from werkzeug.utils import secure_filename
        ext = os.path.splitext(secure_filename(upload.filename))[1].lower()
        if ext not in ('.pdf', '.png', '.jpg', '.jpeg', '.webp', '.doc', '.docx', '.xls', '.xlsx', '.txt', '.zip'):
            abort(400, '不支持的附件格式')
        stored = uuid.uuid4().hex + ext
        save_optimized_upload(upload, os.path.join(app.config['UPLOAD_DIR'], stored))
        x.attachment_name = os.path.basename(upload.filename)
        x.attachment_stored = stored
    elif f.get('remove_attachment') == '1':
        x.attachment_name = x.attachment_stored = None
    if not eid:
        db.session.add(x)
    db.session.commit()
    return redirect(url_for('contract_detail', cid=x.contract_id))


@app.route('/expresses/<int:eid>/attachment')
def express_attachment(eid):
    x = db.get_or_404(Express, eid)
    get_contract(x.contract_id)
    if not x.attachment_stored:
        abort(404)
    return send_from_directory(app.config['UPLOAD_DIR'], x.attachment_stored,
                               download_name=x.attachment_name or 'attachment',
                               as_attachment=bool(request.args.get('dl')))


@app.route('/expresses/<int:eid>/delete', methods=['POST'])
def express_delete(eid):
    x = db.get_or_404(Express, eid); own(x.contract); cid = x.contract_id
    db.session.delete(x); db.session.commit()
    return redirect(request.referrer or url_for('contract_detail', cid=cid))


@app.route('/expresses')
def expresses():
    q = request.args.get('q', '').strip().lower(); items = [x for x in Express.query.order_by(Express.sent_date.desc(), Express.id.desc()).all() if can_see(x.contract)]
    for t in q.split():
        items = [x for x in items if t in ' '.join([x.company or '', x.tracking_no or '', x.receiver or '', x.destination or '', x.content or '', x.note or '', x.return_tracking_no or '', x.contract.no, x.contract.title]).lower()]
    return render_template('expresses.html', items=items, q=request.args.get('q', ''), fee=sum(x.fee or 0 for x in items))


@app.route('/files/<int:aid>/raw')
def file_raw(aid):
    a = db.get_or_404(Attachment, aid); own(a.contract)
    return send_from_directory(app.config['UPLOAD_DIR'], a.stored,
                               mimetype=mimetypes.guess_type(a.name)[0] or 'application/octet-stream',
                               download_name=a.name, as_attachment=bool(request.args.get('dl')))


@app.route('/files/<int:aid>/delete', methods=['POST'])
def file_delete(aid):
    a = db.get_or_404(Attachment, aid); own(a.contract)
    cid = a.contract_id; _rm(a)
    db.session.delete(a); db.session.commit()
    return redirect(request.referrer or url_for('contract_detail', cid=cid))


# ---------- 数据接口 ----------
def _top(kind):
    ps = sorted(Partner.query.filter_by(kind=kind).all(), key=lambda p: -p.total)[:8]
    return [{'name': p.name, 'value': round(p.total)} for p in ps if p.total]


def _kinds(mains, direction):  # 某类合同涉及的货物种类数（含子合同）
    return len({x.cargo_id for c in mains if c.direction == direction for x in [c] + list(c.children) if x.cargo_id})


def yoy_stats(mains, k):
    """同比：当前累计值 vs 一年前同一天的累计值（按签订/收付款/退款/发车日期回推；无日期的记录两期都计入）。"""
    today = date.today()
    try:
        ly = today.replace(year=today.year - 1)
    except ValueError:
        ly = today.replace(year=today.year - 1, day=28)
    ok = lambda dt: dt is None or dt <= ly
    contracts = lambda ds: [c for c in mains if c.direction in ds and ok(c.sign_date)]
    sal = sum(c.eff for c in contracts(('sales',))); pur = sum(c.eff for c in contracts(('purchase',)))
    svc = sum(c.eff for c in contracts(('warehouse', 'transport')))
    rec = 0.0
    for c in mains:
        if c.direction == 'sales':
            for x in [c] + list(c.children):
                rec += sum(p.amount * (x.rate or 1) for p in x.payments if ok(p.pay_date)) - sum(r.amount * (x.rate or 1) for r in x.refunds if ok(r.refund_date))
    ships = [s for s in Shipment.query.all() if can_see(s.contract)]
    g = lambda cur, old: None if not old else round((cur - old) / abs(old) * 100, 1)
    old_rate = rec / sal if sal else None
    return dict(k_sal=g(k['sales'], sal), k_pur=g(k['purchase'], pur), k_diff=g(k['diff'], sal - pur - svc), k_recv=g(k['received'], rec),
                k_rate=None if old_rate is None else round((k['received'] / k['sales'] - old_rate) * 100 if k['sales'] else 0, 1),
                k_ship=g(len(ships), sum(1 for s in ships if ok(s.depart_date))), base_date=ly.isoformat())


@app.route('/api/stats')
def api_stats():
    mains = scope(Contract.query.filter_by(parent_id=None).all())
    pur = sum(c.eff for c in mains if c.direction == 'purchase')
    sal = sum(c.eff for c in mains if c.direction == 'sales')
    m = defaultdict(lambda: [0, 0]); st = defaultdict(int)
    for c in mains:
        st[c.status] += 1
        if c.sign_date and c.direction in ('purchase', 'sales'):
            m[c.sign_date.strftime('%Y-%m')][c.direction == 'sales'] += c.eff
    ks = sorted(m)
    res = dict(kpi=dict(purchase=pur, sales=sal, diff=sal - pur - sum(c.eff for c in mains if c.direction in ('warehouse', 'transport')), count=len(mains),
                            paid=sum(c.paid for c in mains if c.is_out),
                            received=sum(c.paid for c in mains if c.direction == 'sales'),
                            invoiced=sum(c.invoiced for c in mains),
                            active=sum(1 for c in mains if c.status == '执行中'),
                            suppliers=Partner.query.filter_by(kind='supplier').count(),
                            customers=Partner.query.filter_by(kind='customer').count()),
                   months=ks, pur=[round(m[k][0]) for k in ks], sal=[round(m[k][1]) for k in ks],
                   status=[{'name': k, 'value': v} for k, v in st.items()],
                   top_sup=_top('supplier'), top_cus=_top('customer'))
    extra_stats(res, mains)
    res['yoy'] = yoy_stats(mains, res['kpi'])
    today = date.today(); ym = today.strftime('%Y-%m'); amts = [c.eff for c in mains]
    mm = [c for c in mains if c.sign_date and c.sign_date.strftime('%Y-%m') == ym]
    yy = [c for c in mains if c.sign_date and c.sign_date.year == today.year]
    res['cinfo'] = dict(total=len(mains), total_amt=sum(amts), avg=(sum(amts) / len(amts) if amts else 0), max=max(amts, default=0),
                        month=len(mm), month_amt=sum(c.eff for c in mm), year=len(yy), year_amt=sum(c.eff for c in yy),
                        pur_kinds=_kinds(mains, 'purchase'), pur_tons=sum(c.eff_qty for c in mains if c.direction == 'purchase'),
                        sal_kinds=_kinds(mains, 'sales'), sal_tons=sum(c.eff_qty for c in mains if c.direction == 'sales'),
                        sales=sum(1 for c in mains if c.direction == 'sales'), purchase=sum(1 for c in mains if c.direction == 'purchase'),
                        subs=sum(len(c.children) for c in mains), month_label=today.strftime('%Y年%m月'))
    return jsonify(res)


@app.route('/api/graph')
def api_graph():
    mains = [c for c in scope(Contract.query.filter_by(parent_id=None).all()) if c.direction in ('purchase', 'sales')]
    links = []; sold = set()
    for c in mains:
        if c.direction == 'purchase':
            links.append(['S|' + c.partner.name, 'P|' + c.no, round(c.eff)])
        else:
            src = ('P|' + c.link.no) if c.link else 'X|未关联采购'
            if c.link:
                sold.add(c.link_id)
            links.append([src, 'Q|' + c.no, round(c.eff)])
            links.append(['Q|' + c.no, 'C|' + c.partner.name, round(c.eff)])
    for c in mains:
        if c.direction == 'purchase' and c.id not in sold:
            links.append(['P|' + c.no, 'X|库存/待售', round(c.eff)])
    links = [l for l in links if l[2] > 0]
    names = sorted({n for l in links for n in l[:2]})
    # 往来单位关系图
    gn = [{'name': '本公司', 'cat': 1, 'value': 0}]; ge = []
    for kind, cat in (('supplier', 0), ('customer', 2)):
        for p in Partner.query.filter_by(kind=kind):
            gn.append({'name': p.name, 'cat': cat, 'value': round(p.total), 'logo': '/partners/%d/logo' % p.id, 'auto': not p.logo})
            pd = round(sum(c.paid for c in p.mains))
            ge.append([p.name, '本公司', round(p.total), pd] if cat == 0 else ['本公司', p.name, round(p.total), pd])
    pn, pe = build_pay(mains)
    top = lambda cat: [{'name': n['name'], 'value': n['value']} for n in sorted((x for x in gn if x['cat'] == cat and x['value']), key=lambda x: -x['value'])[:5]]
    return jsonify(top_sup=top(0), top_cus=top(2), pnodes=pn, pedges=pe, nodes=[{'name': n} for n in names], links=[{'source': a, 'target': b, 'value': v} for a, b, v in links],
                   gnodes=gn, gedges=[{'source': a, 'target': b, 'value': v, 'paid': pd} for a, b, v, pd in ge])


def build_pay(mains, services=False):
    """合同级关系图（6 列）：供应商/服务商 → 采购合同 → 采购子合同 → 销售子合同 → 销售合同 → 客户。
    连线带付款/回款进度；子合同可关联对应的（采购）合同或子合同；节点和连线带 cid，供前端点击预览。"""
    pn, pe, seen, eseen = [], [], set(), set()

    def node(col, key, label, partner=None, contract=None):
        if key not in seen:
            seen.add(key); n = {'name': key, 'label': label, 'col': col}
            if partner:
                n['logo'] = '/partners/%d/logo' % partner.id; n['auto'] = not partner.logo
            if contract:
                n['cid'] = contract.id
            pn.append(n)

    def edge(s, t, kind, c=None):
        if (s, t) in eseen:
            return
        eseen.add((s, t)); e = {'source': s, 'target': t, 'kind': kind}
        if c is not None:
            e.update(total=round(c.eff), paid=round(c.paid), inv=round(c.invoiced), cid=c.id)
        pe.append(e)

    def pkey(c):
        return ('p|' if c.parent_id else 'P|') + c.no

    def add_purchase(m):  # 供应商 → 主合同 → 子合同
        if not m.partner or not (m.direction == 'purchase' or (services and m.direction in ('warehouse', 'transport'))):
            return
        s, p = 'S|' + m.partner.name, 'P|' + m.no
        node(0, s, m.partner.name, m.partner); node(1, p, m.no + ('' if m.direction == 'purchase' else '（' + DIR[m.direction] + '）'), contract=m)
        edge(s, p, 'pay', m)
        for sub in sorted(m.children, key=lambda x: x.no):
            if can_see(sub):
                k = 'p|' + sub.no; node(2, k, sub.no, contract=sub); edge(p, k, 'pay', sub)

    def link_from(target):  # 销售(子)合同所对应的采购(子)合同
        t = target.link
        if not t or not can_see(t):
            return None
        add_purchase(t.parent or t)
        if pkey(t) not in seen:
            node(2 if t.parent_id else 1, pkey(t), t.no, contract=t)
        return pkey(t)

    for c in mains:
        add_purchase(c)
    for c in mains:
        if c.partner and c.direction == 'sales':
            q, cu = 'Q|' + c.no, 'C|' + c.partner.name
            node(4, q, c.no, contract=c); node(5, cu, c.partner.name, c.partner); edge(q, cu, 'recv', c)
            src = link_from(c)
            if src:
                edge(src, q, 'link')
            for sub in sorted(c.children, key=lambda x: x.no):
                if not can_see(sub):
                    continue
                k = 'q|' + sub.no; node(3, k, sub.no, contract=sub); edge(k, q, 'recv', sub)
                src = link_from(sub)
                if src:
                    edge(src, k, 'link')
    return pn, pe


@app.route('/api/contract/<int:cid>/graph')
def api_contract_graph(cid):
    c = get_contract(cid); root = c.parent or c
    mains, seen, queue = [root], {root.id}, [root]
    while queue:  # 沿购销关联（含子合同）扩展到整条链路
        m = queue.pop(0); grp = [m] + list(m.children); nxt = []
        for x in grp:
            if x.link:
                nxt.append(x.link.parent or x.link)
        for y in Contract.query.filter(Contract.link_id.in_([x.id for x in grp])).all():
            nxt.append(y.parent or y)
        for n in nxt:
            if n.id not in seen and can_see(n):
                seen.add(n.id); mains.append(n); queue.append(n)
    pn, pe = build_pay(sorted(mains, key=lambda x: x.id), services=True)
    return jsonify(pnodes=pn, pedges=pe)


@app.route('/api/contract/<int:cid>/brief')
def api_contract_brief(cid):
    c = get_contract(cid); ents = [c] + sorted(c.children, key=lambda x: x.no)
    pays, refs, files = [], [], []
    for x in ents:
        for p in x.payments:
            pays.append(dict(date=p.pay_date.isoformat() if p.pay_date else '', amount=p.amount, currency=x.currency, stage=p.stage or '', method=p.method or '', ref=p.ref or '', no=x.no))
        for r in x.refunds:
            refs.append(dict(date=r.refund_date.isoformat() if r.refund_date else '', amount=r.amount, currency=x.currency, reason=r.reason or '', method=r.method or '', no=x.no))
        for a in x.files:
            files.append(dict(id=a.id, name=a.name, category=a.category or '', size=a.size or 0, no=x.no))
    files.sort(key=lambda a: (a['category'] != '合同正本', a['no'] != c.no))
    pays.sort(key=lambda p: p['date']); refs.sort(key=lambda p: p['date'])
    return jsonify(id=c.id, no=c.no, sys_code=c.sys_code or '', title=c.title, direction=DIR[c.direction], out=c.is_out, partner=c.partner.name if c.partner else '',
                   amount=c.amount, currency=c.currency, cny=round(c.eff), sign_date=c.sign_date.isoformat() if c.sign_date else '', status=c.status or '',
                   paid=round(c.paid), refunded=round(c.refunded), invoiced=round(c.invoiced), cargo=c.cargo.name if c.cargo else '',
                   children=[dict(id=x.id, no=x.no, title=x.title, cny=round(x.cny)) for x in ents[1:]], files=files, payments=pays, refunds=refs)


@app.route('/api/project/<int:pid>/graph')
def api_project_graph(pid):
    pn, pe = build_pay(db.get_or_404(Project, pid).mains, services=True)
    return jsonify(pnodes=pn, pedges=pe)


# ---------- 物流运输 ----------
@app.route('/contracts/<int:cid>/shipment', methods=['POST'])
def shipment_add(cid):
    get_contract(cid); f = request.form
    t = lambda k: f.get(k, '').strip()
    s = edit_target(Shipment, f, cid) or Shipment(contract_id=cid)
    s.waybill = t('waybill'); s.plate = t('plate'); s.driver = t('driver'); s.phone = t('phone'); s.carrier = t('carrier')
    s.origin = t('origin'); s.destination = t('destination'); s.cargo = t('cargo'); s.qty = f.get('qty', type=float) or 0; s.unit = t('unit') or '吨'
    s.depart_date = d(f.get('depart_date')); s.arrive_date = d(f.get('arrive_date')); s.status = f.get('status') or '待发运'; s.note = t('note')
    if not s.id:
        db.session.add(s)
    db.session.commit()
    return redirect(url_for('contract_detail', cid=cid))


@app.route('/shipments/<int:sid>/status', methods=['POST'])
def shipment_status(sid):
    s = db.get_or_404(Shipment, sid); own(s.contract); s.status = request.form['status']
    if s.status == '已到达' and not s.arrive_date:
        s.arrive_date = datetime.now().date()
    db.session.commit()
    return redirect(request.referrer or url_for('shipments'))


@app.route('/shipments/<int:sid>/delete', methods=['POST'])
def shipment_delete(sid):
    x = db.get_or_404(Shipment, sid); own(x.contract)
    db.session.delete(x); db.session.commit()
    return redirect(request.referrer or url_for('shipments'))


@app.route('/shipments')
def shipments():
    st = request.args.get('status', ''); items = [x for x in Shipment.query.order_by(Shipment.id.desc()).all() if can_see(x.contract)]
    return render_template('shipments.html', items=[s for s in items if not st or s.status == st], st=st,
                           qty=sum(s.qty or 0 for s in items if s.status != '已作废'))


# ---------- 项目管理 ----------
@app.route('/projects')
def projects():
    return render_template('projects.html', items=Project.query.order_by(Project.id.desc()).all())


@app.route('/projects/new')
@app.route('/projects/<int:pid>/edit')
def project_form(pid=None):
    return render_template('project_form.html', p=db.get_or_404(Project, pid) if pid else None)


@app.route('/projects/save', methods=['POST'])
def project_save():
    f = request.form; pid = f.get('id', type=int)
    p = db.session.get(Project, pid) if pid else Project()
    p.code = f['code'].strip(); p.name = f['name'].strip(); p.manager = f.get('manager', '').strip()
    p.status = f.get('status'); p.start_date = d(f.get('start_date')); p.end_date = d(f.get('end_date')); p.note = f.get('note')
    if not pid:
        db.session.add(p)
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback(); flash('项目编号已存在')
        return redirect(request.referrer or url_for('projects'))
    return redirect(url_for('project_detail', pid=p.id))


@app.route('/projects/<int:pid>')
def project_detail(pid):
    p = db.get_or_404(Project, pid)
    ships = [s for c in p.mains for x in [c] + list(c.children) for s in x.shipments]
    free = scope(Contract.query.filter_by(project_id=None, parent_id=None).order_by(Contract.no).all())
    return render_template('project_detail.html', p=p, st=p.stats(), ships=ships, free=free)


@app.route('/projects/<int:pid>/attach', methods=['POST'])
def project_attach(pid):
    db.get_or_404(Project, pid)
    c = db.session.get(Contract, request.form.get('contract_id', type=int) or 0)
    if c:
        c.project_id = pid; db.session.commit()
    return redirect(url_for('project_detail', pid=pid))


@app.route('/projects/<int:pid>/detach/<int:cid>', methods=['POST'])
def project_detach(pid, cid):
    c = get_contract(cid)
    if c.project_id == pid:
        c.project_id = None; db.session.commit()
    return redirect(url_for('project_detail', pid=pid))


@app.route('/projects/<int:pid>/delete', methods=['POST'])
def project_delete(pid):
    p = db.get_or_404(Project, pid)
    for c in p.contracts:
        c.project_id = None
    db.session.delete(p); db.session.commit()
    return redirect(url_for('projects'))


# ---------- 业务档案类别 / 文件改名 ----------
@app.route('/categories')
def categories():
    items = ArchiveCategory.query.order_by(ArchiveCategory.id).all()
    return render_template('categories.html', items=[(x, Attachment.query.filter_by(category=x.name).count()) for x in items])


@app.route('/categories/add', methods=['POST'])
def category_add():
    n = request.form.get('name', '').strip()
    if not n:
        flash('类别名称不能为空')
    elif ArchiveCategory.query.filter_by(name=n).first():
        flash('该类别已存在')
    else:
        db.session.add(ArchiveCategory(name=n)); db.session.commit()
    return redirect(url_for('categories'))


@app.route('/categories/<int:xid>/rename', methods=['POST'])
def category_rename(xid):
    x = db.get_or_404(ArchiveCategory, xid); n = request.form.get('name', '').strip()
    if n and n != x.name and not ArchiveCategory.query.filter_by(name=n).first():
        Attachment.query.filter_by(category=x.name).update({'category': n}); x.name = n; db.session.commit()
    else:
        flash('名称为空或已存在')
    return redirect(url_for('categories'))


@app.route('/categories/<int:xid>/delete', methods=['POST'])
def category_delete(xid):
    x = db.get_or_404(ArchiveCategory, xid)
    db.session.delete(x); db.session.commit()  # 已归类的文件保留原类别名称
    return redirect(url_for('categories'))


@app.route('/files/<int:aid>/rename', methods=['POST'])
def file_rename(aid):
    a = db.get_or_404(Attachment, aid); own(a.contract); n = request.form.get('name', '').strip()
    if n:
        a.name = n if '.' in n else n + os.path.splitext(a.name)[1]; db.session.commit()
    return redirect(request.referrer or url_for('files'))


@app.route('/files/<int:aid>/category', methods=['POST'])
def file_category(aid):
    """档案分类在上传时确定；旧接口保留以兼容旧页面，但禁止事后修改。"""
    a = db.get_or_404(Attachment, aid)
    own(a.contract)
    flash('档案分类在上传时确定，上传后不可修改')
    return redirect(url_for('contract_detail', cid=a.contract_id))


def save_upload(fs, ext):
    stored = uuid.uuid4().hex + ext
    save_optimized_upload(fs, os.path.join(app.config['UPLOAD_DIR'], stored))
    return stored


def rm_stored(name):
    if name:
        try:
            os.remove(os.path.join(app.config['UPLOAD_DIR'], name))
        except OSError:
            pass


def _hue(s):
    return int(hashlib.md5(s.encode('utf-8')).hexdigest()[:6], 16) % 360


def name_logo(name, w=240, h=80):
    """未上传 Logo 时，按公司全名自动生成 240×80 像素的名称图片（SVG）。"""
    per = 10
    lines = [name[i:i + per] for i in range(0, len(name), per)] or ['']
    if len(lines) > 2:
        lines = lines[:2]; lines[1] = lines[1][:per - 1] + '…'
    fs = min(26, (w - 24) / max(1, max(len(x) for x in lines)))
    y0 = (h - len(lines) * fs * 1.2) / 2 + fs * 0.95
    txt = ''.join(f'<text x="{w // 2}" y="{y0 + i * fs * 1.2:.1f}" text-anchor="middle" font-size="{fs:.1f}" font-weight="600" '
                  f'font-family="PingFang SC,Microsoft YaHei,Arial,sans-serif" fill="#fff">{xml_escape(t)}</text>' for i, t in enumerate(lines))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
            f'<rect width="{w}" height="{h}" rx="12" fill="hsl({_hue(name)},55%,36%)"/>{txt}</svg>')


def cargo_icon(name=''):
    hue = _hue(name) if name else 210
    a, b, c = (f'hsl({hue},65%,{x}%)' for x in (62, 45, 53))
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="96" height="96" viewBox="0 0 96 96">'
            f'<polygon points="48,10 86,28 48,46 10,28" fill="{a}"/><polygon points="10,28 48,46 48,88 10,70" fill="{b}"/>'
            f'<polygon points="86,28 48,46 48,88 86,70" fill="{c}"/><polygon points="38,15 76,33 66,38 28,20" fill="rgba(255,255,255,.55)"/>'
            '<polygon points="48,46 48,88 58,83 58,41" fill="rgba(255,255,255,.35)"/></svg>')


def _img(stored, fallback_svg):
    hdr = {'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-cache'}
    if stored and os.path.exists(os.path.join(app.config['UPLOAD_DIR'], stored)):
        r = send_from_directory(app.config['UPLOAD_DIR'], stored, mimetype=mimetypes.guess_type(stored)[0] or 'application/octet-stream')
    else:
        r = Response(fallback_svg, mimetype='image/svg+xml')
    r.headers.update(hdr)
    return r


@app.route('/partners/<int:pid>/logo')
def partner_logo(pid):
    p = db.get_or_404(Partner, pid)
    return _img(p.logo, name_logo(p.name))


@app.route('/partnerdocs/<int:did>/raw')
def partnerdoc_raw(did):
    x = db.get_or_404(PartnerDoc, did)
    return send_from_directory(app.config['UPLOAD_DIR'], x.stored, mimetype=mimetypes.guess_type(x.name)[0] or 'application/octet-stream',
                               download_name=x.name, as_attachment=bool(request.args.get('dl')))


@app.route('/partnerdocs/<int:did>/rename', methods=['POST'])
def partnerdoc_rename(did):
    x = db.get_or_404(PartnerDoc, did); t = request.form.get('title', '').strip()
    if t:
        x.title = t; db.session.commit()
    return '', 204


@app.route('/partnerdocs/<int:did>/delete', methods=['POST'])
def partnerdoc_delete(did):
    x = db.get_or_404(PartnerDoc, did); rm_stored(x.stored)
    db.session.delete(x); db.session.commit()
    return '', 204


# ---------- 货物维护 ----------
@app.route('/cargos')
def cargos():
    items = Cargo.query.order_by(Cargo.name).all()
    return render_template('cargos.html', hs_total=HsCode.query.count(), items=items, used={c.id: Contract.query.filter_by(cargo_id=c.id).count() for c in items})


@app.route('/cargos/save', methods=['POST'])
def cargo_save():
    f = request.form; cid = f.get('id', type=int)
    c = db.session.get(Cargo, cid) if cid else Cargo()
    for k in ('code', 'name', 'spec', 'unit', 'hs_code', 'origin', 'note'):
        setattr(c, k, f.get(k, '').strip())
    if not c.name:
        flash('货物名称不能为空'); return redirect(url_for('cargos'))
    c.unit = c.unit or '吨'; c.price = f.get('price', type=float) or 0
    c.hs_code = c.hs_code.replace('.', '').replace(' ', '')
    c.hs_name = f.get('hs_name', '').strip()
    if c.hs_code and not c.hs_name:
        h = db.session.get(HsCode, c.hs_code)
        c.hs_name = h.name if h else ''
    if not cid:
        db.session.add(c)
    im = request.files.get('image')
    if im and im.filename:
        ext = os.path.splitext(im.filename)[1].lower()
        if ext in IMG_EXT:
            rm_stored(c.image); c.image = save_upload(im, ext)
        else:
            flash('图片仅支持 png / jpg / gif / webp')
    if f.get('clear_image'):
        rm_stored(c.image); c.image = None
    db.session.commit()
    return redirect(url_for('cargos'))


@app.route('/cargos/<int:cid>/delete', methods=['POST'])
def cargo_delete(cid):
    c = db.get_or_404(Cargo, cid)
    if Contract.query.filter_by(cargo_id=cid).count():
        flash('该货物已被合同引用，无法删除')
    else:
        rm_stored(c.image); db.session.delete(c); db.session.commit()
    return redirect(url_for('cargos'))


@app.route('/api/hs')
def api_hs():
    q = request.args.get('q', '').strip().replace('.', '')
    if not q:
        return jsonify([])
    qs = HsCode.query.filter(db.or_(HsCode.code.like(q + '%'), HsCode.name.contains(q))).order_by(HsCode.code).limit(20)
    return jsonify([[x.code, x.name] for x in qs])


@app.route('/hs/import', methods=['POST'])
def hs_import():
    f = request.files.get('file'); n = 0
    if not f or not f.filename:
        flash('请选择文件'); return redirect(url_for('cargos'))
    raw = f.read()
    for enc in ('utf-8-sig', 'gb18030'):
        try:
            text = raw.decode(enc); break
        except UnicodeDecodeError:
            continue
    else:
        flash('文件编码无法识别，请另存为 UTF-8 的 CSV'); return redirect(url_for('cargos'))
    import csv, io as _io
    for row in csv.reader(_io.StringIO(text)):
        if len(row) < 2:
            row = re.split(r'[\t ]+', row[0], 1) if row else []
        if len(row) < 2:
            continue
        code = re.sub(r'[^0-9]', '', row[0])
        if 2 <= len(code) <= 10 and row[1].strip():
            h = db.session.get(HsCode, code)
            if h:
                h.name = row[1].strip()
            else:
                db.session.add(HsCode(code=code, name=row[1].strip()))
            n += 1
    db.session.commit()
    flash('已导入 / 更新 %d 条 HS 编码' % n)
    return redirect(url_for('cargos'))


@app.route('/cargos/<int:cid>/image')
def cargo_image(cid):
    c = db.session.get(Cargo, cid) if cid else None
    return _img(c.image if c else None, cargo_icon(c.name if c else ''))


# ---------- 系统设置（菜单显示 / 基本信息） ----------
def compression_config():
    try:
        return validate_compression(json.loads(get_setting('upload_compression', '{}')))
    except (ValueError, TypeError):
        return DEFAULT_COMPRESSION.copy()


def save_optimized_upload(file_storage, destination):
    return _save_optimized_upload(file_storage, destination, compression_config())


@app.route('/settings/compression', methods=['POST'])
def compression_save():
    if g.me.role != 'admin':
        abort(403)
    try:
        if request.form.get('reset') == '1':
            config = DEFAULT_COMPRESSION.copy()
        else:
            config = dict(enabled='enabled' in request.form, png='png' in request.form, mode=request.form['mode'])
            config.update({k: request.form[k] for k in COMPRESSION_RANGES})
            config = validate_compression(config)
        set_setting('upload_compression', json.dumps(config))
        flash('文件压缩设置已保存，新上传文件立即生效')
    except (ValueError, TypeError, KeyError):
        flash('压缩参数无效，请检查输入范围')
    return redirect('/settings?section=compression')


@app.route('/settings')
def settings():
    return render_template('settings.html', compression=compression_config(), compression_ranges=COMPRESSION_RANGES, gs_available=bool(ghostscript_executable()), archive_order=archive_order(), menus=MENUS, hidden=hidden_menus(), hub=get_setting('hub_city', '乌鲁木齐'),
                           company=get_setting('company_name', DEFAULT_COMPANY), nbg=len(login_bgs()), rules=code_rules(), code_dates=CODE_DATES,
                           ui=ui_conf(), sort_partners=get_setting('sort_partners', 'name_asc'), sys_title=get_setting('sys_title', ''), reasons='\n'.join(refund_reasons()),
                           lg=dict(copyright=get_setting('login_copyright', '版权所有 © %d %s' % (datetime.now().year, get_setting('company_name', DEFAULT_COMPANY))),
                                   icp=get_setting('login_icp', ''), phone=get_setting('login_phone', '')),
                           region_data=REGION_DATA, hs_total=HsCode.query.count(), fonts={'sans': '默认（黑体类）', 'hei': '黑体', 'song': '宋体', 'kai': '楷体'})


@app.route('/settings/menu-layout', methods=['POST'])
def menu_layout_save():
    layout = request.form.get('layout')
    if layout not in ('classic', 'portal'):
        flash('无效的菜单布局')
    else:
        set_setting('ui_menu_layout', layout)
        flash('菜单布局已保存')
    return redirect('/settings?section=ui')


@app.route('/settings/ui-reset', methods=['POST'])
def ui_reset():
    if g.me.role != 'admin': abort(403)
    defaults = {'ui_side':14,'ui_title':22,'ui_body':14,'ui_label':13,'ui_th':13,'ui_code':13,'ui_name':14,'ui_value':14}
    for k,v in defaults.items():
        row = db.session.get(Setting,k)
        if row: row.value = str(v)
        else: db.session.add(Setting(key=k,value=str(v)))
    db.session.commit()
    flash('已恢复推荐字号，字体及菜单布局保持不变')
    return redirect('/settings?section=ui')


@app.route('/settings/save', methods=['POST'])
def settings_save():
    f = request.form; shown = set(f.getlist('menu'))
    set_setting('hidden_menus', json.dumps([m[0] for m in MENUS if m[0] not in shown and m[0] != 'dashboard']))
    set_setting('company_name', f.get('company', '').strip() or DEFAULT_COMPANY)
    set_setting('sys_title', f.get('sys_title', '').strip())
    for k in ('ui_side', 'ui_title', 'ui_body', 'ui_label', 'ui_th', 'ui_code', 'ui_name', 'ui_value'):
        set_setting(k, str(f.get(k, type=int) or ''))
    set_setting('ui_font', f.get('ui_font', 'sans') if f.get('ui_font') in FONTS else 'sans')
    for k in ('ui_font_zh', 'ui_font_west'):
        v = f.get(k, '').strip()[:80]
        if v and not re.fullmatch(r'[\w\s\-\u4e00-\u9fff]+', v):
            flash('字体名称只能包含字母、数字、中文、空格及连字符'); return redirect('/settings?section=ui')
        set_setting(k, v)
    set_setting('sort_partners', f.get('sort_partners') if f.get('sort_partners') in ('name_asc','name_desc','code_asc','code_desc','id_desc','id_asc') else 'name_asc')
    set_setting('refund_reasons', '\n'.join(x.strip() for x in f.get('reasons', '').splitlines() if x.strip()))
    for k in ('login_copyright', 'login_icp', 'login_phone'):
        set_setting(k, f.get(k, '').strip())
    rules = {}
    for k in DEFAULT_RULES:
        pre = re.sub(r'[^0-9A-Za-z\u4e00-\u9fa5]', '', f.get('rule_prefix_' + k, ''))[:10]
        dt = f.get('rule_date_' + k, 'YYYYMM'); dg = f.get('rule_digits_' + k, type=int) or 4
        sep = f.get('rule_sep_' + k, '-')
        rules[k] = dict(prefix=pre, date=dt if dt in CODE_DATES else 'YYYYMM', digits=max(2, min(8, dg)), sep=sep if sep in ('', '-', '_', '/') else '-')
    set_setting('code_rules', json.dumps(rules, ensure_ascii=False))
    hub = f.get('hub', '').strip()
    if find_coord(hub):
        set_setting('hub_city', hub)
    elif hub:
        flash('未找到该城市/区县名称，总部位置未修改')
    flash('设置已保存')
    return redirect(url_for('settings'))


# ---------- 统计扩展 / 地图 ----------
def extra_stats(res, mains):
    k = res['kpi']
    ships = [s for s in Shipment.query.all() if can_see(s.contract)]
    cost = k['purchase'] + sum(c.eff for c in mains if c.direction in ('warehouse', 'transport'))
    k.update(ar=max(0, k['sales'] - k['received']), ap=max(0, cost - k['paid']), rate=(k['received'] / k['sales'] if k['sales'] else 0),
             projects=Project.query.filter_by(status='进行中').count(), shipments=len(ships),
             in_transit=sum(1 for s in ships if s.status == '运输中'), cargos=Cargo.query.count(), refunded=sum(c.refunded for c in mains))
    cash = defaultdict(lambda: [0, 0])
    for p in Payment.query.all():
        if p.pay_date and can_see(p.contract):
            cash[p.pay_date.strftime('%Y-%m')][0 if p.contract.is_out else 1] += p.cny
    ks = sorted(cash)
    cs = defaultdict(lambda: [0, 0])
    for c in mains:
        if c.cargo_id and c.direction in ('purchase', 'sales'):
            cs[c.cargo.name][c.direction == 'sales'] += c.eff
    st = defaultdict(int)
    for s in ships:
        st[s.status] += 1
    pj = sorted(Project.query.all(), key=lambda p: -p.stats()['margin'])[:8]
    res.update(cash_months=ks, cash_out=[round(cash[x][0]) for x in ks], cash_in=[round(cash[x][1]) for x in ks],
               cargo_sales=sorted(({'name': n, 'value': round(v[1])} for n, v in cs.items() if v[1]), key=lambda x: -x['value']),
               cargo_purchase=sorted(({'name': n, 'value': round(v[0])} for n, v in cs.items() if v[0]), key=lambda x: -x['value']),
               project_margin=[{'name': p.name, 'value': round(p.stats()['margin'])} for p in pj],
               ship_status=[{'name': n, 'value': v} for n, v in st.items()])


@app.route('/api/map')
def api_map():
    hub_name = get_setting('hub_city', '乌鲁木齐')
    hub = find_coord(hub_name) or CITIES['乌鲁木齐']
    pts = {}
    for p in Partner.query.all():
        r = REGIONS.get(p.region_code or '')
        if r and p.city:  # 大屏只标注到市一级：同一城市的单位合并为一个点
            key, label, coord = r['p'] + r['c'], r['c'], (r.get('clng') or p.lng, r.get('clat') or p.lat)
            place = ' · '.join(dict.fromkeys(x for x in (p.province, p.city) if x))
        else:  # 旧数据：只有城市名
            label = (p.city or '').strip(); coord = find_coord(label) if label else None
            if not coord:
                continue
            key, place = label, label
        e = pts.setdefault(key, {'city': label, 'place': place, 'coord': list(coord), 'partners': [], 'kinds': set(), 'amount': 0, 'cargo': {}})
        e['partners'].append(p.name); e['kinds'].add(p.kind); e['amount'] += p.total
        for c in p.mains:
            if c.cargo:
                x = e['cargo'].setdefault(c.cargo_id, [c.cargo.name, 0]); x[1] += c.eff
    out = []
    for e in pts.values():
        best = max(e['cargo'].items(), key=lambda kv: kv[1][1], default=None)
        out.append({'city': e['city'], 'place': e['place'], 'coord': e['coord'], 'partners': e['partners'], 'kinds': sorted(e['kinds']), 'amount': round(e['amount']),
                    'cargo': best[1][0] if best else '货物', 'img': '/cargos/%d/image' % (best[0] if best else 0)})
    return jsonify(hub={'name': hub_name, 'coord': hub, 'company': get_setting('company_name', DEFAULT_COMPANY)}, points=out)


# ---------- 帮助中心（根据当前启用的菜单自动生成） ----------
import helpdoc


def _help_ctx():
    h = hidden_menus()
    ok = {m[0] for m in MENUS if m[0] not in h and m[3] not in h} | {'login', 'settings'}
    return dict(company=get_setting('company_name', DEFAULT_COMPANY), version=VERSION, ok=ok, admin=g.me.role == 'admin',
                rules=code_rules(), reasons=refund_reasons())


@app.route('/help')
def help_home():
    return render_template('help.html', mode='home')


@app.route('/help/manual')
def help_manual():
    return render_template('help.html', mode='manual', doc=helpdoc.manual(_help_ctx()))


@app.route('/help/flow')
def help_flow():
    c = _help_ctx()
    return render_template('help.html', mode='flow', doc=helpdoc.flow(c), svg=helpdoc.flow_svg(helpdoc.flow(c)))


def _help_file(kind):
    c = _help_ctx(); doc = helpdoc.manual(c) if kind == 'manual' else helpdoc.flow(c)
    name = '%s%s-%s' % (c['company'], '操作手册' if kind == 'manual' else '业务流程', 'v' + VERSION)
    data = helpdoc.to_docx(doc, c, kind)
    if data is None:  # 未安装 python-docx：退回为 HTML 文件
        r = make_response(helpdoc.to_html(doc, c, kind)); r.mimetype = 'text/html'; ext = 'html'
    else:
        r = make_response(data); r.mimetype = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'; ext = 'docx'
    from urllib.parse import quote
    r.headers['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(name + '.' + ext)
    return r


@app.route('/help/manual.docx')
def help_manual_file():
    return _help_file('manual')


@app.route('/help/flow.docx')
def help_flow_file():
    return _help_file('flow')


# ---------- 登录页背景照片（管理员在“系统设置”上传实景照片） ----------
def login_bgs():
    try:
        lst = json.loads(get_setting('login_bgs', '[]'))
    except ValueError:
        lst = []
    return [x for x in lst if os.path.exists(os.path.join(app.config['UPLOAD_DIR'], x))]


@app.route('/login-bg/<int:i>')
def login_bg(i):
    lst = login_bgs()
    if i >= len(lst):
        abort(404)
    r = send_from_directory(app.config['UPLOAD_DIR'], lst[i], mimetype=mimetypes.guess_type(lst[i])[0] or 'image/jpeg')
    r.headers['Cache-Control'] = 'public, max-age=300'; r.headers['X-Content-Type-Options'] = 'nosniff'
    return r


@app.route('/ui-font')
def ui_font():
    ff = get_setting('ui_font_file', '')
    if not ff or not os.path.exists(os.path.join(app.config['UPLOAD_DIR'], ff)):
        abort(404)
    r = send_from_directory(app.config['UPLOAD_DIR'], ff, mimetype='font/' + os.path.splitext(ff)[1][1:])
    r.headers['Cache-Control'] = 'public, max-age=86400'
    return r


@app.route('/settings/font', methods=['POST'])
def font_upload():
    f = request.files.get('font')
    ext = os.path.splitext(f.filename)[1].lower() if f and f.filename else ''
    if ext not in ('.ttf', '.otf', '.woff', '.woff2'):
        flash('字体文件仅支持 ttf / otf / woff / woff2')
    else:
        data = f.read()
        if len(data) > 40 * 1024 * 1024:
            flash('字体文件不能超过 40 MB')
        else:
            rm_stored(get_setting('ui_font_file', ''))
            stored = uuid.uuid4().hex + ext
            with open(os.path.join(app.config['UPLOAD_DIR'], stored), 'wb') as fh:
                fh.write(data)
            set_setting('ui_font_file', stored); set_setting('ui_font_name', f.filename)
            flash('字体已上传并应用')
    return redirect(url_for('settings'))


@app.route('/settings/font-delete', methods=['POST'])
def font_delete():
    rm_stored(get_setting('ui_font_file', '')); set_setting('ui_font_file', ''); set_setting('ui_font_name', '')
    flash('已恢复内置字体')
    return redirect(url_for('settings'))


@app.route('/settings/bg-add', methods=['POST'])
def settings_bg_add():
    lst = login_bgs()
    for f in request.files.getlist('photos'):
        if not f.filename:
            continue
        ext = os.path.splitext(f.filename)[1].lower()
        if len(lst) >= 8:
            flash('最多保留 8 张背景照片'); break
        if ext in ('.jpg', '.jpeg', '.png', '.webp'):
            lst.append(save_upload(f, ext))
        else:
            flash('背景照片仅支持 jpg / png / webp')
    set_setting('login_bgs', json.dumps(lst))
    return redirect(url_for('settings'))


@app.route('/settings/bg-delete/<int:i>', methods=['POST'])
def settings_bg_delete(i):
    lst = login_bgs()
    if i < len(lst):
        rm_stored(lst.pop(i)); set_setting('login_bgs', json.dumps(lst))
    return redirect(url_for('settings'))


def seed():
    if Partner.query.count():
        return
    s = [Partner(kind='supplier', name=n, contact=c, country=k) for n, c, k in
         [('乌鲁木齐金棉纺织', '张伟', '中国'), ('哈萨克斯坦阿拉木图农产', 'Ivanov', '哈萨克斯坦')]]
    u = [Partner(kind='customer', name=n, contact=c, country=k) for n, c, k in
         [('塔什干国际贸易', 'Karimov', '乌兹别克斯坦'), ('比什凯克商贸', 'Asanov', '吉尔吉斯斯坦')]]
    db.session.add_all(s + u); db.session.flush()
    p1 = Contract(no='PO-2026-001', title='棉纱年度采购框架', direction='purchase', partner_id=s[0].id,
                  amount=0, sign_date=d('2026-01-10'))
    p2 = Contract(no='PO-2026-002', title='干果采购合同', direction='purchase', partner_id=s[1].id,
                  amount=180000, sign_date=d('2026-03-05'))
    db.session.add_all([p1, p2]); db.session.flush()
    db.session.add_all([
        Contract(no='PO-2026-001-A', title='第一批棉纱', direction='purchase', partner_id=s[0].id, parent_id=p1.id, amount=320000, sign_date=d('2026-02-01')),
        Contract(no='PO-2026-001-B', title='第二批棉纱', direction='purchase', partner_id=s[0].id, parent_id=p1.id, amount=260000, sign_date=d('2026-04-12')),
        Contract(no='SO-2026-001', title='棉纱出口塔什干', direction='sales', partner_id=u[0].id, link_id=p1.id, amount=88000, currency='USD', rate=7.2, sign_date=d('2026-02-20')),
        Contract(no='SO-2026-002', title='干果出口比什凯克', direction='sales', partner_id=u[1].id, link_id=p2.id, amount=215000, sign_date=d('2026-03-28'), status='已完成')])
    db.session.flush()
    q = lambda n: Contract.query.filter_by(no=n).first().id
    dt = d
    db.session.add_all([
        Payment(contract_id=q('PO-2026-001-A'), pay_date=dt('2026-02-05'), amount=96000, stage='预付款', method='电汇T/T', ref='T/T0205'),
        Payment(contract_id=q('PO-2026-001-A'), pay_date=dt('2026-03-10'), amount=224000, stage='尾款', method='电汇T/T', ref='T/T0310'),
        Payment(contract_id=q('PO-2026-001-B'), pay_date=dt('2026-04-15'), amount=78000, stage='预付款', method='信用证L/C'),
        Payment(contract_id=q('PO-2026-002'), pay_date=dt('2026-03-08'), amount=54000, stage='预付款', method='电汇T/T'),
        Payment(contract_id=q('SO-2026-001'), pay_date=dt('2026-03-01'), amount=26400, stage='预付款', method='电汇T/T', ref='USD预收'),
        Payment(contract_id=q('SO-2026-002'), pay_date=dt('2026-04-20'), amount=215000, stage='全款', method='电汇T/T'),
        Invoice(contract_id=q('PO-2026-001-A'), no='FP-0310', amount=320000, tax=36814.16, issue_date=dt('2026-03-12'), status='已开票'),
        Invoice(contract_id=q('PO-2026-002'), no='FP-0402', amount=180000, tax=20707.96, issue_date=dt('2026-04-02'), status='已开票'),
        Invoice(contract_id=q('SO-2026-002'), no='XS-0421', amount=215000, tax=24734.51, issue_date=dt('2026-04-21'), status='已开票')])
    wh_p = Partner(kind='supplier', name='霍尔果斯仓储中心', contact='李明', country='中国')
    tr_p = Partner(kind='supplier', name='乌鲁木齐恒通物流', contact='王强', country='中国')
    db.session.add_all([wh_p, tr_p]); db.session.flush()
    pj1 = Project(code='XJ-2026-01', name='棉纱中亚出口项目', manager='张经理', status='进行中', start_date=dt('2026-01-10'))
    pj2 = Project(code='XJ-2026-02', name='干果进口转售项目', manager='张经理', status='已完成', start_date=dt('2026-03-05'))
    db.session.add_all([pj1, pj2]); db.session.flush()
    wh = Contract(no='WH-2026-001', title='霍尔果斯仓储服务', direction='warehouse', partner_id=wh_p.id, amount=36000, sign_date=dt('2026-02-15'), project_id=pj1.id)
    tr = Contract(no='TR-2026-001', title='棉纱乌鲁木齐至塔什干运输', direction='transport', partner_id=tr_p.id, amount=52000, sign_date=dt('2026-02-25'), project_id=pj1.id)
    db.session.add_all([wh, tr]); db.session.flush()
    for no, pj in (('PO-2026-001', pj1), ('SO-2026-001', pj1), ('PO-2026-002', pj2), ('SO-2026-002', pj2)):
        Contract.query.filter_by(no=no).first().project_id = pj.id
    cg = {n: Cargo(name=n, spec=sp, unit=un, hs_code=h, origin=o) for n, sp, un, h, o in (('棉纱', 'C32S 精梳', '吨', '5205', '新疆'), ('干果', '葡萄干/杏干', '吨', '0806', '中亚'), ('日用百货', '混装', '件', '3924', '义乌'))}
    db.session.add_all(cg.values()); db.session.flush()
    for no, cn in (('PO-2026-001', '棉纱'), ('SO-2026-001', '棉纱'), ('PO-2026-002', '干果'), ('SO-2026-002', '干果')):
        Contract.query.filter_by(no=no).first().cargo_id = cg[cn].id
    for nm, code in (('乌鲁木齐金棉纺织', '659001'), ('哈萨克斯坦阿拉木图农产', '652701'), ('塔什干国际贸易', '653101'), ('比什凯克商贸', '653024'), ('霍尔果斯仓储中心', '654004'), ('乌鲁木齐恒通物流', '650102')):
        apply_region(Partner.query.filter_by(name=nm).first(), code)
    extra = [Partner(kind='supplier', name='义乌小商品供应', country='中国', address='国际商贸城'), Partner(kind='supplier', name='郑州农资集团', country='中国'), Partner(kind='customer', name='广州跨境电商', country='中国')]
    for x, code in zip(extra, ('330782', '410105', '440106')):
        apply_region(x, code)
    db.session.add_all(extra)
    db.session.add_all([
        Payment(contract_id=tr.id, pay_date=dt('2026-03-02'), amount=15600, stage='预付款', method='电汇T/T'),
        Payment(contract_id=wh.id, pay_date=dt('2026-03-01'), amount=36000, stage='全款', method='电汇T/T'),
        Shipment(contract_id=tr.id, waybill='YD0301', plate='新A·12345', driver='买买提', phone='13900000001', carrier='乌鲁木齐恒通物流', origin='乌鲁木齐', destination='塔什干', cargo='棉纱', qty=28, depart_date=dt('2026-03-03'), arrive_date=dt('2026-03-12'), status='已到达'),
        Shipment(contract_id=tr.id, waybill='YD0315', plate='新A·67890', driver='阿力木', phone='13900000002', carrier='乌鲁木齐恒通物流', origin='乌鲁木齐', destination='塔什干', cargo='棉纱', qty=30, depart_date=dt('2026-03-15'), status='运输中')])
    for nm, cc in (('乌鲁木齐金棉纺织', '91650100MA7DEMO001'), ('哈萨克斯坦阿拉木图农产', 'KZ-BIN-DEMO002'), ('塔什干国际贸易', 'UZ-TIN-DEMO003'), ('比什凯克商贸', 'KG-INN-DEMO004')):
        Partner.query.filter_by(name=nm).first().credit_code = cc
    so1 = Contract.query.filter_by(no='SO-2026-001').first()
    db.session.add_all([Express(contract_id=so1.id, company='顺丰国际', tracking_no='SF1234567890', receiver='Karimov', destination='乌兹别克斯坦 塔什干', fee=386, days=6, sent_date=dt('2026-02-22'), content='合同正本、提单副本', note='DHL备用'),
                        Express(contract_id=so1.id, company='EMS', tracking_no='EE987654321CN', receiver='Karimov', destination='乌兹别克斯坦 塔什干', fee=212, days=9, sent_date=dt('2026-03-18'), content='原产地证、发票', note='')])
    db.session.add(Refund(contract_id=so1.id, refund_date=dt('2026-04-01'), amount=1200, reason='质量原因', method='电汇T/T', note='部分批次含杂质，协商退款'))
    db.session.commit()
    backfill()


# ---------- v2.6 业务凭证 ----------
def voucher_scope(v):
    return not v.contracts or any(can_see(c) for c in v.contracts)

@app.route('/vouchers')
def vouchers():
    items = [v for v in Voucher.query.order_by(Voucher.voucher_date.desc(), Voucher.id.desc()).all() if voucher_scope(v)]
    return render_template('vouchers.html', items=items)

@app.route('/vouchers/new')
@app.route('/vouchers/<int:vid>/edit')
def voucher_form(vid=None):
    v = db.get_or_404(Voucher, vid) if vid else None
    if v and not voucher_scope(v): abort(403)
    contracts = scope(Contract.query.order_by(Contract.no).all())
    invoices = [i for i in Invoice.query.order_by(Invoice.id.desc()).all() if i.contract in contracts]
    return render_template('voucher_form.html', v=v, contracts=contracts, invoices=invoices,
                           projects=Project.query.order_by(Project.id.desc()).all(), today=date.today().isoformat(), voucher_default_no='PZ-'+datetime.now().strftime('%Y%m%d%H%M%S%f')[:19])

@app.route('/vouchers/save', methods=['POST'])
def voucher_save():
    from decimal import Decimal, InvalidOperation
    f=request.form; vid=f.get('id', type=int)
    v=db.get_or_404(Voucher,vid) if vid else Voucher()
    if vid and not voucher_scope(v): abort(403)
    no=(f.get('no') or '').strip()
    if not no: flash('凭证编号不能为空'); return redirect(request.referrer or '/vouchers')
    try: amount=Decimal(f.get('amount','0'))
    except InvalidOperation: flash('金额格式错误'); return redirect(request.referrer or '/vouchers')
    if not amount.is_finite() or amount < 0: abort(400)
    contract_ids={int(x) for x in f.getlist('contracts') if x.isdigit()}
    invoice_ids={int(x) for x in f.getlist('invoices') if x.isdigit()}
    cs=Contract.query.filter(Contract.id.in_(contract_ids)).all() if contract_ids else []
    ins=Invoice.query.filter(Invoice.id.in_(invoice_ids)).all() if invoice_ids else []
    if len(cs)!=len(contract_ids) or len(ins)!=len(invoice_ids): abort(400)
    if any(not can_see(c) for c in cs) or any(not can_see(i.contract) for i in ins): abort(403)
    if any(i.contract_id not in contract_ids for i in ins):
        flash('关联发票必须属于已选合同'); return redirect(request.referrer or '/vouchers')
    pid=f.get('project_id',type=int)
    if pid and not db.session.get(Project,pid): abort(400)
    if pid and any(c.project_id!=pid for c in cs):
        flash('所选合同必须属于所选项目'); return redirect(request.referrer or '/vouchers')
    v.no=no; v.voucher_date=d(f.get('voucher_date')) or date.today()
    v.kind=f.get('kind','业务凭证')[:30]; v.summary=f.get('summary','').strip()[:240]
    if not v.summary: flash('请输入摘要'); return redirect(request.referrer or '/vouchers')
    v.amount=amount; v.project_id=pid; v.note=f.get('note',''); v.contracts=cs; v.invoices=ins
    if not vid: v.created_by=g.me.id; db.session.add(v)
    try:
        db.session.flush()
        for up in request.files.getlist('files'):
            if not up or not up.filename: continue
            ext=os.path.splitext(up.filename)[1].lower()
            if ext not in ('.pdf','.png','.jpg','.jpeg','.webp','.doc','.docx','.xls','.xlsx','.txt'): abort(400)
            stored=uuid.uuid4().hex+ext; save_optimized_upload(up, os.path.join(app.config['UPLOAD_DIR'],stored))
            db.session.add(VoucherFile(voucher_id=v.id,name=os.path.basename(up.filename)[:255],stored=stored))
        db.session.commit()
    except IntegrityError:
        db.session.rollback(); flash('凭证编号已存在'); return redirect(request.referrer or '/vouchers')
    return redirect(url_for('vouchers'))

@app.route('/vouchers/<int:vid>/delete', methods=['POST'])
def voucher_delete(vid):
    v=db.get_or_404(Voucher,vid)
    if not voucher_scope(v): abort(403)
    if g.me.role not in ('admin','manager'): abort(403)
    db.session.delete(v); db.session.commit()
    return redirect(url_for('vouchers'))

@app.route('/voucherfiles/<int:fid>/raw')
def voucher_file_raw(fid):
    f=db.get_or_404(VoucherFile,fid)
    if not voucher_scope(f.voucher): abort(403)
    return send_from_directory(app.config['UPLOAD_DIR'],f.stored,download_name=f.name,as_attachment=bool(request.args.get('dl')))

DEFAULT_ARCHIVE_ORDER=['项目基本信息','采购合同','销售合同','仓储运输合同','发票资料','业务凭证','收付款记录','合同附件','其他业务附件']
def archive_order():
    try:
        value=json.loads(get_setting('archive_print_order','[]'))
        return [x for x in value if x in DEFAULT_ARCHIVE_ORDER] + [x for x in DEFAULT_ARCHIVE_ORDER if x not in value]
    except (ValueError,TypeError): return DEFAULT_ARCHIVE_ORDER[:]

@app.route('/settings/archive-order', methods=['POST'])
def archive_order_save():
    value=request.form.getlist('archive_order')
    if len(value)!=len(set(value)) or set(value)!=set(DEFAULT_ARCHIVE_ORDER): abort(400)
    set_setting('archive_print_order',json.dumps(value,ensure_ascii=False))
    flash('归档打印顺序已保存')
    return redirect('/settings?section=archive')

@app.route('/projects/<int:pid>/archive-print')
def project_archive_print(pid):
    from io import BytesIO
    from flask import send_file
    from pypdf import PdfReader, PdfWriter
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from PIL import Image, ImageOps
    p=db.get_or_404(Project,pid)
    if p.status not in ('已完成','完成'): abort(403,description='项目完成后才能打印归档资料')
    contracts=[c for c in Contract.query.filter_by(project_id=pid).all() if can_see(c)]
    if not contracts: abort(403)
    writer=PdfWriter(); missing=[]; sections=[]
    def add_pdf(data,title):
        try:
            reader=PdfReader(BytesIO(data))
            if reader.is_encrypted: raise ValueError('加密PDF')
            for page in reader.pages: writer.add_page(page)
            sections.append(title)
        except Exception as exc: missing.append(title+'（PDF无法读取：'+str(exc)[:50]+'）')
    def page_text(lines,title):
        buf=BytesIO(); c=canvas.Canvas(buf,pagesize=(595,842));
        pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
        c.setFont('STSong-Light',16); c.drawString(42,790,title)
        y=755; c.setFont('STSong-Light',10)
        for line in lines:
            if y<50: c.showPage(); c.setFont('STSong-Light',10); y=790
            c.drawString(42,y,str(line)[:72]); y-=21
        c.save(); add_pdf(buf.getvalue(),title)
    def append_file(stored,name,label):
        path=os.path.join(app.config['UPLOAD_DIR'],stored or '')
        if not stored or not os.path.isfile(path): missing.append(label+'：文件缺失'); return
        ext=os.path.splitext(name or '')[1].lower()
        if ext=='.pdf':
            with open(path,'rb') as f: add_pdf(f.read(),label)
        elif ext in ('.png','.jpg','.jpeg','.webp'):
            try:
                img=ImageOps.exif_transpose(Image.open(path)).convert('RGB')
                buf=BytesIO(); img.save(buf,'PDF'); add_pdf(buf.getvalue(),label)
            except Exception: missing.append(label+'：图片转换失败')
        elif ext in ('.doc','.docx','.xls','.xlsx'):
            import shutil, subprocess, tempfile
            office=shutil.which('libreoffice') or shutil.which('soffice')
            if not office:
                missing.append(label+'：服务器未安装 LibreOffice，无法转换 Office 文件')
            else:
                with tempfile.TemporaryDirectory() as tmp:
                    try:
                        result=subprocess.run([office,'-env:UserInstallation=file://'+tmp+'/profile',
                            '--headless','--convert-to','pdf','--outdir',tmp,path],
                            capture_output=True,timeout=90)
                        target=os.path.join(tmp,os.path.splitext(os.path.basename(path))[0]+'.pdf')
                        if result.returncode or not os.path.isfile(target): raise ValueError('转换失败')
                        with open(target,'rb') as f: add_pdf(f.read(),label)
                    except Exception: missing.append(label+'：Office 转换失败')
        else:
            missing.append(label+'：'+ext+' 尚不支持自动转换')
    page_text(['项目编号：'+p.code,'项目名称：'+p.name,'项目状态：'+p.status,
               '项目负责人：'+(p.manager or ''),'归档生成时间：'+datetime.now().strftime('%Y-%m-%d %H:%M')], '项目业务资料封面')
    for cat in archive_order():
        if cat=='项目基本信息':
            page_text(['项目编号：'+p.code,'项目名称：'+p.name,'负责人：'+(p.manager or ''),
                       '开始日期：'+str(p.start_date or ''),'结束日期：'+str(p.end_date or '')],cat)
        elif cat in ('采购合同','销售合同','仓储运输合同','合同附件','其他业务附件'):
            for c in contracts:
                direction = '采购合同' if c.direction=='purchase' else ('销售合同' if c.direction=='sales' else '仓储运输合同')
                if cat in ('合同附件','其他业务附件'):
                    for f in c.files:
                        is_other=f.category not in ('合同正本','发票','付款凭证')
                        if (cat=='其他业务附件' and is_other) or (cat=='合同附件' and not is_other):
                            append_file(f.stored,f.name,cat+' / '+c.no+' / '+f.name)
                elif cat==direction:
                    page_text(['合同编号：'+c.no,'合同名称：'+c.title,'合同金额：'+str(c.amount or 0),
                               '合同类型：'+direction],cat+' / '+c.no)
        elif cat=='发票资料':
            for c in contracts:
                for i in c.invoices:
                    if i.file_stored: append_file(i.file_stored,i.file_name or '',cat+' / '+(i.no or ''))
                    else: page_text(['发票号：'+(i.no or ''),'合同：'+c.no,'金额：'+str(i.amount or 0)],cat)
        elif cat=='业务凭证':
            for v in Voucher.query.filter_by(project_id=pid).all():
                if not voucher_scope(v): continue
                page_text(['凭证编号：'+v.no,'日期：'+str(v.voucher_date),'摘要：'+v.summary,
                           '金额：'+str(v.amount),'关联合同：'+', '.join(c.no for c in v.contracts)],cat)
                for f in v.files: append_file(f.stored,f.name,cat+' / '+v.no+' / '+f.name)
        elif cat=='收付款记录':
            lines=[]
            for c in contracts:
                for pay in c.payments:
                    lines.append('%s / %s / %s / %s' %(c.no,pay.pay_date or '',pay.amount or 0,pay.ref or ''))
            if lines: page_text(lines,cat)
    if missing:
        page_text(['以下资料未合并，请核对原始文件：']+missing,'未合并资料清单')
    buf=BytesIO(); writer.write(buf); buf.seek(0)
    return send_file(buf,mimetype='application/pdf',as_attachment=False,
                     download_name='项目归档_%s.pdf'%re.sub(r'[^0-9A-Za-z_-]','_',p.code))


# --- 企业资产与经营分析 (v2.7.0) ---
from flask import send_file
from io import BytesIO, StringIO
import csv

def _asset_visible(a):
    if a.contract_id:
        c=db.session.get(Contract,a.contract_id)
        return c is not None and can_see(c)
    if a.project_id and getattr(g,'me',None) and g.me.role=='staff':
        return any(c.project_id==a.project_id for c in scope(Contract.query.all()))
    return getattr(g,'me',None) is not None and g.me.role!='staff'

@app.route('/assets')
def assets_list():
    items=[a for a in FixedAsset.query.order_by(FixedAsset.id.desc()).all() if _asset_visible(a)]
    return render_template('assets.html', items=items, projects=Project.query.order_by(Project.id.desc()).all(), contracts=scope(Contract.query.all()), today=date.today(), total=sum(float(a.original_value or 0) for a in items), net=sum(float(a.original_value or 0)-a.depreciation() for a in items))

@app.route('/assets/save',methods=['POST'])
def assets_save():
    if g.me.role not in ('admin','manager'):
        abort(403)
    aid=request.form.get('id',type=int)
    a=db.session.get(FixedAsset,aid) if aid else FixedAsset()
    if aid and a is None: abort(404)
    code=request.form.get('code','').strip(); name=request.form.get('name','').strip()
    if not code or not name: flash('资产编号和名称必填'); return redirect('/assets')
    if FixedAsset.query.filter(FixedAsset.code==code,FixedAsset.id!= (aid or -1)).first():
        flash('资产编号已存在'); return redirect('/assets')
    a.code=code; a.name=name
    for field in ('category','department','custodian','location','status','note'):
        setattr(a,field,request.form.get(field,'').strip())
    for field in ('project_id','contract_id'):
        setattr(a,field,request.form.get(field,type=int) or None)
    if a.contract_id:
        c=db.get_or_404(Contract,a.contract_id)
        if a.project_id and c.project_id!=a.project_id:
            flash('关联合同不属于所选项目'); return redirect('/assets')
        a.project_id=c.project_id
    try:
        a.purchase_date=date.fromisoformat(request.form['purchase_date']) if request.form.get('purchase_date') else None
        a.original_value=max(0,round(float(request.form.get('original_value') or 0),2))
        a.residual_rate=float(request.form.get('residual_rate') or 0)
        a.useful_life=int(request.form.get('useful_life') or 60)
        if not (0<=a.residual_rate<=100 and 1<=a.useful_life<=1200): raise ValueError()
    except (ValueError,TypeError):
        flash('日期、原值、残值率或使用年限不合法'); return redirect('/assets')
    if not aid: db.session.add(a)
    db.session.commit(); flash('资产保存成功'); return redirect('/assets')

@app.route('/assets/<int:aid>/delete',methods=['POST'])
def asset_delete(aid):
    if g.me.role!='admin': abort(403)
    a=db.get_or_404(FixedAsset,aid); db.session.delete(a); db.session.commit()
    flash('资产记录已删除'); return redirect('/assets')

def _bi_data():
    mains=scope([c for c in Contract.query.all() if not c.parent_id])
    sales=[c for c in mains if not c.is_out]; costs=[c for c in mains if c.is_out]
    total_sales=sum(c.eff for c in sales); total_cost=sum(c.eff for c in costs)
    recv=sum(c.paid for c in sales); paid=sum(c.paid for c in costs)
    invoices_in=sum(c.invoiced for c in costs); invoices_out=sum(c.invoiced for c in sales)
    projects=[]
    for p in Project.query.all():
        pm=[c for c in mains if c.project_id==p.id]
        if not pm: continue
        rev=sum(c.eff for c in pm if not c.is_out)
        cost=sum(c.eff for c in pm if c.is_out)
        projects.append(dict(name=p.name,code=p.code,status=p.status,revenue=rev,cost=cost,margin=rev-cost,margin_rate=round((rev-cost)/rev*100,2) if rev else None, receivable=max(0,rev-sum(c.paid for c in pm if not c.is_out)),payable=max(0,cost-sum(c.paid for c in pm if c.is_out))))
    partners={}
    for c in mains:
        key=c.partner.name if c.partner else '未指定单位'
        item=partners.setdefault(key,dict(name=key,sales=0,purchase=0,receivable=0,payable=0,contracts=0))
        item['contracts']+=1
        if c.is_out:
            item['purchase']+=c.eff;item['payable']+=max(0,c.eff-c.paid)
        else:
            item['sales']+=c.eff;item['receivable']+=max(0,c.eff-c.paid)
    assets=[a for a in FixedAsset.query.all() if _asset_visible(a)]
    asset_total=sum(float(a.original_value or 0) for a in assets)
    asset_dep=sum(a.depreciation() for a in assets)
    return dict(sales=total_sales,cost=total_cost,margin=total_sales-total_cost,margin_rate=round((total_sales-total_cost)/total_sales*100,2) if total_sales else None,recv=recv,paid=paid,receivable=max(0,total_sales-recv),payable=max(0,total_cost-paid),invoices_in=invoices_in,invoices_out=invoices_out,projects=sorted(projects,key=lambda x:x['revenue'],reverse=True),partners=sorted(partners.values(),key=lambda x:x['sales']+x['purchase'],reverse=True),assets=assets,asset_total=asset_total,asset_dep=asset_dep,asset_net=asset_total-asset_dep)

BI_REPORTS={'overview':'经营总览','projects':'项目盈利分析','partners':'客户供应商分析','cash':'资金与账款分析','assets':'资产分析报表'}

@app.route('/enterprise/annual')
def annual_report():
    from annual_report import summarize
    year = request.args.get('year', date.today().year, type=int)
    if not 1900 <= year <= date.today().year: abort(400)
    contracts = scope(Contract.query.all())
    ids = [c.id for c in contracts]
    def records(model, field):
        start, end = date(year, 1, 1), date(year+1, 1, 1)
        return model.query.filter(model.contract_id.in_(ids), field >= start, field < end).all()
    args = (contracts, records(Payment, Payment.pay_date), records(Refund, Refund.refund_date), records(Invoice, Invoice.issue_date), records(Shipment, Shipment.depart_date), records(Attachment, Attachment.uploaded))
    report = summarize(*args, year)
    previous = summarize(contracts, [], [], [], [], [], year-1)
    report['growth'] = (report['sales']/previous['sales']-1)*100 if previous['sales'] > 0 else None
    report['scope'] = '本人权限范围' if g.me.role == 'staff' else '企业全量数据'
    report['asof'] = min(date.today(), date(year,12,31)).isoformat()
    return render_template('annual_report.html', report=report, current_year=date.today().year)

@app.route('/enterprise')
@app.route('/enterprise/<kind>')
def enterprise(kind='overview'):
    if kind not in BI_REPORTS: abort(404)
    return render_template('enterprise.html',kind=kind,kind_name=BI_REPORTS[kind],d=_bi_data(),report_names=BI_REPORTS,today=date.today())

@app.route('/enterprise/<kind>/export')
def enterprise_export(kind):
    if kind not in BI_REPORTS: abort(404)
    d=_bi_data(); rows=[]
    if kind=='projects':
        rows=[['项目编号','项目名称','状态','销售合同额','采购及费用合同额','合同毛利','合同毛利率%','待收款','待付款']]+[[p[k] for k in ('code','name','status','revenue','cost','margin','margin_rate','receivable','payable')] for p in d['projects']]
    elif kind=='partners':
        rows=[['单位','销售额','采购及费用额','待收款','待付款','合同数']]+[[p[k] for k in ('name','sales','purchase','receivable','payable','contracts')] for p in d['partners']]
    elif kind=='assets':
        rows=[['资产编号','资产名称','分类','部门','原值','估算累计折旧','估算净值','状态']]+[[a.code,a.name,a.category,a.department,float(a.original_value or 0),a.depreciation(),float(a.original_value or 0)-a.depreciation(),a.status] for a in d['assets']]
    else:
        rows=[['指标','金额(人民币)']]+[[k,d[k]] for k in ('sales','cost','margin','recv','paid','receivable','payable','invoices_in','invoices_out','asset_total','asset_net')]
    out=StringIO();writer=csv.writer(out);writer.writerows(rows)
    return Response('\ufeff'+out.getvalue(),mimetype='text/csv; charset=utf-8',headers={'Content-Disposition':f'attachment; filename=enterprise_{kind}.csv'})

with app.app_context():
    db.create_all()


if __name__ == '__main__':
    with app.app_context():
        if 'seed' in sys.argv:
            seed(); print('示例数据已写入')
            sys.exit()
    app.run(host='0.0.0.0', port=5000, debug=False)



