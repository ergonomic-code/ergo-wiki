from ..model.rules import Rule, Rules


def format_rule(rule: Rule) -> str:
    prefix = rule.marker + " "
    return prefix + rule.text.replace("\n", "\n" + " " * len(prefix))


def format_rules(rules: Rules, scope: str) -> str:
    return scope + " Rules:\n" + "\n".join(map(format_rule, rules.items))
