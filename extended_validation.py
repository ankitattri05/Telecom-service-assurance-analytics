from pathlib import Path
import argparse
import numpy as np, pandas as pd, json
from sklearn.compose import ColumnTransformer
from sklearn.preprocessing import OneHotEncoder, StandardScaler
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score, average_precision_score, brier_score_loss, log_loss, precision_recall_curve, precision_score, recall_score, f1_score
from sklearn.calibration import calibration_curve
BASE=Path(__file__).resolve().parents[2]
parser=argparse.ArgumentParser()
parser.add_argument('--data-dir', type=Path, default=BASE/'Dataset')
parser.add_argument('--out-dir', type=Path, default=Path(__file__).resolve().parents[1]/'results')
args=parser.parse_args()
DATA=args.data_dir
OUT=args.out_dir

def make_model(vendor='Vendor_MTTR_Profile'):
    cats=['Fault_Category','Severity']+(['VendorTech_ID'] if vendor=='VendorTech_ID' else [])
    nums=['Vendor_MTTR_Profile'] if vendor=='Vendor_MTTR_Profile' else []
    prep=ColumnTransformer([('cat',OneHotEncoder(handle_unknown='ignore'),cats),('num',StandardScaler(),nums)])
    return Pipeline([('prep',prep),('lr',LogisticRegression(max_iter=2000,random_state=42))])
def score(y,p,thr=None):
    y=np.asarray(y); p=np.asarray(p); prev=y.mean()
    z={'ROC_AUC':roc_auc_score(y,p),'PR_AUC':average_precision_score(y,p),'Brier':brier_score_loss(y,p),'Log_Loss':log_loss(y,p,labels=[0,1]),'Brier_Skill_vs_prevalence':1-brier_score_loss(y,p)/(prev*(1-prev))}
    for pct in (10,20):
        n=int(np.ceil(len(y)*pct/100)); ix=np.argsort(-p)[:n]; tp=y[ix].sum()
        z.update({f'Top{pct}_Precision':tp/n,f'Top{pct}_Recall':tp/max(1,y.sum()),f'Top{pct}_Lift':(tp/n)/prev})
    if thr is not None:
        pred=p>=thr; z.update({'Threshold':thr,'Precision':precision_score(y,pred,zero_division=0),'Recall':recall_score(y,pred,zero_division=0),'F1':f1_score(y,pred,zero_division=0)})
    return z
def lookup(train,val,cols):
    rates=train.groupby(cols).y.mean(); fallback=train.y.mean()
    if len(cols)==1:return val[cols[0]].map(rates).fillna(fallback).to_numpy()
    return np.array([rates.get(tuple(x),fallback) for x in val[cols].itertuples(index=False,name=None)])
def threshold_f1(y,p):
    pr,re,th=precision_recall_curve(y,p); f=2*pr[:-1]*re[:-1]/(pr[:-1]+re[:-1]+1e-12); return float(th[np.nanargmax(f)])
f=pd.read_csv(DATA/'Fact_Incident.csv'); s=pd.read_csv(DATA/'Dim_Site.csv')
d=f.merge(s[['Site_ID','Site_Type','Site_Criticality','Zone','Customer_Base','Power_Backup','Sampling_Probability','Sampling_Weight']],on='Site_ID',validate='many_to_one')
d['Date']=pd.to_datetime(d.Date_ID.astype(str),format='%Y%m%d'); d['y']=(d.SLA_Breach=='Yes').astype(int)
# verify vendor profile and ID are one-to-one and profile dimension is consistent
v=pd.read_csv(DATA/'Dim_VendorTechnology.csv'); vc=f[['VendorTech_ID','Vendor_MTTR_Profile']].merge(v[['VendorTech_ID','Vendor_MTTR_Profile']],on='VendorTech_ID',suffixes=('_fact','_dim'),validate='many_to_one')
assert np.allclose(vc.Vendor_MTTR_Profile_fact,vc.Vendor_MTTR_Profile_dim)
assert f.groupby('VendorTech_ID').Vendor_MTTR_Profile.nunique().max()==1
# Embargo: last two calendar days before each validation interval are excluded from training.
folds=[('2023_train_to_2024H1',d[d.Date<=pd.Timestamp('2023-12-29')],d[d.Date.between('2024-01-01','2024-06-30')]),('expanding_to_2024H2',d[d.Date<=pd.Timestamp('2024-06-28')],d[d.Date.between('2024-07-01','2024-12-31')])]
fr=[]
for name,tr,va in folds:
 for variant in ['Vendor_MTTR_Profile','VendorTech_ID']:
  m=make_model(variant).fit(tr[['Fault_Category','Severity',variant]],tr.y); p=m.predict_proba(va[['Fault_Category','Severity',variant]])[:,1]
  fr.append({'Fold':name,'Variant':variant,'Train_N':len(tr),'Train_Breaches':int(tr.y.sum()),'Validation_N':len(va),'Validation_Breaches':int(va.y.sum()),**score(va.y,p)})
 for variant,cols in [('prevalence',[]),('severity_only',['Severity']),('category_only',['Fault_Category']),('category_x_severity',['Fault_Category','Severity'])]:
  p=np.repeat(tr.y.mean(),len(va)) if not cols else lookup(tr,va,cols)
  fr.append({'Fold':name,'Variant':variant,'Train_N':len(tr),'Train_Breaches':int(tr.y.sum()),'Validation_N':len(va),'Validation_Breaches':int(va.y.sum()),**score(va.y,p)})
