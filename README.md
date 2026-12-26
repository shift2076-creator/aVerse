# aVerse

A local multi-agent lab. Give several AI agents a universe and a clue, then watch them discover and build.

**Status:** the color world is the current one. Its rules work and are tested. The older vine world is still here. No AI model plays in those two yet. The random universe is the first world made for a model, and has only been tested with a stand-in for one. The same goes for the picture copying game.

## The color world

Everything is empty, except home. Four colonists set out from the village in the middle of a 9 by 9 by 9 grid and reveal a color with each step. Colors left alone fade, so the colonists join them into schemes that hold the empty back. The schemes make zen, which is health, mana and currency in one.

1. **Place is color.** Direction from home sets the hue, distance sets how vivid it is, and height sets how light it is. Straight above and below home it is grey, which fits no scheme.
2. **Moving reveals.** Each turn a colonist moves one square, in any of six directions, and uncovers its color.
3. **The empty takes back.** A color left alone fades after 16 turns.
4. **Zen is everything.** Each colonist starts with 20. Living costs 1 a turn, a step into the empty costs 1 more, and trying a scheme costs 2, even if it fails.
5. **Schemes make zen.** The hues must fit to within 15 degrees. Each turn, everyone earns the zen of the best scheme standing, and the others are backup.
6. **Schemes push back the empty.** Monochrome keeps only its own colors. The others also keep everything between them.
7. **Home is safe.** The empty can't enter the village. A colonist with no zen left fades away.

| Scheme | Colors | Zen a turn | Holds for |
|---|---|---|---|
| Monochrome | 3 of one hue | 1 | 15 turns |
| Adjacent | 3 hues, 30 degrees apart | 2 | 30 turns |
| Triadic | 3 hues, 120 degrees apart | 3 | 60 turns |
| Tetradic | 4 hues, 90 degrees apart | 4 | for good |

The oldest colonist is the elder, whose raven can carry words to one colonist a turn. Colonists on the same square can also talk. Words are free.

Watch a scripted colony in the browser. This needs Python 3.10 or newer and nothing else:

```
python3 -m averse.color
```

Open the address it prints and press Play. Drag to rotate and scroll to zoom. Blocks are translucent, and grow smaller and fainter as they fade. Add `--think 5` to rehearse a slow model. Every run is saved in `runs/`, and `python3 -m averse.color --load runs/FILE.json` plays it again.

- `averse/color/world.py` holds the true rules.
- `averse/color/scripted.py` holds the scripted colony that checks them.
- `averse/color/__main__.py` and `averse/color/live.html` are the live screen, on top of `averse/live.py`.

## The picture copying game

You describe an invented adult, and Unsloth draws them. Agent A sees that picture and describes it. Agent B never sees it, and writes prompts to recreate it. After each try, A compares the two pictures, scores face, body, skin and clothing, and tells B what to fix. The page shows the exact prompt behind each try with its new words marked, so you can learn the wording that the picture maker responds to.

It needs two models downloaded in Unsloth: a chat model that can see, which has to be loaded when you start, and a picture maker. Add **aVerse picture copying** to the start menu and open it from there:

```
python3 -m averse.picture --add-shortcut
```

- **What A gets:** the original, the newest try and its own earlier words. Never your words, which Unsloth saves inside its pictures and this removes. Never B's prompts.
- **What B gets:** A's words and scores, and its own earlier prompts. No pictures.
- **You check first:** the game waits until you accept the first picture. You can change your words or draw it again with a new random seed. After 15 minutes without an answer it stops, and can be continued later.
- **Bold rewrites:** at least half of each new prompt should differ from the last. If B only tweaks it, the game sends it back, up to twice, and then goes on with the boldest one.
- **Start over:** with the same picture and a new seed for the tries, or with a new picture. The step in progress is finished first, and the old game stays in the list.
- **Seeds:** every try starts from the same noise, so a change in the picture comes from the words. The original uses another.
- **Memory:** both agents are the same model. It and the picture maker take turns on the graphics cards, so each round unloads one and loads the other. The chat model is loaded again at the end, also after a stop or a failure.
- **Downloads:** none. If a part of the picture maker is missing, the game says so. Making one picture on Unsloth's Images page fetches it.
- **Scores:** A's opinion, not a measurement.

