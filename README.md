**English** | [Tiếng Việt](README.vi.md)

![ba-ai-os: skills for BAs, POs and PMs in Claude Code, Codex and Antigravity. On a booking request, the word quick is circled in red with the note: how fast?](docs/assets/hero-en.png)

<h1 align="center">ba-ai-os</h1>

<p align="center"><b>Hand your AI a pile of notes and get documents you can pass on.</b><br>Minutes, specs, wireframes, test cases and weekly reports, exported to Word, Excel, PowerPoint and HTML.</p>

<p align="center">
  <img src="https://img.shields.io/badge/license-MIT-d9580b" alt="License: MIT">
  <img src="https://img.shields.io/badge/python-3.11%2B-2456b8" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Claude_Code-172033" alt="Claude Code">
  <img src="https://img.shields.io/badge/Codex-172033" alt="Codex">
  <img src="https://img.shields.io/badge/Antigravity-172033" alt="Antigravity">
</p>

<p align="center"><a href="#no-made-up-answers">See an example</a> · <a href="#what-do-you-have">Pick a task</a> · <a href="#install-once">Install</a> · <a href="sample-project/README.md">Sample project</a></p>

## No made-up answers

A client says: *"We want quick confirmation and some way to handle late cancellations."*

| What AI tends to write | What `ba-ai-os` asks it to write |
|---|---|
| The system confirms within 30 minutes | **Open question:** How fast must we confirm? Nobody has approved a figure |
| The late cancellation fee is 100,000 VND | **Open question:** Is there a late cancellation fee, and how is it calculated? |
| The backlog has no issues | The `owner` column is missing, so unassigned tickets **cannot be assessed** |

A plausible number that nobody approved is the most dangerous thing in a spec. All 10 skills share one set of rules that makes the AI stop and ask. See all [10 AI pitfalls for IT BAs](docs/ba-ai-pitfalls.md).

## What do you have?

You don't need to know how to write prompts. Say what you need in plain language and the AI picks a matching **skill**, a guide that teaches it to do one job properly. The kit is written for Vietnamese teams, so most linked guides are in Vietnamese.

| You have | You get | Skill |
|---|---|---|
| Meeting notes or a transcript | Minutes, what was decided, who does what, what is still open (Word) | `ba-meeting-to-action` |
| A problem and no clear direction | Options A/B/C, what each one costs you, a recommendation with reasons | `ba-discovery-and-options` |
| An approved direction | Requirements, user stories, acceptance criteria, easy-to-miss cases (Word) | `ba-requirement-spec` |
| A client who changed their mind | What is affected, and whether to go, stop or split (Word, Excel) | `ba-change-impact` |
| A spec to hand to developers | Clickable screens, API description, screen-to-data map (Excel) | `ba-api-ui-blueprint` |
| One bug or one idea | One complete draft ticket, checked for duplicates, awaiting your approval | `ba-work-item-intake` |
| A backlog nobody has cleaned up | Items with no owner, no acceptance criteria or no recent update (Excel) | `ba-backlog-audit` |
| Approved acceptance criteria | Test cases, a requirement coverage table, demo data (Excel) | `ba-verify-and-demo` |
| A week of backlog and notes | A weekly report (Word or PowerPoint) | `ba-weekly-status` |
| Earlier project decisions in `.ba-os/` | Local fact recall with IDs, sources and history | `ba-memory` |

![Excel sheet listing tickets with no owner, no acceptance criteria or no recent update, next to an HTML booking wireframe](docs/assets/sample-output.png)

*Real output from the sample project, synthetic data: an Excel backlog audit and a clickable screen.*

<details>
<summary><b>New to these terms?</b></summary>

| Term | Meaning |
|---|---|
| AC | Acceptance criteria: what must be true for the work to count as done |
| ADR | A record of one decision: what was chosen, why, and what was rejected |
| Backlog, ticket | The list of work to do, and one item on it |
| RTM | A table showing which requirements have test cases |
| SLA | A committed time limit, such as a reply within 2 hours |
| SRS, BRD | Software requirements and business requirements documents |
| Token | The unit for text an AI reads and writes. More tokens use more of your quota |
| Wireframe | A rough screen used to agree on the design before coding |

</details>

## Install once

One install covers **Claude Code**, **Codex** and **Antigravity**. You need Python 3.11 or later and no admin rights.

**1. Download:** choose **Code → Download ZIP** and unzip it, or run `git clone https://github.com/phuocptworks/ba-ai-os.git`.

**2. Open a terminal in that folder and run:**

```sh
python3 -B setup.py init --runtime all
python3 -B setup.py sync
python3 -B setup.py doctor
```

On Windows, use `py -3` in place of `python3`. The three commands create a profile, install the kit and check the result.

**Not comfortable with a terminal?** Open the folder in Claude Code, Codex or Antigravity and say: *"Read README.md and install this kit for me. Show me which files you will add first."*

Your own skills and settings stay as they are. To undo the last install, run `python3 -B setup.py rollback --runtime all`. To install for one agent or add your own skills, see the [configuration page](docs/configuration.en.md).

## Try your first prompt

Open Claude Code, Codex or Antigravity in the `ba-ai-os` folder and paste this:

```text
Read sample-project/raw-request.md and sample-project/.ba-os/decisions/ADR-001.md,
write a spec with user stories, acceptance criteria and easy-to-miss cases,
then export Word to local/.
```

