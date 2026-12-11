from collections import defaultdict
from hashlib import sha256
from map_families import family_key, raw_geometry_support
ID='EXP-20261212-001:PILOT-DEVELOPMENT-v1'
g=defaultdict(list)
for e in raw_geometry_support(): g[family_key(e)].append(e)
chosen=sorted(g,key=lambda k:sha256(repr((ID,k)).encode()).digest())[:32]
APPROVED_EDGES=tuple(e for k in chosen for e in g[k])
assert len(APPROVED_EDGES)==62 and len(chosen)==32
from itertools import product
from collections import defaultdict
from fractions import Fraction
from math import floor, ceil
import json, numpy as np
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
from simulator import Problem, MASKS, BITS, DELAYS_IN, DELAYS_OUT, DELAY_SUPPORT, REPLIES, REPLY_WEIGHTS, WAIT_LIMIT, require_baseline_query_model

# Exact joint probabilities in millionths (prior x delay x reply).
M=10**6
ints=lambda vals: tuple(round(x*100) for x in vals)
budgets=(Fraction(7,100),Fraction(45,100),Fraction(67,100))
targets=("A","B")
cases=[]
for edges in APPROVED_EDGES:
 for completeness,noise,offset in product(("complete","missing"),("low","high"),(1,4)):
  dummy=Problem(edges,completeness,noise,1)
  p=Problem(edges,completeness,noise,max(dummy.distance("S","A"),dummy.distance("S","B"))+offset)
  prior=ints(p.prior)
  def deliveries(pos,t,joint):
   mass=sum(joint)
   return {j:(mass,sum(w for w,mask in zip(joint,MASKS) if not mask&BITS[j]),0,0)
       for j in targets if t+p.distance(pos,j)+1<=p.deadline}
  root=deliveries("S",0,tuple(w*10**4 for w in prior))
  info={}
  for j in targets:
   t=p.distance("S",j)+1
   if t<p.deadline:
    branches={}
    for positive in (True,False):
     joint=tuple(w*q*100 for w,q in zip(prior,ints(p.scan_likelihood(j,positive))))
     branches[str(positive)]=deliveries(j,t,joint)
    info["scan"+j]=((0,0,0,0),branches)
  qrows={}
  limit=min(WAIT_LIMIT,p.deadline)
  delays=[ints(DELAYS_IN if m else DELAYS_OUT) for m in MASKS]
  for t in range(1,limit+1):
   for i,reply in enumerate(REPLIES):
    joint=tuple(w*d[t-1]*ints(row)[i] for w,d,row in zip(prior,delays,REPLY_WEIGHTS))
    qrows[t,reply]=joint
  qrows[limit,"silence"]=tuple(w*sum(x for t,x in zip(DELAY_SUPPORT,d) if t is None or t>limit)*100
                               for w,d in zip(prior,delays))
  assert sum(map(sum,qrows.values()))==M
  info["ask"]=((0,0,M,sum(t*sum(q) for (t,_),q in qrows.items())),
               {repr((t,e)):deliveries("S",t,q) for (t,e),q in qrows.items()})
  cases.append((root,info))
N=len(cases)

# x is root probability; each y is root probability times the terminal decision's
# conditional probability given a branch. Coefficients on y use joint event mass.
vals=[]; coeff_r=[];coeff_c=[];coeff_w=[];right=[]; partitions=[]; metadata=[]
def var(v, lab):
 i=len(vals); vals.append(v); metadata.append(lab); return i
def row(columns,rhs):
 r=len(right); right.append(rhs)
 for k,v in columns:
  coeff_r.append(r);coeff_c.append(k);coeff_w.append(v)
for sc,(root,info) in enumerate(cases):
 roots=[var(v,(sc,"direct",a)) for a,v in root.items()]
 edgespace={}
 for a,(immediate,branches) in info.items():
  x=var(immediate,(sc,a));roots.append(x)
  group=[]
  for b,outputs in branches.items():
   y=[var(v,(sc,a,b,z)) for z,v in outputs.items()]
   if y:
    row([(x,-1)]+[(i,1) for i in y],0)
   group.append(y)
  edgespace[x]=group
 row([(i,1) for i in roots],1)
 partitions.append((roots,edgespace))
