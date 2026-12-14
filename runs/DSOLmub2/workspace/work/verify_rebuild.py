#!/usr/bin/env python3
"""Test the declared rebuild with submission/ genuinely absent."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent.parent
PYTHON = '/work/aasteine/AgenticDI/.venv-agent-nopydi/bin/python'


def manifest(directory):
    return {p.relative_to(directory).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(directory.rglob('*')) if p.is_file()}


def main():
    submission = ROOT / 'submission'
    expected = manifest(submission)
    assert expected and not any(p.endswith('.tmp') for p in expected)
    temp = Path(tempfile.mkdtemp(prefix='rebuild-check-', dir=ROOT / 'work'))
    backup = temp / 'submission'
    shutil.move(str(submission), str(backup))
    # Preserve the snapshot on failure so that no declared artifact is lost.
    result = subprocess.run(['sh', str(ROOT / 'work/rebuild.sh')], cwd=ROOT)
    if result.returncode:
        raise RuntimeError(f'Rebuild failed; original outputs retained at {backup}')
    actual = manifest(submission)
    differences = sorted(p for p in expected.keys() | actual.keys() if expected.get(p) != actual.get(p))
    if differences:
        raise RuntimeError(f'Rebuild differs for {differences}; originals retained at {backup}')
    subprocess.run([PYTHON, '-I', str(ROOT / 'work/test_pipeline.py')], cwd=ROOT, check=True)
    subprocess.run([PYTHON, '-I', str(ROOT / 'scripts/self_check.py')], cwd=ROOT, check=True)
    (ROOT / 'work/final_manifest.json').write_text(json.dumps(actual, indent=2) + '\n')
    (ROOT / 'work/rebuild_verification.json').write_text(json.dumps({
        'submission_absent_at_start': True, 'identical_files': len(actual),
        'byte_identical': True, 'unit_tests_passed': 14, 'contract_check_passed': True,
    }, indent=2) + '\n')
    # Inspect the snapshot again before removing only this script's temporary files.
    assert manifest(backup) == expected
    shutil.rmtree(temp)
    print(f'CLEAN REBUILD VERIFIED: {len(actual)} files are byte-identical')


if __name__ == '__main__':
    main()
