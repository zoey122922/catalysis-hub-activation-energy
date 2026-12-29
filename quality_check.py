#!/usr/bin/env python3
"""Record non-destructive QC flags; never change or drop source values."""
import csv, gzip, hashlib, json, math, pathlib, sys
from collections import Counter

def run(path):
    with gzip.open(path/'reactions.jsonl.gz','rt',encoding='utf-8') as f: reactions=[json.loads(line) for line in f]
    with gzip.open(path/'structures.jsonl.gz','rt',encoding='utf-8') as f: structures=[json.loads(line) for line in f]
    summary=json.loads((path/'summary.json').read_text()); counts=Counter(); ids=set(); structures_by_id={}; invalid_trajdata=set()
    for s in structures:
        uid=s['uniqueId']; assert uid not in structures_by_id,uid;structures_by_id[uid]=s
        if s.get('Trajdata'):
            try:
                parsed=json.loads(s['Trajdata'])
                if not isinstance(parsed,dict):invalid_trajdata.add(uid)
            except (ValueError,TypeError):invalid_trajdata.add(uid)
    flags=[]
    for r in reactions:
        ident=r['id'];assert ident not in ids;ids.add(ident);ea=r['activationEnergy'];er=r['reactionEnergy'];assert isinstance(ea,(int,float)) and math.isfinite(ea)
        checks=[]
        if ea<0: checks.append('activation_energy_negative')
        elif ea==0: checks.append('activation_energy_zero')
        if abs(ea)>10:checks.append('absolute_activation_energy_gt_10_eV')
        if er is None:checks.append('reaction_energy_missing')
        elif abs(er)>10:checks.append('absolute_reaction_energy_gt_10_eV')
        if not ((r.get('publication') or {}).get('doi')):checks.append('publication_doi_missing')
        linked={s['aseId'] for s in r.get('reactionSystems') or []};available=set(r['system_ids']);assert available<=structures_by_id.keys();assert available<=linked
        if linked-available:checks.append('structure_link_unresolved')
        if not available:checks.append('no_linked_structure_retrieved')
        if any(not structures_by_id[uid].get('Trajdata') for uid in available):checks.append('structure_trajdata_missing')
        if available&invalid_trajdata:checks.append('structure_trajdata_unparseable')
        for flag in checks: counts[flag]+=1
        flags.append({'reaction_id':ident,'pubId':r['pubId'],'activationEnergy':ea,'reactionEnergy':er,'flag_count':len(checks),'qc_flags':';'.join(checks)})
    assert len(reactions)==summary['reaction_count']==sum(summary['source_counts'].values());assert len(structures)==summary['unique_structures']
    with (path/'qc_flags.csv').open('w',newline='',encoding='utf-8') as file:
        w=csv.DictWriter(file,fieldnames=list(flags[0]));w.writeheader();w.writerows(flags)
    info={'policy':'Flags are heuristics, not corrections or proof of erroneous values. Values are preserved exactly. Review the original source publication before training.','count_by_flag':dict(counts),'reactions_flagged':sum(r['flag_count']>0 for r in flags),'total_reactions':len(reactions),'unparseable_trajdata_count':len(invalid_trajdata)}
    (path/'qc_summary.json').write_text(json.dumps(info,indent=2)+'\n',encoding='utf-8')
    files=sorted(p for p in path.iterdir() if p.is_file() and p.name!='SHA256SUMS');(path/'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in files),encoding='utf-8')
    print(json.dumps(info,indent=2))
if __name__=='__main__':run(pathlib.Path(sys.argv[1] if len(sys.argv)>1 else 'data'))