for j,b in enumerate(budgets,1):
 row([(i,v[j]/(M*N)) for i,v in enumerate(vals) if v[j]],float(b-Fraction(1,10**7)))
row([(i,-v[0]/(M*N)) for i,v in enumerate(vals) if v[0]],-float(Fraction(1,2)+Fraction(1,10**7)))
matrix=coo_matrix((coeff_w,(coeff_r,coeff_c)),shape=(len(right),len(vals))).tocsr()
result=linprog(-(np.asarray(vals)[:,0]-np.asarray(vals)[:,1])/(M*N),A_ub=matrix,b_ub=right,bounds=(0,None),method="highs")
assert result.success, result.message
lam=tuple(Fraction(round(-x*10**7),10**7) for x in result.ineqlin.marginals[-4:])
assert all(l>=0 for l in lam)
def score(v):
 return v[0]-v[1]-sum(x*y for x,y in zip(lam,(*v[1:],-v[0])))
oracle=sum(max([0]+[score(v) for v in root.values()]+
              [score(v)+sum(max([0]+[score(q) for q in out.values()]) for out in branches.values())
               for v,branches in info.values()]) for root,info in cases)
ub=oracle/(M*N)+sum(a*b for a,b in zip(lam,(*budgets,-Fraction(1,2))))
# Exact integer-rational witness from rounded LP flow. Unassigned mass abandons.
D=10**9
z=[max(0,floor(x*D)) for x in result.x]
for roots,edgespace in partitions:
 over=max(0,sum(z[i] for i in roots)-D)
 for i in roots:
  cap=min(over,z[i]); z[i]-=cap; over-=cap
 for x,groups in edgespace.items():
  for g in groups:
   over=max(0,sum(z[i] for i in g)-z[x])
   for i in g:
    cap=min(over,z[i]); z[i]-=cap; over-=cap
agg=tuple(Fraction(sum(n*v[j] for n,v in zip(z,vals)),M*N*D) for j in range(4))
assert all(a<=b for a,b in zip(agg[1:],budgets)) and agg[0]>=Fraction(1,2)
print('correct witness',str(agg[0]-agg[1]),float(agg[0]-agg[1]))
print("scenarios",N,"variables",len(vals),"lp",float(-result.fun),"dual",list(map(str,lam)),
      "certified upper",str(ub),float(ub),"exact randomized witness",
      [str(v) for v in agg],[float(v) for v in agg])
# Extract a deterministic witness without needing any optimizer tie resolution:
# choose the largest root and continuation flows, abandonment is leftover.
def pick(ids,parent):
 win,highest=None,parent-sum(z[i] for i in ids)
 for i in ids:
  if z[i]>highest:win,highest=i,z[i]
 return win
def vector(choices):
 return tuple(sum(vals[i][j] for i in choices if i is not None) for j in range(4))
variants=[]
for roots,edgespace in partitions:
 options=[]
 for i in roots:
  outputs=edgespace.get(i,())
  for ys in product(*[([None]+g) for g in outputs]):
   opts=(i,*ys)
   # Every exhaustive deterministic outcome is a valid policy action map.
   options.append((vector(opts),opts))
 options.append(((0,0,0,0),()))
 approx=pick(roots,D)
 chosen=(approx,*[pick(g,z[approx]) for g in edgespace.get(approx,())]) if approx is not None else ()
 variants.append((vector(chosen),options,chosen))
sums=list(map(sum,zip(*[v[0] for v in variants])))
print("deterministic rounded",sums,[s/(M*N) for s in sums])
# Correct for any budget overrun greedily; improve coverage if a local move is feasible.
limits=tuple(int(b*M*N) for b in budgets)
def excess(numbers):return sum(max(0,v-b)*scale for v,b,scale in zip(numbers[1:],limits,(10,1,1)))
if excess(sums):
 while excess(sums):
  move=None
  for k,(old,options,_) in enumerate(variants):
   for new,chosen in options:
    updated=tuple(s+v-o for s,v,o in zip(sums,new,old))
    reduction=excess(sums)-excess(updated)
    if reduction>0:
     rank=(((old[0]-old[1])-(new[0]-new[1]))/reduction,-reduction,k)
     if move is None or rank<move[0]:move=(rank,k,new,options,chosen,updated)
  if move is None:raise RuntimeError("deterministic repair failure")
  _,k,new,options,chosen,sums=move
  variants[k]=(new,options,chosen)
