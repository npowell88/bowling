"""Bowling game state machine + traditional 10-pin scoring."""

from dataclasses import dataclass, field


@dataclass
class Frame:
    throws: list[int] = field(default_factory=list)  # pins knocked down per throw


@dataclass
class Player:
    name: str
    frames: list[Frame] = field(default_factory=lambda: [Frame() for _ in range(10)])


class Game:
    """A single 10-pin bowling game across 1..N players.

    Phase transitions:
      setup_pins  — waiting for the player to reset pins; we must see 10 standing
      throwing    — pins verified; waiting for the next throw's capture
      done        — game is over
    """

    def __init__(self, player_names: list[str]):
        if not player_names:
            raise ValueError("need at least one player")
        self.players = [Player(name) for name in player_names]
        self.current_player_idx = 0
        self.current_frame_idx = 0
        self.phase = "setup_pins"
        self.pins_standing = 10  # pins upright before next throw
        self.last_event: dict | None = None  # for UI celebration/display

    # ------------- accessors -------------

    @property
    def current_player(self) -> Player:
        return self.players[self.current_player_idx]

    @property
    def current_frame(self) -> Frame:
        return self.current_player.frames[self.current_frame_idx]

    def is_tenth_frame(self) -> bool:
        return self.current_frame_idx == 9

    # ------------- state transitions -------------

    def verify_setup(self, standing_count: int) -> bool:
        """Called when player claims pins are set up. Returns True if 10 standing."""
        if self.phase != "setup_pins":
            return False
        if standing_count == 10:
            self.pins_standing = 10
            self.phase = "throwing"
            return True
        return False

    def record_throw(self, standing_after: int) -> dict:
        """Record a throw's result. Returns event dict for the UI."""
        if self.phase != "throwing":
            raise RuntimeError(f"cannot throw in phase {self.phase!r}")
        standing_after = max(0, min(standing_after, self.pins_standing))
        knocked = self.pins_standing - standing_after
        frame = self.current_frame
        frame.throws.append(knocked)

        event = {
            "player": self.current_player.name,
            "frame": self.current_frame_idx + 1,
            "throw_index": len(frame.throws),  # 1-based
            "knocked": knocked,
            "standing": standing_after,
            "strike": False,
            "spare": False,
            "frame_done": False,
            "game_over": False,
            "needs_pin_reset": False,
        }

        if not self.is_tenth_frame():
            self._advance_after_throw_regular(frame, knocked, standing_after, event)
        else:
            self._advance_after_throw_tenth(frame, knocked, standing_after, event)

        if self.phase == "done":
            event["game_over"] = True
        self.last_event = event
        return event

    # ------------- frame advancement helpers -------------

    def _advance_after_throw_regular(self, frame, knocked, standing_after, event):
        if len(frame.throws) == 1:
            if knocked == 10:  # strike
                event["strike"] = True
                event["frame_done"] = True
                self._advance_player()
            else:
                self.pins_standing = standing_after
        else:  # second throw of a regular frame
            if sum(frame.throws) == 10:
                event["spare"] = True
            event["frame_done"] = True
            self._advance_player()

    def _advance_after_throw_tenth(self, frame, knocked, standing_after, event):
        throws = frame.throws
        if len(throws) == 1:
            if knocked == 10:
                event["strike"] = True
                self.pins_standing = 10
                self.phase = "setup_pins"
                event["needs_pin_reset"] = True
            else:
                self.pins_standing = standing_after
            return
        if len(throws) == 2:
            earned_third = throws[0] == 10 or sum(throws[:2]) == 10
            if not earned_third:
                event["frame_done"] = True
                self._advance_player()
                return
            if throws[0] == 10:
                if knocked == 10:  # strike after strike
                    event["strike"] = True
                    self.pins_standing = 10
                    self.phase = "setup_pins"
                    event["needs_pin_reset"] = True
                else:
                    self.pins_standing = standing_after
            else:  # spare
                event["spare"] = True
                self.pins_standing = 10
                self.phase = "setup_pins"
                event["needs_pin_reset"] = True
            return
        # 3rd throw
        if knocked == 10:
            event["strike"] = True
        event["frame_done"] = True
        self._advance_player()

    def _advance_player(self):
        self.current_player_idx += 1
        if self.current_player_idx >= len(self.players):
            self.current_player_idx = 0
            self.current_frame_idx += 1
            if self.current_frame_idx >= 10:
                self.phase = "done"
                return
        self.phase = "setup_pins"
        self.pins_standing = 10

    # ------------- serialization for the UI -------------

    def to_dict(self) -> dict:
        return {
            "phase": self.phase,
            "current_player_idx": self.current_player_idx,
            "current_frame_idx": self.current_frame_idx,
            "pins_standing": self.pins_standing,
            "needs_pin_reset_verification": self.phase == "setup_pins",
            "players": [
                {
                    "name": p.name,
                    "frames": [f.throws for f in p.frames],
                    "scores": compute_scores(p),
                    "total": _total(compute_scores(p)),
                }
                for p in self.players
            ],
            "last_event": self.last_event,
        }


# ----------------- scoring -----------------

def compute_scores(player: Player) -> list[int | None]:
    """Return a running total per frame, or None for not-yet-scorable frames."""
    scores: list[int | None] = []
    running = 0
    frames = player.frames
    for i, frame in enumerate(frames):
        throws = frame.throws
        if not throws:
            scores.append(None)
            continue
        if i < 9:
            if throws[0] == 10:  # strike
                bonus = _next_throws(frames, i, 2)
                if bonus is None:
                    scores.append(None)
                    continue
                running += 10 + sum(bonus)
            elif len(throws) < 2:
                scores.append(None)
                continue
            elif sum(throws) == 10:  # spare
                bonus = _next_throws(frames, i, 1)
                if bonus is None:
                    scores.append(None)
                    continue
                running += 10 + sum(bonus)
            else:
                running += sum(throws)
        else:
            needs_third = throws[0] == 10 or (len(throws) >= 2 and sum(throws[:2]) == 10)
            if needs_third and len(throws) < 3:
                scores.append(None)
                continue
            if not needs_third and len(throws) < 2:
                scores.append(None)
                continue
            running += sum(throws)
        scores.append(running)
    return scores


def _next_throws(frames, frame_idx, n):
    collected = []
    for j in range(frame_idx + 1, len(frames)):
        for t in frames[j].throws:
            collected.append(t)
            if len(collected) == n:
                return collected
    return None


def _total(scores):
    for s in reversed(scores):
        if s is not None:
            return s
    return 0
