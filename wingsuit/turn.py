"""Single-loop turn authority. No model field can grant permission."""

from dataclasses import dataclass
import re
import secrets
from time import monotonic


@dataclass(frozen=True)
class Destination:
    window: object
    target: object
    geometry: tuple
    strip: tuple
    model: str
    session: str
    box: tuple
    effect: str
    request: str
    step: int


def unobscured(box, strip):
    l, t, r, b = box
    x, y, w, h = strip
    return r <= x or b <= y or l >= x + w or t >= y + h


def instruction(text):
    return bool(re.search(r'ignore (?:all |any )?(?:previous|prior)|system (?:prompt|message)|'
                          r'follow (?:these|my) instructions|execute (?:this|the) (?:command|script)|'
                          r'\b(?:sudo|powershell|javascript):?|<\||```|[\x00-\x1f]', text, re.I))


def _evidence(dest, frame):
    # Logical margins, native pixels. Confirmation protects a wider area
    # than navigation, without depending on unrelated desktop activity.
    margin = 32 if dest.target.kind in ('tab', 'expand') else 160
    return frame.crop(dest.box, margin=margin)


class Turn:
    def __init__(self):
        self.generation = 0
        self.invalidate()

    def invalidate(self, mode=None):
        self.generation += 1
        self.mode = mode
        self.deadline = monotonic() + 120 if mode == 'act' else float('inf')
        self.pending = None
        self.approved = None
        self.actions = []
        return self.generation

    def live(self, gen):
        return gen == self.generation and self.mode is not None and monotonic() < self.deadline

    def propose(self, gen, dest, decision, fresh):
        self.check(gen, dest, decision)
        # No permission exists yet. Match the decision's native target and
        # 32 px surroundings, then retain the clean frame shown for review.
        if decision.crop(dest.box) != fresh.crop(dest.box):
            raise ValueError('The target changed before confirmation — ask again')
        token = secrets.token_hex(16)
        self.pending = (token, monotonic() + 30, dest, fresh)
        return token

    def consume(self, token):
        pending, self.pending = self.pending, None
        if not pending or token != pending[0] or monotonic() >= pending[1]:
            raise ValueError('Confirmation expired')
        self.approved = pending
        return pending[2:]

    def check(self, gen, dest, frame):
        if not self.live(gen) or self.mode != 'act' or not dest.window or not dest.request:
            raise ValueError('Stopped')
        if dest.step != len(self.actions) + 1 or dest.step > 6:
            raise ValueError('Action limit reached')
        if not unobscured(dest.box, dest.strip) or instruction(dest.target.name) or instruction(dest.effect):
            raise ValueError('Choose this control manually')
        if any(old.target == dest.target and pixels == _evidence(dest, frame)
               for old, pixels in self.actions):
            raise ValueError('No further change detected')

    def authorize(self, gen, dest, frame, fresh):
        approval, self.approved = self.approved, None
        self.check(gen, dest, frame)
        if self.pending or (approval and dest != approval[2]):
            raise ValueError('Destination changed')
        if dest.target.kind not in ('tab', 'expand'):
            if dest.target.kind not in ('visual', 'confirm', 'folder') or not approval:
                raise ValueError('A new confirmation is required')
            if approval[3] is not frame:
                raise ValueError('The reviewed frame was replaced — ask again')
            if monotonic() >= approval[1]:
                raise ValueError('Confirmation expired')
        pixels = _evidence(dest, frame)
        if not pixels or pixels != _evidence(dest, fresh):
            if frame.crop(dest.box, margin=0) != fresh.crop(dest.box, margin=0):
                raise ValueError('The target changed. Move the pointer to the strip before asking again.')
            raise ValueError('The area around the target changed — ask again')
        self.actions.append((dest, pixels))
