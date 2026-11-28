# -*- coding: utf-8 -*-
"""帮助中心：根据当前启用的菜单自动生成「操作手册」与「业务流程」，可在线查看或导出 Word（未安装 python-docx 时导出 HTML）。"""
import io
from html import escape as esc

# key -> (标题, [说明段落], [操作要点])
MANUAL = [
    ('login', '登录与账号', ['使用管理员分配的用户名和密码登录。登录页底部显示公司版权、备案号和技术咨询电话（管理员可在“系统设置”中修改）。'],
     ['首次使用请立即在“我的资料”中修改初始密码。', '角色：管理员（全部权限）、管理人员（查看全部合同）、业务员（仅查看和维护自己创建的合同）、只读（仅查看）。']),
    ('dashboard', '仪表盘', ['汇总销售、采购、毛利、回款、付款、退款、应收应付、开票、货物等指标。图表不显示坐标刻度，仅在已有数据上标注数值。'],
     ['金额统一折算为人民币；有子合同的主合同以子合同合计计算。', '业务员只能看到自己创建的合同产生的数据。']),
    ('graph', '购销关系图', ['以图形展示供应商 → 采购合同 → 销售合同 → 客户的上下游关系，连线上显示付款/回款进度和开票情况。'], ['节点优先显示上传的 Logo；未上传时系统按公司全名自动生成名称图片。', '点击合同节点可预览合同及档案，点击连线可查看付款/回款日期与金额。', '往来单位关系图的节点大小按历史签订合同总金额绘制，右上角显示客户、供应商签约金额 Top5。']),
    ('projects', '项目管理', ['把相关的采购、销售、仓储、运输合同归集到一个项目，统一查看项目毛利和进度。'], ['在合同表单里选择“所属项目”，即可把合同归入项目。']),
    ('contracts', '合同管理', ['维护采购、销售、仓储、运输四类合同，支持主合同与子合同。每份合同有两个编号：合同编号（手工录入，沿用原有编号）和系统合同编码（自动生成）。'],
     ['新建合同：填写合同编号、名称、类型、往来单位、金额等；“系统合同编码”留空则按规则自动生成，也可手工填写。', '子合同：在主合同详情页点击“添加子合同”。', '销售合同可关联对应的采购合同，用于购销关系图。', '合同详情页集中维护业务档案、发票、收付款、退款、快递和运输记录，页面右侧的竖向“时间线”自动汇总签订、收付款、退款、开票、发运、邮寄等时间节点。', '合同列表默认按签订日期从近到远排序；新建合同时即可上传业务档案附件；可填写合同数量（吨），用于数据大屏的采购/销售货物吨数。', '销售合同 / 子合同可关联对应的采购合同 / 子合同；采购合同也可反向勾选对应的销售合同，关系图按“供应商 → 采购合同 → 采购子合同 → 销售子合同 → 销售合同 → 客户”绘制。']),
    ('customer', '主数据 · 客户', ['维护客户名称、统一社会信用代码、联系人、电话、地址（精确到县一级）和尽职资料。客户编码由系统自动生成，从 K00001 开始依次递增。'],
     ['Logo 建议 240×80 像素（宽×高）的横向图片，png / jpg / gif / webp；系统按比例显示，不会拉伸变形。', '尽职资料可自定义名称，如营业执照、法人身份证等，支持在线预览。', '客户、供应商均可维护“邮寄地址”，在合同中新增快递时自动带入。']),
    ('supplier', '主数据 · 供应商', ['维护供应商信息。供应商编码自动生成，从 G00001 开始。'], ['仓储、运输等服务商也作为供应商登记，仓储合同、运输合同的往来单位从供应商中选择；供应商可维护邮寄地址。']),
    ('cargos', '主数据 · 货物', ['每个货物一行显示，维护名称、规格、单位、海关 HS 编码和参考价。输入 HS 编码或中文名称时可自动联想，名称自动带出。'],
     ['内置 HS 编码为章及常用品目层级；管理员可通过“导入 HS 编码 CSV”导入完整的 8/10 位税则编码（两列：编码、中文名称）。']),
    ('shipments', '物流运输', ['汇总所有合同下的运输记录：车号、运输公司、起运地、目的地、司机、发车/到达日期和状态。'], ['在合同详情页的“物流运输记录”中新增，状态可直接修改。']),
    ('express', '快递记录', ['汇总合同相关的邮寄记录：邮寄目的地、快递公司/单号、邮寄内容、费用、天数、邮寄时间和备注。'], ['在合同详情页新增快递（点击按钮弹出填写窗口），已有记录可一键“复制”后修改；这里统一查看和搜索。']),
    ('invoices', '发票管理', ['汇总进项发票和销项发票。采购类合同记录进项发票，销售类合同记录销项发票。'],
     ['点击“新增发票”弹窗填写，可同时上传发票文件（支持预览、下载）。', '录入发票时输入价税合计总额和税率，系统自动计算税额：税额 = 总额 − 总额 ÷ (1 + 税率)。', '税率默认 13%，可按实际修改；税率填 0 表示免税。', '说明：税率字段用于计算税额，不是外汇汇率。']),
    ('payments', '收付款', ['汇总所有收付款记录。采购合同记录付款，销售合同记录回款，连线上的进度即由此计算。'], ['累计金额为收付款总额扣除退款后的净额。']),
    ('refunds', '退款记录', ['登记因质量原因、实际吨数差异等产生的退款，退款会冲减合同的已付/已收净额。'],
     ['在合同详情页的“退款记录”中新增：退款日期、金额、原因、方式、流水号和备注。', '退款金额不能超过该合同已付/已收的净额。', '退款原因可在“系统设置”中自定义。']),
    ('files', '业务档案', ['全局检索所有合同的业务档案，支持图片、PDF、Word、Excel、文本的在线预览与下载。'], ['档案类别由管理员在“档案类别”中维护。']),
    ('categories', '档案类别', ['自定义业务档案的类别名称，可增加或删除。'], []),
    ('screen', '数据大屏', ['适合在大屏上展示：标题居中、中国地图用连线展示总部与各业务城市（县级）的辐射关系，另有趋势、排行与上下游 Logo 关系图。'], ['图表不显示刻度，仅标注已有数据；地图城市标注到市一级；“合同情况”面板显示历史签订合同、当月新签、平均签约金额等；指标卡下方显示同比（较去年同期累计值），增长为红色、下降为绿色；数据每 30 秒自动刷新。']),
]
ADMIN_ONLY = [
    ('users', '用户管理（管理员）', ['新增、停用用户并分配角色。'], ['管理员：全部权限；管理人员：可查看所有合同；业务员：只能看到并编辑自己创建的合同；只读：仅查看。']),
    ('settings', '系统设置（管理员）', ['自定义功能菜单显示、系统标题、侧栏/标题/内容字号与字体、各类合同的系统编码规则、退款原因、登录页版权/备案号/咨询电话和登录背景照片。'],
     ['编码规则可按合同类型设置前缀、日期格式（无 / YYYY / YYYYMM / YYYYMMDD）、流水号位数和分隔符，页面实时预览。']),
]
FLOW = [
    ('主数据准备', '登记客户、供应商（含仓储、运输服务商，编码自动生成）并上传尽职资料；维护货物与 HS 编码。', ['customer', 'supplier', 'cargos']),
    ('签订采购合同', '与供应商签订采购合同，系统自动生成系统合同编码；可拆分子合同并归入项目。', ['contracts', 'projects']),
    ('签订销售合同', '与客户签订销售合同，并关联对应的采购合同，形成购销链路。', ['contracts', 'graph']),
    ('仓储与运输', '签订仓储、运输合同；记录车次与到货情况。', ['contracts', 'shipments']),
    ('付款与开票', '向供应商付款、收取进项发票；向客户开具销项发票。录入总额与税率，系统自动算税。', ['payments', 'invoices']),
    ('回款', '登记客户回款，连线显示回款进度。', ['payments']),
    ('退款', '出现质量问题或实际吨数差异时登记退款，冲减已付/已收。', ['refunds']),
    ('单据邮寄与归档', '登记合同正本、发票的快递；上传业务档案。', ['express', 'files']),
    ('监控与分析', '通过仪表盘、购销关系图和数据大屏查看经营情况。', ['dashboard', 'graph', 'screen']),
]


