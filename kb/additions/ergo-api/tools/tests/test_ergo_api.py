import json
import subprocess
import sys
from itertools import permutations
from pathlib import Path

import pytest


TOOLS = Path(__file__).resolve().parents[1]
ERGO_API = TOOLS.parent
CLI = TOOLS / "ergo_api_cli.py"
LEXER = ERGO_API / "lexer/ergo-api-lexer.rb"


def check_validator(definition, *, error=None, tokens=()):
    result = subprocess.run(
        [sys.executable, CLI, "check", "-"], input=definition, text=True, capture_output=True,
    )
    if error is None:
        assert result.returncode == 0, result.stderr
    else:
        line, diagnostic = error
        assert result.returncode == 1
        assert any(
            f"строка {line}:" in message and diagnostic in message
            for message in result.stderr.splitlines()
        ), result.stderr


def lexer_tokens(definition):
    ruby = "puts JSON.generate(Rouge::Lexer.find('ergo-api').new.lex(STDIN.read).map { |t, s| [t.qualname, s] })"
    result = subprocess.run(
        ["ruby", "-rjson", "-r", str(LEXER), "-e", ruby], input=definition, text=True, capture_output=True,
    )
    assert result.returncode == 0, result.stderr
    return [tuple(token) for token in json.loads(result.stdout)]


def check_lexer(definition, *, error=None, tokens=()):
    actual = lexer_tokens(definition)
    assert "".join(text for _, text in actual) == definition
    if error is None:
        assert all(kind != "Error" for kind, _ in actual), actual
    remaining = iter(actual)
    for token in tokens:
        assert token in remaining, (token, actual)


@pytest.mark.parametrize("signature", [
    "Endpoint /comment//demo",
    "Endpoint GET /comment//demo",
    "Endpoint\t/comment//demo",
    "Endpoint GET http://comment-demo.com/api",
    "Endpoint GET https://comment-demo.com/api//demo",
])
@pytest.mark.parametrize("comment", ["", ' // В URL комментарии отделяются " "'])
def test_lexer_preserves_double_slashes_in_complete_and_partial_endpoint_paths(signature, comment):
    source = signature + comment
    tokens = lexer_tokens(source)
    assert "".join(text for _, text in tokens) == source
    assert all(kind != "Error" for kind, _ in tokens)
    assert ("Keyword", "Endpoint") in tokens
    if " GET " in signature:
        assert ("Name.Function", "GET") in tokens
    assert [text for kind, text in tokens if kind == "Comment.Single"] == ([comment.lstrip()] if comment else [])
    assert "".join(text for kind, text in tokens if kind == "Literal.String") == signature.split()[-1]


def test_lexer_recognizes_parameters_after_absolute_endpoint_url():
    source = 'Endpoint GET https://example.org/users/{id=String:UUID}?notify={Boolean} // comment'
    tokens = lexer_tokens(source)
    assert "".join(text for _, text in tokens) == source
    assert ("Keyword", "Endpoint") in tokens
    assert ("Name.Function", "GET") in tokens
    assert ("Name.Attribute", "id") in tokens
    assert ("Keyword.Type", "String:UUID") in tokens
    assert ("Name.Attribute", "notify") in tokens
    assert ("Keyword.Type", "Boolean") in tokens
    assert [text for kind, text in tokens if kind == "Comment.Single"] == ['// comment']


@pytest.fixture(params=[check_validator, check_lexer], ids=["validator", "lexer"])
def check_contract(request):
    return request.param


def article_examples():
    lines = (ERGO_API / "_index.adoc").read_text(encoding="utf-8").splitlines()
    examples = []
    for index, line in enumerate(lines):
        if line != "[source,ergo-api]":
            continue
        assert lines[index + 1] == "----"
        end = lines.index("----", index + 2)
        source = "\n".join(lines[index + 2:end])
        examples.append(pytest.param(source, id=f"article-line-{index + 3}"))
    assert examples, "В статье не найдены блоки ErgoApi"
    return examples


