# aVerse

A local multi-agent lab. Give several AI agents a universe and a clue, then watch them discover and build.

**Status:** planning. There is no code yet, and the model setup is still open.

## First world

A first colony on a world where vines are the dominant species. Three agents share one task: make life better for future generations. Scattered clues point to two approaches: live in balance with the vines, or push them back to reveal treasures and wonders, knowing that cornered vines fight back.

## Proposed design

- **World:** Python code holds the true rules. Agents act only through actions such as look, move, test, combine and write_note. The model never narrates outcomes.
- **Clue:** one line pointing at something the rules really allow.
- **Agents:** each has a role and a private memory, and all share a notebook.
- **Building:** what agents make is saved in the world, and other agents can reuse it.
- **Viewer:** a live event log first, a map later.
- **Limits:** a turn cap, saved state, rewind and rerun.

## Safety

- The model server stays on localhost.
- API keys are read from environment variables and never committed.
- If agents ever write code, it runs in a podman container with no network and no access to the home folder or SSH keys.

## First steps

1. Check that the chosen model loads on the lab machine.
2. Build the smallest world: a small grid, a few hidden rules and one agent, with tests for the rules.
3. Add more agents and the shared notebook.
