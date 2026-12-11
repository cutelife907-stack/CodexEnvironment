from collections import defaultdict
from hashlib import sha256
from itertools import product
from fractions import Fraction
from math import floor
import os, json, numpy as np
MODE=os.environ.get('ACTION_ORDER','both')
assert MODE in ('both','ask-scan','scan-ask')
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
from map_families import family_key, raw_geometry_support
from simulator import Problem, MASKS, BITS, DELAYS_IN, DELAYS_OUT, DELAY_SUPPORT, REPLIES, REPLY_WEIGHTS, WAIT_LIMIT, require_baseline_query_model
ID='EXP-20261212-001:PILOT-DEVELOPMENT-v1'
g=defaultdict(list)
for e in raw_geometry_support(): g[family_key(e)].append(e)
chosen=sorted(g,key=lambda k:sha256(repr((ID,k)).encode()).digest())[:32]
edges=tuple(e for k in chosen for e in g[k])
assert len(edges)==62
cases=[(e,complete,noise,offset) for e in edges for complete,noise,offset in product(("complete","missing"),("low","high"),(1,4))]
N=len(cases)
M=100_000_000
B=(Fraction(7,100),Fraction(45,100),Fraction(67,100),-Fraction(1,2))
targets=("A","B")
ints=lambda vals:tuple(round(x*100) for x in vals)

