"""Which PostgreSQL schemas the pipeline scripts may target (plan1.1 S7.1).

The dataset lives in trialmatch_project. For the behavior-at-scale benchmark, smaller copies are loaded into
temporary schemas named trialmatch_scale_<something> and dropped afterwards. Any other name is refused, so a typo can
never load into (or reset) the app's workflow schema trialmatch_app, public, or anything else.
"""
import re

DEFAULT = 'trialmatch_project'
_SCALE = re.compile(r'^trialmatch_scale_[a-z0-9_]{1,40}$')


def check_schema(name):
    """Return the name if allowed, else raise SystemExit with an explanation."""
    if name == DEFAULT or _SCALE.match(name or ''):
        return name
    raise SystemExit(f"--schema must be '{DEFAULT}' or match trialmatch_scale_<a-z0-9_>, got {name!r}")


def schema_sql(text, schema):
    """The schema/index DDL is written for trialmatch_project; point it at another allowed schema."""
    check_schema(schema)
    return text if schema == DEFAULT else text.replace(DEFAULT, schema)
