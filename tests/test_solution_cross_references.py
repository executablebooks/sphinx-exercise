from bs4 import BeautifulSoup
import pytest


TITLES = {
    "en": ("Solution to", "Exercise"),
    "fr": ("Solution de", "Exercice"),
    "zh_CN": ("解答", "练习"),
}


def read_page(app, docname):
    if app.builder.name == "dirhtml":
        path = app.outdir / docname / "index.html"
    else:
        path = app.outdir / (docname + ".html")
    return BeautifulSoup(path.read_text(encoding="utf8"), "html.parser")


def reference(page, name):
    paragraph = next(
        p for p in page.select("p") if p.get_text().startswith(name + ": ")
    )
    return paragraph.find("a")


@pytest.mark.parametrize(
    "builder,language,parallel",
    [
        ("html", "en", 0),
        ("dirhtml", "fr", 0),
        ("html", "zh_CN", 2),
        ("dirhtml", "en", 2),
    ],
)
def test_solution_reference_titles(make_app, rootdir, builder, language, parallel):
    """A solution's identity must survive cross-document reference resolution (#91)."""
    app = make_app(
        buildername=builder,
        srcdir=rootdir / "test-solutionreferences",
        confoverrides={"language": language},
        parallel=parallel,
    )
    app.build()
    assert not app._warning.getvalue()
    solution, exercise = TITLES[language]

    # References sort both before and after the target document; the target
    # itself also contains same-document and author-explicit references.
    for docname in ("a-refs", "nested/answers", "z-refs"):
        page = read_page(app, docname)
        assert reference(page, "Implicit").get_text() == (
            f"{solution} {exercise} 1 (Vecteurs α — 向量 x^2 bold)"
        )
        assert reference(page, "Unnumbered").get_text() == (
            f"{solution} {exercise} (Another question)"
        )
        assert reference(page, "Explicit").get_text() == "Chosen answer"
        assert reference(page, "Any").get_text() == (
            f"{solution} {exercise} 1 (Vecteurs α — 向量 x^2 bold)"
        )
        assert reference(page, "Explicit any").get_text() == "Chosen answer"
        assert reference(page, "Exercise").get_text() == f"{exercise} 1"
        assert reference(page, "Section").get_text() == "Ordinary section"
        assert reference(page, "Python").get_text() == "answer_two()"
        assert reference(page, "External")["href"] == (
            "https://example.invalid/nested/answers.html#answer-one"
        )
        uri = (
            app.builder.get_relative_uri(docname, "nested/answers")
            if docname != "nested/answers"
            else ""
        )
        assert reference(page, "Implicit")["href"] == uri + "#Answer-One"
        assert reference(page, "Explicit")["href"] == uri + "#Answer-One"
        assert reference(page, "Any")["href"] == uri + "#Answer-One"

    # Resolving a solution reference must not consume the exercise's subtitle
    # or its inline math/formatting, nor change the solution's exercise link.
    answers = read_page(app, "nested/answers")
    title = answers.select_one("#Answer-One .admonition-title")
    assert title.select_one(".math")
    assert title.select_one("strong").get_text() == "bold"
    assert title.find("a")["href"] == (
        app.builder.get_relative_uri("nested/answers", "nested/questions")
        + "#question-one"
    )


def test_solution_reference_cached_environment(make_app, rootdir):
    """Rewriting from cached doctrees must recompute titles without stale mutations."""
    app = make_app(buildername="html", srcdir=rootdir / "test-solutionreferences")
    app.build()
    questions = app.srcdir / "nested" / "questions.rst"
    questions.write_text(
        questions.read_text(encoding="utf8").replace("Vecteurs α", "Revised α"),
        encoding="utf8",
    )
    app.build(force_all=True)
    assert not app._warning.getvalue()
    for docname in ("a-refs", "nested/answers", "z-refs"):
        page = read_page(app, docname)
        for role in ("Implicit", "Any"):
            assert reference(page, role).get_text() == (
                "Solution to Exercise 1 (Revised α — 向量 x^2 bold)"
            )


