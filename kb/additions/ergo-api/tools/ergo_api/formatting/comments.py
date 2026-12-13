import re

from ..model.comments import Comment
from ..parsing.scanner import scan


def restore_comments(text: str, comments: tuple[Comment, ...]) -> str:
    lexemes = tuple(token for token in scan(text) if token.significant)
    offset_change = 0
    for comment in comments:
        if comment.standalone:
            offset = lexemes[comment.anchor].start if comment.anchor < len(lexemes) else len(text) - offset_change
        else:
            offset = lexemes[comment.anchor - 1].end
        offset += offset_change
        if not comment.standalone:
            # Keep separators and nullable/query markers before the comment.
            while offset < len(text) and text[offset] in ',&?':
                offset += 1
            if text.startswith(' |', offset):
                offset += 2
        line_start = text.rfind('\n', 0, offset) + 1
        prefix = text[line_start:offset]
        indentation = re.match(r'[ \t]*', prefix)[0]
        if comment.standalone:
            insertion = ('' if not prefix.strip() else '\n' + indentation) + comment.text + '\n' + indentation
        else:
            suffix = text[offset:].split('\n', 1)[0]
            insertion = ' ' + comment.text + ('\n' + indentation if suffix.strip() else '')
        text = text[:offset] + insertion + text[offset:]
        offset_change += len(insertion)
    return text