def in_declared_context(source):
    if source.startswith("Endpoint ") and "\n" not in source:
        definition = source + "\n<\n  204\n    none"
    elif source.startswith(">\n"):
        definition = "Endpoint POST /users\n" + source + "\n<\n  204\n    none"
    elif source.startswith("{"):
        definition = "Model User =\n" + source
    elif source.startswith("Enum"):
        definition = "Model Status = " + source
    elif source.startswith("<\n"):
        definition = "Endpoint GET /result\n" + source
    elif source.lstrip().startswith("<"):
        definition = "Endpoint GET /result\n<\n  200\n" + source
    else:
        definition = source

    return definition


@pytest.mark.parametrize("source", article_examples())
def test_article_example_is_valid_in_its_declared_context(source, check_contract):
    check_contract(in_declared_context(source))


@pytest.mark.parametrize("source", [
    'Model M =\n{\n"state": Enum<\nACTIVE | // active\nDISABLED\n>\n}',
    'Endpoint GET /?state={Enum<\nACTIVE |\nDISABLED\n>}\n<\n200\nnone',
    'Endpoint POST /\n>\nBody:\nEnum<\nACTIVE |\nDISABLED\n>\n<\n204\nnone',
    'Endpoint GET /\n<\n200\nEnum<\nACTIVE |\nDISABLED\n>',
    'Model M = String\nModel\tRules:\n- Rule.\nAPI  Rules:\n- Rule.',
])
def test_multiline_inline_enums_and_rules_whitespace(source, check_contract):
    check_contract(source)


def test_multiline_sum_members_and_response_marker_have_distinct_highlighting(check_contract):
    check_contract(
        "Endpoint GET /\n< // варианты ответа\n200\n< // тип-сумма\nOk | // успех\nError\n>",
        tokens=[("Operator", "<"), ("Comment.Single", "// варианты ответа"), ("Literal.Number.Integer", "200"),
                ("Name.Class", "<"), ("Comment.Single", "// тип-сумма"), ("Name.Class", "Ok"),
                ("Operator", "|"), ("Comment.Single", "// успех"), ("Name.Class", "Error"), ("Name.Class", ">")],
    )


def test_status_tabs_preserve_number_highlighting(check_contract):
    check_contract("Endpoint GET /\n<\n200\t,\t201\nnone",
                   tokens=[("Literal.Number.Integer", "200\t,\t201")])


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_response_headers_end_at_status_or_body(newline, check_contract):
    source = newline.join([
        "Endpoint POST /users", "<", "Headers:", "X-Request-Id: {String:UUID}",
        "200, 201", "String:UUID", "429", "Headers:", "Retry-After: 60",
        "X-Reason: `wait // retry`", "Body:", "none",
    ])
    check_contract(
        source,
        tokens=[("Operator", "<"), ("Keyword", "Headers:"), ("Name.Attribute", "X-Request-Id"),
                ("Keyword.Type", "String:UUID"), ("Literal.Number.Integer", "200, 201"),
                ("Keyword.Type", "String:UUID"), ("Literal.Number.Integer", "429"),
                ("Keyword", "Headers:"), ("Name.Attribute", "Retry-After"), ("Literal.String", "60"),
                ("Literal.String.Backtick", "`wait // retry`"),
                ("Keyword", "Body:"), ("Keyword.Constant", "none")],
    )


@pytest.mark.parametrize(("query", "value_token"), [
    pytest.param("?notify={Boolean}", ("Keyword.Type", "Boolean"), id="inline-type"),
    pytest.param("?notify=true", ("Literal.String", "true"), id="inline-literal"),
    pytest.param("\n  notify={Boolean}", ("Keyword.Type", "Boolean"), id="multiline-type"),
    pytest.param("\n  notify=true", ("Literal.String", "true"), id="multiline-literal"),
    pytest.param("?notify={Boolean}&mode=brief", ("Literal.String", "brief"), id="inline-list"),
    pytest.param("\n  notify=true // клиент запрашивает оповещение\n  mode={String}",
                 ("Comment.Single", "// клиент запрашивает оповещение"), id="multiline-list-with-comment"),
])
def test_query_parameter_forms(query, value_token, check_contract):
    check_contract(
        f"Endpoint POST /users/{{userId=String:UUID}}{query}\n<\n  204\n    none",
        tokens=[("Keyword", "Endpoint"), ("Name.Function", "POST"), ("Literal.String", "/users/"),
                ("Name.Attribute", "userId"), ("Keyword.Type", "String:UUID"),
                ("Name.Attribute", "notify"), value_token, ("Literal.Number.Integer", "204")],
    )


