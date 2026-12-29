"""Prompt tailor_resume v4: v3 plus one rule on how a job title is copied."""

from app.ai.prompts import PromptModule, tailor_resume_v3, tailor_resume_v4

BASE = "# Jordan Avery\n\n## Skills\nRuby on Rails"


def system() -> str:
    return tailor_resume_v4.render(BASE, "Posting", []).system.lower()


def test_the_prompt_is_a_versioned_module_named_v4() -> None:
    assert isinstance(tailor_resume_v4, PromptModule)
    assert tailor_resume_v4.VERSION == "v4"
    assert tailor_resume_v4.render(BASE, "Posting", []).version == "v4"


def test_v4_says_a_title_is_one_unbroken_piece_of_the_base_resume() -> None:
    assert "one unbroken piece of the base resume" in system()


def test_v4_keeps_a_separated_note_as_a_bullet_and_a_list_of_titles_whole() -> None:
    assert "first bullet" in system()
    assert "several titles" in system() and "whole" in system()


def test_v4_is_v3_plus_that_rule_and_nothing_else() -> None:
    v3 = tailor_resume_v3.render(BASE, "Posting", ["go"], ["# Past"])
    v4 = tailor_resume_v4.render(BASE, "Posting", ["go"], ["# Past"])

    assert v4.user == v3.user
    added = set(v4.system.splitlines()) - set(v3.system.splitlines())
    assert len(added) == 1
    assert v4.system.replace(added.pop() + "\n", "") == v3.system
