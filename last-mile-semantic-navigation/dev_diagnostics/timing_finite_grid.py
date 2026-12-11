"""Registered finite grid; both strategies evaluated on identical public support."""
from fractions import Fraction
import json,os
from time import perf_counter
import timing_evidence_ablation as timing
scope=vars(timing)
methods=(False,True)
settings=((2,.16,.08),(1.5,.16,.08),(2.5,.16,.08),(2,.12,.08),(2,.20,.08),(2,.16,.06),(2,.16,.10))
assert len(settings)==len(set(settings))==7
strata=tuple(scope["product"](("complete","missing"),("low","high"),(1,4)))
metric_names=("correct","wrong","inquiry","wait","coverage")
constraints=((1,Fraction(7,100)),(2,Fraction(45,100)),(3,Fraction(67,100)),(4,-Fraction(1,2)))
d=scope["SCALE"]*len(scope["edges"])
N=d*len(strata)
Problem=scope["Problem"]
problems={}
for e in scope["edges"]:
 p=Problem(e,"complete","low",1)
 r=max(p.distance("S","A"),p.distance("S","B"))
 for c,n,o in strata:
  problems[(e,c,n,o)]=Problem(e,c,n,r+o)
assert len(problems)==496
baseline=timing.BASELINE_NUMERATORS

def qualification(values):
 return tuple((-values[j] if j==4 else values[j])<=limit for j,limit in constraints)
def total(num):
 num=tuple(num)
 return tuple(sum(row[j] for row in num) for j in range(5))
def blend(x,a,b):
 return tuple(x*u+(1-x)*v for u,v in zip(a,b))
def pair_domain(a,b):
 lo,hi=Fraction(0),Fraction(1)
 for j,limit in constraints:
  v,w=(a[j],b[j]) if j!=4 else (-a[j],-b[j])
  rhs=limit-w
  delta=v-w
  if delta>0:hi=min(hi,rhs/delta)
  elif delta<0:lo=max(lo,rhs/delta)
  elif rhs<0:return None
 return (lo,hi) if lo<=hi else None
def summarize(metrics):
 return [float(x) for x in metrics]
def micros(v):
 return [str(x) for x in v]
def group_by(pure):
 return tuple(Fraction(u,N) for u in total(pure.values()))
def stratum_values(pure,group):
 return tuple(Fraction(u,d) for u in total(row for k,row in pure.items() if k[1:]==group))
def choose(pures):
 values=[group_by(p) for p in pures]
 pure_best=None
 best=None
 valid_pairs=0
 for i,a in enumerate(values):
  if all(qualification(a)):
   v=(a[0],i,i,Fraction(1),a)
   if pure_best is None or v[0]>pure_best[0]:pure_best=v
   if best is None or v[0]>best[0]:best=v
 for i,a in enumerate(values):
  for j in range(i+1,len(values)):
   b=values[j];interval=pair_domain(a,b)
   if interval is None:continue
   valid_pairs+=1
   lo,hi=interval
   x=hi if a[0]>b[0] else lo
   val=blend(x,a,b)
   assert all(qualification(val))
   cand=(val[0],i,j,x,val)
   if best is None or cand[0]>best[0]:best=cand
 return values,pure_best,best,valid_pairs
def variant_details(pures,v):
 if v is None:return None
 correct,i,j,x,a=v
 component_i=[stratum_values(pures[i],g) for g in strata]
 component_j=[stratum_values(pures[j],g) for g in strata]
 layer=[blend(x,g,h) for g,h in zip(component_i,component_j)]
 assert tuple(sum(v[k] for v in layer)/len(strata) for k in range(5))==a
 return dict(indices=[i,j],x_i=str(x),values=micros(a),layers=[micros(v) for v in layer])
def run(rho):
 rows={m:[] for m in methods}
 n_equal=0
 for idx,(w,q,t) in enumerate(settings):
  scope.update(wrong_penalty=w,inquiry_cost=q,wait_cost=t)
  block={m:{} for m in methods}
  for k,p in problems.items():
   check=(not rho or p.completeness=="complete")
   paired=[]
   for m in methods:
    data,trace,n_checks=scope["simulate"](p,m,rho,check)
    block[m][k]=tuple(data)
    paired.append((data,trace))
    if not m:n_equal+=n_checks
   if check:assert paired[0]==paired[1]
  for m in methods:
   if idx==0:
    assert total(block[m].values())==baseline[rho][m]
   rows[m].append(block[m])
 summary={}
 for m in methods:
  vals,pure_best,best,n_pairs=choose(rows[m])
  name="masked" if m else "full"
  result=summary[name]=dict(pure_values=[micros(v) for v in vals],
     pure_qualifications=[qualification(v) for v in vals],
     pure_layers=[[micros(stratum_values(p,g)) for g in strata] for p in rows[m]],feasible_pair_intervals=n_pairs,
     pure_best=variant_details(rows[m],pure_best),best=variant_details(rows[m],best))
  if best:
   _,i,j,x,a=best
   _,pi,_,_,pa=pure_best if pure_best else (None,None,None,None,())
   print("rho",rho,name,"pure best",pi,summarize(pa),"best indices",i,j,"weight",x,
      "overall",summarize(a),"qualification",qualification(a),"pairs",n_pairs,flush=True)
   for g,v in zip(strata,result["best"]["layers"]):
    print("layer",*g,*[round(float(Fraction(x)),10) for x in v],flush=True)
  else:print("rho",rho,name,"incomparable",flush=True)
 if not rho:assert summary["full"]==summary["masked"]
 if summary["full"]["best"] and summary["masked"]["best"]:
  diff=Fraction(summary["full"]["best"]["values"][0])-Fraction(summary["masked"]["best"]["values"][0])
  assert diff=={1.: -Fraction(59463,9920000), .5: Fraction(8883,7936000), 0.: Fraction(0)}[rho]
  print("rho",rho,"difference full-minus-masked",diff,"percentage points",float(100*diff),"equal states",n_equal,flush=True)
 return summary

start=perf_counter()
result={rho:run(rho) for rho in (1.,.5,0.)}
print("wall time",perf_counter()-start,flush=True)
if os.environ.get("CERTIFICATE_FILE"):
 with open(os.environ["CERTIFICATE_FILE"],"w",encoding="utf8") as f:
  json.dump(dict(scope=scope["ID"],settings=settings,metrics=metric_names,strata=strata,grid=result),f,indent=2)
