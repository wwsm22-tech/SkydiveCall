"""Only consume local task metadata. No transcript, command or chat history queries."""
from dataclasses import dataclass
from pathlib import Path
import sqlite3
import time

ROOT = Path.home() / ".codex/skydive/tasks"


def database():
    files = list(ROOT.glob("*/*/primary.sqlite3"))
    if len(files) != 1:
        raise RuntimeError("스카이다이브 기록 파일이 없거나 여러 계정이 있습니다. 자동 종료를 보류합니다.")
    return files[0]


@dataclass(frozen=True)
class Snapshot:
    newest: int
    task: int
    status: str
    reason: str
    changed: float
    blocked: bool
    spoken_end: bool = False

    @property
    def key(self):
        return self.task, self.changed

    @property
    def success(self):
        return (self.status == "done" and self.reason == "success"
                and not self.blocked and self.task > 0)


    @property
    def finished(self):
        if self.task!=self.newest:
            return False
        return self.success or (self.spoken_end and self.status=='done' and not self.reason
                    and self.task==self.newest and self.task>0 and not self.blocked)


class Store:
    def __init__(self, path=None):
        self.path = path or database()
        self.conn = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro",
                                    uri=True, timeout=.025, isolation_level=None)
        self.conn.execute("PRAGMA query_only=ON")
        self.conn.execute("PRAGMA trusted_schema=OFF")
        self.last_version = None
        self.observed_active = None
        self.since = 0.

    def owned_by(self, born):
        """Unfinished rows last changed before this process began are leftovers, not live work."""
        self.since = born-2
        self.last_version = None

    def read(self, force=False):
        # One statement gives a consistent snapshot even when the writer is active.
        version = self.conn.execute("PRAGMA data_version").fetchone()[0]
        if not force and version == self.last_version:
            return self.last
        row = self.conn.execute("""
            WITH r AS (
                SELECT id, json_extract(cast(record as text),'$.state') st,
                  json_extract(cast(record as text),'$.reason') why,
                  json_extract(cast(record as text),'$.changed') changed,
                  json_extract(cast(record as text),'$.hidden') hidden,
                  json_extract(cast(record as text),'$.source') source,
                  json_extract(cast(record as text),'$.activated') activated,
                  json_extract(cast(record as text),'$.deactivated') deactivated
                FROM tasks
            ), t AS (
                SELECT *, (typeof(changed) IN ('integer','real') AND changed>0 AND changed < ?) old FROM r
            )
            SELECT coalesce((select max(id) from t),0), v.id, v.st, v.why, v.changed,
              EXISTS(SELECT 1 FROM pending)
              OR EXISTS(SELECT 1 FROM t WHERE (st IS NOT 'done' OR hidden IS NULL) AND NOT old),
              n.id,n.st,n.why,n.changed,n.hidden,n.source,n.activated,n.deactivated,
              (SELECT CASE WHEN count(*)=1 THEN max(id) END FROM t WHERE st='active' AND NOT old),
              EXISTS(SELECT 1 FROM t a WHERE a.id=? AND a.id<n.id
                  AND a.st='done' AND a.hidden=1 AND a.source='spoken_summary'
                  AND a.why IS NULL AND a.activated>0 AND a.activated<=a.deactivated
                  AND a.deactivated=n.deactivated AND n.activated>=a.activated AND n.activated<=n.deactivated
                  AND NOT EXISTS(SELECT 1 FROM t b WHERE b.id>a.id AND b.id<n.id
                    AND (b.hidden IS NOT 1 OR b.why IS NOT NULL OR b.source IS NOT 'spoken_summary'
                         OR b.deactivated IS NOT n.deactivated)))
            FROM (SELECT 1) LEFT JOIN
              (SELECT * FROM t WHERE hidden=0 ORDER BY id DESC LIMIT 1) v ON 1
            LEFT JOIN (SELECT * FROM t ORDER BY id DESC LIMIT 1) n ON 1
        """,(self.since,self.observed_active)).fetchone()
        self.last = Snapshot(row[0], row[1] or 0, row[2] or "", row[3] or "",
                             row[4] or 0., bool(row[5]))
        ident,state,reason,changed,hidden,source,started,ended,active_id,same_end=row[6:]
        if active_id is not None:
            self.observed_active=active_id
        if (ident and (ident==self.observed_active or same_end) and state=='done' and reason is None
                and hidden==1 and source=='spoken_summary'
                and all(isinstance(t,(int,float)) for t in (started,ended,changed))
                and 0 < started <= ended <= changed+.01):
            self.last=Snapshot(ident,ident,state,"",changed,bool(row[5]),spoken_end=True)
        self.last_version = version
        return self.last

    def close(self):
        self.conn.close()


class Guard:
    """Use a fresh success or an observed spoken task ending. A follow-up retires that success."""
    def __init__(self, initial, start=None, delay=1.0):
        self.delay=delay
        self.baseline = initial.newest
        self.start = time.time() if start is None else start
        self.retired = None
        self.key = None
        self.watermark = None
        self.since = None
        self.last_tick = None
        self.wait_for_task = False

    def reset_timer(self):
        self.since = self.key = None
        self.watermark = None

    def observe(self, snap, now, *, mine=False, candidate=False):
        if self.last_tick is not None and now - self.last_tick > .45:
            self.reset_timer()
        self.last_tick = now
        if (snap is None or not snap.finished or snap.task <= self.baseline
                or snap.changed < self.start - 2 or snap.key == self.retired):
            self.reset_timer()
            return False
        if mine:
            self.baseline = max(self.baseline,snap.newest)
            self.retired = snap.key
            self.wait_for_task = True
            self.reset_timer()
            return False
        self.wait_for_task = False
        if self.key != snap.key or self.watermark != snap.newest:
            self.key, self.since = snap.key, now
            self.watermark = snap.newest
        # A tentative onset can delay the deadline briefly for verification,
        # but generic noise can't reset the timer or start another task.
        elapsed = now - self.since
        return elapsed >= self.delay and (not candidate or elapsed >= self.delay+.62)

    def confirm(self, snap):
        return (self.key is not None and snap.finished and snap.key == self.key
                and snap.newest == self.watermark and snap.key != self.retired)
