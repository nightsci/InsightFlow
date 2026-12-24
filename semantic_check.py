"""可选 CPU 实验，编码器和矩阵不进入发布包。"""
import json
from pathlib import Path
import sys

import clustering as cl
import core


def encode(rows,root):
    sys.path.insert(0,str(root/"libs"))
    sys.path.insert(0,str(root/"compat"))
    import numpy as np
    from tokenizers import Tokenizer
    import onnxruntime as ort
    tokenizer=Tokenizer.from_file(str(root/"tokenizer.json"))
    tokenizer.enable_truncation(max_length=128)
    tokenizer.enable_padding(pad_id=1,pad_token="<pad>")
    cfg=ort.SessionOptions()
    cfg.intra_op_num_threads=3
    session=ort.InferenceSession(str(root/"model_quantized.onnx"),sess_options=cfg,providers=["CPUExecutionProvider"])
    inputs={x.name for x in session.get_inputs()}
    vectors=[]
    items=list(rows.values())
    for start in range(0,len(items),8):
        batch=tokenizer.encode_batch([r["title"]+" "+cl.clean(r["body"])[:500] for r in items[start:start+8]])
        ids=np.array([r.ids for r in batch],dtype=np.int64)
        mask=np.array([r.attention_mask for r in batch],dtype=np.int64)
        data={"input_ids":ids,"attention_mask":mask,"token_type_ids":np.zeros_like(ids)}
        output=session.run(None,{k:v for k,v in data.items() if k in inputs})[0]
        vectors.extend((output*mask[:,:,None]).sum(axis=1)/mask.sum(axis=1,keepdims=True))
    m=np.stack(vectors)
    m/=np.maximum(np.linalg.norm(m,axis=1,keepdims=True),1e-10)
    sim=m@m.T
    return {(i,j):round(float(sim[a,b]),6) for a,i in enumerate(rows) for b,j in enumerate(rows)
            if a<b and rows[i]["product"]==rows[j]["product"]}


def main():
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(core.DATABASE.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        rows=cl.corpus(db)
    tf=cl.similarities(rows)
    semantic=encode(rows,core.ROOT/"local"/"semantic")
    hybrid={k:round(.5*v+.5*tf.get(k,0),6) for k,v in semantic.items()}
    out={}
    for name,scores,t in [("tfidf",tf,.30),("semantic",semantic,.78),("hybrid",hybrid,.54)]:
        groups=cl.group(rows,scores,t)
        out[name]=dict(threshold=t,n=len(groups),groups=[g for g in groups if len(g)>1],
                       top=[(i,j,s,tf.get((i,j),0),semantic[i,j]) for (i,j),s in
                            sorted(scores.items(),key=lambda kv:-kv[1])[:20]])
        print(name,len(groups),out[name]["groups"][:12])
    (core.ROOT/"local"/"final"/"semantic.json").write_text(json.dumps(out),encoding="utf8")


if __name__=="__main__":
    main()
