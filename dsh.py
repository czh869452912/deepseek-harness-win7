#!/usr/bin/env python
"""
Root entrypoint launcher for DeepSeek Harness Win7.
Forwards to apps.cli.main.
"""
import sys

if __name__ == '__main__' and sys.platform == 'win32' and sys.getwindowsversion()[:2] == (6, 1):
    try:
        import _socket
    except ImportError as error:
        print('DeepSeek Harness could not load its Python socket extension on Windows 7.', file=sys.stderr)
        print('Check that Windows 7 SP1 has DLL loader update KB3063858 or an equivalent update. '
              'Use dsh-win7-offline-upgrade.zip or AIO for your Windows architecture, '
              'restart Windows, then retry.', file=sys.stderr)
        print(str(error), file=sys.stderr)
        sys.exit(1)

from apps.cli.main import main

if __name__ == "__main__":
    main()
