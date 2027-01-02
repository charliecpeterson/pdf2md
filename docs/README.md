# docs/

## Current

| | |
|---|---|
| [options.md](options.md) | every `convert` flag, which PDF wants which, and worked recipes |
| [output-format.md](output-format.md) | what a bundle contains — the `FORMAT_VERSION` contract |
| [reader-and-scan-checks.md](reader-and-scan-checks.md) | citation checks, table passage fidelity and a controlled three-model scan comparison |
| [book-and-ocr-probes.md](book-and-ocr-probes.md) | visual and text retrieval, cited answers, book warning placement, PaddleOCR-VL 1.8 and MinerU 4.5.6 |
| [january-2027-checks.md](january-2027-checks.md) | Marker 2.2, Docling 2.159 and PaddleOCR-VL as a second table reader, each against what it would replace |
| [answer-support.md](answer-support.md) | how to check quoted text and numbered excerpts, with two local models compared on identical passages |
| [visual-and-paired.md](visual-and-paired.md) | when source images help, how to retrieve evidence for two claims and what happens when a passage is missing |
| [linked-evidence.md](linked-evidence.md) | retrieving a figure or equation and its discussion together on six new papers |
| [reference-validation.md](reference-validation.md) | checking section numbers, conflicting references and retrieval on six more papers |
| [caption-retrieval.md](caption-retrieval.md) | recovering detached figure captions and testing which discussion passages a reserved result displaces |
| [integer-equation-labels.md](integer-equation-labels.md) | locating integer equation numbers when the same digits occur in the formula |
| [reader-study.md](reader-study.md) | timed reader comparison, task orders, offline recorder and scoring key |
| [module-map.md](module-map.md) | what each module owns and why |
| [gotchas/](gotchas/) | rules learned the hard way, one file per area, each with its measurement |
| [methods.md](methods.md) | how each behaviour is measured, and against what |
| [known-limits.md](known-limits.md) | what this does not do well |
| [qa-corpus.md](qa-corpus.md) | the labelled corpus and where to keep it |
| [accuracy-improvement-notes.md](accuracy-improvement-notes.md) | candidate accuracy work, and what has been measured and rejected |
| [accuracy-confidence-roadmap.md](accuracy-confidence-roadmap.md) | proposed next experiments, informed by the September 2026 research review |
| [missing-content-pilot.md](missing-content-pilot.md) | completed omission pilot, provenance fix, fresh source labels, and non-promotion decision |
| [scan-omission-pilot.md](scan-omission-pilot.md) | read-only second-reader experiment on known scan omissions, source review, and limits |
| [scan-evaluation-protocol.md](scan-evaluation-protocol.md) | frozen fresh-scan sources, detector policy, human review budget, and decision rules |
| [scan-evaluation.md](scan-evaluation.md) | seven-page human review ready from 23 fresh scan pages; labels and accuracy decision pending |
| [omission-evaluation-protocol.md](omission-evaluation-protocol.md) | frozen source selection, sampling, and acceptance rules for the fresh omission evaluation |
| [figure-to-text.md](figure-to-text.md) | how a chart becomes data, tier by tier |
| [dense-numeric-tables.md](dense-numeric-tables.md) | the hardest table case, and what is known about it |
| [public-release-plan.md](public-release-plan.md) | what has to happen before this repo is public, and what has been done |

## results/

The JSON a measurement produced, kept beside the document that cites it. Each is
named for its harness and its date, because a number without a run behind it
cannot be re-derived. `scripts/README.md` says which harness writes which.

## archive/

Completed workstreams: the record of a measurement that is finished, kept because
the conclusion is still cited and the method is how it was reached.

| | |
|---|---|
| [archive/PROJECT_PLAN.md](archive/PROJECT_PLAN.md) | the original rationale and decision log |
| [archive/quality-and-ingestion-plan.md](archive/quality-and-ingestion-plan.md) | the 2026 quality, performance and ingestion workstream |
| [archive/engine-bakeoff.md](archive/engine-bakeoff.md), [archive/bakeoff-results.md](archive/bakeoff-results.md) | how Docling was chosen and MinerU scoped |
| [archive/olmocr-bench-predictions.md](archive/olmocr-bench-predictions.md) | the benchmark that put Marker behind an opt-in flag |
| [archive/blind-v3-result.md](archive/blind-v3-result.md) | the blind corpus run |
| [archive/scan-degradation-benchmark.md](archive/scan-degradation-benchmark.md) | how table reading degrades as a scan gets worse |
| [archive/agent-benchmark.md](archive/agent-benchmark.md) | whether an agent can answer questions from a bundle |

Nothing here is deleted when it is finished. A rejected approach is the most
expensive kind of knowledge this project has, and `docs/gotchas/` is full of rules
that only make sense next to the measurement that produced them.