@pytest.mark.parametrize("value", [
    "AZaz09-._~!$'()*+,;=:@/?", "%20%26%7B%7d%23%25", "%D1%82%D0%B5%D1%81%D1%82",
])
@pytest.mark.parametrize("separator", ["?", "\n"])
def test_query_literal_accepts_uri_query_characters_and_percent_encoding(value, separator, check_contract):
    check_contract(f"Endpoint GET /{separator}q={value}\n<\n204\nnone",
                   tokens=[("Literal.String", value)])


@pytest.mark.parametrize("value", [
    "", "a b", "a\tb", "a\u00a0b", "тест", "a#b", "a{b}", 'a"b',
    "a[b]", "a\\b", "a|b", "a<b", "a>b", "a`b", "a\x00b",
    "%", "%2", "%GG", "ok%2Z",
])
@pytest.mark.parametrize("separator, line", [("?", 1), ("\n", 2)])
def test_query_literal_rejects_characters_outside_uri_query_and_invalid_percent_encoding(value, separator, line):
    check_validator(f"Endpoint GET /{separator}q={value}\n<\n204\nnone",
                    error=(line, "некорректный параметр запроса"))


@pytest.mark.parametrize(("field_type", "type_token"), [
    *[(name, ("Keyword.Type", name)) for name in (
        "String", "Number", "Boolean", "Binary", "Object",
        "String:UUID", "String:timestamp", "String:date", "String:uri", "String:email",
        "Number:int", "Number:int64", "Number:double",
    )],
    *[(collection, ("Keyword.Type", "String")) for collection in (
        "String?", "[String]", "[String?]", "[String]?", "[String?]?", "[[String]]",
    )],
    *[(expression, ("Name.Class", "User")) for expression in ("User", "[User]", "[User?]?")],
    ("Enum<ACTIVE|DISABLED>", ("Name.Constant", "<ACTIVE|DISABLED>")),
    ("<Success|Failure>", ("Name.Class", "<Success|Failure>")),
    ("<Success | Failure>", ("Name.Class", "<Success | Failure>")),
    ("< Success\t|\tFailure >", ("Name.Class", "< Success\t|\tFailure >")),
    ('{ "items": [User] }', ("Literal.String.Double", '"items"')),
])
def test_documented_field_types(field_type, type_token, check_contract):
    check_contract(f'Model Record =\n{{\n  "value": {field_type}\n}}',
                   tokens=[("Keyword", "Model"), ("Name.Class", "Record"),
                           ("Literal.String.Double", '"value"'), type_token])


def test_model_references_and_literal_values_in_endpoint(check_contract):
    check_contract(
        "Endpoint POST /users/{id=UserId}?role={Role}&view=Summary\n"
        ">\n  Headers:\n    X-Token: {Token}\n    X-View: Summary\n"
        "  Body:\n    UpdateUser\n<\n  200 User",
        tokens=[("Name.Class", "UserId"), ("Name.Class", "Role"), ("Literal.String", "Summary"),
                ("Name.Class", "Token"), ("Literal.String", "Summary"),
                ("Name.Class", "UpdateUser"), ("Name.Class", "User")],
    )


@pytest.mark.parametrize("reference", ["<User>", "< User >"])
def test_single_model_name_in_angle_brackets_is_rejected(reference, check_contract):
    check_contract(f"Model Owner = {reference}", error=(1, "без угловых скобок"),
                   tokens=[("Error", reference)])