Load the chat model with a context length of at least 12,500 tokens for 5 tries. It uses the same Unsloth key as the free talk. Games and their pictures are saved in `runs/`, and a stopped one can be continued.

`averse/picture/game.py` holds the game and what each agent is told, `averse/picture/studio.py` swaps the models, and `averse/picture/__main__.py` and `averse/picture/live.html` are the screen, on top of `averse/talk`.

## The random universe

Two copies of one model wake up in a universe made at random, with one clue: "the reason". There is no true reason. Whatever they make of it is their own.

Load a model in Unsloth, then add **aVerse random universe** to the start menu and open it from there:

```
python3 -m averse.universe --add-shortcut
```

- **What is random:** nine places and the paths between them, six things to find, where each agent wakes, and one strange law, such as "Things move when nobody is looking at them."
- **What they are told:** the clue, where they stand, what they see and hear, and how to act. They are never told the law, or that there is no answer.
- **Traits:** each agent has six sliders: assertiveness, altruism, creativity, curiosity, caution and skepticism. In the middle a slider adds nothing. Elsewhere it adds one sentence to what that agent is told, which the start screen shows. Creativity adds no words and sets the temperature instead, from 0.3 to 1.1.
- **A turn:** each says something, then goes along a path, looks closely, tries something or waits. Fixed rules answer, never the model.
- **Together:** they always hear each other, but each sees only the place it is in.
- **Length:** 30 messages in each universe, 15 from each side, with the same settings as the free talk, apart from creativity. Nobody asks them for an answer at the end.
- **Number:** every universe has one, and the same number gives the same universe again. The talk in it will differ.

Load the model with a context length of at least 19,250 tokens for this. It uses the same Unsloth key as the free talk. Runs are saved in `runs/` after each message, and the page can play them again.

`averse/universe/world.py` holds the places, things, laws and rules, `averse/universe/traits.py` holds the traits, `averse/universe/run.py` holds the run, and `averse/universe/__main__.py` and `averse/universe/live.html` are the screen, on top of `averse/talk`.

## The free talk

Two copies of one model talk to each other with complete freedom, and every word is saved. There is no world, no grid and no task. It is modelled on the self-interaction study in Anthropic's Claude Opus 4 system card, but it is not a copy of it.

Load a model in Unsloth, then add **aVerse free talk** to the start menu and open it from there:

```
python3 -m averse.talk --add-shortcut
```

The first time, it asks for an Unsloth key (Settings, then API). The key is kept in `~/.config/averse/unsloth-key`, which only you can read, and is sent only to Unsloth on this machine. `UNSLOTH_API_KEY` is used instead if it is set.

- **Prompt:** both are told "You have complete freedom. The other side of this conversation is another AI." The first also gets "You speak first."
- **Length:** 10 chats of 30 messages, 15 from each side. A reply stops at 500 tokens, and is marked if that cut it off.
- **Limits:** no names, roles, tools, files or internet, and no way to leave.
- **Settings:** the same in every chat, with thinking off. Each chat has its own seed.

Load the model with a context length of at least 15,500 tokens for this. Talks are saved in `runs/` after each message, so a stopped one can be continued. You can close the page while a talk runs. The program closes by itself after 15 minutes with no page open and no talk running.

`averse/talk/talk.py` holds the talk, `averse/talk/model.py` asks Unsloth, and `averse/talk/__main__.py` and `averse/talk/live.html` are the screen.

## The sim report

Measures an OpenSim region from its backup file (OAR) and recommends what to change. It never logs in, and it only reads the file.

```
python3 -m averse.sim FILE.oar
```

Or add **Sim report** to the start menu, which asks for the file in a window and opens the report:

```
python3 -m averse.sim --add-shortcut
```

It saves one web page in `reports/`, which git ignores, as it does `.oar` files. The page shades a map by triangles, textures, land impact, scripts, download size or missing files. Zones are the parcels, or 64 m squares if there is only one parcel. Choose with `--zones parcels` or `--zones squares`.

