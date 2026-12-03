from __future__ import annotations
import json, math
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
POSITIVE=("delta_n","avg_ocs","preference","season")
WEIGHTS=(*POSITIVE,"redundancy")
def check_config(config):
    if set(config.get('weights',{})) != set(WEIGHTS): raise ValueError('bad weights')
    w=config['weights']
    if any(not isinstance(w[n],(int,float)) or isinstance(w[n],bool) or not math.isfinite(w[n]) or w[n]<0 for n in WEIGHTS): raise ValueError('bad weights')
    if not math.isclose(sum(w[n] for n in POSITIVE),1.0,abs_tol=1e-9): raise ValueError('positive weights must sum to 1')
    if w['redundancy']>1: raise ValueError('redundancy weight must be <=1')
    if not isinstance(config.get('delta_n_cap'),(int,float)) or config['delta_n_cap']<=0: raise ValueError('bad cap')
def _number(x): return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)
def score_candidate(candidate,config):
    check_config(config)
    if not isinstance(candidate.get('candidate_id'),str) or not candidate['candidate_id'].strip(): raise ValueError('candidate_id required')
    values={}; missing=[]; count=candidate.get('new_outfits')
    if count is None: missing.append({'component':'delta_n','reason':'unavailable'})
    elif _number(count) and count>=0: values['delta_n']=min(float(count),config['delta_n_cap'])/config['delta_n_cap']
    else: missing.append({'component':'delta_n','reason':'invalid'})
    for name in ('avg_ocs','preference','season','redundancy'):
        v=candidate.get(name)
        if name=='avg_ocs' and count==0: values[name]=0.0
        elif v is None: missing.append({'component':name,'reason':'unavailable'})
        elif _number(v) and 0<=v<=1: values[name]=float(v)
        else: missing.append({'component':name,'reason':'invalid'})
    used=[n for n in POSITIVE if n in values]; total=sum(config['weights'][n] for n in used)
    out={'candidate_id':candidate['candidate_id'],'wus':None,'improves':None,'status':'unscorable','components':values,'contributions':{},'missing':missing}
    if total<=0:return out
    contributions={n:config['weights'][n]/total*values[n] for n in used}
    if 'redundancy' in values: contributions['redundancy']=-config['weights']['redundancy']*values['redundancy']
    score=math.fsum(contributions.values())
    out.update(wus=score,improves=score>config.get('min_wus',0),status='partial' if missing else 'complete',contributions=contributions)
    return out
def rank_candidates(candidates,config):
    ids=[x.get('candidate_id') for x in candidates]
    if len(ids)!=len(set(ids)): raise ValueError('duplicate candidate_id')
    scored=[score_candidate(x,config) for x in candidates]
    ranked=sorted((x for x in scored if x['wus'] is not None),key=lambda x:(-x['wus'],x['candidate_id']))
    unscorable=sorted((x for x in scored if x['wus'] is None),key=lambda x:x['candidate_id'])
    return {'config_version':config['config_version'],'weights':dict(config['weights']),'ranked':[{'rank':i,**x} for i,x in enumerate(ranked,1)],'unscorable':unscorable}
def sensitivity(candidates,config,factors=(0.5,1.5)):
    base=[x['candidate_id'] for x in rank_candidates(candidates,config)['ranked']]; rows=[]
    for name in WEIGHTS:
        for factor in factors:
            w=dict(config['weights']); w[name]*=factor
            if name in POSITIVE:
                total=sum(w[n] for n in POSITIVE)
                if total<=0: raise ValueError('zero positive weight')
                for n in POSITIVE:w[n]/=total
            order=[x['candidate_id'] for x in rank_candidates(candidates,{**config,'weights':w})['ranked']]
            rows.append({'weight':name,'factor':factor,'order':order,'order_changed':order!=base,'top1_changed':order[:1]!=base[:1],'weights_used':w})
    return rows
