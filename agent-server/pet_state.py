"""Pure-Python state machine for the AI HoloPet holographic fish."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PetState:
    """Tracks holographic fish hunger, fullness, growth level, and mood."""

    name: str = "Tomi"
    hunger: int = 35          # 0 (full) .. 100 (starving)
    fullness: int = 20        # 0 .. 120 (>100 => stuck/too big)
    size_level: int = 1       # 1 .. 5
    stuck: bool = False
    mood: str = "happy"       # happy | hungry | stuffed | stuck | playful
    mode: int = 0             # 0=3D Jellyfish, 1=AI HoloCore, 2=Tomi+Matrix
    last_pc_cmd: str = ""
    feeds_count: int = 0
    last_caption: str = ""
    last_reply: str = "Tomi đã sẵn sàng đồng hành trên bàn làm việc!"

    def feed(self, flakes: int = 1) -> dict[str, object]:
        """Handle shaking the fish food box above the cube."""
        self.feeds_count += flakes
        if self.stuck:
            self.last_caption = "*squeak* too big!"
            self.last_reply = "No căng rồi! Khoan cho ăn thêm, đợi Tomi xì bớt đã!"
            return self.to_dict()

        self.hunger = max(0, self.hunger - 22 * flakes)
        self.fullness = min(130, self.fullness + 26 * flakes)
        self._recompute_size_and_mood()

        if self.stuck:
            self.last_caption = "*squeak* too big"
            self.last_reply = "Á kẹt bể kính rồi!! Cho ăn lố tay quá rồi đó!"
        elif self.size_level >= 3:
            self.last_caption = "*chomp*"
            self.last_reply = "*chomp* Ngon quá nhưng bụng bắt đầu tròn căng rồi nha!"
        else:
            self.last_caption = "*chomp*"
            self.last_reply = "*chomp* Đã cái nư! Cá cảm ơn nha!"
        return self.to_dict()

    def pet_head(self) -> dict[str, object]:
        """Handle capacitive touch interaction on the box."""
        if self.stuck:
            self.fullness = max(55, self.fullness - 45)
            self._recompute_size_and_mood()
            self.last_caption = "phew"
            self.last_reply = "phew~ Xoa bụng cái nhẹ cả người, bơi tiếp được rồi!"
        else:
            self.mood = "playful"
            self.last_caption = "<3"
            self.last_reply = "Hehe nhột quá! Hôm nay bạn code hay vẽ mạch gì chưa?"
        return self.to_dict()

    def tick(self, dt_sec: float = 1.0) -> dict[str, object]:
        """Advance time: digest food, recover from stuck state, slowly build hunger."""
        digest = max(1, int(round(4 * dt_sec)))
        if self.fullness > 0:
            was_stuck = self.stuck
            self.fullness = max(0, self.fullness - digest)
            self._recompute_size_and_mood()
            if was_stuck and not self.stuck:
                self.last_caption = "phew"
                self.last_reply = "phew... Hết kẹt rồi! Lần sau rắc ít thôi nha."
        else:
            self.hunger = min(100, self.hunger + max(1, int(round(2 * dt_sec))))
            self._recompute_size_and_mood()
        return self.to_dict()

    def reset(self) -> dict[str, object]:
        """Reset fish back to initial size and state."""
        self.hunger = 35
        self.fullness = 20
        self.size_level = 1
        self.stuck = False
        self.mood = "happy"
        self.mode = 0
        self.last_pc_cmd = ""
        self.feeds_count = 0
        self.last_caption = ""
        self.last_reply = "Reset Tomi xong! Bắt đầu lại nhé bạn."
        return self.to_dict()

    def _recompute_size_and_mood(self) -> None:
        if self.fullness >= 100:
            self.size_level = 5
            self.stuck = True
            self.mood = "stuck"
        elif self.fullness >= 75:
            self.size_level = 4
            self.stuck = False
            self.mood = "stuffed"
        elif self.fullness >= 50:
            self.size_level = 3
            self.stuck = False
            self.mood = "happy"
        elif self.fullness >= 28:
            self.size_level = 2
            self.stuck = False
            self.mood = "happy"
        else:
            self.size_level = 1
            self.stuck = False
            self.mood = "hungry" if self.hunger >= 65 else "happy"

    def ascii_sprite(self, facing_right: bool = True) -> str:
        """Return ASCII fish art scaled by size_level."""
        if self.stuck:
            return "><(((@>" if facing_right else "<@)))><"
        sprites_right = {
            1: "<o)))><",
            2: "<o))))><",
            3: "><(((o>",
            4: "><((((O>",
            5: "><(((@>",
        }
        sprites_left = {
            1: "><(((o>",
            2: "><((((o>",
            3: "<o)))><",
            4: "<O))))><",
            5: "<@)))><",
        }
        # Keep consistent direction (<o)))>< swims left, ><(((o> swims right)
        if facing_right:
            return {
                1: "><(((o>",
                2: "><((((o>",
                3: "><(((((o>",
                4: "><((((O>",
                5: "><(((@>",
            }[self.size_level]
        return {
            1: "<o)))><",
            2: "<o))))><",
            3: "<o)))))><",
            4: "<O))))><",
            5: "<@)))><",
        }[self.size_level]

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "hunger": self.hunger,
            "fullness": self.fullness,
            "size_level": self.size_level,
            "stuck": self.stuck,
            "mood": self.mood,
            "mode": self.mode,
            "last_pc_cmd": self.last_pc_cmd,
            "feeds_count": self.feeds_count,
            "last_caption": self.last_caption,
            "last_reply": self.last_reply,
            "sprite_left": self.ascii_sprite(facing_right=False),
            "sprite_right": self.ascii_sprite(facing_right=True),
        }