@pytest.mark.sphinx("latex", testroot="solutionreferences", freshenv=True)
def test_solution_reference_latex(app):
    """LaTeX keeps solution captions and author-supplied text across chapters."""
    app.build()
    assert not app._warning.getvalue()
    tex = (app.outdir / "references.tex").read_text(encoding="utf8")
    assert tex.count("Chosen answer") == 6
    assert tex.count("Solution to Exercise 1 (Vecteurs") == 7
    assert "Solution to Exercise (Another question)" in tex


@pytest.mark.sphinx(
    "html",
    testroot="solutionreferences",
    freshenv=True,
    confoverrides={"exercise_style": "solution_follow_exercise"},
)
def test_solution_reference_follow_exercise(app):
    app.build()
    # This fixture intentionally keeps questions and answers in separate
    # documents, so the existing order validator reports that layout.
    for docname in ("a-refs", "nested/answers", "z-refs"):
        page = read_page(app, docname)
        assert reference(page, "Implicit").get_text() == "Solution"
        assert reference(page, "Any").get_text() == "Solution"
        assert reference(page, "Unnumbered").get_text() == "Solution"
        assert reference(page, "Explicit").get_text() == "Chosen answer"


def test_hidden_solution_reference(make_app, rootdir):
    srcdir = rootdir / "test-solutionreferences"
    answers = srcdir / "nested" / "answers.rst"
    with answers.open("a", encoding="utf8") as stream:
        stream.write(
            "\n.. solution:: question-one\n"
            "   :label: hidden-answer\n"
            "   :hidden:\n\n"
            "   Hidden answer.\n\n"
            "Hidden: :ref:`hidden-answer`.\n"
        )
    app = make_app(buildername="html", srcdir=srcdir)
    app.build()
    warning = app._warning.getvalue()
    assert "hidden-answer" in warning
    assert "undefined label" in warning or "title or caption not found" in warning
    page = read_page(app, "nested/answers")
    assert page.select_one("#hidden-answer") is None
    assert "Hidden answer." not in page.get_text()


def test_any_reference_winners(make_app, rootdir):
    """Native any-role precedence and ambiguity diagnostics must be preserved."""
    srcdir = rootdir / "test-solutionreferences"
    (srcdir / "Answer-One.rst").write_text(
        "A separate document\n===================\n", encoding="utf8"
    )
    (srcdir / "nested/Answer-One.rst").write_text(
        "A separate document\n===================\n", encoding="utf8"
    )
    with (srcdir / "index.rst").open("a", encoding="utf8") as stream:
        stream.write("   Answer-One\n   nested/Answer-One\n")
    with (srcdir / "nested/questions.rst").open("a", encoding="utf8") as stream:
        stream.write("\n.. py:class:: other_answer\n")
    with (srcdir / "references.inc").open("a", encoding="utf8") as stream:
        stream.write(
            "\nMixed: :any:`answer_two`.\n\n"
            "Mixed explicit: :any:`Chosen mixed <answer_two>`.\n\n"
            "Python only: :any:`other_answer`.\n"
        )
    app = make_app(buildername="html", srcdir=srcdir)
    app.build()
    warning = app._warning.getvalue()
    assert "more than one target found" in warning
    assert ":doc:" in warning and ":std:ref:" in warning and ":py:func:" in warning
    for docname in ("a-refs", "nested/answers", "z-refs"):
        page = read_page(app, docname)
        assert reference(page, "Any").get_text() == "A separate document"
        assert reference(page, "Any")["href"] == app.builder.get_relative_uri(
            docname,
            "nested/Answer-One" if docname == "nested/answers" else "Answer-One",
        )
        assert reference(page, "Explicit any").get_text() == "Chosen answer"
        assert reference(page, "Implicit").get_text() == (
            "Solution to Exercise 1 (Vecteurs α — 向量 x^2 bold)"
        )
        assert reference(page, "Mixed").get_text() == (
            "Solution to Exercise (Another question)"
        )
        assert reference(page, "Mixed explicit").get_text() == "Chosen mixed"
        assert reference(page, "Python only").get_text() == "other_answer"
