from pathlib import Path

import sphinx.addnodes as sphinx_nodes
from sphinx.transforms.post_transforms import SphinxPostTransform
from sphinx.util import logging
from sphinx.builders.latex import LaTeXBuilder
from docutils import nodes as docutil_nodes

from ._compat import findall
from .utils import get_node_number, find_parent
from .nodes import (
    exercise_enumerable_node,
    solution_node,
    exercise_title,
    exercise_subtitle,
    solution_title,
    is_exercise_node,
    exercise_latex_number_reference,
)

logger = logging.getLogger(__name__)


def build_reference_node(app, target_node):
    """
    Builds a docutil.nodes.reference object
    to a given target_node.
    """
    refuri = app.builder.get_relative_uri(
        app.env.docname, target_node.get("docname", "")
    )
    refuri += "#" + target_node.get("label")
    reference = docutil_nodes.reference(
        "",
        "",
        internal=True,
        refuri=refuri,
        anchorname="",
    )
    return reference


class UpdateReferencesToEnumerated(SphinxPostTransform):
    """
        Updates all :ref: to :numref: if used when referencing
        an enumerated exercise node.
    ]"""

    default_priority = 5

    def run(self):
        if not hasattr(self.env, "sphinx_exercise_registry"):
            return

        for node in findall(self.document, sphinx_nodes.pending_xref):
            if node.get("reftype") != "numref":
                target_label = node.get("reftarget")
                if target_label in self.env.sphinx_exercise_registry:
                    target = self.env.sphinx_exercise_registry[target_label]
                    target_node = target.get("node")
                    if isinstance(target_node, exercise_enumerable_node):
                        # Don't Modify Custom Text
                        if node.get("refexplicit"):
                            continue
                        node["reftype"] = "numref"
                        # Get Metadata from Inline
                        inline = node.children[0]
                        classes = inline["classes"]
                        if "std-ref" in classes:
                            classes.remove("std-ref")
                        classes.append("std-numref")
                        # Construct a Literal Node
                        literal = docutil_nodes.literal()
                        literal["classes"] = classes
                        literal.children += inline.children
                        node.children[0] = literal


class ResolveTitlesInExercises(SphinxPostTransform):
    """
    Resolve Titles for Exercise Nodes and Enumerated Exercise Nodes
    for:
        1. Numbering
        2. Formatting Title and Subtitles into docutils.title node
    """

    default_priority = 20

    def resolve_title(self, node):
        title = node.children[0]
        if isinstance(title, exercise_title):
            updated_title = docutil_nodes.title()
            if isinstance(node, exercise_enumerable_node):
                # Numfig (HTML) will use "Exercise %s" so we just need the subtitle
                if self.app.builder.format == "latex":
                    # Resolve Title
                    node_number = get_node_number(self.app, node, "exercise")
                    title_text = self.app.config.numfig_format["exercise"] % node_number
                    updated_title += docutil_nodes.Text(title_text)
                updated_title["title"] = self.app.config.numfig_format["exercise"]
            else:
                # Use default text "Exercise"
                updated_title += title.children[0]
            # Parse Custom Titles
            if len(title.children) > 1:
                subtitle = title.children[1]
                if isinstance(subtitle, exercise_subtitle):
                    updated_title += docutil_nodes.Text(" (")
                    for child in subtitle.children:
                        updated_title += child
                    updated_title += docutil_nodes.Text(")")
            updated_title.parent = title.parent
            node.children[0] = updated_title
        node.resolved_title = True
        return node

    def run(self):
        if not hasattr(self.env, "sphinx_exercise_registry"):
            return

        for node in findall(self.document, is_exercise_node):
            node = self.resolve_title(node)


# Solution Nodes


def solution_title_parts(app, node, exercise_node):
    """Read the caption parts without resolving or changing either node."""
    entry_text = node.get("title")
    if app.config.exercise_style == "solution_follow_exercise":
        return entry_text, "", None

    title = exercise_node.children[0]
    reference_text = " " + title.children[0].astext()
    if isinstance(exercise_node, exercise_enumerable_node):
        reference_text += " " + get_node_number(app, exercise_node, "exercise")
    subtitle = (
        title.children[1]
        if len(title.children) > 1 and isinstance(title.children[1], exercise_subtitle)
        else None
    )
    return entry_text, reference_text, subtitle


def resolve_solution_title(app, node, exercise_node):
    """
    Resolve Titles for Solution Nodes for:

        1. Numbering of Target Exercise Nodes
        2. Formatting Title and Subtitles into docutils.title node
        3. Ensure mathjax is triggered for pages that include path
           in titles inherited from Exercise Node

    Caption parts are shared with reference resolution.
    """

    title = node.children[0]
    if isinstance(title, solution_title):
        entry_title_text, updated_title_text, subtitle = solution_title_parts(
            app, node, exercise_node
        )

        # New Title Node
        updated_title = docutil_nodes.title()

        # Check if exercise_style is set to "solution_follow_exercise"
        if app.config.exercise_style == "solution_follow_exercise":
            # Simple title: just "Solution" without reference to exercise
            updated_title += docutil_nodes.Text(entry_title_text)
            node["title"] = entry_title_text
        else:
            # Link the exercise in the full solution title.
            wrap_reference = build_reference_node(app, exercise_node)
            wrap_reference += docutil_nodes.Text(updated_title_text)

            # Parse Custom Titles from Exercise
            if subtitle is not None:
                wrap_reference += docutil_nodes.Text(" (")
                for child in subtitle.children:
                    if isinstance(child, docutil_nodes.math):
                        # Ensure mathjax is loaded for pages that only contain
                        # references to nodes that contain math
                        domain = app.env.get_domain("math")
                        domain.data["has_equations"][app.env.docname] = True
                    wrap_reference += child.deepcopy()
                wrap_reference += docutil_nodes.Text(")")

            # Build the title with entry text + hyperlinked reference
            updated_title += docutil_nodes.Text(entry_title_text)
            updated_title += wrap_reference
            node["title"] = entry_title_text + updated_title_text

        updated_title.parent = title.parent
        node.children[0] = updated_title
    node.resolved_title = True
    return node