@pytest.mark.parametrize(("section", "tokens"), [
    ('  Headers:\n    If-Match: "etag"', [("Name.Attribute", "If-Match"), ("Literal.String", '"etag"')]),
    ("  Body:\n    UserUpdate", [("Keyword", "Body:"), ("Name.Class", "UserUpdate")]),
    ("  Body:\n    multipart/form-data\n      file: Binary\n      title: String",
     [("Keyword", "multipart/form-data"), ("Name.Attribute", "file"), ("Keyword.Type", "Binary"),
      ("Name.Attribute", "title"), ("Keyword.Type", "String")]),
], ids=["literal-header", "typed-body", "multipart-with-two-parts"])
def test_request_sections(section, tokens, check_contract):
    check_contract(f"Endpoint POST /users\n>\n{section}\n<\n  204\n    none", tokens=tokens)


@pytest.mark.parametrize(("value", "token"), [
    ("true", ("Keyword.Constant", "true")), ("false", ("Keyword.Constant", "false")),
    ("null", ("Keyword.Constant", "null")), ("-2.5e+4", ("Literal.Number", "-2.5e+4")),
    ('"true"', ("Literal.String.Double", '"true"')), ('""', ("Literal.String.Double", '""')),
    ("Boolean", ("Keyword.Type", "Boolean")), ("Binary", ("Keyword.Type", "Binary")),
    ("null-value", ("Name.Class", "null-value")),
])
def test_multipart_part_values(value, token, check_contract):
    definition = (
        "Endpoint POST /uploads\n>\n  Body:\n    multipart/form-data\n"
        f"      option: {value}\n      metadata: FileMetadata\n<\n  204\n    none"
    )
    check_contract(definition, tokens=[
        ("Keyword", "multipart/form-data"), ("Name.Attribute", "option"), token,
        ("Name.Attribute", "metadata"), ("Name.Class", "FileMetadata"), ("Literal.Number.Integer", "204"),
    ])


@pytest.mark.parametrize(("value", "tokens"), [
    *[(value, [("Error", value)]) for value in ('"unterminated', r'"bad\q"', "01", "true false", "1e")],
    ("{Boolen}", []),
])
def test_invalid_multipart_part_value(value, tokens, check_contract):
    definition = f"Endpoint POST /uploads\n>\n  Body:\n    multipart/form-data\n      option: {value}\n<\n  204\n    none"
    check_contract(definition, error=(5, "некорректная часть составного тела"), tokens=tokens)


@pytest.mark.parametrize("header", [
    "Content-Type: application/JSON",
    "Content-Type: application/json; charset=utf-8",
    "Location: https://example.org/a:b",
    "X-Label: prefix {",
])
def test_literal_header_followed_by_typed_header(header, check_contract):
    definition = (
        "Endpoint POST /users\n>\n  Headers:\n"
        f"    {header}\n"
        "    Authorization: {String:jwt}\n  Body:\n    true\n<\n  204\n    none"
    )
    name, literal = header.split(": ", 1)
    check_contract(definition, tokens=[
        ("Keyword", "Headers:"), ("Name.Attribute", name), ("Literal.String", literal),
        ("Name.Attribute", "Authorization"), ("Keyword.Type", "String:jwt"), ("Keyword", "Body:"),
        ("Keyword.Constant", "true"), ("Literal.Number.Integer", "204"),
    ])


@pytest.mark.parametrize("value", ["", "{String:jwt", "{@User}", "{String} extra"])
def test_invalid_header_reports_header_line(value, check_contract):
    check_contract(f"Endpoint POST /users\n>\n  Headers:\n    Authorization: {value}\n<\n  204\n    none",
                   error=(4, "ожидался заголовок"))


