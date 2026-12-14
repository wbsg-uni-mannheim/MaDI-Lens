"""Fetch title embeddings once and cache them (rebuild.sh uses the cache only)."""
import json, os, numpy as np
from openai import OpenAI
from load import SOURCES, load
from normalize import clean
CACHE = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'cache')
def text_of(r):
    return ' '.join(x for x in [clean(r['brand']), clean(r['title'])] if x)[:2000]
if __name__ == '__main__':
    c = OpenAI()
    keys, texts = [], []
    for s in SOURCES:
        for r in load(s):
            keys.append(f"{s}|{r['id']}"); texts.append(text_of(r))
    for model in ['text-embedding-3-large']:
        vecs = []
        for i in range(0, len(texts), 256):
            resp = c.embeddings.create(model=model, input=texts[i:i+256])
            vecs += [d.embedding for d in resp.data]
        np.save(os.path.join(CACHE, f'emb_{model}.npy'), np.array(vecs, dtype=np.float32))
    json.dump(keys, open(os.path.join(CACHE, 'emb_keys.json'), 'w'))