class ResolveTitlesInSolutions(SphinxPostTransform):
    default_priority = 21

    def run(self):
        if not hasattr(self.env, "sphinx_exercise_registry"):
            return

        # Update Solution Directives
        for node in findall(self.document, solution_node):
            target_label = node.get("target_label")
            try:
                target = self.env.sphinx_exercise_registry[target_label]
                target_node = target.get("node")
                node = resolve_solution_title(self.app, node, target_node)
            except Exception:
                if isinstance(self.app.builder, LaTeXBuilder):
                    docname = find_parent(self.app.builder.env, node, "section")
                else:
                    try:
                        docname = self.app.builder.current_docname
                    except AttributeError:
                        docname = self.env.docname  # for builder such as JupyterBuilder that don't support current_docname
                docpath = self.env.doc2path(docname)
                path = str(Path(docpath).with_suffix(""))
                msg = f"undefined label: {target_label}"
                logger.warning(msg, location=path, color="red")
                return


class ResolveLinkTextToSolutions(SphinxPostTransform):
    """Track implicit solution captions through Sphinx's native resolution."""

    default_priority = 9  # Before Sphinx's ReferencesResolver (10).

    def run(self):
        registry = getattr(self.env, "sphinx_exercise_registry", {})
        labels = self.env.get_domain("std").labels
        for node in findall(self.document, sphinx_nodes.pending_xref):
            is_ref = node.get("refdomain") == "std" and node.get("reftype") == "ref"
            is_any = not node.get("refdomain") and node.get("reftype") == "any"
            if not (is_ref or is_any) or node.get("refexplicit"):
                continue
            # The any role preserves case; the standard domain lowercases it
            # when trying its ref candidate.
            label = labels.get(node.get("reftarget", "").lower())
            if label is None:
                continue
            docname, labelid, _ = label
            target = registry.get(labelid, {}).get("node")
            if (
                not isinstance(target, solution_node)
                or target.get("docname") != docname
            ):
                continue
            exercise = registry.get(target.get("target_label"), {}).get("node")
            if exercise is None:
                continue  # Leave missing targets to the existing diagnostic.

            # References can precede the target document, and writers can run
            # in parallel. Read caption parts without resolving shared nodes.
            entry, reference, subtitle = solution_title_parts(
                self.app, target, exercise
            )
            caption = entry + reference
            if subtitle is not None:
                caption += " (" + subtitle.astext() + ")"
            # An any reference may instead select a document or another domain.
            # Keep its original content and explicitness for native resolution,
            # including ambiguity warnings, and carry our caption outside it.
            wrapper = docutil_nodes.inline(sphinx_exercise_solution_caption=caption)
            node.replace_self(wrapper)
            wrapper += node


class ApplySolutionReferenceCaptions(SphinxPostTransform):
    """Fill captions only for references won by the standard ref resolver."""

    default_priority = 11  # After Sphinx's ReferencesResolver (10).

    def run(self):
        for wrapper in findall(self.document, docutil_nodes.inline):
            caption = wrapper.get("sphinx_exercise_solution_caption")
            if caption is None:
                continue
            if len(wrapper) == 1 and isinstance(wrapper[0], docutil_nodes.reference):
                reference = wrapper[0]
                if (
                    reference
                    and isinstance(reference[0], docutil_nodes.Element)
                    and "std-ref" in reference[0].get("classes", [])
                ):
                    inline = reference[0]
                    inline.clear()
                    inline += docutil_nodes.Text(caption)
            wrapper.replace_self(wrapper.children)


class UpdateReferencesToEnumeratedInLatex(SphinxPostTransform):
    """Use the exercise labels expected by the LaTeX writer."""

    default_priority = 22
    formats = ("latex",)

    def run(self):
        if not hasattr(self.env, "sphinx_exercise_registry"):
            return

        # Update numbered exercise references.
        for node in findall(self.document, docutil_nodes.reference):
            refid = node.get("refid")
            if refid in self.env.sphinx_exercise_registry:
                target = self.env.sphinx_exercise_registry[refid]
                target_node = target.get("node")
                if isinstance(target_node, exercise_enumerable_node):
                    new_node = exercise_latex_number_reference()
                    new_node.parent = node.parent
                    new_node.attributes = node.attributes
                    for child in node.children:
                        new_node += child
                    node.replace_self(new_node)