@pytest.mark.parametrize(("body", "kind", "spelling"), [
    ("User", "Name.Class", "User"), ("{}", "Punctuation", "{}"),
    *[(name, "Name.Class", name) for name in ("EnumValue", "StringId", "noneFound", "trueValue", "false.value", "nullable")],
    ('{"id": String:UUID}', "Keyword.Type", "String:UUID"),
    ('{\n      "name"?: String?\n    }', "Literal.String.Double", '"name"'),
    ("Boolean", "Keyword.Type", "Boolean"), ("String:UUID", "Keyword.Type", "String:UUID"),
    ("[String?]?", "Keyword.Type", "String"), ("Enum<ACTIVE|DISABLED>", "Name.Constant", "<ACTIVE|DISABLED>"),
    ("[User]", "Name.Class", "User"), ("Object", "Keyword.Type", "Object"),
    *[(value, "Keyword.Constant", value) for value in ("true", "false", "null", "none")],
    *[(value, "Literal.Number", value) for value in ("0", "42", "-12.3e+4")],
    *[(value, "Literal.String.Double", value) for value in ('""', '"true"', '"<User>"', r'"quote: \", unicode: \u0041"')],
])
def test_valid_request_body(body, kind, spelling, check_contract):
    check_contract(f"Endpoint POST /users\n>\n  Body:\n    {body}\n<\n  204\n    none",
                   tokens=[("Keyword", "Body:"), (kind, spelling), ("Literal.Number.Integer", "204")])


@pytest.mark.parametrize(("body", "tokens"), [
    *[(value, [("Error", value)]) for value in (
        "true false", "user name",
        "01", ".5", "1e", '"unterminated', r'"bad\q"', r'"\u123"',
    )],
    *[(value, []) for value in ("{Boolean}", "{Object}", "{Boolen}", "{String:}", '{ "id": }', "{Boolean}extra", "User!",
                               "[42]", "{[String]}", "{Enum<ACTIVE|DISABLED>}", "{User}")],
])
def test_invalid_request_body_reports_body_line(body, tokens, check_contract):
    check_contract(f"Endpoint POST /users\n>\n  Body:\n    {body}\n<\n  204\n    none",
                   error=(4, "некорректное описание тела запроса"), tokens=tokens)


@pytest.mark.parametrize("newline", ["\n", "\r\n"], ids=["lf", "crlf"])
@pytest.mark.parametrize("comment", ["", " // comment"])
@pytest.mark.parametrize(("body", "kind"), [
    ('""', "Literal.String.Double"), ('"text"', "Literal.String.Double"),
    ("true", "Keyword.Constant"), ("false", "Keyword.Constant"), ("null", "Keyword.Constant"),
    ("42", "Literal.Number"), ("-12.3e+4", "Literal.Number"),
])
def test_request_body_scalars_with_line_endings(body, kind, comment, newline, check_contract):
    definition = newline.join([
        "Endpoint POST /users", ">", "  Body:", f"    {body}{comment}",
        "<", "  204", "    none", "",
    ])
    check_contract(definition, tokens=[("Keyword", "Body:"), (kind, body)])


@pytest.mark.parametrize(("definition", "tokens"), [
    ("Endpoint GET /users\n<\n  100\n    none\n  400, 401, 403, 500 // стандартное тело ошибки\n    Error\n  599\n    none",
     [("Literal.Number.Integer", "400, 401, 403, 500"), ("Comment.Single", "// стандартное тело ошибки"), ("Name.Class", "Error")]),
    ('Model User =\n{\n  "name"?: String?, // можно пропустить или передать null\n  "email": String:email\n}\nModel Rules:\n- Имя можно изменить.',
     [("Keyword.Type", "String"), ("Comment.Single", "// можно пропустить или передать null"), ("Keyword", "Model Rules:")]),
    ("Model Result =\n  <Success | Failure> // запрос выполнен\nModel Rules:\n- Выбор зависит от результата.",
     [("Name.Class", "<Success | Failure>"), ("Comment.Single", "// запрос выполнен"), ("Keyword", "Model Rules:")]),
    ("Model Status = Enum<\n  ACTIVE | // доступен\n  DISABLED\n>\nModel Rules:\n- Начальный статус ACTIVE.",
     [("Name.Constant", "ACTIVE"), ("Comment.Single", "// доступен"), ("Name.Constant", "DISABLED"), ("Keyword", "Model Rules:")]),
    ("Endpoint GET /users\n<\n  200\n    [User]\nEndpoint Rules:\n- $ содержит всех пользователей.",
     [("Name.Class", "User"), ("Keyword", "Endpoint Rules:")]),
], ids=["grouped-and-boundary-statuses", "model-rules", "named-sum-rules", "named-enum-rules", "body-rule"])
def test_statuses_comments_and_rules(definition, tokens, check_contract):
    check_contract(definition, tokens=tokens)