def manual(ctx):
    ok = ctx['ok']; secs = []
    for k, t, ps, bs in MANUAL:
        if k in ok:
            secs.append(dict(title=t, paras=ps, bullets=bs))
    if ctx.get('admin'):
        for k, t, ps, bs in ADMIN_ONLY:
            secs.append(dict(title=t, paras=ps, bullets=bs))
    r = ctx['rules']
    secs.append(dict(title='附：当前系统合同编码规则', paras=[], bullets=[
        '%s合同：%s' % (n, rule_example(r.get(k, {}))) for k, n in (('purchase', '采购'), ('sales', '销售'), ('warehouse', '仓储'), ('transport', '运输'))]))
    secs.append(dict(title='附：当前退款原因', paras=[], bullets=[('、'.join(ctx['reasons']))]))
    return dict(title='操作手册', sections=secs)


def rule_example(r):
    d = {'': '', 'YYYY': '2026', 'YYYYMM': '202611', 'YYYYMMDD': '20261120'}.get(r.get('date', ''), '202611')
    sep = r.get('sep', '-'); parts = [p for p in (r.get('prefix', ''), d, '1'.zfill(r.get('digits', 4))) if p]
    return sep.join(parts)


def flow(ctx):
    ok = ctx['ok']; steps = []
    for t, d, keys in FLOW:
        if any(k in ok for k in keys):
            steps.append(dict(title=t, desc=d))
    return dict(title='业务流程', steps=steps)


