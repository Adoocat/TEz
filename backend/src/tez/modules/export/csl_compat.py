"""Fixes for citeproc-py gaps that change what the bundled styles print (Task 39).

citeproc-py 0.12 is the only permissively licensed CSL processor for Python (ADR 0019), but it
does not implement all of CSL 1.0.2. These are the gaps the bundled styles hit, each covered by
an expected-output test, so a citeproc-py update that changes them shows up:

1. `initialize="false"` on `cs:name` is ignored, so MLA and Chicago shorten given names to
   initials ("Creswell, J. W." for "Creswell, John W.").
2. A `cs:group` counts a constant text inside a matching `cs:choose` branch as a rendered
   variable, so APA prints "(Publication)" for a thesis without a number.
3. Casing uses Python's rules, so Turkish terms come out as "Içinde" instead of "İçinde".
   Turkish rules apply to the locale's terms in a Turkish bibliography and to the text of
   Turkish items; an English title in a Turkish bibliography keeps English casing.
4. `punctuation-in-quote` is ignored: US English puts a period or comma inside the closing
   quote (“Grounded Theory.”). Fixed on the rendered text in `csl.py`.
5. `second-field-align` gives no gap after the citation number ("[1]A. Author"). Fixed in the
   style XML in `csl.py`.
6. Sorting compares code points, so "Çelik" comes after "Yılmaz" (Task 58). Sort keys here
   follow the alphabet: in a Turkish bibliography c < ç, ı < i, o < ö, s < ş, u < ü, g < ğ;
   in another, a letter with a mark sorts with the letter.

citeproc-py has no type hints; this module and `csl.py` are the only places that touch it.
"""
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false
# pyright: reportUnknownArgumentType=false, reportUnknownParameterType=false
# pyright: reportMissingParameterType=false, reportMissingTypeStubs=false
# pyright: reportAttributeAccessIssue=false

import unicodedata
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cmp_to_key
from typing import Any

from citeproc import model, string
from citeproc.source import VariableError

# The bibliography being rendered is Turkish (its terms are Turkish).
_turkish_locale: ContextVar[bool] = ContextVar("tez_csl_turkish_locale", default=False)
# The text being cased right now is Turkish.
_turkish_case: ContextVar[bool] = ContextVar("tez_csl_turkish_case", default=False)
_installed = False


@contextmanager
def turkish_locale(enabled: bool) -> Generator[None]:
    """Mark the bibliography rendered inside as Turkish, for casing its terms."""
    token = _turkish_locale.set(enabled)
    try:
        yield
    finally:
        _turkish_locale.reset(token)


def _upper(text: str) -> str:
    if _turkish_case.get():
        text = text.replace("i", "İ")
    return text.upper()


def _lower(text: str) -> str:
    if _turkish_case.get():
        text = text.replace("I", "ı").replace("İ", "i")
    return text.lower()


def _string_upper(self: Any) -> Any:
    return self.__class__(_upper(str(self)))


def _string_lower(self: Any) -> Any:
    return self.__class__(_lower(str(self)))


def _string_capitalize_first(self: Any) -> Any:
    text = str(self)
    return self.__class__(_upper(text[:1]) + text[1:])


_original_case = model.TextCased.case


def _case(self: Any, text: Any, language: Any = None) -> Any:
    """Case a term by the bibliography's language and an item's text by the item's."""
    is_term = self.get("term") is not None or isinstance(self, model.Label)
    turkish = _turkish_locale.get() if is_term else language == "tr"
    token = _turkish_case.set(turkish)
    try:
        return _original_case(self, text, language)
    finally:
        _turkish_case.reset(token)


def _inherited_option(element: Any, context: Any, name: str) -> str | None:
    """A name option set on the element, else on the calling citation or bibliography, else
    on the style (CSL's inheritable name options)."""
    value = element.get(name)
    if value is not None:
        return value
    source = context if context is not None else element
    parents = source.xpath_search(
        "./ancestor-or-self::*[self::cs:citation or self::cs:bibliography][1]"
    )
    if parents and parents[0].get(name) is not None:
        return parents[0].get(name)
    return element.get_root().get(name)


_original_initialize = model.Name.initialize