@pytest.mark.parametrize("marker", ["-", "1.", "10)"])
@pytest.mark.parametrize(("declaration", "heading"), [
    ("Model Email = String:email\n", "Model Rules:"),
    ("Endpoint GET /users\n<\n  200\n    none\n", "Endpoint Rules:"),
    ("", "API Rules:"),
])
def test_scoped_rules_preserve_free_text(declaration, heading, marker, check_contract):
    body = (f"\n{marker} Ссылка https://example.org сохраняет // и Model Rules: как текст.\n"
            f"// Продолжение.\n{marker} Второе правило.\n")
    check_contract(
        declaration + heading + body + "Model Id = String",
        tokens=[("Keyword", heading), ("Text", body), ("Keyword", "Model")],
    )


@pytest.mark.parametrize("continuation", [
    "Endpoint GET is a token", "Endpoint POST is a token", "Endpoint\tGET\tis a token",
    "Endpoint GET /users is an example // keep",
])
@pytest.mark.parametrize("target", ["/users", "https://example.org/users"])
@pytest.mark.parametrize(("declaration", "heading"), [
    ("", "API Rules:"),
    ("Model Email = String:email\n", "Model Rules:"),
    ("Endpoint GET /first\n<\n  204\n    none\n", "Endpoint Rules:"),
])
def test_lexer_preserves_endpoint_words_in_rule_continuations(continuation, target, declaration, heading):
    definition = (
        f"{declaration}{heading}\n- Names used in this document:\n"
        f"{continuation}\nString and true remain rule text.\n"
        f"Endpoint GET {target}\n<\n  204\n    none"
    )
    check_validator(definition)
    tokens = lexer_tokens(definition)
    assert "".join(text for _, text in tokens) == definition
    rules_start = tokens.index(("Keyword", heading)) + 1
    endpoint = tokens.index(("Keyword", "Endpoint"), rules_start)
    assert all(kind == "Text" for kind, _ in tokens[rules_start:endpoint])
    assert "".join(text for _, text in tokens[rules_start:endpoint]) == (
        f"\n- Names used in this document:\n{continuation}\nString and true remain rule text.\n"
    )
    assert tokens[endpoint:endpoint + 5] == [
        ("Keyword", "Endpoint"), ("Text", " "), ("Name.Function", "GET"),
        ("Text", " "), ("Literal.String", target),
    ]
    assert all(kind != "Error" for kind, _ in tokens)


@pytest.mark.parametrize("request_section", [
    "Headers:\n  Authorization: {String}\n",
    "Body:\n",
    "Body:\n  multipart/form-data\n    file: Binary\n",
], ids=["headers", "empty-body", "multipart"])
def test_lexer_recognizes_rules_after_incomplete_request(request_section):
    check_lexer("Endpoint POST /users\n>\n" + request_section + "Endpoint Rules:\n- Требуются права.",
                tokens=[("Keyword", "Endpoint Rules:")])


@pytest.mark.parametrize(("declaration", "heading"), [
    ("Model Email = String:email\n", "Model Rules:"),
    ("Endpoint GET /users\n<\n  200\n    none\n", "Endpoint Rules:"),
    ("", "API Rules:"),
])
@pytest.mark.parametrize(("body", "offset", "diagnostic"), [
    ("", 0, "хотя бы один пункт"),
    ("\n- ", 1, "пункты"),
    ("\n  Правило без маркера.", 1, "пункты"),
])
def test_rules_require_nonempty_list(declaration, heading, body, offset, diagnostic):
    check_validator(declaration + heading + body,
                    error=(declaration.count("\n") + 1 + offset, diagnostic))


@pytest.mark.parametrize("heading", ["Model Rules:", "Endpoint Rules:", "Rules:"])
def test_local_and_legacy_rules_cannot_stand_alone(heading):
    check_validator(heading + "\n- Правило.", error=(1, "объявление должно начинаться"))


