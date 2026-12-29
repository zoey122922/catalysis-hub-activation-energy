#!/usr/bin/env python3
"""Fetch every numeric activation-energy record, including zero and negative values."""
import argparse, csv, datetime, gzip, hashlib, json, math, os, pathlib, sys, time, urllib.request, urllib.error
from collections import Counter

ENDPOINT = 'https://api-catalysis-hub.slac.stanford.edu/graphql'
SELECT = '''id Equation chemicalComposition surfaceComposition facet sites coverages reactants products reactionEnergy activationEnergy dftCode dftFunctional pubId publication { pubId title authors journal year doi publisher pages number } reactionSystems { name aseId energyCorrection }'''

def read_query(query, key):
    # One request per 7 seconds, sequential, below site's 10/min cap.
    for attempt in range(4):
        req=urllib.request.Request(ENDPOINT,data=json.dumps({'query':query}).encode(),headers={'Content-Type':'application/json','X-API-Key':key})
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                result=json.load(r)
            if result.get('errors'):
                raise RuntimeError(json.dumps(result['errors'],ensure_ascii=False))
            return result['data']
        except urllib.error.HTTPError as exc:
            if exc.code not in (429,500,502,503,504) or attempt == 3: raise
            delay=max(30, int(exc.headers.get('Retry-After','0') or '0')) if str(exc.headers.get('Retry-After','0')).isdigit() else 30
            print(f'HTTP {exc.code}; retrying after {delay}s',flush=True);time.sleep(delay)
        except (TimeoutError,urllib.error.URLError):
            if attempt==3:raise
            time.sleep(30)
    raise RuntimeError('Request failed')

def node_pages(key, op, page_size, directory):
    directory.mkdir(parents=True,exist_ok=True)
    cursor=None; seen=set(); count=None; page_no=0; rows=[]
    while True:
        args=f'first: {page_size}, activationEnergy: 0, op: {json.dumps(op)}, order: "id"'
        if cursor is not None: args += ', after: '+json.dumps(cursor)
        query=f'{{ reactions({args}) {{ totalCount pageInfo {{ hasNextPage endCursor }} edges {{ node {{ {SELECT} }} }} }} }}'
        filename=directory/f'{page_no:05d}.json.gz'
        if filename.exists():
            with gzip.open(filename,'rt',encoding='utf-8') as f: payload=json.load(f)
            if payload['query']!=query: raise RuntimeError(f'Checkpoint query mismatch: {filename}')
            data=payload['data']
        else:
            data=read_query(query,key)['reactions']; temp=filename.with_suffix('.tmp')
            with gzip.open(temp,'wt',encoding='utf-8') as f: json.dump({'query':query,'data':data},f,ensure_ascii=False,allow_nan=False)
            temp.replace(filename)
            time.sleep(7)
        if count is None: count=data['totalCount']
        if data['totalCount']!=count: raise RuntimeError('Source totalCount changed during export; retry from a clean snapshot')
        for edge in data['edges']:
            node=edge['node']; ident=node['id']; val=node['activationEnergy']
            if ident in seen: raise RuntimeError(f'Duplicate reaction ID within {op}: {ident}')
            if not isinstance(val,(int,float)) or isinstance(val,bool) or not math.isfinite(val): raise RuntimeError(f'Non-numeric activationEnergy: {ident}')
            if (op=='>' and val<=0) or (op=='<=' and val>0): raise RuntimeError(f'Unexpected sign: {ident}')
            seen.add(ident); rows.append(node)
        page_no+=1
        print(f'{op} 0: {len(rows)}/{count} rows, page {page_no}',flush=True)
        p=data['pageInfo']
        if not p['hasNextPage']: break
        next_cursor=p['endCursor']
        if not data['edges'] or not next_cursor or next_cursor==cursor:raise RuntimeError('Pagination cursor did not advance')
        cursor=next_cursor
    if len(rows)!=count: raise RuntimeError(f'Count mismatch ({len(rows)} != {count})')
    return rows, count

def write_jsonl(path, items):
    with gzip.open(path,'wt',encoding='utf-8') as f:
        for row in items: f.write(json.dumps(row,ensure_ascii=False,allow_nan=False,separators=(',',':'))+'\n')

