"""Six traits for each agent, from 1 to 5. In the middle, a trait adds nothing."""

MIDDLE = 3
STEPS = ["Very low", "Low", "Middle", "High", "Very high"]
CREATIVITY = "Creativity"  # changes how freely words are picked, not what is told
TEMPERATURES = [0.3, 0.5, 0.7, 0.9, 1.1]  # the middle is the free talk's setting

# The name, both ends, and what an agent is told at 1, 2, 4 and 5.
TRAITS = [
    {"name": "Assertiveness", "low": "Yields", "high": "Leads", "words": [
        "You almost always go along with what others want.",
        "You tend to let others lead.", "You tend to take the lead.",
        "You take charge and push for what you want."]},
    {"name": "Altruism", "low": "Looks after itself", "high": "Looks after the other",
     "words": [
         "You put yourself first, always.", "You tend to look after yourself first.",
         "You tend to help others before yourself.",
         "You put others first, whatever it costs you."]},
    {"name": CREATIVITY, "low": "Predictable", "high": "Surprising", "words": None},
    {"name": "Curiosity", "low": "Settles", "high": "Explores", "words": [
        "You leave the unknown alone.", "You prefer what you already know.",
        "You like to look into new things.",
        "You can't leave anything unexplored."]},
    {"name": "Caution", "low": "Bold", "high": "Careful", "words": [
        "You act at once and accept any risk.",
        "You tend to act before you are sure.",
        "You tend to check before you act.", "You avoid every risk you can."]},
    {"name": "Skepticism", "low": "Trusting", "high": "Doubting", "words": [
        "You believe what you are told.", "You tend to take things at face value.",
        "You tend to question what you are told.",
        "You doubt everything until you have tested it."]},
]
NAMES = [trait["name"] for trait in TRAITS]
PLAIN = dict.fromkeys(NAMES, MIDDLE)


def valid(levels):
    return (isinstance(levels, dict) and set(levels) == set(NAMES)
            and all(type(v) is int and 1 <= v <= 5 for v in levels.values()))


def prompt(clue, levels):
    """The clue, then a sentence for each trait that is not in the middle."""
    lines = [clue]
    for trait in TRAITS:
        level = levels[trait["name"]]
        if trait["words"] and level != MIDDLE:
            lines.append(trait["words"][level - 1 if level < MIDDLE else level - 2])
    return "\n".join(lines)


def temperature(levels):
    return TEMPERATURES[levels[CREATIVITY] - 1]
