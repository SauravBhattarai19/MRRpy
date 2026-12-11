"""
Connect the course to the MRRpy package.

1. Writes src/data/mrrpy/settings.json: every setting's label, unit, help text,
   default, choices and "matters when" sentence, read from MRRpy's own catalogue
   (MRRpy/config_schema.py), with a link to its row in the user manual.  The
   <InMRRpy> cards in the chapters show these, so the course never copies a
   default or a help text by hand.
2. Checks the course against the package, and exits non-zero on any problem:
   - every setting named in an <InMRRpy settings={[...]}> card exists;
   - every file named in code={[...]} exists in this repository;
   - every ```yaml block in src/content loads into MRRpy's Config and passes
     Config.validate() (apart from the DEM file, which a reader supplies);
   - every `SETTING_NAME` written as inline code in the chapters is a real
     Config setting (so a renamed setting cannot go stale in the prose).

Run from anywhere with the MRRpy environment:
    python study/scripts/export_mrrpy.py
Re-run it after any change to MRRpy's settings, then rebuild the site.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
STUDY = os.path.dirname(HERE)
REPO = os.path.dirname(STUDY)
sys.path.insert(0, REPO)

import yaml                                   # noqa: E402
import MRRpy                                  # noqa: E402
from MRRpy import Config                      # noqa: E402
from MRRpy import config_schema as S          # noqa: E402
from tools.mkdocs_hooks import scan           # noqa: E402

DOCS = "https://mrrpy.readthedocs.io/en/latest/"
CONTENT = os.path.join(STUDY, "src", "content")
OUT = os.path.join(STUDY, "src", "data", "mrrpy", "settings.json")


def _jsonable(v):
    if isinstance(v, tuple):
        return [_jsonable(x) for x in v]
    if isinstance(v, list):
        return [_jsonable(x) for x in v]
    if isinstance(v, dict):
        return {str(k): _jsonable(x) for k, x in v.items()}
    return v


def _docs_url(page, name):
    path = page[:-3]                                    # manual/routing.md → manual/routing
    path = path[:-len("index")] if path.endswith("index") else path + "/"
    return f"{DOCS}{path}#{name}"


def export():
    where = scan(os.path.join(REPO, "docsite"))
    out = {}
    for p in S.PARAMS:
        try:
            choices = [list(c) for c in S.choices_for(p)]
        except ValueError:
            choices = None
        cond = S.condition_text(p)
        out[p.name] = dict(
            label=p.label, unit=p.unit, help=p.help, kind=p.kind, level=p.level,
            default=_jsonable(p.default), when=None if cond == "always" else cond,
            choices=choices, docs=_docs_url(where[p.name], p.name) if p.name in where else None,
        )
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(dict(version=MRRpy.__version__, settings=out), f, ensure_ascii=False, indent=0)
    print(f"wrote {os.path.relpath(OUT, REPO)}: {len(out)} settings from MRRpy {MRRpy.__version__}")


CARD = re.compile(r"<InMRRpy\b(.*?)>", re.S)
NAMES = re.compile(r"settings=\{\[(.*?)\]\}", re.S)
CODE = re.compile(r"code=\{\[(.*?)\]\}", re.S)
YAML = re.compile(r"^```yaml\n(.*?)^```", re.S | re.M)
DEM_ONLY = ("DEM_PATH not found", "DEM_PATH is empty")
INLINE = re.compile(r"`([A-Z][A-Z0-9]*(?:_[A-Za-z0-9]+)+)`")
FENCE = re.compile(r"^```.*?^```", re.S | re.M)


def check():
    bad = 0
    for fn in sorted(os.listdir(CONTENT)):
        if not fn.endswith(".mdx"):
            continue
        text = open(os.path.join(CONTENT, fn), encoding="utf-8").read()
        for card in CARD.finditer(text):
            attrs = card.group(1)
            for m in NAMES.finditer(attrs):
                for name in re.findall(r"'([A-Za-z_]+)'", m.group(1)):
                    if name not in S.PARAM_BY_NAME:
                        print(f"FAIL {fn}: MRRpy has no setting {name}"); bad += 1
            for m in CODE.finditer(attrs):
                for path in re.findall(r"'([^']+)'", m.group(1)):
                    if not os.path.exists(os.path.join(REPO, path.split("#")[0])):
                        print(f"FAIL {fn}: no file {path} in the repository"); bad += 1
        for name in sorted(set(INLINE.findall(FENCE.sub("", text)))):
            if not hasattr(Config, name):
                print(f"FAIL {fn}: `{name}` is not an MRRpy setting"); bad += 1
        for k, m in enumerate(YAML.finditer(text), 1):
            label = f"{fn} yaml block {k}"
            try:
                cfg = Config.from_dict(yaml.safe_load(m.group(1)) or {})
            except Exception as e:                          # unknown name or bad value
                print(f"FAIL {label}: {e}"); bad += 1
                continue
            try:
                cfg.validate()
            except Exception as e:
                lines = [ln.strip(" •") for ln in str(e).splitlines()[1:] if ln.strip()]
                other = [ln for ln in lines if not ln.startswith(DEM_ONLY)]
                if other:
                    print(f"FAIL {label}: " + "; ".join(other)); bad += 1
                    continue
            print(f"PASS {label}")
    return bad


if __name__ == "__main__":
    export()
    n = check()
    print("all checks passed" if n == 0 else f"{n} problem(s)")
    sys.exit(1 if n else 0)
