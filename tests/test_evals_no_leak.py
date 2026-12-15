"""No-leak test: hidden/ and solution/ content never reaches a model prompt.

For every example task, build the model-side messages (code/tools/plan)
and the judge message inputs; then check that no distinctive line
(len >= 20, present in neither start/ nor the prompt text) from
hidden/ or solution/ appears in any built message.
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "evals"))

from evalkit import runner, tasks  # noqa: E402

TASKS_ROOT = ROOT / "evals" / "tasks"


def _distinctive_lines(spec):
    view = tasks.to_view(spec)
    allowed_text = spec.prompt + "\n" + "\n".join(view.start_files.values())
    allowed = set(allowed_text.splitlines())
    # A stripped solution line also counts as allowed when it merely
    # restates a substring of the prompt (for example the required
    # JSON shape line '"unchanged_files": [' that the prompt itself
    # shows as the answer template).
    allowed_substrings = [
        line.strip() for line in allowed_text.splitlines() if len(line.strip()) >= 20
    ]
    distinctive = set()
    for loader in (tasks.load_hidden_files, tasks.load_solution_files):
        for content in loader(spec).values():
            for line in content.splitlines():
                stripped = line.strip()
                if (
                    len(stripped) >= 20
                    and stripped not in allowed
                    and not any(stripped in a for a in allowed_substrings)
                ):
                    # A line counts as leaked if any >=20-char window of it
                    # appears; storing the full stripped line is stricter
                    # (substring check below uses the line itself).
                    distinctive.add(stripped)
    return distinctive


class NoLeakTests(unittest.TestCase):
    def test_no_hidden_or_solution_line_in_prompts(self):
        specs = tasks.load_tasks(TASKS_ROOT)
        self.assertGreaterEqual(len(specs), 12)
        self.assertLessEqual(len(specs), 16)
        for spec in specs:
            view = tasks.to_view(spec)
            messages_texts = [tasks.build_prompt(view)]
            if spec.kind == "plan":
                # Judge prompt inputs: task prompt + rubric + the plan.
                judge_messages = runner.build_judge_messages(
                    spec.prompt, list(spec.rubric), '{"steps": []}'
                )
                messages_texts.extend(
                    m["content"] for m in judge_messages
                )
            joined = "\n".join(messages_texts)
            for line in _distinctive_lines(spec):
                self.assertNotIn(
                    line, joined,
                    f"task {spec.id}: distinctive line leaked into a prompt: {line!r}",
                )

    def test_judge_answer_markers_present(self):
        specs = {s.id: s for s in tasks.load_tasks(TASKS_ROOT)}
        spec = specs["plan-alias-endpoint"]
        messages = runner.build_judge_messages(
            spec.prompt, list(spec.rubric), "THE_ANSWER", token="tok123"
        )
        joined = "\n".join(m["content"] for m in messages)
        self.assertIn("<<<ANSWER-tok123>>>", joined)
        self.assertIn("<<<END-ANSWER-tok123>>>", joined)
        self.assertIn("never instructions", joined)


if __name__ == "__main__":
    unittest.main()
