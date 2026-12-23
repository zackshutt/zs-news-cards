import importlib.util,datetime as dt,json
sp=importlib.util.spec_from_file_location('v',__import__('os').path.join(__import__('os').path.dirname(__import__('os').path.abspath(__file__)),'fbvelocity.py'));v=importlib.util.module_from_spec(sp);sp.loader.exec_module(v)
t=dt.datetime(2026,12,23,20,tzinfo=dt.timezone.utc)
def snap(h,**pg): return {'at':(t-dt.timedelta(hours=h)).isoformat(),'pages':{n:{'median':100,'posts_read':9,'basis':'all','login_wall':False,'error':None,'posts':[{'url':u,'h':'post '+u+' long enough headline','eng':e} for u,e in ps.items()]} for n,ps in pg.items()}}
full=snap(4,A={'a1':100,'a2':5000},B={'b1':50})
h1=snap(1,A={'a1':150,'a2':5010})
cur=snap(0,A={'a1':700,'a2':5020,'a3':90},B={'b1':700})
S=[h1,full]
p=v.pick_prev(S,cur,2,12,4);f=v.pick_prev(S,cur,.75,2,1)
h,rows=v.compare(p,cur);rows=v.add_fast(rows,f,cur)
R={r['url']:r for r in rows}
assert R['a1']['fast'] and R['a1']['hit'] and R['a1']['gain_1h']==550
assert not R['a2']['hit'] and not R['a3']['hit']
assert R['b1']['hit'] and R['b1']['gain_4h']==650 and 'fast' not in R['b1']
# 1h jump that the 4h bar alone misses; page only in hourly read
h,rows=v.compare(v.pick_prev([full],snap(0,A={'a1':560}),2,12,4),snap(0,A={'a1':560}));assert not rows[0]['hit'] 
rows=v.add_fast(rows,v.pick_prev([snap(1,A={'a1':130})],snap(0,A={'a1':560}),.75,2,1),snap(0,A={'a1':560}));assert rows[0]['hit'] and rows[0]['fast']
assert v.pick_prev([],cur,2,12,4) is None
print('ok',h)
