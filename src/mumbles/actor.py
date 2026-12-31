"""How Byte moves, for the badge and the settings window. No drawing here, only numbers.

Nothing jumps from one state to another: places and shapes are pulled along by springs, a new
drawing is hidden inside a quick squash, and Byte walks to where it needs to be.
"""
import math

STEP = 1 / 120       # the movement is worked out this finely, however often it is drawn
WALK = ("byte-5", "byte-6", "byte-7", "byte-8")
STRIDE = 10          # pixels walked per drawing
LEAP = 13.5          # the leaping drawing's feet are this far above its floor, so it is drawn lower
GRAVITY = 1000
HOPS = {"scarf": 1, "leather-jacket": 0.54}  # how fast a hop begins; the others 0.76, so there is room for ears or tall hair


def ease(x):
    """0 to 1, quick at first and soft at the end."""
    x = min(1.0, max(0.0, x))
    return 1 - (1 - x) ** 3


class Spring:
    """A value that is pulled towards its goal. bounce: 1 stops dead, lower overshoots a little."""
    def __init__(self, value=0.0, speed=16.0, bounce=1.0):
        self.value = self.goal = value
        self.speed, self.bounce, self.velocity = speed, bounce, 0.0

    def step(self, dt):
        pull = self.speed ** 2 * (self.goal - self.value) - 2 * self.bounce * self.speed * self.velocity
        self.velocity += pull * dt
        self.value += self.velocity * dt

    def settle(self):
        self.value, self.velocity = self.goal, 0.0