def transform(rows, out, counts):
    out.mkdir(parents=True,exist_ok=True)
    if len({r['id'] for r in rows})!=len(rows):raise RuntimeError('Overlapping IDs between sign partitions')
    structures={}; pub_counts=Counter(); missing_structures=[]; links=[]; flat=[]; reactions=[]
    for node in rows:
        row=dict(node); systems=row.pop('systems',[]) or []; rs=row.get('reactionSystems') or []
        pub=row.get('publication') or {}; pub_counts[row.get('pubId') or '(unassigned)']+=1
        ids=[]
        for s in systems:
            uid=s['uniqueId']
            if uid in structures:
                if structures[uid]!=s: raise RuntimeError(f'Conflicting duplicate system: {uid}')
            else: structures[uid]=s
            ids.append(uid)
        row['system_ids']=ids; reactions.append(row)
        for link in rs:
            links.append({'reaction_id':row['id'],**link})
            if link['aseId'] not in ids: missing_structures.append({'reaction_id':row['id'],'ase_id':link['aseId'],'role':link['name']})
        f={k:v for k,v in row.items() if k not in ('publication','reactionSystems')}
        f['doi']=pub.get('doi');f['publication_title']=pub.get('title');f['publication_year']=pub.get('year');f['reactionSystems']=rs
        f['has_atomic_structure']=bool(ids);f['structure_count']=len(ids);flat.append(f)
    write_jsonl(out/'reactions.jsonl.gz',reactions)
    write_jsonl(out/'structures.jsonl.gz',structures.values())
    write_jsonl(out/'reaction_systems.jsonl.gz',links)
    with (out/'reactions.csv').open('w',encoding='utf-8',newline='') as f:
        columns=list(dict.fromkeys(k for item in flat for k in item)); writer=csv.DictWriter(f,fieldnames=columns);writer.writeheader()
        for r in flat:writer.writerow({k:json.dumps(v,ensure_ascii=False,separators=(',',':')) if isinstance(v,(list,dict)) else v for k,v in r.items()})
    with (out/'publication_counts.csv').open('w',encoding='utf-8',newline='') as f:
        w=csv.writer(f);w.writerow(['pub_id','reaction_count']);w.writerows(pub_counts.most_common())
    (out/'missing_structure_links.json').write_text(json.dumps(missing_structures,ensure_ascii=False,indent=2),encoding='utf-8')
    summary={'source':ENDPOINT,'exported_at_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'selection':'activationEnergy > 0 UNION activationEnergy <= 0; null excluded; values not modified','reaction_count':len(rows),'source_counts':counts,'positive':sum(r['activationEnergy']>0 for r in rows),'zero':sum(r['activationEnergy']==0 for r in rows),'negative':sum(r['activationEnergy']<0 for r in rows),'missing_reaction_energy':sum(r['reactionEnergy'] is None for r in rows),'reaction_count_with_structures':sum(bool(r['system_ids']) for r in reactions),'unique_structures':len(structures),'structures_with_trajdata':sum(bool(s.get('Trajdata')) for s in structures.values()),'reaction_system_links':len(links),'missing_structure_links':len(missing_structures),'publication_count':len(pub_counts),'activation_energy_min_eV':min(r['activationEnergy'] for r in rows),'activation_energy_max_eV':max(r['activationEnergy'] for r in rows)}
    (out/'summary.json').write_text(json.dumps(summary,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    files=sorted(p for p in out.iterdir() if p.is_file() and p.name!='SHA256SUMS')
    (out/'SHA256SUMS').write_text(''.join(f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n' for p in files),encoding='utf-8')
    print(json.dumps(summary,indent=2),flush=True)

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--output',type=pathlib.Path,default=pathlib.Path('data'));parser.add_argument('--checkpoint',type=pathlib.Path,default=pathlib.Path('.checkpoints'));parser.add_argument('--page-size',type=int,default=100);parser.add_argument('--key-file',type=pathlib.Path);args=parser.parse_args();
    key=os.environ.get('CATHUB_API_KEY') or (args.key_file.read_text().strip() if args.key_file else '')
    if not key: raise SystemExit('Set CATHUB_API_KEY (never commit it)')
    if not 1<=args.page_size<=200: raise SystemExit('page size must be between 1 and 200')
    positive,p=node_pages(key,'>',args.page_size,args.checkpoint/'positive');negative,n=node_pages(key,'<=',args.page_size,args.checkpoint/'nonpositive');transform(positive+negative,args.output,{'positive':p,'nonpositive':n})
