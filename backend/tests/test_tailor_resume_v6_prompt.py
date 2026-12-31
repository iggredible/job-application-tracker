"""Prompt tailor_resume v6: v5 plus the stories and the rules for them."""

from app.ai.prompts import tailor_resume_v6

BASE = "# Jordan Avery\n\n## Skills\nRuby on Rails"
STORY = "[STORY-3] A cache\nEmployer: Coldline\nI added Redis."


def render():
    return tailor_resume_v6.render(BASE, "Posting", ["go"], ["a past one"], [STORY])


def test_the_prompt_is_named_v6_and_sends_the_stories() -> None:
    prompt = render()

    assert prompt.version == "v6"
    assert f"<stories>\n{STORY}\n</stories>" in prompt.user
    assert f"<base_resume>\n{BASE}\n</base_resume>" in prompt.user


def test_v6_no_longer_says_the_base_resume_is_the_only_source() -> None:
    assert "the only source of facts" not in render().system


def test_v6_merges_same_achievements_replaces_only_when_clearly_more_relevant() -> None:
    system = render().system

    assert "same achievement" in system
    assert "keep the base resume's numbers" in system
    assert "clearly more relevant" in system
    assert "no limit on the number of bullets" in system


def test_v6_states_the_story_rules() -> None:
    system = render().system

    assert "same employer" in system
    assert "base resume's version" in system
    assert "summary" in system.lower()
