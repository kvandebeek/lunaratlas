"""Exercise the actual console application on every release target, without reference map downloads."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from PIL import Image
import numpy as np


def main():
    cli, version, *options = sys.argv[1:]
    assert subprocess.check_output([cli, '--version'], text=True).strip() == 'LunarAtlas ' + version
    caps = json.loads(subprocess.check_output([cli, 'receive']))
    assert caps['version'] == version and caps['protocol'] == 1 and caps['knowledge'], caps
    if '--running' not in options:
        return
    with tempfile.TemporaryDirectory() as folder:
        photo = Path(folder) / 'Queue test.tif'
        ramp = np.minimum(65535, np.arange(512)*200).astype('uint16')
        Image.fromarray(np.tile(ramp, (512, 1))).save(photo)
        record = dict(schema='lunarmosaic.handoff/1', file=photo.name, width=512, height=512,
                      sha256=hashlib.sha256(photo.read_bytes()).hexdigest())
        Path(str(photo) + '.handoff.json').write_text(json.dumps(record), encoding='utf-8')
        for _ in range(2):
            run = subprocess.run([cli, 'receive', str(photo), '--request', 'smoke'],
                                 capture_output=True, timeout=60)
            reply = json.loads(run.stdout)
            # Clipped pixels must reach the quality gate. A launch or a protocol error is not delivery.
            assert run.returncode == 1 and reply['status'] == 'refused', reply
            assert reply['request'] == 'smoke' and reply['version'] == version, reply


if __name__ == '__main__':
    main()