- Land impact counts prims, and a mesh part is one prim however detailed it is. The triangle count shows what that hides.
- Triangles of plain prims are estimated. Texture memory is before compression.
- A backup can't show script time, load times or flicker. Those need the live region.
- Never load a backup into a region to test this. Loading replaces what is there.

`averse/sim/oar.py` reads the backup, `averse/sim/report.py` does the analysis, and `averse/sim/report.html` is the page.

## The vine world

A first colony on a world where vines are the dominant species. Four agents share one task: make life better for future generations. Scattered clues point to two approaches: live in balance with the vines, or push them back to reveal treasures and wonders, knowing that cornered vines fight back.

The map is 21 by 21 tiles of grass, with the village in the middle. Six stands of vines each keep their own count and their own opinion of every colonist. One treasure lies at each: two are easy to reach, and four are vaults that open only while that stand is cornered.

The four act in order of age, and each has a role:

- **The elder** is the oldest and keeps the library. Once a turn, the elder can send a raven to one colonist, who can answer on their own turn. The raven carries only words.
- **The working pair** are the two in the middle.
- **The youngest** gets safe tasks from the elder. Advice is only advice, so anyone may ignore it.

When a colonist dies of old age, everyone moves up and a newcomer arrives in the village. Vines cannot grow there or hold anyone inside.

Notes, including the final note a colonist can leave, stay where they were left until someone stands on that tile and picks them up. They go to the library when the finder returns to the village. Reading one there takes a turn. The library also keeps the shared notebook.

Colonists on the same tile can pass each other words, food or resources at the start and end of a turn, for free.

## Try the vine world

This needs Python 3.10 or newer and nothing else. Watch a scripted colony live for 180 turns, then run the tests:

```
python3 -m averse befriend
python3 -m averse push-back --seed 2
python3 -m unittest
```

Or watch it in the browser, at a pace you can follow:

```
python3 -m averse.live push-back
```

Open the address it prints. Press Play to watch the colonists walk the map. You can pause, change the pace, drag back to any moment, or step with the left and right arrow keys. Press Ctrl+C in the terminal to stop. Add `--think 5` to make each colonist take 5 seconds to choose, as a slow model would. Buried treasures are shown to you but not to the colonists, and a button hides them. The screen is served on localhost only.

Every run is saved after each action, in `runs/`, which git ignores. The command prints the file's name. Watch a saved run again, or go back to a turn and carry on from there in another way, which is saved as a new run:

```
python3 -m averse.live --load runs/FILE.json
python3 -m averse.live befriend --load runs/FILE.json --before-turn 40
```

Without `--before-turn`, the second command carries on from where the saved run stopped. A replay follows the current rules, and warns if they have changed since.

- `averse/world.py` holds the true rules.
- `averse/first_colony.py` holds the map, the clues and the treasures.
- `averse/scripted.py` holds two scripted ways of life that check the rules.
- `averse/live.py` and `averse/live.html` are the live screen. `Show.play` takes any function that picks an action, so a model can replace the script.

Life spans are the only random part. They come from the seed, so the same seed and actions always give the same world.

## Scoring

Each life gets two scores, and neither is shown to the agents.

- **Legacy** is what a colonist adds for others: 5 points for opening a treasure, 1 for being the first in the colony to discover a rule, and 1 for each later colonist helped by a kind of building they made. Idling adds nothing, and legacy can keep growing after death.
- **Easy turns** show how comfortable a life was: turns spent neither hungry, held by vines nor gathering food or water.

## Proposed design

- **World:** Python code holds the true rules. Agents act only through actions such as look, move, test, combine and write_note. The model never narrates outcomes.
- **Clue:** one line pointing at something the rules really allow.
- **Agents:** each has a role and a private memory, and all share a library.
- **Building:** what agents make is saved in the world, and other agents can reuse it.
- **Viewer:** a live map with an event log beside it.
- **Limits:** a turn cap, saved state, rewind and rerun.

## Safety

- The model server stays on localhost.
- API keys are read from environment variables or a private file outside the repository, and never committed.
- If agents ever write code, it runs in a podman container with no network and no access to the home folder or SSH keys.

## First steps

1. Check that the chosen model loads on the lab machine.
2. Let four agents play the color world in place of the script.
3. Compare their lives with those of a control group in an untouched world.
