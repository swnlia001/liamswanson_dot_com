# Heart model

These scripts generate the heart on the landing page. They are only needed
to change its shape; the site itself uses the files they produce.

    python3 -m venv /tmp/heart
    /tmp/heart/bin/pip install -r tools/heart/requirements.txt
    /tmp/heart/bin/python tools/heart/model.py   # writes models/heart.json
    /tmp/heart/bin/python tools/heart/still.py   # writes images/heart.svg

Run `still.py` after every change to the model, so the still picture matches.

- Shape, triangle size and arteries: the settings at the top of `model.py`
- Rotation speed and line weights: `js/heart.js`
- Colours: `--page`, `--text` and `--ink` in `css/styles.css`, and the
  styles in `still.py`

The heart is an illustration, not a medical reference.
