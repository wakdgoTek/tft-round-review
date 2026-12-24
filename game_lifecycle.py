import re
import time
from pathlib import Path


TRANSITION = re.compile(
    rb'^\[([\d.:-]+)\]\[\s*\d+\]TFT: \[(?:Standalone|Client)\] TFTLobbySubsystem_\d+: '
    rb'Entering LobbyState\[ETFTLobbyState::([A-Za-z]+)\]')
LOBBY = {b'Frontend', b'SoloMode', b'Matchmaking', b'EndOfGameInterstitial', b'EndOfGameSummary'}


class MatchLifecycle:
    """Read only TFT's lobby transitions. A missing log leaves window capture available."""

    def __init__(self, path):
        self.path = Path(path)
        self.session = self.file_id = None
        self.state = self.start = self.result = None
        self.offset = 0
        self.partial = b''
        self.next_check = 0.0

    def poll(self, session, now=None):
        now = time.monotonic() if now is None else now
        if session != self.session:
            self.__init__(self.path)
            self.session = session
        if now < self.next_check:
            return self.state, self.start
        self.next_check = now + 1.5
        try:
            stat = self.path.stat()
            # A previous client's log can remain on disk while the new one opens.
            birth = (session or '').partition(':')[2]
            if birth.isdigit() and stat.st_mtime + 2 < int(birth) / 10_000_000 - 11644473600:
                return None, None
            identity = stat.st_dev, stat.st_ino
            if self.file_id != identity or stat.st_size < self.offset:
                self.file_id = identity
                self.offset = max(0, stat.st_size - 8 * 1024 * 1024)
                self.partial = b''
                self.state = self.start = self.result = None
            if stat.st_size != self.offset:
                with self.path.open('rb') as stream:
                    stream.seek(self.offset)
                    while block := stream.read(128 * 1024):
                        lines = (self.partial + block).split(b'\n')
                        self.partial = lines.pop()[-8192:]
                        for line in lines:
                            if b'Entering LobbyState[' not in line:
                                continue
                            transition = TRANSITION.match(line)
                            if transition:
                                stamp, phase = transition.groups()
                                if phase == b'InGame':
                                    if self.state != 'game':
                                        self.start = stamp.decode('ascii')
                                        self.result = None
                                    self.state = 'game'
                                elif phase in LOBBY:
                                    if self.state == 'game' and phase in (b'EndOfGameInterstitial', b'EndOfGameSummary'):
                                        self.result = stamp.decode('ascii')
                                    self.state = 'lobby'
                        self.offset = stream.tell()
        except OSError:
            self.state = self.start = self.result = self.file_id = None
        return self.state, self.start