The first file is the client's request, the second a decision already made. The request leaves the confirmation time, cancellation fee and technician permissions undecided on purpose. A correct spec lists all three as open questions.

Want to try it without using your AI quota? This command only runs Python on your machine. It audits 12 sample tickets and lists those with no owner, no acceptance criteria or no recent update:

```sh
python3 -B packs/tools/csv-json-tracker/tracker.py audit sample-project/backlog.csv --require owner,acceptance_criteria --as-of 2026-12-14
```

The [HomeCare sample project](sample-project/README.md) has data and suggested prompts for all 10 skills.

## Shared safety rules

- **Nothing made up.** Unconfirmed time limits, owners, deadlines and root causes are marked `TBD` or listed as open questions.
- **Approve before writing.** The AI must show a preview and wait for your approval before writing to an external system.
- **Requirements survive editing.** "Must" does not become "should", and `<= 30 minutes` does not become "about 30 minutes".
- **No clean report on incomplete data.** Missing columns or cut-off pages are reported as not assessable.
- **Facts, assumptions and recommendations stay separate**, so readers know what still needs confirming.

These are instructions for the AI plus checking tools, so review the output before you send it.

## Included tools

These six are installed with the kit. We recommend keeping them, but the skills still work without them and return plain text.

| Sound familiar? | What helps |
|---|---|
| The AI writes well, then you copy it into Word and rebuild every table | [`office-docs`](packs/tools/office-docs/README.md) exports Word with page numbers, Excel with filters and status colors, and 16:9 slides. It also condenses documents before the AI reads them, which saves quota |
| You check hundreds of backlog rows by hand, or the AI skips some and says "all good" | [`csv-json-tracker`](packs/tools/csv-json-tracker/README.md) checks every row and names the exact items with gaps. If a column is missing, it says so |
| The client approves the spec, then sees the screen and says "that's not it" | [`spec-validators`](packs/tools/spec-validators/README.md) builds clickable screens that open offline in a browser. It also catches errors in API files before handoff |
| Your demo is full of "test1" and "abc", or the import fails on table links | [`test-data-factory`](packs/tools/test-data-factory/README.md) exports Vietnamese demo data to SQL, CSV and JSON after checking the links between tables |
| Every new chat starts with explaining the project again | [`local-memory`](packs/tools/local-memory/README.md) keeps status, facts and decisions in the project folder for the AI to read next time |
| You forget which skills exist, where files live, or how to open the memory | [`control-panel`](packs/tools/control-panel/README.md) is a browser panel (in Vietnamese). Tell your agent "Mở bảng điều khiển", then click **Tạo biểu tượng** to add an icon for next time |

### Worth adding

The kit works without these, but they save more effort:

- **Clients send PDFs or old Word and Excel files?** [Microsoft MarkItDown](https://github.com/microsoft/markitdown) lets the AI read `.pdf`, `.doc` and `.xls`.
- **Need to edit the client's own file, or find what changed between two versions?** [Agent Office Toolkit](https://github.com/phuocptworks/agent-office-toolkit) edits existing Office files, reads comments and tracked changes, and compares versions. It needs Rust and Node.js. See [how to enable it](packs/tools/office-docs/README.md#agent-office-toolkit-tùy-chọn).

## Where does your data go?

The Python tools process files on your machine. What you give Claude Code, Codex or Antigravity may be sent to their cloud service, so only share data your company allows.

## Docs and license

[Configuration](docs/configuration.en.md) · [Maintenance](docs/maintenance/README.en.md) · [Skill evals](evals/README.md) · [Optional components](THIRD_PARTY_NOTICES.md)

The code and all 10 skills use the [MIT License](LICENSE).

Local memory bundles one 3.16 MB MIT model and two graph libraries for its browser view; runtime code uses Python stdlib. See [notices](THIRD_PARTY_NOTICES.md).

Open it from the control panel or run `local_memory.py <project> ui` to browse and manage the memory in a browser: 2D and 3D graph, list and search, served only on this machine while the command runs.

Local-memory 2.0 includes semantic recall and history. The BA tuning set scores
18/24; default-threshold XQuAD scores 95.75% / 76.75% / 94.25% (vi/en/unaccented).
Unanswerable-query rejection is 15/42 (35.71%), below the 70% target: inspect
returned candidates and sources. See [measurements and limitations](docs/maintenance/README.en.md#local-memory-20-maintenance).


T-010 remeasurement: the top hit is marked weak for **6/24 answerable questions** and **9/42 unanswerable questions**; empty results are not weak hits. The label requires score <0.43 and meaningful-word coverage <60%; the 0.25 threshold stays unchanged. `--json` is machine-readable: search/list/add keep arrays, context returns a `notice` and `items` object. Verify the sources of all returned data.

## Canonical specs and traceability

Keep each canonical Word, Excel, Markdown or HTML document in a `spec-index.json`
with stable rule/AC IDs, per-rule approval status, versions and optional SHA-256.
Approved changes update the canonical spec before API/UI/tests. Use full trace
for SRS/BRD and CRs, a short approved spec for sizeable features, and skip small
fixes, messages, minutes and weekly reports.

`python3 -B setup.py check-trace --index sample-project/spec-index.json` checks
explicit coverage, IDs, recorded versions/hashes and recorded observations offline.
Unlinked cases are reported separately from missing coverage; a link does not
prove execution. Divergence needs an evidence-based `system_bug`, `spec_stale`
or `undecided` decision. See the [schema, limits and CLI](packs/tools/spec-validators/README.md).
