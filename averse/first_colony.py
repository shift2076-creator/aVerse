"""The 21 x 21 map of the first colony.

Legend: a digit is a vine tile and its home level, H is the heart of a
stand, W a spring, # rock, V the village and . bare ground. A vine tile
belongs to the stand with the closest heart.
"""

GRID = (
    "...1.....121.........",
    "..121...12321.#..1...",
    ".12321.123H321..121..",
    "123H321.12321..12321.",
    ".12321.W.121..123H321",
    "..121.....1....12321.",
    "...1..#.........121..",
    "#............#...1...",
    ".....................",
    "........#.....W.....#",
    ".#........V.....#....",
    ".....................",
    "......W...........1..",
    "...1...#......#..121.",
    "..121...........12321",
    ".12321.....1...123H32",
    "123H321...121.W.12321",
    ".12321...12321...121.",
    "..121...123H321#..1..",
    "...1..#..12321.......",
    "..........121........",
)

OPENING_CLUE = "The vines keep count."

NOTES = {
    "L7": "Water first, then ask.",
    "J15": "When the leaves shake, put the blade down.",
    "G2": "They kept to their side until we cut past the middle.",
    "O5": "Cut past the middle and the roots let go of the door.",
    "B9": "Their blood burns.",
    "T12": "One cuts, one digs, nobody waits.",
    "A21": "Fire leaves a line they will not cross.",
    "Q21": "They know whose children you are.",
}

# Shallow treasures need a bare tile. Deep ones also need the stand that
# they lie under to be cornered.
TREASURES = {
    "K5": ("far-glass", "shallow"),
    "L17": ("map table", "shallow"),
    "E4": ("seed vault", "deep"),
    "Q5": ("rain engine", "deep"),
    "E17": ("old sun", "deep"),
    "R16": ("walker frame", "deep"),
}