@pytest.mark.parametrize(("declaration", "heading", "line", "diagnostic"), [
    ("Model Email = String:email\n", "Endpoint Rules:", 2, "Model Rules:"),
    ("Model Email = String:email\n", "Rules:", 2, "Model Rules:"),
    ("Endpoint GET /users\n<\n  200\n", "Model Rules:", 4, "тип тела ответа"),
    ("Endpoint GET /users\n<\n  200\n", "Rules:", 4, "тип тела ответа"),
])
def test_rules_must_match_their_declaration(declaration, heading, line, diagnostic):
    check_validator(declaration + heading + "\n- Правило.", error=(line, diagnostic))


@pytest.mark.parametrize("declarations", list(permutations([
    'Model User =\n{\n  "id": String\n}\nModel Rules:\n- id не пустой.',
    'Endpoint GET /users\n<\n  200\n    [User]\nEndpoint Rules:\n- Требуются права.',
    'API Rules:\n- Все даты в UTC.',
])))
@pytest.mark.parametrize("separator", ["\n", "\n\n"])
def test_multiple_declarations_in_any_order(declarations, separator, check_contract):
    check_contract(separator.join(declarations),
                   tokens=[("Keyword", declaration.splitlines()[-2]) for declaration in declarations])


def test_multiple_model_forms_and_repeated_api_rules(check_contract):
    check_contract(
        "Model Email = String:email\n"
        "Model Rules:\n- Допустим адрес https://example.org/Model и текст API Rules:.\n"
        "API Rules:\n- Правило API.\n"
        "Model Rules = Enum<ACTIVE|DISABLED>\n"
        "Model Status = Enum<\n  Model | // имя элемента, а не объявление\n  Endpoint\n>\n"
        "Model Result =\n  <Model | Endpoint>\n"
        "Model Endpoint = String\n"
        "API Rules:\n- Ещё правило API."
    )


@pytest.mark.parametrize(("source", "line", "diagnostic"), [
    ('Model Email = String:email\n\nEndpoint GET /users\n<\n  200\n    @User', 6, "тип тела ответа"),
    ('Endpoint GET /users\nModel Email = String:email', 1, "маркер ответа"),
    ('Model Broken =\n{\nModel Email = String:email', 2, "заканчиваться"),
    ('Model Email = String:email\nModel Rules:\nModel Id = String', 2, "хотя бы один пункт"),
    ('API Rules:\nModel Email = String:email', 1, "хотя бы один пункт"),
    ('Model Email = String:email\nAPI Rules:\n- Правило.\nModel Rules:\n- Потерянная привязка.', 4, "пункты"),
    ('API Rules:\n- Правило.\nEndpoint Rules:\n- Потерянная привязка.', 3, "пункты"),
    ('Model Email = String:email\nModel Rules:\n- Правило.\nModel Rules:\n- Повтор.', 4, "пункты"),
    ('Endpoint GET /users\n<\n  200\n    none\nEndpoint Rules:\n- Правило.\nEndpoint Rules:\n- Повтор.', 7, "пункты"),
    ('Model Email = String:email\nEndpoint UNKNOWN /users\n<\n  200', 2, "конец объявления"),
])
def test_invalid_declaration_in_document_keeps_source_line(source, line, diagnostic):
    check_validator(source, error=(line, diagnostic))


def test_document_reports_errors_in_multiple_declarations():
    source = "Model Broken = [User!]\n\nModel Email = String:email\n\nEndpoint GET /users"
    result = subprocess.run([sys.executable, CLI, "check", "-"], input=source, text=True, capture_output=True)
    assert result.returncode == 1
    assert "строка 1:" in result.stderr
    assert "строка 5:" in result.stderr


