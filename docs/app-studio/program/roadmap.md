# Roadmap

| Phase | What ships | Stories |
| --- | --- | --- |
| 0 | This plan | WR-770 |
| 1. First vertical slice (engine) | Import a proven app (the Santa tracker), its manifest, preflight, read-only CLI driver, external access result | WR-771 to WR-774 |
| 2. First vertical slice (screens) | Configuration screen, terminal with an AI agent, run locally, deploy to the test workspace and verify | WR-775, WR-778, WR-779, WR-781, WR-782 |
| 3. Parity | Templates, data sources, checkpoints, design pane, edit in place, VS Code, sharing check | WR-776, WR-777, WR-780, WR-783 to WR-786 |
| 4. Beyond parity | App inventory, learning loop, measured gains in the parity matrix | WR-787, WR-788 |

## The first vertical slice

1. Import the Santa tracker's configuration (WR-771).
2. Choose internal or external access, and validate the platform settings (WR-774, WR-775).
3. Choose the database and data sources (WR-775, WR-776).
4. Generate AI instructions and start Claude Code in KratosForge (WR-778, WR-779).
5. Build or change the app, run it locally and test it (WR-781).
6. Deploy to the test workspace and verify the deployment (WR-782), with a card go for the live run.

The engine half (steps 1 and 2's checks) needs no new screen, so it starts first. The screens wait for
mockups.

## Coordination

- One pull request per story, at most two open at a time.
- Quality review for every pull request; Security for the stories its table names; UX for screens and
  copy.
- Only release management merges.
