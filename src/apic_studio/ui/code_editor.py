import builtins
import keyword

from PySide6.QtCore import QRegularExpression, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QKeyEvent,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextDocument,
)
from PySide6.QtWidgets import QPlainTextEdit, QWidget


def _format(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
    fmt = QTextCharFormat()
    fmt.setForeground(QColor(color))
    if bold:
        fmt.setFontWeight(QFont.Weight.Bold)
    fmt.setFontItalic(italic)
    return fmt


class PythonHighlighter(QSyntaxHighlighter):
    KEYWORD = _format("#cc7832", bold=True)
    BUILTIN = _format("#8888c6")
    SELF = _format("#94558d", italic=True)
    DEFINITION = _format("#ffc66d")
    DECORATOR = _format("#bbb529")
    NUMBER = _format("#6897bb")
    STRING = _format("#6a8759")
    COMMENT = _format("#808080", italic=True)

    IN_SINGLE_TRIPLE = 1
    IN_DOUBLE_TRIPLE = 2

    def __init__(self, document: QTextDocument):
        super().__init__(document)

        keywords = sorted((set(keyword.kwlist) | set(keyword.softkwlist)) - {"_"})
        names = sorted(
            n for n in dir(builtins) if not n.startswith("_") and n not in keywords
        )

        self._rules = [
            (self._words(keywords), 0, self.KEYWORD),
            (self._words(names), 0, self.BUILTIN),
            (QRegularExpression(r"\b(self|cls)\b"), 0, self.SELF),
            (QRegularExpression(r"\b(?:def|class)\s+(\w+)"), 1, self.DEFINITION),
            (QRegularExpression(r"^\s*@[\w.]+"), 0, self.DECORATOR),
            (
                QRegularExpression(
                    r"\b(?:0[xX][0-9a-fA-F_]+|0[bB][01_]+|0[oO][0-7_]+"
                    r"|\d[\d_]*\.?[\d_]*(?:[eE][+-]?\d+)?j?)\b"
                ),
                0,
                self.NUMBER,
            ),
        ]

        self._string = QRegularExpression(
            r"[rRbBuUfF]{0,2}(\"(?:[^\"\\]|\\.)*\"?|'(?:[^'\\]|\\.)*'?)"
        )
        self._triple = {
            self.IN_SINGLE_TRIPLE: "'''",
            self.IN_DOUBLE_TRIPLE: '"""',
        }

    @staticmethod
    def _words(words: list[str]) -> QRegularExpression:
        return QRegularExpression(r"\b(?:" + "|".join(words) + r")\b")

    def highlightBlock(self, text: str) -> None:
        for pattern, group, fmt in self._rules:
            it = pattern.globalMatch(text)
            while it.hasNext():
                match = it.next()
                self.setFormat(
                    match.capturedStart(group), match.capturedLength(group), fmt
                )

        self.setCurrentBlockState(0)
        self._highlight_strings_and_comments(text)

    def _highlight_strings_and_comments(self, text: str) -> None:
        pos = 0
        state = self.previousBlockState()

        if state in self._triple:
            pos = self._close_triple(text, 0, state)
            if pos < 0:
                return

        while pos < len(text):
            char = text[pos]

            if char == "#":
                self.setFormat(pos, len(text) - pos, self.COMMENT)
                return

            if char in "'\"":
                start = self._prefix_start(text, pos)
                quote = text[pos : pos + 3]
                if quote in ("'''", '"""'):
                    state = (
                        self.IN_SINGLE_TRIPLE
                        if quote == "'''"
                        else self.IN_DOUBLE_TRIPLE
                    )
                    end = self._close_triple(text, pos + 3, state, start)
                    if end < 0:
                        return
                    pos = end
                    continue

                match = self._string.match(text, pos)
                length = match.capturedEnd() - pos if match.hasMatch() else 1
                self.setFormat(start, pos + length - start, self.STRING)
                pos += length
                continue

            pos += 1

    def _prefix_start(self, text: str, quote_pos: int) -> int:
        start = quote_pos
        while start > 0 and quote_pos - start < 2 and text[start - 1] in "rRbBuUfF":
            start -= 1
        if start > 0 and (text[start - 1].isalnum() or text[start - 1] == "_"):
            return quote_pos
        return start

    def _close_triple(
        self, text: str, search_from: int, state: int, start: int | None = None
    ) -> int:
        start = search_from if start is None else start
        end = text.find(self._triple[state], search_from)
        if end < 0:
            self.setFormat(start, len(text) - start, self.STRING)
            self.setCurrentBlockState(state)
            return -1

        end += 3
        self.setFormat(start, end - start, self.STRING)
        return end


class CodeEditor(QPlainTextEdit):
    INDENT = "    "

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        font = QFont("Consolas")
        font.setStyleHint(QFont.StyleHint.Monospace)
        self.setFont(font)
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(self.INDENT))
        self.setMinimumSize(560, 320)
        self.highlighter = PythonHighlighter(self.document())

    def keyPressEvent(self, e: QKeyEvent):
        if e.key() == Qt.Key.Key_Tab and not e.modifiers():
            self.insertPlainText(self.INDENT)
            return
        super().keyPressEvent(e)
