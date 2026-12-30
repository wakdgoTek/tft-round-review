import re
import time
from datetime import datetime, timezone
from pathlib import Path


TRANSITION = re.compile(
    rb'^\[([\d.:-]+)\]\[\s*\d+\]TFT: \[(?:Standalone|Client)\] TFTLobbySubsystem_\d+: '
    rb'Entering LobbyState\[ETFTLobbyState::([A-Za-z]+)\]')
# The first Home screen may remain open indefinitely before TFT creates
# a lobby subsystem. Only accept the mode's own completed state transitions.
FRONTEND = re.compile(
    rb'^\[([\d.:-]+)\]\[\s*\d+\]TFT: \[Standalone\] BP_Mode_Frontend\d*_C_\d+: '
    rb'Exiting state \[ETFTFrontendState::\w+\], Entering state \[ETFTFrontendState::(Home|Lobby|Journal)\]')
LOBBY = {b'Frontend', b'SoloMode', b'SocialMode', b'Matchmaking', b'EndOfGameInterstitial', b'EndOfGameSummary'}


def capture_delay_seconds(match):
    """Elapsed time before a late recording, based on this process's InGame event.

    Never use an archived estimate or an OCR stage to extend a local result
    window. Normal loading time is too noisy to label as missed gameplay.
    """
    session = match.get('captureSession')
    if not isinstance(session, str) or match.get('archived'):
        return 0
    parts = re.fullmatch(r'[1-9][0-9]{0,9}:([1-9][0-9]{17})/([0-9]{4}\.[0-9]{2}\.[0-9]{2}-'
                         r'[0-9]{2}\.[0-9]{2}\.[0-9]{2}:[0-9]{3})', session)
    if not parts:
        return 0
    try:
        start = datetime.strptime(parts[2], '%Y.%m.%d-%H.%M.%S:%f').replace(tzinfo=timezone.utc)
        capture = datetime.fromisoformat(match['started'])
        end = datetime.fromisoformat(match['ended'])
        created = int(parts[1]) / 10_000_000 - 11644473600
        if (not capture.tzinfo or not end.tzinfo or not 0 < created <= start.timestamp() + 2
                or not start < capture < end or (end-start).total_seconds() > 10800):
            return 0
        delay = (capture-start).total_seconds()
        return round(delay) if delay >= 90 else 0
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        return 0


class MatchLifecycle:
    """Read only TFT's lobby transitions. A missing log leaves window capture available."""

    def __init__(self, path):
        self.path = Path(path)
        self.session = self.file_id = None
        self.lobby_phase = self.state = self.start = self.result = None
        self.offset = 0
        self.partial = b''
        self.next_check = 0.0

    def poll(self, session, now=None, *, force=False):
        now = time.monotonic() if now is None else now
        if session != self.session:
            self.__init__(self.path)
            self.session = session
        if not force and now < self.next_check:
            return self.state, self.start
        self.next_check = now + 1.5
        try:
            stat = self.path.stat()
            # A previous client's log can remain on disk while the new one opens.
            birth = (session or '').partition(':')[2]
            if birth.isdigit() and stat.st_mtime + 2 < int(birth) / 10_000_000 - 11644473600:
                self.lobby_phase = self.state = self.start = self.result = self.file_id = None
                return None, None
            identity = stat.st_dev, stat.st_ino
            if self.file_id != identity or stat.st_size < self.offset:
                self.file_id = identity
                self.offset = max(0, stat.st_size - 8 * 1024 * 1024)
                self.partial = b''
                self.lobby_phase = self.state = self.start = self.result = None
            if stat.st_size != self.offset:
                with self.path.open('rb') as stream:
                    stream.seek(self.offset)
                    while block := stream.read(128 * 1024):
                        lines = (self.partial + block).split(b'\n')
                        self.partial = lines.pop()[-8192:]
                        for line in lines:
                            if b'Entering LobbyState[' not in line:
                                # Frontend can return a few seconds BEFORE the actual
                                # end result. Never use it to end an observed match.
                                if self.state != 'game' and b'Entering state [ETFTFrontendState::' in line:
                                    screen = FRONTEND.match(line)
                                    if screen and self.lobby_phase != b'Matchmaking':
                                        self.state = 'lobby'
                                        self.lobby_phase = screen[2]
                                continue
                            transition = TRANSITION.match(line)
                            if transition:
                                stamp, phase = transition.groups()
                                if phase == b'InGame':
                                    if self.state != 'game':
                                        self.start = stamp.decode('ascii')
                                        self.result = None
                                    self.state = 'game'
                                    self.lobby_phase = None
                                elif phase in LOBBY:
                                    if self.state == 'game' and phase in (b'EndOfGameInterstitial', b'EndOfGameSummary'):
                                        self.result = stamp.decode('ascii')
                                    self.state = 'lobby'
                                    self.lobby_phase = phase
                                elif self.state == 'lobby':
                                    # A new, unrecognised transition invalidates old
                                    # evidence that the client is safe to restart.
                                    self.lobby_phase = self.state = None
                        self.offset = stream.tell()
        except OSError:
            self.lobby_phase = self.state = self.start = self.result = self.file_id = None
        return self.state, self.start