def flow_svg(doc):
    steps = doc['steps']; w, h, gap = 170, 74, 34
    cols = min(4, max(1, len(steps))); rows = (len(steps) + cols - 1) // cols
    W = cols * w + (cols + 1) * gap; H = rows * h + (rows + 1) * gap
    out = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" style="width:100%%;max-width:%dpx" font-family="PingFang SC,Microsoft YaHei,sans-serif">' % (W, H, W),
           '<defs><marker id="ar" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0 0L8 4L0 8z" fill="#6b7a90"/></marker></defs>']
    pos = []
    for i, s in enumerate(steps):
        r, c = divmod(i, cols)
        if r % 2: c = cols - 1 - c  # 蛇形排列，连线不交叉
        x = gap + c * (w + gap); y = gap + r * (h + gap); pos.append((x, y))
    for i in range(len(pos) - 1):
        (x1, y1), (x2, y2) = pos[i], pos[i + 1]
        if y1 == y2:
            a, b = (x1 + w, x2) if x2 > x1 else (x1, x2 + w)
            out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#6b7a90" stroke-width="2" marker-end="url(#ar)"/>' % (a, y1 + h // 2, b, y2 + h // 2))
        else:
            out.append('<line x1="%d" y1="%d" x2="%d" y2="%d" stroke="#6b7a90" stroke-width="2" marker-end="url(#ar)"/>' % (x1 + w // 2, y1 + h, x2 + w // 2, y2))
    for i, (s, (x, y)) in enumerate(zip(steps, pos)):
        out.append('<rect x="%d" y="%d" width="%d" height="%d" rx="10" fill="#eef3ff" stroke="#2f5bea"/>' % (x, y, w, h))
        out.append('<text x="%d" y="%d" font-size="12" fill="#2f5bea">步骤 %d</text>' % (x + 10, y + 20, i + 1))
        out.append('<text x="%d" y="%d" font-size="15" font-weight="700" fill="#16233b">%s</text>' % (x + 10, y + 46, esc(s['title'])))
    out.append('</svg>')
    return ''.join(out)


def to_html(doc, ctx, kind):
    b = ['<!doctype html><meta charset="utf-8"><title>%s</title><body style="font-family:PingFang SC,Microsoft YaHei,sans-serif;max-width:860px;margin:30px auto;line-height:1.8">' % esc(doc['title']),
         '<h1>%s%s</h1><p>版本 v%s</p>' % (esc(ctx['company']), esc(doc['title']), esc(ctx['version']))]
    if kind == 'manual':
        for s in doc['sections']:
            b.append('<h2>%s</h2>' % esc(s['title']))
            b += ['<p>%s</p>' % esc(p) for p in s['paras']]
            if s['bullets']:
                b.append('<ul>' + ''.join('<li>%s</li>' % esc(x) for x in s['bullets']) + '</ul>')
    else:
        b.append(flow_svg(doc))
        b.append('<ol>' + ''.join('<li><b>%s</b>：%s</li>' % (esc(s['title']), esc(s['desc'])) for s in doc['steps']) + '</ol>')
    return ''.join(b)


def to_docx(doc, ctx, kind):
    try:
        from docx import Document
        from docx.shared import Pt
        from docx.oxml.ns import qn
    except ImportError:
        return None
    d = Document()
    st = d.styles['Normal']; st.font.name = '宋体'; st.font.size = Pt(11)
    st.element.rPr.rFonts.set(qn('w:eastAsia'), '宋体')
    d.add_heading('%s%s' % (ctx['company'], doc['title']), 0)
    d.add_paragraph('系统版本 v%s' % ctx['version'])
    if kind == 'manual':
        for s in doc['sections']:
            d.add_heading(s['title'], 1)
            for p in s['paras']:
                d.add_paragraph(p)
            for x in s['bullets']:
                d.add_paragraph(x, style='List Bullet')
    else:
        steps = doc['steps']
        t = d.add_table(rows=1, cols=3); t.style = 'Light Grid Accent 1'
        for c, h in zip(t.rows[0].cells, ('步骤', '环节', '说明')):
            c.text = h
        for i, s in enumerate(steps):
            r = t.add_row().cells; r[0].text = str(i + 1); r[1].text = s['title']; r[2].text = s['desc']
        d.add_paragraph()
        d.add_paragraph('流程：' + ' → '.join(s['title'] for s in steps))
    bio = io.BytesIO(); d.save(bio)
    return bio.getvalue()
