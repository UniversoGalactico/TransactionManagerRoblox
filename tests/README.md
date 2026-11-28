# Tests and verification

The public tests are standalone: they do not include or require the maintainer's private verifier.

- `python3 tests/model.py`: check the importable Roblox model matches the source.
- `lua5.4 tests/release_edges.lua` or `luau tests/release_edges.lua`: exact integer/revision limits, restored receipts, eviction, reuse and close.
- `lua5.4 tests/studio_mock.lua`: exact smoke script with serial scheduler doubles, including non-Studio exit.
- `python3 tests/full_oracle.py`: independent Python integer model, complete checkpoint comparisons.
- `python3 tests/checkpoint_fuzz.py --profiles 32 --mutations 64 --seed 414131`: independent restore oracle with corrupted and coherent alternative records.
- `luau tests/native_campaign.lua`: 192,000 profile transitions including caps, retries and restore.
- `python3 tests/native_studio.py /path/to/luau --optimization 0`: smoke doubles in native Luau CLI (also supports 1 and 2).

GitHub Actions runs both Lua 5.4 and a checksum-pinned public Luau CLI. The Studio test must still be run in your own game; the maintainer reported the included 22-check test passed. Neither a scheduler double nor a native CLI is a Roblox engine test.

## Historical v0.3 audit

The exact module was tested privately with a development Luau verification toolkit: 192,000 profile transitions plus 24,000 full Python-oracle transactions, 30,046 numeric cases and 2,048 checkpoint variants per optimization level (O0/O1/O2). The private host model checked 588 arithmetic obligations for the scalar balance update and reviewed two-call reversal wrapper, not the whole module or a formal theorem about Roblox. Those historical private results are not reproduced by the public workflow. Public CI results are available from the Actions tab.

Reviewed module SHA-256: `0b8747c6c66da9a86622213d6c116f210f4be9b13c4680abe10e818e1c8cf5c3`.

Tests do not guarantee persistence, record authenticity or all application behavior.