def root(case):
 e,complete,noise,offset=case
 dummy=Problem(e,complete,noise,1)
 p=Problem(e,complete,noise,max(dummy.distance("S","A"),dummy.distance("S","B"))+offset)
 delays=tuple(ints(DELAYS_IN if k else DELAYS_OUT) for k in MASKS)
 def mult(joint,L,denom):
  nums=tuple(w*q for w,q in zip(joint,L))
  assert all(q%denom==0 for q in nums)
  return tuple(q//denom for q in nums)
 def state(pos,t,joint,can_scan,can_ask):
  tree={}
  mass=sum(joint)
  if not mass:return tree
  for target in targets:
   if t+p.distance(pos,target)+1<=p.deadline:
    wrong=sum(w for w,m in zip(joint,MASKS) if not m&BITS[target])
    tree["deliver"+target]=((mass,wrong,0,0),{})
  if can_scan and (can_ask or MODE!='scan-ask'):
   for target in targets:
    when=t+p.distance(pos,target)+1
    if when+1>p.deadline:continue
    branches={}
    for s in [True,False]:
     j=mult(joint,ints(p.scan_likelihood(target,s)),100)
     branches[str(s)]=state(target,when,j,False,can_ask)
    tree["scan"+target]=((0,0,0,0),branches)
  if can_ask and (can_scan or MODE!='ask-scan') and t+2+min(p.distance(pos,l) for l in targets)<=p.deadline:
   limit=min(WAIT_LIMIT,p.deadline-t)
   q={}
   for d in range(1,limit+1):
    for ri,reply in enumerate(REPLIES):
     q[d,reply]=mult(joint,(drow[d-1]*ints(rrow)[ri] for drow,rrow in zip(delays,REPLY_WEIGHTS)),10000)
   q[limit,"silence"]=mult(joint,(sum(v for d,v in zip(DELAY_SUPPORT,row) if d is None or d>limit) for row in delays),100)
   assert sum(map(sum,q.values()))==mass
   tree["ask"]=((0,0,mass,sum(d*sum(j) for (d,_),j in q.items())),
                {repr((d,o)):state(pos,t+d,j,can_scan,False) for (d,o),j in q.items()})
  return tree
 return state("S",0,tuple(x*(M//100) for x in ints(p.prior)),True,True)
trees=[root(c) for c in cases]
coeff_r=[];coeff_c=[];coeff_w=[];right=[];vals=[]; constraints=[];meta=[]
def row(columns,rhs):
 r=len(right);right.append(rhs)
 for k,v in columns:
  coeff_r.append(r);coeff_c.append(k);coeff_w.append(v)
def flatten(tree,parent,history):
 if not tree:return
 ids=[];subtrees=[]
 for a,(v,branches) in tree.items():
  i=len(vals); vals.append(v);ids.append(i);subtrees.append((a,i,branches));meta.append((*history,a))
 cols=[(i,1) for i in ids]
 if parent is not None:cols.append((parent,-1))
 constraints.append((ids,parent))
 row(cols, int(parent is None))
 for a,i,branches in subtrees:
  for b,child in branches.items():flatten(child,i,(*history,a,b))
for j,t in enumerate(trees):flatten(t,None,(j,))
V=np.asarray(vals,dtype=np.float64)
for i,b in enumerate(B,1):
 coeff=V[:,i] if i<4 else -V[:,0]
 row([(j,v/(M*N)) for j,v in enumerate(coeff) if v],float(b-Fraction(1,10**7)))
matrix=coo_matrix((coeff_w,(coeff_r,coeff_c)),shape=(len(right),len(vals))).tocsr()
from time import perf_counter
solve_start=perf_counter()
result=linprog(-(V[:,0]-V[:,1])/(M*N),A_ub=matrix,b_ub=right,bounds=(0,None),method="highs")
assert result.success,result.message
print("mode",MODE,"constraint rows",len(right),"HiGHS iterations",result.nit,"solver seconds",perf_counter()-solve_start,flush=True)
lam=tuple(Fraction(round(-x*10**8),10**8) for x in result.ineqlin.marginals[-4:])
assert all(l>=0 for l in lam)
def inscore(v):return v[0]-v[1]-sum(x*y for x,y in zip(lam,(*v[1:],-v[0])))
def dp(t):return max([0]+[inscore(v)+sum(map(dp,branches.values())) for v,branches in t.values()])
U=sum(map(dp,trees))/(M*N)+sum(a*b for a,b in zip(lam,B))
D=10**9
z=[max(0,floor(x*D)) for x in result.x]
for ids,parent in constraints:
 cap=D if parent is None else z[parent]
 over=max(0,sum(z[i] for i in ids)-cap)
 for i in ids:
  k=min(z[i],over);z[i]-=k;over-=k
 assert sum(z[i] for i in ids)<=cap
nums=tuple(sum(n*v[j] for n,v in zip(z,vals)) for j in range(4))
agg=tuple(Fraction(n,M*N*D) for n in nums)
assert agg[0]>=.5 and all(a<=b for a,b in zip(agg[1:],B))
L=agg[0]-agg[1]
print("N",N,"variables",len(vals),"lp",float(-result.fun),"lambda",[str(x) for x in lam],flush=True)
print("L2",L,float(L),"U2",U,float(U),"metrics",[(str(x),float(x)) for x in agg],flush=True)

# Independently replay the rounded policy using simulator posterior routines.
from simulator import answered,unanswered
flow=dict(zip(meta,z))
def replay(p,h,pos,now,belief,parent,can_scan,can_ask):
 require_baseline_query_model(p)
 if not parent:return [0.]*6
 out=[0.]*6
 for a in ('deliverA','deliverB','scanA','scanB','ask'):
  m=flow.get((*h,a),0)
  if not m:continue
  mratio=m/parent
  if a.startswith("deliver"):
   x=a[-1]; assert now+p.distance(pos,x)+1<=p.deadline
   pc=sum(w for k,w in zip(MASKS,belief) if k&BITS[x])
   v=[1.,1.-pc,0.,0.,0.,0.]
  elif a.startswith("scan"):
   assert can_scan and (can_ask or MODE!='scan-ask')
   x=a[-1]; t=now+p.distance(pos,x)+1; assert t<p.deadline
   v=[0.,0.,0.,0.,float(not can_ask),0.]
   for s in [True,False]:
    raw=[w*q for w,q in zip(belief,p.scan_likelihood(x,s))]
    w=sum(raw)
    if w:
     for i,q in enumerate(replay(p,(*h,a,str(s)),x,t,[y/w for y in raw],m,False,can_ask)):v[i]+=w*q
  else:
   assert can_ask and (can_scan or MODE!='ask-scan')
   lim=min(WAIT_LIMIT,p.deadline-now)
   branches=[]
   for d in range(1,lim+1):
    for j,e in enumerate(REPLIES):
     w=sum(pr*((DELAYS_IN if mask else DELAYS_OUT)[d-1])*r[j]
           for pr,mask,r in zip(belief,MASKS,REPLY_WEIGHTS))
     if w:branches.append((d,e,w,answered(belief,d,e)))
   branches.append((lim,"silence",1-sum(x[2] for x in branches),unanswered(belief,lim)))
   v=[0.,0.,1.,0.,0.,float(not can_scan)]
   for d,e,w,b in branches:
    v[3]+=w*d
    for i,r in enumerate(replay(p,(*h,a,repr((d,e))),pos,now+d,b,m,can_scan,False)):v[i]+=w*r
  for i,r in enumerate(v):out[i]+=mratio*r
 return out
second=[]
for j,(e,complete,noise,offset) in enumerate(cases):
 dummy=Problem(e,complete,noise,1)
 p=Problem(e,complete,noise,max(dummy.distance("S","A"),dummy.distance("S","B"))+offset)
 second.append(replay(p,(j,),"S",0,p.prior,D,True,True))
check=tuple(sum(v[i] for v in second)/N for i in range(6))
assert all(abs(a-float(b))<1e-11 for a,b in zip(check,agg)),(check,agg)
assert MODE!="ask-scan" or check[5] == 0
assert MODE!="scan-ask" or check[4] == 0
print("independent replay; last two ask→scan, scan→ask",check,flush=True)
print("budget margins", .07-check[1], .45-check[2], .67-check[3], check[0]-.50,flush=True)
import os
if os.environ.get("CERTIFICATE_FILE"):
 with open(os.environ["CERTIFICATE_FILE"],"w",encoding="utf-8") as f:
  json.dump(dict(scope=ID, order=MODE, order_usage=check[4:], metrics=["coverage","wrong","inquiry","wait"], objective="on-time-correct",
   denominator=D, lower=str(L),upper=str(U), multipliers=[str(x) for x in lam],
   case_table=cases, positive_flows=[(k,v) for k,v in flow.items() if v]),f,indent=2)