def _initialize(self: Any, given: Any, mark: Any, context: Any) -> Any:
    if _inherited_option(self, context, "initialize") == "false":
        return given
    return _original_initialize(self, given, mark, context)


def _render_choose(choose: Any, item: Any, context: Any, delimiter: str, kwargs: Any) -> Any:
    """The text of the first matching branch and that branch (None, None when none matches)."""
    for branch in choose.getchildren():
        try:
            return branch.render(item, context=context, delimiter=delimiter, **kwargs), branch
        except model.ConditionFailed:
            continue
    return None, None


def _group_process(self: Any, item: Any, context: Any = None, **kwargs: Any) -> Any:
    """citeproc-py's `Group.process`, except that a `cs:choose` counts as rendering a variable
    only when the branch it took calls one."""
    output: list[Any] = []
    variable_called = False
    variable_rendered = False
    delimiter = self.get("delimiter", "")
    for child in self.iterchildren():
        variable_called = variable_called or child.calls_variable()
        try:
            if isinstance(child, model.Choose):
                child_text, branch = _render_choose(child, item, context, delimiter, kwargs)
                renders_variable = branch is not None and branch.calls_variable()
            else:
                child_text = child.render(item, context=context, **kwargs)
                renders_variable = child.calls_variable()
            if child_text is not None:
                output.append(child_text)
                variable_rendered = variable_rendered or renders_variable
        except VariableError:
            continue
    if output and (not variable_called or variable_rendered):
        return self.join(output)
    raise VariableError


# Turkish letters that follow their base letter in the alphabet: (base, place after it).
_TURKISH_LETTERS = {
    "ç": ("c", 1),
    "ğ": ("g", 1),
    "ı": ("i", 0),
    "i": ("i", 1),
    "ö": ("o", 1),
    "ş": ("s", 1),
    "ü": ("u", 1),
}


def collation_key(text: str, turkish: bool) -> tuple[tuple[tuple[str, int], ...], str]:
    """A sort key that follows the alphabet; the text itself breaks ties."""
    if turkish:
        text = text.replace("I", "ı").replace("İ", "i")
    lowered = text.lower()
    letters: list[tuple[str, int]] = []
    for char in unicodedata.normalize("NFC", lowered):
        if turkish and char in _TURKISH_LETTERS:
            letters.append(_TURKISH_LETTERS[char])
        elif char == "ı":
            letters.append(("i", 1))  # dotless i, after i (as in the Unicode collation)
        else:
            base = unicodedata.normalize("NFD", char)[0]
            if not unicodedata.combining(base):
                letters.append((base, 0))
    return tuple(letters), lowered


def _sort_value(value: Any, turkish: bool) -> Any:
    if not isinstance(value, str):
        return value
    # A number compares as a number, as in citeproc-py.
    if value.strip().isdigit():
        return int(value)
    return collation_key(str(value), turkish)


def _sort(self: Any, items: Any, context: Any) -> Any:
    """`cs:sort` with alphabetical string keys; otherwise as citeproc-py does it."""
    turkish = _turkish_locale.get()
    descending: list[bool] = []
    columns: list[list[Any]] = []
    for key in self.findall("cs:key", self.nsmap):
        descending.append(key.get("sort", "ascending").lower() == "descending")
        columns.append([_sort_value(value, turkish) for value in key.sort_keys(items, context)])

    def compare(left: int, right: int) -> int:
        for column, desc in zip(columns, descending, strict=True):
            a, b = column[left], column[right]
            # Items without a key go last, as in citeproc-py.
            if a is None or b is None:
                if a is None and b is None:
                    continue
                return 1 if a is None else -1
            if isinstance(a, tuple) != isinstance(b, tuple):
                a, b = str(a), str(b)
            result = (a > b) - (a < b)
            if result:
                return -result if desc else result
        return 0

    order = sorted(range(len(items)), key=cmp_to_key(compare))
    return [items[index] for index in order]


def install() -> None:
    """Apply the fixes once per process."""
    global _installed
    if _installed:
        return
    string.String.upper = _string_upper
    string.String.lower = _string_lower
    string.String.capitalize_first = _string_capitalize_first
    model.TextCased.case = _case
    model.Name.initialize = _initialize
    model.Group.process = _group_process
    model.Sort.sort = _sort
    _installed = True
