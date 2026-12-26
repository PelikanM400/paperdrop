"""Runner-only fixture: register a real production-shaped task, already paused.

The installed EXE is the only code that removes it. The fixture never runs a
wallpaper action and is not included in the installer payload.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
from paperdrop.platforms.windows_scheduler import Scheduler, Task, current_sid, require_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('create', 'inspect'))
    parser.add_argument('app', type=Path)
    args = parser.parse_args()
    exe = require_path(args.app.resolve(strict=True))
    if exe.name.lower() != 'paperdrop.exe' or not exe.is_file():
        parser.error('expected the full installed PaperDrop.exe path')
    sid = current_sid()
    # Match production_scheduler's identity for this SID and installed EXE.
    location = hashlib.sha256(str(exe).lower().encode('utf-8')).hexdigest()[:24]
    task = Task('PaperDrop-Daily-' + sid + '-' + location, sid, exe)
    scheduler = Scheduler(task)
    if args.mode == 'create':
        if scheduler.read() is not None:
            raise RuntimeError('Refusing to replace an existing task in the test account.')
        start = (dt.datetime.now().replace(hour=14, minute=27, second=0, microsecond=0)
                 + dt.timedelta(days=7)).isoformat(timespec='seconds')
        scheduler._call('create', xml=task.definition(start, False))
    snapshot = scheduler.read()
    daily_time = task.validate(snapshot, enabled=False)
    print(json.dumps({
        'dailyTime': daily_time,
        'enabled': snapshot['enabled'],
        'lastRun': snapshot['last_run'],
        'taskXmlSha256': hashlib.sha256(snapshot['xml'].encode('utf-8')).hexdigest(),
    }, sort_keys=True))


if __name__ == '__main__':
    main()
