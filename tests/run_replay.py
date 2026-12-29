import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from tests import replay; replay.install()
from engine import update as U
real = U.pd.Timestamp.now
class P:
    def __getattr__(s, k): return getattr(replay.pd, k)
class T(replay.pd.Timestamp):
    @classmethod
    def now(c, tz=None): return replay.NOW
p = P(); p.Timestamp = T; U.pd = p; U.main()