class Byte:
    """Set `does` with `do`, call `move` before each picture, then read the numbers."""
    def __init__(self, home=0.0, left=None):
        self.home, self.left = home, home if left is None else left  # where it stands, and paces to
        self.x, self.speed = home, 0.0
        self.does, self.t = "stand", 0.0
        self.drawing, self.facing = "byte-1", 1    # facing: 1 right, -1 left
        self.wears = self.wants = "scarf"          # the outfit, and the one to change into
        self.changing = False                      # a squash has begun that hides a new drawing
        self.dip = 0.0
        self.squash = Spring(0, 26, 0.42)          # above 0 is flat and wide, below is tall and thin
        self.lean = Spring(0, 9, 0.6)              # radians
        self.pinch = Spring(0, 44, 1)              # narrower for a moment while it turns around
        self.up = Spring(0, 17, 0.72)              # 0 hidden behind the badge, 1 standing on it
        self.lift = self.rise = 0.0                # a hop: pixels above the floor, and its speed
        self.hops, self.walked, self.pace = [], 0.0, -1
        self.landed = self.sprung = True           # this act's first hop is over; has begun
        self.loud, self.bedtime, self.clock = 0.0, False, 0.0
        self.look = 0                              # -1, 0 or 1: a glance aside

    def do(self, what):
        self.does, self.t = what, 0.0
        self.hops = {"tada": [0.09, 0.71, 1.09], "typed": [0.12], "poke": [0.09]}.get(what, [])
        self.landed = what not in ("tada", "poke")  # those begin with a leap
        self.sprung = False
        if what == "walk":
            self.pace = -1 if self.x > (self.home + self.left) / 2 else 1

    def arrive(self):
        self.up.goal = 1.0

    def leave(self):
        self.up.goal = 0.0

    def _drawing(self):
        """Which drawing suits what Byte does now."""
        t, what = self.t, self.does
        if what == "tada":
            return "byte-tada" if self.landed else "byte-9"  # one leap, then small hops with its arms up
        if what == "poke":
            return "byte-1" if self.landed else "byte-9"
        if what == "wave":
            return "byte-4" if t < 1.9 else self._aside()
        if what == "listen":
            return "byte-3" if t % 7 > 5.4 else "byte-1"
        if what in ("erase", "puzzled", "sit", "sleepy"):
            return {"erase": "byte-10", "puzzled": "byte-12", "sit": "byte-13", "sleepy": "byte-14"}[what]
        if what in ("stand", "typed"):
            for after, night, name in ((22, 9, "byte-16"), (16, 3.5, "byte-14"), (10, 99, "byte-13")):
                if t > (night if self.bedtime else after):
                    return name
            if not self.look and 3.2 < t < 4.8:
                return "byte-2"
        return self._aside()

    def _aside(self):
        return "byte-2" if self.look else "byte-1"

    def _step(self, dt):
        self.clock += dt
        if self.does == "walk" or abs(self.home - self.x) < 12:
            self.t += dt  # anything else waits until Byte is home
        # Where to: up and down while working, else home. It gets going and slows down gently.
        if self.does == "walk":
            goal = self.left if self.pace < 0 else self.home
            if abs(goal - self.x) < 5:
                self.pace = -self.pace
                goal = self.left if self.pace < 0 else self.home
            top = 72
        else:
            goal, top = self.home, 190
        far = goal - self.x
        want = math.copysign(min(top, abs(far) * 7), far) if abs(far) > 0.3 else 0.0
        self.speed += (want - self.speed) * min(1.0, dt * 14)
        self.x += self.speed * dt
        walking = abs(self.speed) > 22
        self.walked += abs(self.speed) * dt

        # Which drawing, and which way it faces. Steps follow each other directly; anything else
        # changes in a single picture, hidden at the hardest point of a quick squash.
        if walking:
            name, facing = WALK[int(self.walked / STRIDE) % 4], 1 if self.speed > 0 else -1
        else:
            name = self._drawing()
            facing = self.look if self.look and name == "byte-2" else 1
        wants = self.wears if self.lift > 0 else self.wants  # no new outfit in mid-air: a hood needs a lower hop
        if walking and self.drawing in WALK and facing == self.facing:
            self.drawing, self.changing = name, False
        elif (name, facing, wants) != (self.drawing, self.facing, self.wears) and not self.changing:
            self.changing, self.dip = True, 0.0
        if self.changing:
            self.dip += dt
            self.squash.goal = 0.13
            self.pinch.goal = 0.25 if facing != self.facing else 0.0
            if self.dip > 0.07:
                self.drawing, self.facing, self.changing = name, facing, False
                self.wears = wants
        else:
            self.squash.goal = self.pinch.goal = 0.0

        # Hops: crouch, fly, land softly
        if self.hops and self.t > self.hops[0] and self.lift <= 0 and not walking and not self.changing:
            self.hops.pop(0)
            self.sprung = True
            self.rise = (150 if self.landed else 220) * HOPS.get(self.wears, 0.76)
            self.squash.velocity = -3.2
        if self.rise or self.lift > 0:
            self.lift += self.rise * dt
            self.rise -= GRAVITY * dt
            if self.lift <= 0:
                self.squash.velocity += 2.6
                self.lift = self.rise = 0.0
                self.landed = self.landed or self.sprung  # not when it was the hop of the act before
                self.drawing = self._drawing()  # a new drawing on landing, at the hardest squash

        # Which way it faces, and how it leans
        if walking:
            self.lean.goal = self.speed / 1600
        else:
            sway = {"wave": 0.05 * math.sin(self.t * 11) * max(0.0, 1 - self.t / 1.9),
                    "erase": 0.045 * math.sin(self.t * 4.2), "puzzled": 0.05 * math.sin(self.t * 2.4),
                    "listen": 0.03 * math.sin(self.t * 1.7) * (0.4 + self.loud)}
            self.lean.goal = sway.get(self.does, 0.0)
        for spring in (self.squash, self.lean, self.pinch, self.up):
            spring.step(dt)

    def move(self, seconds):
        seconds = min(seconds, 0.25)
        steps = max(1, math.ceil(seconds / STEP))
        for _ in range(steps):
            self._step(seconds / steps)

    @property
    def height(self) -> float:
        """How far above the floor to draw it."""
        return self.lift - (LEAP if self.drawing == "byte-9" else 0.0)

    def still(self):
        """Animations are off: stand in place with the drawing that fits."""
        self.x, self.t, self.lift, self.rise, self.landed = self.home, 0.5, 0.0, 0.0, True
        self.drawing = "byte-2" if self.does == "walk" else self._drawing()
        self.wears = self.wants
        self.facing, self.changing, self.hops, self.clock = 1, False, [], 0.0
        self.pinch.goal = self.squash.goal = self.lean.goal = 0.0
        for spring in (self.squash, self.lean, self.pinch, self.up):
            spring.settle()

    @property
    def shape(self):
        """How wide and how tall to draw it, as (across, up). Across is below 0 when mirrored."""
        asleep = self.drawing in ("byte-14", "byte-16")
        breath = (0.022 if asleep else 0.009) * math.sin(self.clock * (1.6 if asleep else 2.3))
        q = max(-0.2, min(0.2, self.squash.value)) - breath - 0.035 * self.loud
        return self.facing * (1 - min(0.25, max(0.0, self.pinch.value))) * (1 + 0.8 * q), 1 - q

    @property
    def quiet(self) -> bool:
        """Only breathing, so fewer pictures a second are enough."""
        return (abs(self.speed) < 1 and not self.lift and not self.changing and not self.hops
                and self.does in ("stand", "typed", "sit", "sleepy")
                and all(abs(s.goal - s.value) < 0.01 for s in (self.squash, self.lean, self.pinch, self.up)))
