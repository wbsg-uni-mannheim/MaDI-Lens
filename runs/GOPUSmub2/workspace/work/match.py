"""Stage 4: score every candidate with the saved matcher -> submission/matching/scored_pairs.csv"""
import os, pickle, sys
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from block import W, SUB


def main():
    M = pickle.load(open(os.path.join(W, 'model.pkl'), 'rb'))
    F = pd.read_pickle(os.path.join(W, 'feats.pkl'))
    F['score'] = M['model'].predict_proba(F[M['feats']])[:, 1].round(6)
    F['decision'] = (F.score >= M['thr']).astype(int)
    print('threshold', M['thr'], F.groupby('pair').decision.sum().to_dict())
    F[['id1', 'id2', 'pair', 'score', 'decision']].to_pickle(os.path.join(W, 'scored.pkl'))
    os.makedirs(os.path.join(SUB, 'matching'), exist_ok=True)
    p = os.path.join(SUB, 'matching', 'scored_pairs.csv')
    F[['id1', 'id2', 'score', 'decision']].to_csv(p + '.tmp', index=False)
    os.replace(p + '.tmp', p)


if __name__ == '__main__':
    main()
