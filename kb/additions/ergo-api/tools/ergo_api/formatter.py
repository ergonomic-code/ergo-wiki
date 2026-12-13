from .formatting.comments import restore_comments
from .formatting.endpoints import format_endpoint
from .formatting.rules import format_rules
from .formatting.types import format_type
from .model.document import Document, Model
from .model.endpoints import Endpoint
from .model.rules import Rules


def format_model(model: Model) -> str:
    prefix = "Model " + model.name + " ="
    definition = format_type(model.type)
    separator = "\n" if definition.startswith("{") else " "
    text = prefix + separator + definition
    if model.rules is not None:
        text += "\n\n" + format_rules(model.rules, "Model")
    return text


def format_document(document: Document) -> str:
    declarations = []
    for declaration in document.declarations:
        if isinstance(declaration, Model):
            declarations.append(format_model(declaration))
        elif isinstance(declaration, Endpoint):
            declarations.append(format_endpoint(declaration))
        elif isinstance(declaration, Rules):
            declarations.append(format_rules(declaration, "API"))
        else:
            raise TypeError(f"Неизвестное объявление ErgoApi: {type(declaration).__name__}")
    return restore_comments("\n\n".join(declarations) + "\n", document.comments)
