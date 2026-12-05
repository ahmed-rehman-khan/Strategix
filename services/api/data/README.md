# Data

`connect-4.data.gz` is the Connect-4 dataset from the UCI Machine Learning Repository, donated by John Tromp
(https://archive.ics.uci.edu/dataset/26/connect+4), licensed CC BY 4.0. It holds 67,557 eight-disc positions,
each labelled with the perfect-play outcome for the first player (win, draw or loss).

Used by `app/training/connect4_ml.py` (model comparison) and `app/training/connect4_eval_train.py` (learned evaluation).
Self-play data for the evaluation is generated with `python -m app.training.connect4_eval_train gen 1000 SEED` and is not stored in the repository.
