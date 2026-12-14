# The prompts of the coders

A coder annotates one task of one run in two stages, with three requests: the final pipeline, the self-review that
ends the first stage, and the creation process. Each request is a system message and a user message
(`madilens/requests.py`). The system message is `system_prompt.md`. The user message is `user_message.md` filled in:
the run's trace view (for the final pipeline a cut that shows what the use case gives and which skill files the agent
read, for the creation process the whole view), the run's final files, the file of the task from
`annotation_schema/coders/phase_files/`, the coder's own earlier answer where the request builds on one, and the text
of the request.

| File | Content |
|---|---|
| `system_prompt.md` | The system message: what the coder annotates and how. |
| `user_message.md` | The frame of the user message. |
| `stage_1_final_pipeline.md` | The final pipeline: segment the final code into functional units and classify each of them. |
| `stage_1_self_review.md` | The self-review: the coder checks its own list against five questions and returns the corrected list. |
| `stage_2_creation_process.md` | The creation process: the versions of functional units that the agent replaced or dropped. |

The two subfolders hold the parts that these texts include:

| File | Content |
|---|---|
| `checklists/segmentation.md`, `checklists/segmentation_<task>.md` | The segmentation rules for all tasks and for each task. |
| `checklists/technique.md` | The choice of the technique, or that none fits. |
| `checklists/written_decision_logic.md` | What counts as agent-written decision logic: hard-coded values, written rules and the features of a learned model. |
| `checklists/no_functional_unit.md` | For each task, the code that is no functional unit. |
| `parts/trace_view_heads.md`, `parts/final_files_head.md` | The heads of the trace view and of the final files. |
| `parts/earlier_answer.md` | How the coder's earlier answer is introduced. |
| `parts/worked_examples.md` | Worked examples. |
| `parts/corrective_turn.md` | The corrective turn: the problems that the checker found, sent back to the coder. |
| `parts/settings.json` | The cut of the trace view and, for each task, the kinds of parts that the self-review asks about. |

Placeholders are written `{{name}}`. A file split into `@@ key` blocks holds one text per key. A reference such as
`[master @R1]` becomes the line of rule R1 in `annotation_schema/coders/schema.md` when a request is built.
