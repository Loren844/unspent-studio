import pytest
from studio_core.merge import merge_hand_edit
from studio_core.schema import Project, Scene


def make(*scenes: tuple[str, str]) -> Project:
    return Project(
        id="p",
        title="P",
        scenes=[
            Scene(id=scene_id, order=order, narration=text)
            for order, (scene_id, text) in enumerate(scenes, start=1)
        ],
    )


def content(project: Project) -> list[tuple[str, str]]:
    return [(scene.id, scene.narration) for scene in project.scenes]


BASE = (("s1", "one"), ("s2", "two"), ("s3", "three"))


@pytest.mark.parametrize(
    ("by_hand", "in_app", "expected"),
    [
        pytest.param(
            (("s1", "ONE"), *BASE[1:]),
            (*BASE[:2], ("s3", "THREE")),
            (("s1", "ONE"), ("s2", "two"), ("s3", "THREE")),
            id="both rewrite different scenes",
        ),
        pytest.param(
            (("s1", "ONE"), *BASE[1:]),
            (*BASE, ("s4", "four")),
            (("s1", "ONE"), *BASE[1:], ("s4", "four")),
            id="the app adds a scene",
        ),
        pytest.param(
            (BASE[0], ("s4", "by hand"), *BASE[1:]),
            (*BASE, ("s4", "in the app")),
            (BASE[0], ("s5", "by hand"), *BASE[1:], ("s4", "in the app")),
            id="both add a scene under the same id",
        ),
        pytest.param(BASE[:2], BASE, BASE[:2], id="removed by hand"),
        pytest.param(BASE, BASE[1:], BASE[1:], id="removed in the app"),
        pytest.param(
            (("s1", "rewritten"), *BASE[1:]),
            BASE[1:],
            (("s1", "rewritten"), *BASE[1:]),
            id="removed in the app but rewritten by hand",
        ),
        pytest.param(BASE[::-1], BASE, BASE[::-1], id="reordered by hand"),
        pytest.param(BASE, BASE[::-1], BASE[::-1], id="reordered in the app"),
    ],
)
def test_both_sides_keep_their_changes(
    by_hand: tuple[tuple[str, str], ...],
    in_app: tuple[tuple[str, str], ...],
    expected: tuple[tuple[str, str], ...],
) -> None:
    merged = merge_hand_edit(make(*BASE), make(*by_hand), make(*in_app))
    assert content(merged.project) == list(expected)
    assert [scene.order for scene in merged.project.scenes] == list(range(1, len(expected) + 1))
    assert merged.conflicts == []


def test_a_field_changed_on_both_sides_is_reported() -> None:
    merged = merge_hand_edit(make(("s1", "a")), make(("s1", "b")), make(("s1", "c")))
    assert content(merged.project) == [("s1", "b")]
    assert merged.conflicts == ["scene s1 narration"]
