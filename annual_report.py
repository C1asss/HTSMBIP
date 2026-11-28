"""Annual poster aggregation; amounts in CNY, not accounting revenue."""
from collections import defaultdict
from datetime import date

def summarize(contracts, payments, refunds, invoices, shipments, attachments, year):
    def within(d): return d is not None and d.year == year
    signed = [c for c in contracts if within(c.sign_date) and c.status not in ('草稿','已终止') and not c.children]
    amounts = defaultdict(float); months = [0.0]*12; partners = defaultdict(float); goods = defaultdict(float)
    for c in signed:
        amounts[c.direction] += c.cny
        if c.direction == 'sales':
            months[c.sign_date.month-1] += c.cny
            if c.partner: partners[c.partner.name] += c.cny
            for i in c.items:
                goods[i.name] += float(i.quantity or 0)*float(i.unit_price or 0)*(c.rate or 1)
    cash = defaultdict(float); bills = defaultdict(float)
    for rows, field, sign in ((payments,'pay_date',1),(refunds,'refund_date',-1)):
        for r in rows:
            if within(getattr(r,field)):
                cash['out' if r.contract.is_out else 'in'] += sign*r.cny
    for r in invoices:
        if within(r.issue_date) and r.status == '已开票': bills['in' if r.contract.is_out else 'out'] += r.cny
    return dict(year=year, sales=amounts['sales'], purchase=amounts['purchase'], warehouse=amounts['warehouse'], transport=amounts['transport'], count=len(signed), projects=len({c.project_id for c in signed if c.project_id}), customers=len({c.partner_id for c in signed if c.direction=='sales' and c.partner_id}), suppliers=len({c.partner_id for c in signed if c.direction!='sales' and c.partner_id}), months=months, partners=sorted(partners.items(),key=lambda x:(-x[1],x[0]))[:5], goods=sorted(goods.items(),key=lambda x:(-x[1],x[0]))[:5], received=cash['in'], paid=cash['out'], invoice_in=bills['in'], invoice_out=bills['out'], shipments=sum(within(r.depart_date) and r.status in ('运输中','已到达') for r in shipments), attachments=sum(within(r.uploaded) for r in attachments))
