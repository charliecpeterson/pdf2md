# Gotchas: Running a conversion

Which hardware it lands on, and what two runs at once do to each other.

- **The run fingerprint is the wrong key for resuming a parse, because the fix that
  makes a rerun worth doing changes it.** `base-state.json` is written straight after
  the engine returns, and for a long time only `pdf2md enrich` read it, from completed
  bundles: a conversion that died in a later stage threw the parse away, 95 minutes of
  one and 33 of another, both in passage splitting. A resume keyed on
  `run_fingerprint` would have saved neither, since that hashes every `.py` in the
  package and the rerun is on the build that fixes the failure.
  `run_identity.parse_fingerprint` keeps every other input and narrows the
  implementation hash to `engines/` and `engine_state.py`. It rides in `claim.json`,
  not in `base-state.json`, so a completed bundle is byte-for-byte what it was. The
  narrowing is not exact -- an adapter calls into `normalize` and `tables` -- which is
  why a resumed bundle records `derivation.resumed.parsed_by_this_implementation` and
  `--force` never resumes. A resumed bundle carries the run fingerprint an
  uninterrupted run would have and is what an identical later run is served from. The
  state is loaded before `claim_version` runs, because allocating reuses the crashed
  run's number and clears its directory.
- **Nothing in `build_passages` may raise on a property of the document.** Passages
  are built last, so a raise there costs the parse. The splitter cannot split a
  context: a section path that fills `passage_max_tokens` was the first case (handled
  by dropping the Section line), and an author list or a misread title is the same
  failure one level up. `_context_metadata` drops the author list, then all document
  context; `_split_within_budget` drops a block's context when what is left has no
  room, and keeps a block whole and over budget, counted, when not even one character
  fits. The two things that still raise there are properties of the configuration,
  and `_open_run` asks about them before the engine starts.

- **A partial version directory and a running one are indistinguishable from outside, and
  allocation used to delete the difference.** `next_version` returns `max(complete) + 1`,
  so two converts of one document started together both chose the same `v<n>`, and the
  second `shutil.rmtree`'d the first one's in-progress directory on the theory that a
  version without `provenance.json` is a crash. `claim_version` allocates by `mkdir`
  instead -- the directory's creation *is* the claim, so the loser of the race takes the
  next number -- and writes `claim.json` with this host and pid, which is the evidence
  the old code did not have: a claim naming a dead pid on this host is a crashed run and
  its number is reused, anything else is stepped over. A claim from another host counts as
  live, because its pid numbers mean nothing here, and a directory with no claim at all
  predates the file and is treated as abandoned exactly as before. `prune` reads the same
  signal rather than deleting a version a live run is holding. There is still no `--jobs`:
  a batch is parallelised with several processes, which this makes safe.
- **docling's page counter measures work accepted, not work done, and the queue is 100
  pages deep.** `pages_seen` reads the pipeline's page-size map, which its producer thread
  fills as it hands pages to the first stage; the producer only blocks once the queue is
  full, so a document shorter than `queue_max_size` (default 100) is fed in entirely
  within seconds. Measured on a 12-page paper: the count reached 12 of 12 at t=2s and the
  parse ran another 16s. The heartbeat then repeated one fixed sentence -- `all N pages
  read; finishing the last of them` -- for the rest of the parse, which on a 78-page
  review was 2h 22m and read as a stage that had gone silent, and worse, as one that was
  nearly done. The signal that keeps moving is CPU: `_cpu_seconds` (stdlib `os.times`,
  self plus children) is differenced between beats and reported as the measurement it is
  -- `20s CPU in the last 5s` is four cores busy, `0s` is wedged -- which is the question
  anyone watching a multi-hour stage is actually asking, and was previously answerable
  only from `top`. The counter is still used where it means something: past the queue's
  depth the beat carries pages and an ETA. Nothing here introspects further into docling:
  a reachable count of *finished* pages does not exist (`ProcessingResult` is a local in
  `_build_document`, the `RunContext` is not stored on the pipeline, and the queues keep
  no cumulative counters), so the alternative was monkeypatching a model object from a
  heartbeat thread.
- **`auto` is not a record of which device ran, and the device changes the output.**
  Docling's layout detector makes marginally different calls on CUDA than on CPU or MPS,
  and `decide_device` resolves `auto` against what torch can see -- quietly landing on CPU
  when it sees nothing -- so a bundle recording `device: "auto"` says nothing about what
  produced it, and a CUDA bundle was reusable for an MPS run. `engines/docling.resolved_device`
  (the engine seam: it is the only module that may ask docling) feeds
  `run_inputs.engine.device`, so the resolution is in provenance *and* in the fingerprint;
  it is logged once per run and reported by `doctor`, which is where "which box should I run
  this on" gets answered before a corpus is copied to the wrong one. An unusable explicit
  device returns `unavailable: ...` rather than raising -- the same configuration raises
  later from the engine, where a failed conversion is the honest report.
- **`OMP_NUM_THREADS` already caps CPU, and nothing in pdf2md does.** `DoclingEngine`
  builds `AcceleratorOptions` without `num_threads`, which is precisely the condition under
  which docling's own `check_alternative_envvars` reads `DOCLING_NUM_THREADS` or
  `OMP_NUM_THREADS` (default 4). `DOCLING_DEVICE` is the opposite case and is ignored: the
  device *is* passed explicitly, and an init argument beats the environment in
  pydantic-settings. Don't add a `--threads` flag for the first one; don't claim the
  environment variable works for the second.