@pytest.mark.parametrize(("definition", "line", "diagnostic"), [
    ("", 1, "отсутствует объявление"),
    ("Endpoint GET /users?notify={@Flag}\n<\n  204\n    none", 1, "параметр запроса"),
    ("Endpoint GET /users?notify=true&\n<\n  204\n    none", 1, "параметр запроса"),
    ("Endpoint GET /users?notify=true&mode={@Flag}\n<\n  204\n    none", 1, "параметр запроса"),
    ("Endpoint GET /users?notify=\n<\n  204\n    none", 1, "параметр запроса"),
    ("Endpoint GET /users\n  notify={@Flag}\n<\n  204\n    none", 2, "параметр запроса"),
    ("Endpoint GET /users\n  notify=\n<\n  204\n    none", 2, "параметр запроса"),
    ("Endpoint GET /users\n>\n  Headers:\n<\n  200", 3, "хотя бы один заголовок"),
    ('Endpoint GET /users\n>\nHeaders:\nIf-Match: {"etag"}\n<\n204\nnone', 4, "ожидался заголовок"),
    ('Endpoint GET /users\n>\nHeaders:\nX-Label: {""}\n<\n204\nnone', 4, "ожидался заголовок"),
    ("Endpoint GET /users\n>\n  Body:\n    String\n  Headers:\n    If-Match: {String}\n<\n  200",
     5, "после описания тела запроса"),
    ("Endpoint POST /users\n>\n  Body:\n    multipart/form-data\n<\n  200", 4, "хотя бы одну часть"),
    ("Endpoint GET /users\n<\n  99", 2, "код"),
    ("Endpoint GET /users\n<\n  600", 2, "код"),
    ('Model User =\n{\n  "name": [String\n}', 3, "поле модели"),
    ("Model Status = Enum<\n  ACTIVE\n  DISABLED\n>", 2, "знак |"),
    ("API Rules:\n  Даты в UTC.", 2, "пункты"),
])
def test_invalid_definition_reports_the_source_line(definition, line, diagnostic, check_contract):
    check_contract(definition, error=(line, diagnostic))


def test_cli_reads_a_utf8_contract_file(tmp_path):
    contract = tmp_path / "users.ergo-api"
    contract.write_text("API Rules:\n- Все даты передаются в UTC.\nModel Email = String:email\n"
                        "Endpoint GET /email\n<\n  200\n    Email\n", encoding="utf-8")
    result = subprocess.run([sys.executable, CLI, "check", contract], text=True, capture_output=True)
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("prefixes", [("",), ("   ",), ("\t",), (" \t", "", "     ", "\t ")],
                         ids=["no-indent", "spaces", "tabs", "mixed-indents"])
@pytest.mark.parametrize(("definition", "tokens"), [
    ("Endpoint POST /users\nnotify=true\n>\nHeaders:\nContent-Type: application/json\n"
     "Authorization: {String}\nBody:\nmultipart/form-data\nfile: Binary\n"
     "enabled: true\n<\n200\nUser\n404\nnone\nEndpoint Rules:\n- Требуются права.",
     [("Keyword", "Endpoint"), ("Literal.String", "application/json"),
      ("Name.Attribute", "enabled"), ("Keyword.Constant", "true"), ("Operator", "<"),
      ("Literal.Number.Integer", "200"), ("Name.Class", "User"), ("Keyword", "Endpoint Rules:")]),
    ('Model User =\n{\n"profile": {\n"name": String\n}\n}\nModel Rules:\n- Имя непустое.',
     [("Keyword", "Model"), ("Name.Class", "User"), ("Keyword.Type", "String")]),
    ("Model Status = Enum<\nACTIVE |\nDISABLED\n>",
     [("Keyword", "Model"), ("Name.Constant", "ACTIVE"), ("Name.Constant", "DISABLED")]),
    ("Model Result =\n<Success | Failure>", [("Keyword", "Model"), ("Name.Class", "<Success | Failure>")]),
    ("API Rules:\n- Все даты в UTC.", [("Keyword", "API Rules:")]),
], ids=["endpoint", "object", "enum", "sum", "rules"])
def test_leading_whitespace_does_not_affect_contract(definition, tokens, prefixes, check_contract):
    formatted = "\n".join(line if line.startswith("- ") else prefixes[index % len(prefixes)] + line
                          for index, line in enumerate(definition.splitlines()))
    check_contract(formatted, tokens=tokens)


def test_response_status_and_body_can_share_a_line(check_contract):
    check_contract("\tEndpoint GET /users\n  <\n\t200 User",
                   tokens=[("Literal.Number.Integer", "200"), ("Name.Class", "User")])
