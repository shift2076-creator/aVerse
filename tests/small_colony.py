"""A 7 x 7 map with one stand, to keep the rule tests short.

Legend: a digit is a vine tile and its home level, H is the heart of the
stand, W the spring, # rock, V the village and . bare soil.
"""

GRID = (
    "...1233",
    ".#.123H",
    "...1233",
    "..W....",
    ".#..#..",
    ".......",
    "V......",
)

OPENING_CLUE = "The vines keep count."

NOTES = {
    "C1": "They kept to their side until we cut past the middle.",
    "B3": "When the leaves shake, put the blade down.",
    "E4": "Their blood burns.",
    "C5": "Water first, then ask.",
    "D5": "Fire leaves a line they will not cross.",
    "G5": "Cut past the middle and the roots let go of the door.",
    "F6": "One cuts, one digs, nobody waits.",
    "B7": "They know whose children you are.",
}

# Shallow treasures need a bare tile. Deep ones also need a cornered stand.
TREASURES = {
    "D2": ("far-glass", "shallow"),
    "F3": ("seed vault", "deep"),
}