assert sums[0]>=M*N//2
print("det certificate",sums,[s/(M*N) for s in sums], "correct", (sums[0]-sums[1])/(M*N))

assert tuple(sums)==tuple(map(sum,zip(*(vector(chosen) for _,_,chosen in variants))))

# Independent replay: recompute the same witness from the named action table with
# the simulator's posterior routines, not the LP transitions or costs matrices.
from simulator import Action, Observation, answered, unanswered
from dataclasses import replace
from math import isclose
scenarios=[]
for e in APPROVED_EDGES:
 for complete,noise,offset in product(("complete","missing"),("low","high"),(1,4)):
  p=Problem(e,complete,noise,1)
  scenarios.append(replace(p,deadline=max(p.distance("S","A"),p.distance("S","B"))+offset))
def ends(p,now,loc,belief,target):
 if target is None:return (0.,0.,0.,0.)
 assert now+p.distance(loc,target)+1<=p.deadline
 pc=sum(w for w,m in zip(belief,MASKS) if m&BITS[target])
 return (1.,1.-pc,0.,0.)
def verify(p,kind,target,continuations):
 require_baseline_query_model(p)
 if kind=="abandon":return (0.,0.,0.,0.)
 if kind=="direct":return ends(p,0,"S",p.prior,target)
 out=[0.]*4
 if kind=="ask":
  out[2]=1.
  masses=[]
  for t in range(1,min(WAIT_LIMIT,p.deadline)+1):
   for j,e in enumerate(REPLIES):
    w=sum(pr*((DELAYS_IN if m else DELAYS_OUT)[t-1])*w[j]
          for pr,m,w in zip(p.prior,MASKS,REPLY_WEIGHTS))
    if w:masses.append((t,e,w,answered(p.prior,t,e)))
  t=min(WAIT_LIMIT,p.deadline)
  masses.append((t,"silence",1-sum(row[2] for row in masses),unanswered(p.prior,t)))
  for t,e,w,b in masses:
   u=ends(p,t,"S",b,continuations.get(repr((t,e))))
   out[0]+=u[0]*w;out[1]+=u[1]*w;out[3]+=t*w
 else:
  when=p.distance("S",target)+1
  for s in [True,False]:
   raw=[w*q for w,q in zip(p.prior,p.scan_likelihood(target,s))]
   w=sum(raw)
   if w:
    u=ends(p,when,target,[x/w for x in raw],continuations.get(str(s)))
    out[0]+=u[0]*w;out[1]+=u[1]*w
 return tuple(out)
table=[]; vectors=[]
for p,(_,_,selected) in zip(scenarios,variants):
 selected=tuple(i for i in selected if i is not None)
 lab=[metadata[i] for i in selected]
 if not lab:kind,target="abandon",None
 elif lab[0][1]=="direct":kind,target="direct",lab[0][2]
 elif lab[0][1]=="ask":kind,target="ask",None
 else:kind,target="scan",lab[0][1][-1]
 cont={row[2]:row[3] for row in lab[1:]}
 table.append(dict(edges=p.edges,completeness=p.completeness,noise=p.noise,
                   deadline=p.deadline,root=kind,root_target=target,after=cont))
 values=verify(p,kind,target,cont)
 assert all(isclose(a,b/M,abs_tol=1e-11) for a,b in zip(values,vector(selected)))
 vectors.append(values)
checked=tuple(sum(v[j] for v in vectors)/N for j in range(4))
assert all(isclose(a,b/(M*N),abs_tol=1e-11) for a,b in zip(checked,sums))
print("independent replay",checked)
if __name__=="__main__":
 import os
 if os.environ.get("CERTIFICATE_FILE"):
  with open(os.environ["CERTIFICATE_FILE"],"w",encoding="utf8") as f:
   json.dump(dict(scope=ID, base_commit="9e41df31c800ea866f68d3b86ff951dc56d84d6a",
       metrics=["coverage","wrong","inquiry","wait"], deterministic_numerators=sums,
       denominator=M*N,lagrange_multipliers=list(map(str,lam)),
       upper_bound=str(ub),witness=table),f,ensure_ascii=True,indent=2)
