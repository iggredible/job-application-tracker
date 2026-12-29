"""Prompt tailor_resume v3: v1 plus one rule, never to say what the candidate lacks."""

from app.ai.prompts import PromptModule, tailor_resume, tailor_resume_v3

BASE = "# Jordan Avery\n\n## Skills\nRuby on Rails"


def test_the_prompt_is_a_versioned_module_named_v3() -> None:
    assert isinstance(tailor_resume_v3, PromptModule)
    assert tailor_resume_v3.VERSION == "v3"
    assert tailor_resume_v3.render(BASE, "Posting", []).version == "v3"


def test_v3_says_never_to_say_what_the_candidate_lacks() -> None:
    system = tailor_resume_v3.render(BASE, "Posting", []).system.lower()

    assert "never say what the candidate lacks" in system
    assert "even when an example" in system


def test_v3_is_v1_plus_that_rule_and_nothing_else() -> None:
    v1 = tailor_resume.render(BASE, "Posting", ["go"], ["# Past"])
    v3 = tailor_resume_v3.render(BASE, "Posting", ["go"], ["# Past"])

    assert v3.user == v1.user
    added = set(v3.system.splitlines()) - set(v1.system.splitlines())
    assert len(added) == 1
    assert v3.system.replace(added.pop() + "\n", "") == v1.system