pd.DataFrame(fr).to_csv(OUT/'expanding_window_validation.csv',index=False)
# Fit final models through 2024 with two-day embargo before 2025.
tr=d[d.Date<=pd.Timestamp('2024-12-29')].copy(); te=d[d.Date.dt.year==2025].copy(); preds={}; rows=[]; thresholds={}
# select threshold on 2024H2 fold only
trv=d[d.Date<=pd.Timestamp('2024-06-28')]; v=d[d.Date.between('2024-07-01','2024-12-31')]
for variant in ['Vendor_MTTR_Profile','VendorTech_ID']:
 mv=make_model(variant).fit(trv[['Fault_Category','Severity',variant]],trv.y); pv=mv.predict_proba(v[['Fault_Category','Severity',variant]])[:,1]; thr=threshold_f1(v.y,pv); thresholds[variant]=thr
 m=make_model(variant).fit(tr[['Fault_Category','Severity',variant]],tr.y); preds[variant]=m.predict_proba(te[['Fault_Category','Severity',variant]])[:,1]
 rows.append({'Model':variant,**score(te.y,preds[variant],thr)})
for name,cols in [('severity_only',['Severity']),('category_only',['Fault_Category']),('category_x_severity',['Fault_Category','Severity']),('prevalence',[])]:
 preds[name]=np.repeat(tr.y.mean(),len(te)) if not cols else lookup(tr,te,cols); rows.append({'Model':name,**score(te.y,preds[name])})
pd.DataFrame(rows).to_csv(OUT/'holdout_metrics_2025_extended.csv',index=False)
# Site-only negative control, includes generation/sampling metadata intentionally.
control=['Sampling_Probability','Sampling_Weight','Customer_Base','Site_Criticality','Site_Type','Power_Backup','Zone']; cats=[c for c in control if d[c].dtype=='object']; nums=[c for c in control if c not in cats]
cm=Pipeline([('prep',ColumnTransformer([('cat',OneHotEncoder(handle_unknown='ignore'),cats),('num',StandardScaler(),nums)])),('lr',LogisticRegression(max_iter=2000,random_state=42))]).fit(tr[control],tr.y)
pc=cm.predict_proba(te[control])[:,1]
pd.DataFrame([score(te.y,pc)]).to_csv(OUT/'negative_control_extended.csv',index=False)
# Quantile calibration, logistic profile variant
frac,mean=calibration_curve(te.y,preds['Vendor_MTTR_Profile'],n_bins=10,strategy='quantile')
pd.DataFrame({'Mean_Predicted_Risk':mean,'Observed_Breach_Rate':frac}).to_csv(OUT/'calibration_extended.csv',index=False)
# Paired cluster bootstrap: sample sites, preserving all incidents per sampled site.
rng=np.random.default_rng(42); groups={k:g.index.to_numpy() for k,g in te.groupby('Site_ID')}; sites=np.array(list(groups)); pos={idx:i for i,idx in enumerate(te.index)}; metrics_names=['Vendor_MTTR_Profile','VendorTech_ID','category_x_severity']; vals=[]
for b in range(500):
 ix=np.concatenate([groups[k] for k in rng.choice(sites,size=len(sites),replace=True)]); pp=np.array([pos[i] for i in ix]); yb=te.loc[ix,'y'].to_numpy()
 aps={k:average_precision_score(yb,preds[k][pp]) for k in metrics_names}
 for k,x in aps.items(): vals.append((b,k,x))
 vals.extend([(b,'delta_profile_minus_lookup',aps['Vendor_MTTR_Profile']-aps['category_x_severity']),(b,'delta_profile_minus_vendorID',aps['Vendor_MTTR_Profile']-aps['VendorTech_ID'])])
bd=pd.DataFrame(vals,columns=['replicate','metric','value']); ci=bd.groupby('metric').value.quantile([.025,.5,.975]).unstack(); ci.columns=['CI_2_5','Median','CI_97_5']; ci.to_csv(OUT/'paired_site_cluster_bootstrap.csv')
summary={'2025_rows':len(te),'2025_breaches':int(te.y.sum()),'2025_prevalence':float(te.y.mean()),'final_train_rows':len(tr),'final_train_breaches':int(tr.y.sum()),'thresholds_selected_on_2024H2':thresholds,'vendor_id_profile_one_to_one':True,'bootstrap_replicates':500,'bootstrap_seed':42,'folds':[{'name':n,'train_rows':len(a),'train_breaches':int(a.y.sum()),'validation_rows':len(b),'validation_breaches':int(b.y.sum())} for n,a,b in folds],'limitations':['Synthetic target is generated from resolution-time and SLA-target rules; not real operational prediction.','Fault_Category and Severity availability at registration is an explicit assumption.','VendorTech_ID and Vendor_MTTR_Profile are equivalent identifiers in this dataset, so sensitivity comparison is not independent evidence.','2025 is a holdout for this modelling extension only, not untouched for all portfolio exploration.']}
(OUT/'extended_validation_summary.json').write_text(json.dumps(summary,indent=2))
print('FOLDS\n',pd.DataFrame(fr)[['Fold','Variant','Train_N','Validation_N','Validation_Breaches','ROC_AUC','PR_AUC','Brier','Log_Loss','Brier_Skill_vs_prevalence','Top10_Recall','Top20_Recall']].to_string(index=False))
print('\nHOLDOUT\n',pd.DataFrame(rows)[['Model','ROC_AUC','PR_AUC','Brier','Log_Loss','Brier_Skill_vs_prevalence','Top10_Recall','Top20_Recall','Precision','Recall','F1']].to_string(index=False))
print('\nPAIRED BOOTSTRAP\n',ci.to_string())
