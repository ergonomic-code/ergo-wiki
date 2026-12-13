from ..model.rules import Rules
from .types import indent


def format_rules(rules: Rules, scope: str) -> str:
    return scope + " Rules:\n" + "\n".join("- " + rule.text.replace("\n", "\n" + indent(1)) for rule in rules.items)
