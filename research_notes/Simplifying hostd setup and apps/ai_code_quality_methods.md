# Methods for making a largely AI-written codebase reliable and simpler (applied to hostd)

Scope: what the data says about AI-generated code quality, which practices reduce bugs, how to simplify, how to work with AI assistants without regressions, and an assessment of hostd (measured 2026-12-18 on the working tree at commit 0eea64e plus uncommitted changes). Research done 2026-12-18; older data is marked with its year.

## 1. What research and industry data say about defects, duplication and churn in AI-generated code

### Takeaway
All the sources point the same way, but they disagree on how big the effect is. AI assistance goes with more duplicated code and less refactoring (GitClear), more delivery instability (DORA 2024 and 2025), more issues per PR (CodeRabbit: 1.7x), and a security flaw rate of about 25-45% in generated snippets (Pearce, Fu, Veracode). The DORA framing is the one to act on: AI amplifies the engineering system it lands in. Small batches, strong version control and tests decide whether the result is a net gain. Several of the most-quoted numbers come from vendor studies with weak methods (Uplevel, CodeRabbit, GitClear), so treat their exact sizes as soft.

### Cited Findings
**Duplication and refactoring (GitClear)**
- GitClear's 2025 report (published Feb 2025, data 2020-2024) analysed 211M changed lines. Code blocks with 5 or more duplicated lines rose 8x during 2024. "Moved" lines, GitClear's stand-in for refactoring, fell from 24.1% (2020) to 9.5% (2024). Copy/pasted lines rose from 8.3% to 12.3% and passed moved lines for the first time — [DevClass summary](https://www.devclass.com/ai-ml/2025/02/20/ai-is-eroding-code-quality-states-new-in-depth-report/1626250); [Rob Bowley summary](https://blog.robbowley.net/2025/02/17/gitclears-latest-report-indicates-genai-is-having-a-negative-impact-on-code-quality/)
- GitClear's 2026 follow-up, "The Maintainability Gap", covers 623M changes from 2023 to 2026. Against 2022 levels, cross-file function calls (a sign of reuse) are down 35%, refactoring line moves down 70%, and legacy-code maintenance down 74%. Duplication reached a record 73 duplicated lines per 1,000 changed. Moved code went from 21% (2022) to 13% (2023) to 3.8% (2026 YTD) — [GitClear 2026](https://www.gitclear.com/the_ai_code_quality_maintainability_gap)
- Caveats: the data is correlational, not attribution per line. "Moved" captures only one kind of refactoring. GitClear's own pages are inconsistent (one gives copy/paste as 18% against 12.3% elsewhere). GitClear sells code-analytics tooling — [dev.to critique](https://dev.to/gabrielanhaia/copy-paste-overtook-refactoring-in-gitclears-data-agents-need-boundaries-up-front-3bc5); [GitClear research index](https://www.gitclear.com/recent_ai_developer_productivity_code_quality_research)

**Delivery stability (Google DORA)**
- DORA 2024 (older data): each 25% increase in AI adoption went with a 1.5% decrease in delivery throughput and a 7.2% decrease in delivery stability — [InfoQ on DORA 2025](https://www.infoq.com/news/2025/09/dora-state-of-ai-in-dev-2025); [TechTarget](https://techtarget.com/it-infrastructure/news/366631712/Google-DORA-Software-delivery-caught-up-to-AI-coding-tools)
- DORA 2025, "State of AI-assisted Software Development" (~5,000 respondents, 90% use AI): AI adoption now improves throughput, "however, it still increases delivery instability" (instability = change failure rate and rework). DORA ties this to larger changes: "larger changes are slower and more prone to creating instability". It tested "fail fast, fix fast" and found instability still hurts product performance and burnout. Only about 3% report "high trust" in AI output — [InfoQ](https://www.infoq.com/news/2025/09/dora-state-of-ai-in-dev-2025); [Scrum.org summary](https://www.scrum.org/resources/blog/dora-report-2025-summary-state-ai-assisted-software-development); [IT Revolution](https://itrevolution.com/articles/ais-mirror-effect-how-the-2025-dora-report-reveals-your-organizations-true-capabilities/)
- The DORA AI Capabilities Model (Sept 2025) names seven capabilities that amplify AI's benefits. Two apply to a solo developer: "strong version control practices" ("more crucial than ever" given AI's code volume, with rollback as a safety net) and "working in small batches" ("especially powerful in an AI-assisted environment") — [Google Cloud blog](https://cloud.google.com/blog/products/ai-machine-learning/introducing-doras-inaugural-ai-capabilities-model)
- DORA 2026: no new annual survey report was found. DORA published "ROI of AI-Assisted Software Development" (April 2026), which says AI amplifies existing strengths (solid tests, small PRs) and weaknesses (fragile tests, poorly documented architecture). It describes a J-curve: value dips before it rises — [InfoQ May 2026](https://www.infoq.com/news/2026/05/dora-roi-ai-assisted-dev-report/); [dora.dev](https://dora.dev/insights/balancing-ai-tensions/)

**Defects per change**
- CodeRabbit (Dec 2025), 470 open-source PRs (320 AI-co-authored, 150 "presumed human"): 10.83 issues per AI PR against 6.45 per human PR (1.7x). Critical issues 1.4x, logic/correctness 1.75x, maintainability 1.64x, security 1.57x, performance problems such as excessive I/O ~8x, XSS 2.74x. AI did better on spelling (1.76x fewer issues) and testability (1.32x fewer). Caveats: vendor of an AI review tool, small sample, AI/human labels inferred — [CodeRabbit](https://www.coderabbit.ai/blog/state-of-ai-vs-human-code-generation-report); [The Register](https://www.theregister.com/2025/12/17/ai_code_bugs/)
- Uplevel (2024, older data; ~800 developers, 351 with Copilot and 434 without): 41% more bugs in PRs after Copilot access, and no change in cycle time or throughput. Strongly criticised: a two-page report, measures access rather than use, vendor marketing — [DevOps.com](https://devops.com/study-finds-no-devops-productivity-gains-from-generative-ai); [Jason St-Cyr critique](https://jasonstcyr.com/2024/10/09/does-github-copilot-actually-raise-bugs-in-code-by-41/)
- METR randomized controlled trial (July 2025; 16 experienced OSS developers, 246 tasks, mature repos, early-2025 tools such as Cursor with Claude 3.5/3.7): developers were 19% slower with AI (CI +2% to +39%) but believed they were 20% faster. The lesson for hostd is that self-perception is an unreliable measure — [METR](https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/)

**Security (peer-reviewed and vendor)**
- Pearce et al., "Asleep at the Keyboard?" (IEEE S&P 2022; older data, 2021 Copilot): 89 CWE-Top-25 scenarios and 1,689 programs; about 40% were vulnerable (39.33% of top suggestions) — [arXiv 2108.09293](https://arxiv.org/pdf/2108.09293)
- Fu et al., "Security Weaknesses of Copilot-Generated Code in GitHub Projects" (ACM TOSEM 34(8), 2025): about 30% of 733 real-world AI-generated snippets had security weaknesses (29.5% of Python, 24.2% of JS, 43 CWE categories; the per-language figures come from a secondary summary) — [ACM DL](https://dl.acm.org/doi/10.1145/3716848); [cubic.dev summary](https://www.cubic.dev/blog/ai-code-security)
- Veracode GenAI Code Security Report (July 2025, updated Oct 2025): more than 100 LLMs on 80 CWE-prone tasks introduced OWASP-Top-10 vulnerabilities in 45% of cases. Larger and newer models were not measurably safer. Java was worst (~72%); XSS and log injection failed in 86-88% of cases (secondary figures) — [BusinessWire](https://www.businesswire.com/news/home/20250730694951/en/AI-Generated-Code-Poses-Major-Security-Risks-in-Nearly-Half-of-All-Development-Tasks-Veracode-Research-Reveals); [Veracode](https://www.veracode.com/resources/analyst-reports/2025-genai-code-security-report/)
- Package hallucination: Spracklen et al. (USENIX Security 2025) generated 576k samples from 16 LLMs. Of 2.23M recommended packages, 19.7% did not exist (Python 15.8%, JS 21.3%), giving 205k unique fake names, often repeated, which enables "slopsquatting" — [arXiv 2406.10279](https://arxiv.org/html/2406.10279v1); [USENIX PDF](https://www.usenix.org/system/files/usenixsecurity25-spracklen.pdf)

### Inferences
- The defects these studies find are the kind that behaviour tests, static analysis and reviewing small diffs catch: logic and correctness errors, duplication, insecure defaults and invented dependencies. That makes cheap automatic gates the highest-leverage defence.
- For a solo developer, the main risk is DORA's "larger changes → instability" mechanism plus GitClear's "duplicate rather than reuse" pattern. Both are under the developer's direct control through batch size and explicit "reuse/delete first" instructions.
- None of the per-PR or snippet numbers describe today's agentic tools on a well-tested repo. The studies mostly use 2023-2025 models.

### Gaps
- No rigorous, independent study was found that measures defect rates of late-2026 agentic coding (Claude Code, Codex-style agents) in repos that have strong test gates. Most numbers are snippet-level or come from vendors.
- The Google paper "Does mutation testing improve testing practices?" (ICSE 2021) was found, but its exact finding on real bugs was not verified.

## 2. Practices that most reduce bugs in AI-assisted codebases

### Takeaway
The evidence is strongest for two things: checks the agent can run on its own (tests, linters, type checks wired in as gates), and working in small batches. Next come tests that check behaviour and whose strength is measured, using property-based tests, fuzzing, golden tests and mutation testing rather than raw coverage. Then dependency minimisation and supply-chain checks, since about 20% of LLM-suggested packages are hallucinated. Spec-first contracts and short written decision records help mainly because they give the AI context it cannot infer.

### Cited Findings
- Anthropic's Claude Code guidance: "Give Claude something it can run that comes back pass or fail." Without such a check, "that makes you the test suite". It says to ask for evidence (the command run and its output), not "all tests pass" — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- The same guidance splits instructions into non-deterministic ones (prompt, CLAUDE.md, skills) and deterministic ones (hooks, deny rules, CI). "If something has to happen every time, make it a hook, a deny rule, or a managed setting." A `Stop` hook that exits 2 sends Claude back to work while a check fails — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- Bug fixes should start from a reproduction. The guide's example prompt says "write a failing test that reproduces it, then fix it" — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- AI reviewers over-report findings: "A reviewer that's asked to find problems will always find something. If you fix every finding, you end up with extra abstraction layers and tests for cases that can't happen." The guide says to review against a spec and "skip style" — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- Test-first with AI: commit the tests separately before the implementation, because the model will sometimes change tests to make them pass, and the separate commit makes that visible in the diff — [DataCamp](https://www.datacamp.com/tutorial/claude-code-best-practices); [community summary](https://rosmur.github.io/claudecode-best-practices/)
- Mutation testing measures how strong a test suite is. Google runs diff-based mutation testing in code review for thousands of engineers, and mutant suppression rules raised the share of mutants developers found useful from 15% to 89% — [State of Mutation Testing at Google (ICSE-SEIP 2018)](https://research.google/pubs/state-of-mutation-testing-at-google/); [Practical Mutation Testing at Scale](https://arxiv.org/pdf/2102.11378)
- Meta's ACH (FSE 2025) uses an LLM to generate targeted mutants and then tests that kill them. Engineers accepted 73% of the generated tests. Mutation-guided generation killed 12-15% of mutants, against 2.0-2.4% for coverage-guided generation (TestGen-LLM) on the same classes. The point is to ask the AI to kill mutants, not to raise coverage — [arXiv 2501.12862](https://arxiv.org/pdf/2501.12862); [Meta Engineering](https://engineering.fb.com/2025/09/30/security/llms-are-the-key-to-mutation-testing-and-better-compliance/)
- Go mutation tooling: gremlins (go-gremlins/gremlins) is the actively maintained option. It supports `--diff` (only code a change touched), runs only the mutants your tests reach, and is still 0.x. zimmski/go-mutesting has not been updated since 2024, and its forks are dormant or moving (quality-gates/mutago) — [gremlins](https://github.com/go-gremlins/gremlins); [gremlins docs](https://gremlins.dev/latest/); [tool survey](https://illumination-k.dev/en/techblog/post/ba9eb27a-e56c-4e44-924f-4b921ef3e222)
- Go native fuzzing (since 1.18) runs through `go test -fuzz`. Its limits: no corpus minimisation or merge, and no direct OSS-Fuzz support. The older go-fuzz found "tens of bugs" in the Go standard library (2015, older data) — [golang/go#50192](https://github.com/golang/go/issues/50192); [lnd#7452](https://github.com/lightningnetwork/lnd/issues/7452); [Cloudflare](https://blog.cloudflare.com/dns-parser-meet-go-fuzzer)
- Package hallucination (19.7%) means every new dependency an AI proposes needs checking, and a small, pinned dependency set limits exposure — [Spracklen et al.](https://arxiv.org/html/2406.10279v1)
- DORA's small-batch finding has a cost: small batches slightly reduce the individual productivity gain, "which suggests part of AI's productivity boost comes from generating large amounts of code" — [IT Revolution](https://itrevolution.com/articles/ais-mirror-effect-how-the-2025-dora-report-reveals-your-organizations-true-capabilities/)

### Inferences
Priority order for a solo AI-assisted project, from the evidence above:
1. **Deterministic gates the agent runs itself**: one `make check`-style command, a Stop hook, and CI that blocks a release when it fails.
2. **Small batches**, so each AI change is reviewable and can be rolled back.
3. **Behaviour-level tests with measured strength**: property-based tests (rapid for Go, Hypothesis for Python) for invariants, fuzzing for parsers, golden tests for rendered output, and mutation testing on changed code to catch tests that assert nothing.
4. **Static analysis**: Go with golangci-lint (staticcheck, errcheck and govet are defaults in v2), govulncheck and optionally gosec. Python with ruff plus a type checker (mypy or pyright). Bash with shellcheck.
5. **Dependency minimisation** and review of any new import.
6. **Contracts and decision records**: an OpenAPI or schema checked in CI, plus short records of why decisions were made, so the AI does not undo them.

### Gaps
- No controlled study was found that compares these practices head-to-head on defect rates in AI-written code. The ranking above is inferred from DORA correlations, Google/Meta industrial reports and vendor guidance.

## 3. Simplification methods

### Takeaway
The data shows AI tilts codebases toward adding and duplicating rather than moving and reusing (GitClear). That makes deletion and reuse something to schedule and measure on purpose. Tools exist to measure it: Go's `deadcode` (RTA-based unreachable-function finder), complexity linters, duplication detectors, and `vulture` for Python. Replacing custom code with platform primitives shrinks what has to be tested. No quantitative study of that was found; the case rests on arguments and practitioner reports.

### Cited Findings
- `deadcode` (golang.org/x/tools/cmd/deadcode, Go blog, Dec 2023) uses Rapid Type Analysis from main entry points to report unreachable functions. `-test` also counts test binaries as entry points, and `-whyLive` explains why a function is kept. It cannot see functions called only from assembly or through go:linkname — [Go blog: deadcode](https://go.dev/blog/deadcode)
- GitClear 2026: cross-file function calls fell 35% and refactoring moves fell 70% since 2022, which the report calls a "maintainability gap". The authors' and commentators' advice is to give agents boundaries and reuse targets up front — [GitClear 2026](https://www.gitclear.com/the_ai_code_quality_maintainability_gap); [dev.to](https://dev.to/gabrielanhaia/copy-paste-overtook-refactoring-in-gitclears-data-agents-need-boundaries-up-front-3bc5)
- DORA 2026 ROI report: "When AI increases code volume without a proportional verification layer, the team pays for it later" (secondary summary) — [kodus.io summary](https://kodus.io/en/dora-accelerate-state-of-devops/)
- Claude Code guidance on CLAUDE.md and hooks applies the same principle: keep the instruction and config surface small ("If you ever find yourself at forty of them, most are probably preferences") — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)

### Inferences
- Useful metrics to track over time: lines of non-test code per feature, the count from `deadcode -test`, duplication (golangci `dupl`), function complexity (golangci `gocognit`/`gocyclo`/`funlen`, which can be enabled as warnings rather than gates), the insertion-to-deletion ratio in git, and the direct dependency count.
- Platform-primitive substitution means systemd units, timers, sandboxing and socket activation; Podman Quadlet for containers; and Caddy for TLS and reverse proxy instead of custom code. Each removes code paths hostd would otherwise have to test, but the gain has to be judged case by case.
- Fewer binaries and privilege boundaries mean fewer interfaces to keep in sync. hostd ships hostd, hostctl, hostd-setup and hostd-admin.

### Gaps
- No peer-reviewed data was found that quantifies defect reduction from swapping custom code for platform primitives such as systemd or Quadlet. The standard argument is that defects scale with code size.
- No sources were collected on scc, gocyclo or vulture; these are standard tools and their behaviour was not researched here.

## 4. Structuring work with AI assistants to avoid regressions

### Takeaway
Anthropic's late-2026 guidance comes down to four points. Tell the model only what it cannot see, in a short CLAUDE.md. Give it a pass/fail check and ask for evidence. Enforce rules that have no exceptions with hooks or CI, not prose. Write a spec first and review against it, with a fresh-context reviewer and "skip style".

### Cited Findings
- CLAUDE.md should hold only "what Claude couldn't work out from the code itself": the exact test, lint and typecheck commands (including how to run one test), and decisions that are not in the repo. "The single most useful line in your CLAUDE.md is the command that runs [your check]." — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- Spec first: have Claude interview you into a `SPEC.md`, then build in a fresh session and review the diff against SPEC.md with a subagent — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- Vague prompts are an anti-pattern. "fix the login bug" should become "...write a failing test that reproduces it, then fix it" — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- `/code-review` reviews the diff in a fresh subagent that has not seen the conversation — [Claude Code best practices](https://code.claude.com/docs/en/best-practices)
- The TDD workflow the community agrees on: write failing tests, commit them, implement, and do not edit the tests during implementation — [rosmur summary](https://rosmur.github.io/claudecode-best-practices/); [DataCamp](https://www.datacamp.com/tutorial/claude-code-best-practices)
- DORA: 21% of respondents keep AI prompts in version control, and frequent commits plus strong rollback improve results with AI — [IT Revolution](https://itrevolution.com/articles/ais-mirror-effect-how-the-2025-dora-report-reveals-your-organizations-true-capabilities/)

### Inferences
- For hostd, rules with no exceptions (the generated files stay in sync, coverage floors, lint) are already in CI. A Claude Code `Stop` hook that runs a fast subset (go vet, the go test package being changed, ruff) would move enforcement into the session itself.
- Because the developer works alone, "review" means an AI reviewer with fresh context plus reading the diff yourself. Keeping commits small, as the existing commit log already does, makes the diff readable.

### Gaps
- Anthropic gives no quantitative data on how much these practices reduce regressions.

## 5. hostd specifically: what it already uses, what it lacks, and measurements

### Takeaway
hostd already has an unusually strong quality harness for a solo project: golangci-lint v2 plus govulncheck, race-enabled shuffled tests, per-package coverage floors enforced in CI, a check that generated files match their source (OpenAPI and CLI docs), fuzz targets, rapid in use, golden-image tests for the Qt shell in a pinned container, shellcheck, ruff, idempotent-install tests in a container, and a real-VM end-to-end test (QEMU and KVM, install, reboot, update, rollback). The gaps:
- no CLAUDE.md/AGENTS.md giving the agent the check commands
- no Python type checking
- no mutation testing
- only 4 fuzz targets and 1 property-test file
- no complexity or duplication linters
- no security linter (gosec)
- no decision-record practice
- deadcode is not run in CI (though the code is currently almost free of dead code)
- code grows about 4 lines added for every line deleted

### Cited Findings (repo observations, read-only, 2026-12-18)
- **Size**:
  - Go: 39,001 lines of non-test code and 25,642 lines of test code (331 files, 58 packages).
  - Python: 10,775 lines, of which 4,481 are tests.
  - QML: 2,002 lines. Shell: 1,723 lines.
  - scc and cloc are not installed; counts are from wc -l.
- **Largest files**: deploy/install.go 1,324 lines, core/engine.go 900, sdk/manifest.go 751, deploy/addons.go 708, modules/display/actions.go 677, core/api/api.go 672.
- **Tests**:
  - 627 Go `Test*` functions and 313 Python `test_*` methods.
  - 4 `Fuzz*` targets (`make fuzz` runs them for 30s each and is not in CI).
  - `pgregory.net/rapid` is a direct dependency but is used in only 1 file (core/engine_prop_test.go).
  - goleak is used for goroutine-leak checks; there are 8 golden/testdata directories.
- **Static analysis**:
  - `.golangci.yml` (v2) enables bodyclose, errorlint, gocritic, misspell, nilerr, noctx, revive, unconvert, unparam and usestdlibvars on top of the v2 defaults (errcheck, govet, ineffassign, staticcheck, unused), with gofmt and goimports as formatters.
  - Not enabled: gosec, gocognit/gocyclo/funlen, dupl.
  - govulncheck runs in `make lint`. Tools are pinned through `tools/go.mod` (`go tool -modfile=tools/go.mod`).
- **`go vet ./...`**: clean (exit 0, about 12 s).
- **`deadcode` (x/tools v0.50.0)**:
  - Without `-test` it reports 113 lines, almost all test helpers: internal/clock/fake.go, internal/testutil, the evdevtest and dbusxtest packages.
  - With `-test` only 2 functions are unreachable: `internal/client/client.go:174 Client.Resources` and `sdk/kit/kit.go:184 EventDef.Type`.
  - Real dead-code candidates seen without `-test`: `internal/ids` Parse/HasPrefix, `internal/paths.DataHome`, `internal/evdev.DeviceInfoFor`, `internal/execx Func.Run`, and the `core/locks.go` keyLocks.waiting/size functions, which are used only by tests.
  - deadcode at x/tools v0.40.0 panicked on this code base, so a recent version is needed.
- **Python**:
  - ruff (E, F, W, B, I, UP, SIM, RUF), py_compile and unittest run in `make lint-scripts` and in CI.
  - No mypy or pyright, and no Hypothesis.
- **Shell**: shellcheck `-S warning` runs on a listed set of scripts. test/shell/live.sh and test/shell/try.sh are not in the list. Newly added add-ons whose hook.sh matches the glob are covered.
- **CI (.github/workflows/ci.yml)** has three jobs:
  - test: make lint, check-generated, test -race -shuffle, build, cover against floors
  - scripts: shellcheck, ruff, Python tests, redocly OpenAPI lint, mkdocs --strict
  - shell: Qt screen tests and golden images in a container

  Releases ("edge" and tags) need all three to pass. They are signed (SHA256SUMS.sig), and actions are pinned by SHA. e2e.yml runs `make test-e2e`; its trigger was not checked.
- **Coverage floors** (scripts/coverage-floors.txt): 80% by default and 85% for core/..., modules/... and deploy. Each exception has a written reason.
- **Contract-first**: docs/openapi.json is generated from code and checked for freshness in CI, then linted with redocly. This is code-first with a checked contract, not spec-first.
- **Dependencies**: 17 direct Go modules and 56 in total, which is small. Notable: modernc.org/sqlite (pure Go), cobra, godbus, go-systemd and fsnotify.
- **AI-workflow files**: there is no CLAUDE.md, AGENTS.md or .claude/ directory in the repo. A root plan.md (48 lines) and docs/design.md exist. There is no ADR directory.
- **Churn**: the whole history is 304 commits since 2026-10-06. Over the last 90 days there were 125,728 insertions against 31,576 deletions, about 4:1. Most-changed files: design/plan.md (55 commits), Makefile (47), internal/daemon/daemon.go (44), modules/apps/instances.go (34), modules/display/module.go (33). Commit messages are descriptive, so counting "fix" commits (9 of 304) is not a reliable bug measure.

### Inferences (prioritised recommendations for hostd)
1. **Add a short CLAUDE.md** of about 15 lines: `make lint test`, how to run one Go test or one Python test file, `make lint-scripts`, `make test-shell` for UI changes, `make generate` after API changes, "bug fix = failing test first", "prefer deleting/reusing; no new dependency without asking". Optionally add a `Stop` hook running `go vet` plus the tests of the changed packages. This is cheap, and it is Anthropic's highest-value recommendation.
2. **Mutation testing on changed code** with gremlins `--diff` in core/ and modules/, run locally or as a weekly CI job that does not block. It finds tests that execute code but assert nothing, which line-coverage floors cannot detect and which is a known failure of AI-written tests.
3. **More property and fuzz tests where invariants matter.** rapid is already a dependency. Targets: the reconcile engine and locks, manifest and TOML parsing (sdk/manifest.go, internal/tomlx), the deploy and install state machine, and the evdev/HID parsers (fuzz). Run `make fuzz` with a short FUZZTIME in a nightly CI job.
4. **Python type checking** with pyright or mypy in basic mode on hostd_shell and the add-on helpers. 10.8k lines of Python have no type checker, while the Go side gets one from the compiler.
5. **Add `deadcode -test ./...` to CI**, failing on new entries. Then delete or justify the two unreachable functions and the test-only production helpers.
6. **Complexity and duplication signals**: enable `gocognit`, `dupl` and maybe `gosec` in golangci, either with thresholds or new-code-only (`issues.new-from-rev`), so the four-to-one growth is visible. Make splitting or simplifying deploy/install.go (1,324 lines) and core/engine.go a goal.
7. **Decision records**: a `docs/decisions/` folder of one-paragraph records ("why systemd and not X", "why Quadlet", "why one daemon"). These are the "decisions not in the repo" that the CLAUDE.md guidance says an agent cannot infer, and they stop agents re-litigating settled choices.
8. **Schedule deletion passes**: for example, every N feature commits, ask the AI for "find code to delete or consolidate" with deadcode output and a duplication report, then review the result as a small PR.
9. **Lint coverage**: add test/shell/*.sh to the shellcheck list, and consider globbing all shell scripts instead of listing them.

### Gaps
- The full golangci-lint run, the e2e job's trigger and frequency, and the current CI pass rate were not checked (no network or gh calls were made against the repo).
- gocyclo, scc, vulture, mypy and pyright are not installed locally, so complexity and Python dead-code numbers were not measured.
- No historical bug-rate data for hostd exists in the repo (there is no issue tracker export), so the effect of any practice on hostd's own defect rate cannot be estimated.
