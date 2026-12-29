"""Prompt tailor_resume v5: v4 plus one rule on keeping the resume's own keyword wording."""

from app.ai.prompts import PromptModule, tailor_resume_v4, tailor_resume_v5

BASE = "# Jordan Avery\n\n## Skills\nRuby on Rails"


def system() -> str:
    return tailor_resume_v5.render(BASE, "Posting", []).system.lower()


def test_the_prompt_is_a_versioned_module_named_v5() -> None:
    assert isinstance(tailor_resume_v5, PromptModule)
    assert tailor_resume_v5.VERSION == "v5"
    assert tailor_resume_v5.render(BASE, "Posting", []).version == "v5"


def test_v5_says_a_keyword_the_base_resume_has_keeps_its_exact_form() -> None:
    assert "already contains" in system()
    assert "exactly that form" in system()


def test_v5_is_v4_plus_that_rule_and_nothing_else() -> None:
    v4 = tailor_resume_v4.render(BASE, "Posting", ["go"], ["# Past"])
    v5 = tailor_resume_v5.render(BASE, "Posting", ["go"], ["# Past"])

    assert v5.user == v4.user
    added = set(v5.system.splitlines()) - set(v4.system.splitlines())
    assert len(added) == 1
    assert v5.system.replace(added.pop() + "\n", "") == v4.system
