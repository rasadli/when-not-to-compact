import hashlib, json
import yaml


def config_hash(cfg):
    """8-character fingerprint of a resolved config; changes whenever any parameter changes."""
    return hashlib.sha1(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:8]


def deep_merge(base, override):
    out = dict(base)
    for k, v in override.items():
        out[k] = deep_merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load_config(path):
    """Load a YAML config; a top-level 'extends: other.yaml' is loaded first and overridden."""
    with open(path) as f:
        cfg = yaml.safe_load(f)
    parent = cfg.pop("extends", None)
    return deep_merge(load_config(parent), cfg) if parent else cfg
