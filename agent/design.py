"""Submit one native design request to an existing, owned editor session."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from native_editor import submit_request
from design_plan import validate


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ipc-dir', type=Path, required=True)
    parser.add_argument('--spec', type=Path, required=True,
                        help='JSON job (new, read, connect-local, apply, save-as, save or close). See examples.')
    parser.add_argument('--timeout', type=int, default=180, help='Native operation deadline, 5 to 300 seconds')
    args = parser.parse_args(argv)
    try:
        if not 5 <= args.timeout <= 300:
            raise ValueError('Timeout out of range')
        if args.spec.stat().st_size > 1048576:
            raise ValueError('Specification exceeds one MiB')
        job = json.loads(args.spec.read_text(encoding='utf-8-sig'))
        validate(job)
        payload = dict(action='design', design=job, timeout=args.timeout)
        print(json.dumps(submit_request(args.ipc_dir.resolve(), payload), ensure_ascii=False))
    except (ValueError, OSError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
