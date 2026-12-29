#!/usr/bin/env python3
"""Resolve all reaction-system links via authenticated GraphQL, in bounded batches."""
import argparse, gzip, json, os, pathlib, time
from fetch import read_query, transform

def read_reaction_pages(checkpoint):
    rows=[]; counts={}
    for partition,op in [('positive','>'),('nonpositive','<=')]:
        files=sorted((checkpoint/partition).glob('*.json.gz'))
        if not files: raise RuntimeError(f'No checkpoint pages for {partition}')
        p_rows=[]; expected=None
        for p in files:
            with gzip.open(p,'rt',encoding='utf-8') as fh: data=json.load(fh)['data']
            if expected is None: expected=data['totalCount']
            if data['totalCount']!=expected: raise RuntimeError('Source count changed')
            p_rows.extend(e['node'] for e in data['edges'])
        if data['pageInfo']['hasNextPage'] or len(p_rows)!=expected or len({r['id'] for r in p_rows})!=expected:raise RuntimeError('Checkpoint incomplete or duplicated')
        counts[partition]=expected;rows.extend(p_rows)
    if len(rows)!=len({r['id'] for r in rows}):raise RuntimeError('Duplicate rows across partitions')
    return rows,counts

def get_structures(rows, key, directory, batch_size=100):
    ids=sorted({s['aseId'] for r in rows for s in r.get('reactionSystems') or [] if s.get('aseId')})
    print('Unique linked structure IDs:',len(ids),flush=True)
    directory.mkdir(parents=True,exist_ok=True);all_structs={};missing=[]
    for start in range(0,len(ids),batch_size):
        batch=ids[start:start+batch_size]
        query='{ '+ ' '.join(f's{i}: systems(first: 1, uniqueId: {json.dumps(uid)}) {{ totalCount edges {{ node {{ uniqueId Trajdata energy calculator calculatorParameters }} }} }}' for i,uid in enumerate(batch))+' }'
        file=directory/f'{start:05d}.json.gz'
        if file.exists():
            with gzip.open(file,'rt',encoding='utf-8') as f: payload=json.load(f)
            if payload['ids']!=batch: raise RuntimeError('Checkpoint mismatch for structure batch')
            data=payload['data']
        else:
            data=read_query(query,key)
            if len(data)!=len(batch):raise RuntimeError(f'Incomplete alias response: {len(data)}/{len(batch)}')
            temp=file.with_suffix('.tmp')
            with gzip.open(temp,'wt',encoding='utf-8') as f:json.dump({'ids':batch,'data':data},f,ensure_ascii=False,allow_nan=False)
            temp.replace(file);time.sleep(7)
        for i,uid in enumerate(batch):
            result=data[f's{i}']; edges=result['edges']
            if not edges:
                missing.append(uid);continue
            if len(edges)!=1 or result['totalCount']!=1:raise RuntimeError(f'Unexpected result count for {uid}')
            struct=edges[0]['node']
            if struct['uniqueId']!=uid:raise RuntimeError(f'Mismatched ASE id {uid}')
            all_structs[uid]=struct
        print(f'Structures checked {min(start+batch_size,len(ids))}/{len(ids)}; fetched {len(all_structs)}; missing {len(missing)}',flush=True)
    return all_structs,missing

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--checkpoint',type=pathlib.Path,default=pathlib.Path('.checkpoints'));p.add_argument('--structure-checkpoint',type=pathlib.Path,default=pathlib.Path('.structure-checkpoints'));p.add_argument('--output',type=pathlib.Path,default=pathlib.Path('data'));p.add_argument('--key-file',type=pathlib.Path);p.add_argument('--batch-size',type=int,default=100);args=p.parse_args()
    if not 1<=args.batch_size<=200:raise SystemExit('Batch size must be 1..200')
    key=os.environ.get('CATHUB_API_KEY') or (args.key_file.read_text().strip() if args.key_file else '')
    if not key:raise SystemExit('Set CATHUB_API_KEY')
    rows,counts=read_reaction_pages(args.checkpoint);structs,missing=get_structures(rows,key,args.structure_checkpoint,args.batch_size)
    for r in rows:
        ids=list(dict.fromkeys(s['aseId'] for s in r.get('reactionSystems') or [] if s.get('aseId')))
        r['systems']=[structs[uid] for uid in ids if uid in structs]
    transform(rows,args.output,counts)
