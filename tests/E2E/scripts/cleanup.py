"""Recover a preserved exact-ID fixture manifest after an interrupted run."""

import argparse
import json
from pathlib import Path

from fixtures import Fixtures


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--state-dir", required=True, type=Path)
parser.add_argument("--manifest-dir", required=True, type=Path)
args = parser.parse_args()
fixture = Fixtures(args.state_dir, args.manifest_dir, recover=True)
fixture.cleanup()
print(json.dumps({"cleanup": "passed", "owned_record_count": len(fixture.records)}))
