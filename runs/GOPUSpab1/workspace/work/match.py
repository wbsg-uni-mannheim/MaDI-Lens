"""Score all candidate pairs. Uses trained model work/cache/model_<pair>.json if present, else heuristic."""
import pandas as pd, numpy as np, os, json, sys
import xgboost as xgb
FEATS=['t_ratio','t_tset','t_partial','t_lenratio','t_exact','t_prefix','t_colon','t_colon2','a_tok','a_str','a_ov','a_jac','a_first','a_ndiff','a_miss','y_diff','v_sim',
 'eq_volume','eq_issue','eq_first_page','eq_last_page','type_eq','type_a_inproc','type_b_inproc','emb_cos','rk1_emb_cos','rk2_emb_cos','rk1_t_ratio','rk2_t_ratio']
def heur(F):
    t=np.maximum(F.t_ratio,F.t_partial*(F.t_lenratio>0.5))
    a=np.where(F.a_tok<0,0.5,F.a_tok)
    s=0.55*t+0.3*a+0.15*F.emb_cos
    return s
def score(F):
    out=np.zeros(len(F)); thr=np.zeros(len(F))
    mp='work/cache/model_pooled.json'
    if os.path.exists(mp):
        m=xgb.XGBClassifier(); m.load_model(mp); cfg=json.load(open(mp+'.thr'))
        x=F[FEATS].copy()
        for k,p in [('p_dc','dblp|crossref'),('p_do','dblp|open_alex'),('p_co','crossref|open_alex')]: x[k]=(F.pair==p).astype(int)
        return m.predict_proba(x[cfg['feats']].values)[:,1],np.full(len(F),cfg['thr'])
    for p,idx in F.groupby('pair').indices.items():
        mp=f'work/cache/model_{p.replace("|","__")}.json'
        if os.path.exists(mp):
            m=xgb.XGBClassifier(); m.load_model(mp)
            out[idx]=m.predict_proba(F.iloc[idx][FEATS].values)[:,1]
            thr[idx]=json.load(open(mp+'.thr'))['thr']
        else:
            out[idx]=heur(F.iloc[idx]); thr[idx]=0.8
    return out,thr
if __name__=='__main__':
    F=pd.read_pickle('work/cache/features.pkl')
    s,thr=score(F)
    # veto: both author lists present and clearly different -> not the same publication
    veto=((F.a_tok>=0)&(F.a_tok<0.25)&(F.a_str<0.5)).values
    s=np.where(veto,np.minimum(s,0.01),s)
    S=pd.DataFrame({'id1':F.id1,'id2':F.id2,'score':np.round(s,5),'decision':(s>=thr).astype(int),'pair':F.pair})
    S.to_pickle('work/cache/scored.pkl')
    S[['id1','id2','score','decision']].to_csv('submission/matching/scored_pairs.csv.tmp',index=False)
    os.replace('submission/matching/scored_pairs.csv.tmp','submission/matching/scored_pairs.csv')
    print(S.groupby('pair').decision.agg(['sum','count']))
