from collections import defaultdict

def calculate(contracts, rate, warn, today, hidden_ar=False, hidden_ap=False):
    labels=['未到期','1–30天','31–60天','61–90天','91–180天','180天以上','未设到期日']
    totals={s:dict(balance=0,overdue=0,soon=0,cost=0,unknown=0,excess=0) for s in ('ar','ap')}
    buckets={s:[0]*len(labels) for s in totals}; rows=[]; partners=defaultdict(float); excluded=0
    for c in contracts:
        side='ap' if c.is_out else 'ar'
        if (side=='ar' and hidden_ar) or (side=='ap' and hidden_ap): continue
        if c.status in ('草稿','已终止') or (c.sign_date and c.sign_date>today): continue
        net=sum(p.cny for p in c.payments if not p.pay_date or p.pay_date<=today)-sum(r.cny for r in c.refunds if not r.refund_date or r.refund_date<=today)
        if c.children:
            excluded+=abs(net); continue
        balance=max(0,c.cny-net); t=totals[side]; t['excess']+=max(0,net-c.cny)
        days=(today-c.due_date).days if c.due_date else None
        i=6 if days is None else 0 if days<=0 else 1 if days<=30 else 2 if days<=60 else 3 if days<=90 else 4 if days<=180 else 5
        cost=balance*rate/100*max(days or 0,0)/365
        t['balance']+=balance; t['cost']+=cost; buckets[side][i]+=balance
        if days is None: t['unknown']+=balance
        elif days>0: t['overdue']+=balance
        elif days>=-warn: t['soon']+=balance
        name=c.partner.name if c.partner else '未指定往来单位'
        if days is not None and days>0: partners[(side,name)]+=balance
        rows.append(dict(c=c,side=side,net=net,balance=balance,days=days,cost=cost,bucket=labels[i]))
    rows.sort(key=lambda r:(r['days'] is not None,r['days'] or 0,r['balance']),reverse=True)
    return dict(rows=rows,labels=labels,buckets=buckets,totals=totals,rate=rate,warn=warn,today=today.isoformat(),excluded=excluded,ranking=[dict(side=s,name=n,amount=v) for (s,n),v in sorted(partners.items(),key=lambda x:-x[1])[:10]])
