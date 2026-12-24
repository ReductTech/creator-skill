"""Read a module's single presentation or Live manifest without mutating it."""
import json
import math
from pathlib import Path
from common.course_metadata import RULES


def manifest_path(module, *, required=True):
    module = Path(module)
    present = [module / name for name in ('outlines.json', 'live.json')
               if (module / name).is_file()]
    if len(present) > 1:
        raise ValueError(f'Module must contain only one of outlines.json or live.json: {module}')
    if not present and required:
        raise ValueError(f'Missing outlines.json or live.json: {module}')
    return present[0] if present else None


def read_course(module):
    path = manifest_path(module)
    doc = json.loads(path.read_text(encoding='utf-8-sig'))
    if path.name == 'live.json':
        if not isinstance(doc, dict) or not isinstance(doc.get('scenes'), list) or not doc['scenes']:
            raise ValueError('live.json requires a nonempty scenes array')
        if 'pages' in doc:
            raise ValueError('Live uses scenes; pages is not a valid live.json field')
        for index, scene in enumerate(doc['scenes'], 1):
            ms = scene.get('durationMs') if isinstance(scene, dict) else None
            if type(ms) not in (int, float) or ms <= 0 or ms > 86400000 or not math.isfinite(ms):
                raise ValueError(f'live.json scene {index}: invalid durationMs')
        # Older Live starters only carry the module UUID. Validate it against the
        # directory using the existing metadata contract, without writing defaults.
        doc.setdefault('moduleIdentity', {'id': doc.get('id'), 'version': RULES['identity_version']})
    return doc
