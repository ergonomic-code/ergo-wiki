import subprocess
import sys
from dataclasses import FrozenInstanceError

import pytest

from test_ergo_api import CLI, TOOLS, article_examples, in_declared_context


sys.path.insert(0, str(TOOLS))

from ergo_api.formatting.endpoints import format_target
from ergo_api import ParseError, format_document, parse_document, validate_document
from ergo_api.model.document import Model
from ergo_api.model.source import Form, Position
from ergo_api.model.types import Collection, Nullable, Object, Reference
from ergo_api.model.values import NoBody


def assert_format(source, expected):
    document = parse_document(source)
    formatted = format_document(document)
    assert formatted == expected
    reparsed = parse_document(formatted)
    assert reparsed == document
    assert format_document(reparsed) == formatted
    assert validate_document(formatted) == ()


def test_nested_objects_keep_their_own_form_and_comments():
    source = '''Model User =
 {
 "single" : {"x" : String, "y":Number},
 "multi": {
"x": String, // hi
"y": Number
 },
 "optional"?: [String?]?,
 }
'''
    expected = '''Model User =
{
  "single": { "x": String, "y": Number },
  "multi": {
    "x": String, // hi
    "y": Number
  },
  "optional"?: [String?]?
}
'''
    assert_format(source, expected)


def test_enums_sums_and_rules_keep_order_and_text():
    source = '''Model Status = Enum < ACTIVE|DISABLED >
Model Mode = Enum<
ON | // можно включить
OFF
>
Model Result =
<Success|Failure> // ответ
Model Rules:
- Сохранить  два пробела, https://example.org и // текст.
API Rules:
- Первое правило.
API Rules:
- Второе правило.
'''
    expected = '''Model Status = Enum<ACTIVE | DISABLED>

Model Mode = Enum<
  ON | // можно включить
  OFF
>

Model Result = <Success | Failure> // ответ

Model Rules:
- Сохранить  два пробела, https://example.org и // текст.

API Rules:
- Первое правило.

API Rules:
- Второе правило.
'''
    assert_format(source, expected)


def test_endpoint_preserves_query_layout_headers_literals_and_body_presence():
    source = '''Endpoint POST /users/{id=String:UUID}
a=true
b={Boolean}
filter={{
"id": String
}} // hi

>
Headers:
Location: https://example.org/a:b
X-Label: prefix { // literal
X-Object: {{
"id": String
}}
Body:
multipart/form-data
file: Binary
metadata: Metadata
number: -12.300e+004
label: "quote: \\" and \\u0041"
<
200,201 // success
{
"ok": Boolean
}
202
none
204
none
Endpoint Rules:
- Text // Model Rules:
'''
    expected = '''Endpoint POST /users/{id=String:UUID}
  a=true
  b={Boolean}
  filter={{
    "id": String
  }} // hi
>
  Headers:
    Location: https://example.org/a:b
    X-Label: prefix { // literal
    X-Object: {{
      "id": String
    }}

  Body:
    multipart/form-data
      file: Binary
      metadata: Metadata
      number: -12.300e+004
      label: "quote: \\" and \\u0041"

<
  200, 201 // success
    {
      "ok": Boolean
    }

  202
    none

  204
    none

Endpoint Rules:
- Text // Model Rules:
'''
    assert_format(source, expected)


@pytest.mark.parametrize(("body", "formatted"), [
    ('{"id":String}', '{ "id": String }'),
    ('{\n"id": String\n}', '{\n      "id": String\n    }'),
    ('{}', '{}'),
    ('{\n}', '{\n    }'),
    ('Boolean', 'Boolean'),
    ('[String?]?', '[String?]?'),
    ('[{\n"id":String\n}]', '[{\n      "id": String\n    }]'),
    ('"// not a comment"', '"// not a comment"'),
    ('-0.00e+123', '-0.00e+123'),
])
def test_request_value_forms(body, formatted):
    assert_format(
        f"Endpoint POST /users\n>\nBody:\n{body}\n<\n204\nnone",
        f"Endpoint POST /users\n>\n  Body:\n    {formatted}\n\n<\n  204\n    none\n",
    )


def body_contract(value, context):
    if context == "response":
        return f"Endpoint POST /values\n\n<\n  200\n    {value}\n"
    body = f"multipart/form-data\n      value: {value}" if context == "part" else value
    return f"Endpoint POST /values\n>\n  Body:\n    {body}\n\n<\n  204\n    none\n"


@pytest.mark.parametrize("context", ["request", "response", "part"])
@pytest.mark.parametrize(("value", "expected"), [
    *[(value, value) for value in (
        "String", "Number", "Boolean", "Binary", "Object",
        "String:UUID?", "Object?", "[String?]?", "[[Number]]",
        "User?", "[User?]?", "{}",
    )],
    ("<User|Error>", "<User | Error>"),
    ("Enum<ON|OFF>?", "Enum<ON | OFF>?"),
    ('{"id":String}?', '{ "id": String }?'),
    ('[{"id":String}]', '[{ "id": String }]'),
])
def test_body_types_use_type_syntax(value, expected, context):
    assert_format(body_contract(value, context), body_contract(expected, context))


@pytest.mark.parametrize("context", ["request", "response", "part"])
@pytest.mark.parametrize("value", [
    "{String}", "{Number}", "{Boolean}", "{Binary}", "{Object}", "{String:UUID?}", "{Object?}",
    "{[String?]?}", "{User}", "{<User|Error>}", "{Enum<ON|OFF>}",
    '{{"id":String}}', "{{}}", '{"literal"}', "{true}",
])
def test_body_types_reject_extra_braces(value, context):
    source = body_contract(value, context)
    with pytest.raises(ParseError) as raised:
        parse_document(source)
    assert validate_document(source) == raised.value.diagnostics


@pytest.mark.parametrize("template", [
    'Model Record =\n{\n  "value": [TYPE]?\n}\n',
    "Endpoint GET /values?kind={TYPE}\n\n<\n  200\n    none\n",
    "Endpoint POST /values\n>\n  Headers:\n    X-Kind: {TYPE}\n\n<\n  204\n    none\n",
    body_contract("TYPE", "request"),
    body_contract("TYPE", "response"),
    body_contract("TYPE", "part"),
])
@pytest.mark.parametrize(("expression", "canonical"), [
    ("<Success|Failure>", "<Success | Failure>"),
    ("< Success\t|\tFailure >", "<Success | Failure>"),
    ("Enum<ACTIVE|DISABLED>", "Enum<ACTIVE | DISABLED>"),
    ("Enum < ACTIVE\t|\tDISABLED >", "Enum<ACTIVE | DISABLED>"),
    ("Enum < ACTIVE >", "Enum<ACTIVE>"),
    ("User ?", "User?"),
])
def test_types_have_uniform_spacing_in_all_contexts(template, expression, canonical):
    assert_format(template.replace("TYPE", expression), template.replace("TYPE", canonical))


@pytest.mark.parametrize("expression", ["<>", "<A | >", "< | B>", "<A B>", "<A || B>"])
def test_invalid_sum_members_remain_invalid(expression):
    with pytest.raises(ParseError):
        parse_document(body_contract(expression, "request"))


@pytest.mark.parametrize(("template", "level"), [
    ("Model Kind = TYPE\n", 0),
    ('Model Record =\n{\n  "value": [TYPE]?\n}\n', 1),
    ('Model Record =\n{\n  "value": {\n    "nested": TYPE\n  }\n}\n', 2),
    ("Endpoint GET /values?kind={TYPE}\n\n<\n  200\n    none\n", 0),
    ("Endpoint GET /values\n  kind={TYPE}\n\n<\n  200\n    none\n", 1),
    ("Endpoint POST /values\n>\n  Headers:\n    X-Kind: {TYPE}\n\n<\n  204\n    none\n", 2),
    (body_contract("TYPE", "request"), 2),
    (body_contract("TYPE", "response"), 2),
    (body_contract("TYPE", "part"), 3),
])
@pytest.mark.parametrize("prefix", ["Enum", ""])
@pytest.mark.parametrize("separator", [" | // active\n\n", " // active\n| "])
def test_multiline_enums_and_sums_preserve_form_comments_and_locations(template, level, prefix, separator):
    expression = prefix + "<\nACTIVE" + separator + "DISABLED\n>"
    canonical = prefix + "<\n" + "  " * (level + 1) + "ACTIVE | // active\n" + "  " * (level + 1) + "DISABLED\n" + "  " * level + ">"
    source = template.replace("TYPE", expression)
    assert_format(source, template.replace("TYPE", canonical))
    broken = source.replace("DISABLED", "| DISABLED")
    diagnostics = validate_document(broken)
    assert len(diagnostics) == 1
    assert diagnostics[0].position.line == broken[:broken.index("| DISABLED")].count("\n") + 1


@pytest.mark.parametrize("expression", ["Enum<\n>", "Enum<\nA |\n>", "Enum<\nA\nB\n>", "Enum<\nA |\nB"])
def test_multiline_inline_enums_require_members_separators_and_closing_bracket(expression):
    assert validate_document(body_contract(expression, "request"))


@pytest.mark.parametrize("spacing", ["  ", "\t", " \t "])
@pytest.mark.parametrize(("prefix", "scope"), [
    ("", "API"),
    ("Model M = String\n\n", "Model"),
    ("Endpoint GET /\n\n<\n  204\n    none\n\n", "Endpoint"),
])
def test_rules_accept_horizontal_whitespace_and_preserve_rule_text(prefix, scope, spacing):
    source = prefix + scope + spacing + "Rules: // rules\n- " + spacing + "Keep  spaces.\n"
    assert_format(source, prefix + scope + " Rules: // rules\n- Keep  spaces.\n")


def test_whitespace_does_not_change_rule_scope_or_declaration_boundaries():
    source = "Model M = String\nModel\tRules:\n- Model rule.\nAPI  Rules:\n- API rule."
    assert_format(source, "Model M = String\n\nModel Rules:\n- Model rule.\n\nAPI Rules:\n- API rule.\n")
    assert validate_document("API Rules:\n- API rule.\nEndpoint\tRules:\n- Wrong scope.")


@pytest.mark.parametrize("path", [
    "/", "/users//active", "/users/{id=String:UUID}", "/{Enum=String}",
    "/{state=Enum<ON | OFF>}", "/{id=Role}",
])
@pytest.mark.parametrize("origin", ["", "https://example.org:8443"])
def test_path_placeholders_use_valid_types_and_complete_segments(path, origin):
    source = f"Endpoint GET {origin}{path}?notify={{Boolean}}\n\n<\n  204\n    none\n"
    assert_format(source, source)


@pytest.mark.parametrize("path", [
    "/{id}", "/{id=<Role>}", "/{=String}", "/{1id=String}", "/{id=}",
    "/{id=String", "/{id=String}}", "/id}", "/prefix-{id=String}",
    "/{id=String}-suffix", "/{id=String}{other=Number}", "/{id=String??}",
    "/{id=Enum<A || B>}", "/{id=String?}", "/{id=Role?}", "/{ids=[Number]}", "/{value=<A | B>}",
    "/{state=Enum<A|B>?}",
])
@pytest.mark.parametrize("origin", ["", "https://example.org:8443"])
def test_invalid_path_placeholders_report_signature_line(path, origin):
    diagnostics = validate_document(f"Endpoint GET {origin}{path}\n<\n204\nnone")
    assert len(diagnostics) == 1
    assert diagnostics[0].position.line == 1


@pytest.mark.parametrize("target", [
    "http://example.org", "https://example.org/", "HTTPS://EXAMPLE.ORG:8443/a%20b",
    "http://localhost:8080/users/{id=String:UUID}", "https://[::1]:8443",
    "https://example.org/a&b//c", "https://example.org/{state=Enum<ON | OFF>}",
])
@pytest.mark.parametrize("query", ["", "?notify={Boolean}&mode=brief", "\n  notify=true"])
def test_absolute_endpoint_urls_preserve_target_queries_and_comments(target, query):
    from test_ergo_api import check_lexer, check_validator

    source = f"Endpoint GET {target}{query} // endpoint\n\n<\n  204\n    none\n"
    document = parse_document(source)
    assert format_target(document.declarations[0].target) == target
    assert [comment.text for comment in document.comments] == ["// endpoint"]
    assert_format(source, source)
    check_validator(source)
    check_lexer(source, tokens=[("Comment.Single", "// endpoint")])


@pytest.mark.parametrize("target", [
    "https://", "http:///users", "https://?q=true", "https://{host}/users",
    "ftp://example.org/users", "https:/example.org/users",
])
def test_invalid_absolute_endpoint_target_is_rejected(target):
    assert validate_document(f"Endpoint GET {target}\n<\n204\nnone")


def test_enum_like_query_literals_and_braces_in_rules_remain_plain_text():
    source = "Endpoint GET /Enum<?label=Enum%3C&enabled=true\n\n<\n  204\n    none\n\nEndpoint Rules:\n- Keep { and Enum<.\n- Next rule.\n"
    assert_format(source, source)


def test_status_lists_accept_tabs_around_commas():
    assert_format("Endpoint GET /\n<\n200\t,\t201\nnone",
                  "Endpoint GET /\n\n<\n  200, 201\n    none\n")


@pytest.mark.parametrize(("query", "formatted"), [
    ("?a=true&b={Boolean}", "?a=true&b={Boolean}"),
    ("?a=true&b={Boolean} // comment", "?a=true&b={Boolean} // comment"),
    ("\na=true // comment\nb={Boolean}", "\n  a=true // comment\n  b={Boolean}"),
])
def test_query_parameter_placement_is_preserved(query, formatted):
    assert_format(f"Endpoint GET /users{query}\n<\n200\nnone",
                  f"Endpoint GET /users{formatted}\n\n<\n  200\n    none\n")


@pytest.mark.parametrize("first", ["a=true&b=2", "a={Enum<ON |\nOFF>} // comment"])
def test_query_cannot_continue_with_a_separate_parameter(first):
    source = f"Endpoint GET /?{first}\n  c=3\n<\n200 none"
    diagnostic, = validate_document(source)
    assert diagnostic.position == Position(first.count("\n") + 2, 3)
    assert "все на отдельных строках" in diagnostic.message


def test_request_marker_requires_headers_or_body():
    with pytest.raises(ParseError, match="после > ожидается секция Headers: или Body:"):
        parse_document("Endpoint GET /a\n>\n<\n204\nnone")


@pytest.mark.parametrize("source", article_examples())
def test_article_examples_survive_formatting_and_reparsing(source):
    document = parse_document(in_declared_context(source))
    formatted = format_document(document)
    assert parse_document(formatted) == document
    assert format_document(parse_document(formatted)) == formatted


@pytest.mark.parametrize("expression", [
    "String", "Number:int64", "String?", "[String?]?", "[[User?]]",
    "<Success|Failure>", "Enum<ON|OFF>", '{ "id": String }?',
    '[{\n"id": User?, // comment\n"items": [String]\n}]?',
])
def test_types_and_modifiers_survive_formatting(expression):
    source = f'Model Record =\n{{\n"value"?: {expression}\n}}'
    document = parse_document(source)
    formatted = format_document(document)
    assert parse_document(formatted) == document
    assert format_document(parse_document(formatted)) == formatted


def test_model_keeps_optional_nullable_collection_and_reference_separate():
    document = parse_document('Model User =\n{\n"children"?: [User?]?\n}')
    model = document.declarations[0]
    assert isinstance(model, Model)
    assert isinstance(model.type, Object)
    assert model.type.form == Form.MULTI_LINE
    field = model.type.fields[0]
    assert field.optional
    assert isinstance(field.type, Nullable)
    assert isinstance(field.type.value, Collection)
    assert isinstance(field.type.value.element, Nullable)
    assert isinstance(field.type.value.element.value, Reference)
    assert field.type.value.element.value.name == "User"
    with pytest.raises(FrozenInstanceError):
        field.optional = False


def test_each_response_has_a_type_or_explicit_none():
    source = "Endpoint GET /users\n<\n200\nUser\n204\nnone"
    endpoint = parse_document(source).declarations[0]
    assert isinstance(endpoint.responses[0].body, Reference)
    assert isinstance(endpoint.responses[1].body, NoBody)
    assert_format(source, "Endpoint GET /users\n\n<\n  200\n    User\n\n  204\n    none\n")


def test_response_headers_keep_their_scope_and_indent_nested_types():
    source = '''Endpoint POST /users
<
Headers:
X-Request-Id:{String:UUID}
200,201
Headers:
X-Meta:{{
"version":Number
}}
Body:
{
"user":User
}
404 none
'''
    expected = '''Endpoint POST /users

<
  Headers:
    X-Request-Id: {String:UUID}

  200, 201
    Headers:
      X-Meta: {{
        "version": Number
      }}

    Body:
      {
        "user": User
      }

  404
    none
'''
    endpoint, = parse_document(source).declarations
    assert [header.name for header in endpoint.common_response_headers] == ["X-Request-Id"]
    success, missing = endpoint.responses
    assert success.statuses == ("200", "201")
    assert [header.name for header in success.headers] == ["X-Meta"]
    assert missing.headers == ()
    assert_format(source, expected)


@pytest.mark.parametrize("status", ["200", "200, 201 // результат"])
@pytest.mark.parametrize("tail", [
    "", "\n  204\n    none", "\nEndpoint Rules:\n- Требуются права.",
    "\nModel Next = String",
])
def test_response_without_body_reports_its_status_line(status, tail):
    source = f"Endpoint GET /users\n<\n  {status}{tail}"
    with pytest.raises(ParseError) as raised:
        parse_document(source)
    assert validate_document(source) == raised.value.diagnostics
    assert raised.value.diagnostics[0].position == Position(3, 3)
    assert "описание тела или none" in raised.value.diagnostics[0].message


@pytest.mark.parametrize("command", ["check", "format"])
def test_cli_rejects_last_response_without_body(command):
    result = subprocess.run([sys.executable, CLI, command, "-"],
                            input="Model Good = String\nEndpoint GET /users\n<\n200\nUser\n204",
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "строка 6:" in result.stderr
    assert "описание тела или none" in result.stderr


def test_positions_keep_original_indents_and_blank_lines():
    source = '\n  Model User =\n\n {\n   "profile": {\n\n\t "name": String\n }\n}\n'
    model = parse_document(source).declarations[0]
    assert model.span.start == Position(2, 3)
    profile = model.type.fields[0]
    assert profile.span.start == Position(5, 4)
    name = profile.type.fields[0]
    assert name.span.start == Position(7, 3)
    assert name.type.span.start == Position(7, 11)
    assert name.type.span.end == Position(7, 17)


@pytest.mark.parametrize(("source", "duplicate", "message"), [
    ('Model M = {"id": String, "id"?: Number}', '"id"', "повтор имени поля"),
    (r'Model M = {"id": String, "\u0069d": Number}', r'"\u0069d"', "повтор имени поля"),
    ('Endpoint GET /{state=Enum<ON|ON>}\n<\n200 none', 'ON', "повтор варианта"),
    ('Endpoint GET /\n<\n200 <Ok | // вариант\n  Ok>', 'Ok', "повтор варианта"),
])
def test_duplicate_name_points_to_second_occurrence(source, duplicate, message):
    diagnostic, = validate_document(source)
    prefix = source[:source.rindex(duplicate)]
    assert diagnostic.position == Position(prefix.count("\n") + 1, len(prefix.rsplit("\n", 1)[-1]) + 1)
    assert diagnostic.message == f"{message} {duplicate}"


def test_names_can_recur_in_independent_types():
    source = 'Model M =\n{ "id": Enum<A | a>, "item": { "id": <A | a> } }\n'
    assert_format(source, source)


def test_syntax_errors_have_locations_and_are_shared_with_validation():
    source = 'Model User =\n{\n\n  "profile": {\n    "name": User!\n  }\n}'
    with pytest.raises(ParseError) as raised:
        parse_document(source)
    diagnostics = raised.value.diagnostics
    assert diagnostics == validate_document(source)
    assert diagnostics[0].position.line == 5
    assert "поле модели" in diagnostics[0].message


def test_ellipsis_comment_remains_in_named_object():
    assert_format('Model User =\n{\n"id": String\n// ...\n}',
                  'Model User =\n{\n  "id": String\n// ...\n}\n')


def test_quoted_names_and_header_values_preserve_their_original_spelling():
    source = 'Model User =\n{\n"field\\\\q": String\n}\nEndpoint GET /a\n>\nHeaders:\nX: "value\\q"\n<\n200\nnone'
    assert_format(source, 'Model User =\n{\n  "field\\\\q": String\n}\n\nEndpoint GET /a\n>\n  Headers:\n'
                         '    X: "value\\q"\n\n<\n  200\n    none\n')


@pytest.mark.parametrize("literal", [
    '`{String}`', '`{".tag": "home"}`', '`// literal`', '``',
    r'`a\`b\\c`', r'`ends\\`', '`a  b\tc`', '`Привет`',
    '`{ Enum< > [ ] ? & # " }`', '`https://example.org/a//b`',
])
@pytest.mark.parametrize("separator", [" ", "\t"])
def test_backtick_header_literals_survive_parsing_formatting_and_highlighting(literal, separator):
    from test_ergo_api import check_lexer, check_validator

    source = (f"Endpoint POST /\n>\n  Headers:\n    X-Literal: {literal}{separator}// comment\n"
              "    X-Type: {String}\n\n  Body:\n    true\n\n<\n  204\n    none\n")
    document = parse_document(source)
    assert document.declarations[0].request.headers[0].value.text == literal
    assert [comment.text for comment in document.comments] == ["// comment"]
    assert_format(source, source.replace(literal + separator + "//", literal + " //"))
    check_validator(source)
    check_lexer(source, tokens=[("Literal.String.Backtick", literal), ("Comment.Single", "// comment")])


@pytest.mark.parametrize("literal", [
    '`unterminated', r'`bad\q`', r'`bad\n`', r'`bad\u0020`',
    '`a` extra', '`a``b`', '`a\nb`', '`a\rb`',
    '` leading`', '`trailing `', '`\tleading`', '`trailing\t`',
    *[f'`a{chr(code)}b`' for code in (0, 1, 8, 11, 12, 31, 127)],
])
def test_backtick_header_rejects_bad_delimiters_escapes_and_invalid_field_values(literal):
    source = f"Endpoint POST /\n>\nHeaders:\nX: {literal}\n<\n204\nnone"
    with pytest.raises(ParseError):
        parse_document(source)
    diagnostics = validate_document(source)
    assert diagnostics[0].position.line == 4


@pytest.mark.parametrize("value", ["a\x00b", "a\x01b", "a\x7fb"])
def test_unquoted_header_rejects_invalid_http_field_value(value):
    assert validate_document(f"Endpoint POST /\n>\nHeaders:\nX: {value}\n<\n204\nnone")


@pytest.mark.parametrize("source", [
    "Model M = `literal`",
    'Model M =\n{\n"value": `literal`\n}',
    "Endpoint GET /?q=`literal`\n<\n204\nnone",
    "Endpoint POST /\n>\nBody:\n`literal`\n<\n204\nnone",
    "Endpoint POST /\n>\nBody:\nmultipart/form-data\npart: `literal`\n<\n204\nnone",
    "Endpoint GET /\n<\n200\n`literal`",
])
def test_backtick_literals_remain_specific_to_headers(source):
    assert validate_document(source)


def test_backticks_and_slashes_in_rule_text_after_headers():
    source = ('Endpoint GET /\n>\nHeaders:\nX: `// literal`\n<\n204\nnone\n'
              'Endpoint Rules:\n- Rule.\n  X: ` // comment`')
    document = parse_document(source)
    assert not document.comments
    assert document.declarations[0].rules.items[0].text == 'Rule.\nX: ` // comment`'
    formatted = format_document(document)
    assert parse_document(formatted) == document


def test_crlf_tabs_and_blank_lines_are_canonicalized():
    assert_format('\r\n\tModel User =\r\n\r\n {\r\n\t"id": String\r\n\r\n}\r\n',
                  'Model User =\n{\n  "id": String\n}\n')


def test_cli_formats_file_from_another_working_directory_without_changing_it(tmp_path):
    source = 'Model User =\n{\n"id": String\n}'
    contract = tmp_path / "пример.ergo-api"
    contract.write_text(source, encoding="utf-8")
    result = subprocess.run([sys.executable, CLI, "format", contract], cwd=tmp_path,
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout == 'Model User =\n{\n  "id": String\n}\n'
    assert result.stderr == ""
    assert contract.read_text(encoding="utf-8") == source


def test_cli_formats_standard_input():
    result = subprocess.run([sys.executable, CLI, "format"], input="API Rules:\n- Привет!",
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "API Rules:\n- Привет!\n"


def test_formatter_does_not_emit_partial_output_for_invalid_document():
    result = subprocess.run([sys.executable, CLI, "format", "-"],
                            input="Model Good = String\nModel Bad = [User!]\nEndpoint GET /users",
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "строка 2:" in result.stderr
    assert "строка 3:" in result.stderr


@pytest.mark.parametrize("invalid_utf8", [False, True])
def test_cli_reports_unreadable_input_without_traceback(tmp_path, invalid_utf8):
    contract = tmp_path / "contract.ergo-api"
    if invalid_utf8:
        contract.write_bytes(b"\xff")
    result = subprocess.run([sys.executable, CLI, "format", contract], capture_output=True, text=True)
    assert result.returncode == 1
    assert result.stdout == ""
    assert "Не удалось прочитать" in result.stderr
    assert "Traceback" not in result.stderr


COMMENT_CONTRACT = '''Model Mode = Enum<
  ON |
  OFF
>

Model User =
{
  "name": String,
  "nested": {
    "url": String
  }
}

Model Rules:
- Имя обязательно.

Endpoint POST /users//active
  notify={Boolean}
  next=https://example.org/a//b
>
  Headers:
    Location: https://example.org/a//b
    X-Label: "escaped: \\" // literal"
  Body:
    multipart/form-data
      user: User
      enabled: true
      label: "// literal"
<
  Headers:
    X-Request-Id: {String:UUID}
  200, 201
    Headers:
      Location: {String:uri}
    Body:
      User
  204
    none
Endpoint Rules:
- Требуются права.
API Rules:
- Все даты в UTC.
'''


@pytest.mark.parametrize('line', [i for i, line in enumerate(COMMENT_CONTRACT.splitlines()) if line])
@pytest.mark.parametrize('standalone', [False, True])
def test_comments_at_every_line_preserve_model_and_formatting(line, standalone):
    lines = COMMENT_CONTRACT.splitlines()
    if standalone:
        lines.insert(line, '// comment')
    else:
        lines[line] += ' // comment'
    document = parse_document('\n'.join(lines))
    formatted = format_document(document)
    assert formatted.count('// comment') == 1
    assert parse_document(formatted) == document
    assert format_document(parse_document(formatted)) == formatted


def test_multiple_standalone_comments_keep_order_and_indentation():
    assert_format('// first\n// second\nModel User =\n{ // open\n// field\n"name": String // name\n// close\n}\n// end\n// last',
                  '// first\n// second\nModel User =\n{ // open\n  // field\n  "name": String // name\n// close\n}\n// end\n// last\n')


def test_comments_preserve_diagnostic_positions():
    source = '// preface\nModel User = // model\n{ // fields\n// field\n  "name": User! // bad\n}'
    with pytest.raises(ParseError) as raised:
        parse_document(source)
    assert raised.value.diagnostics[0].position == Position(5, 15)


@pytest.mark.parametrize('line', [i for i, line in enumerate(COMMENT_CONTRACT.splitlines()) if line])
@pytest.mark.parametrize('standalone', [False, True])
def test_lexer_highlights_comments_outside_rule_text(line, standalone):
    from test_ergo_api import lexer_tokens

    lines = COMMENT_CONTRACT.splitlines()
    if standalone:
        lines.insert(line, '// comment')
    else:
        lines[line] += ' // comment'
    source = '\n'.join(lines)
    expected = [comment.text for comment in parse_document(source).comments]
    assert [text for kind, text in lexer_tokens(source) if kind == 'Comment.Single'] == expected


@pytest.mark.parametrize("continuation_indent", ["", "  ", "    "])
def test_multiline_rule_keeps_slashes_as_text(continuation_indent):
    source = ('API Rules: // heading\n- Первое правило. // first\n'
              f'{continuation_indent}// continuation\n{continuation_indent}Уточнение. // second\n'
              '- Следующее правило.')
    document = parse_document(source)
    assert [comment.text for comment in document.comments] == ['// heading']
    assert document.declarations[0].items[0].text == 'Первое правило. // first\n// continuation\nУточнение. // second'
    assert_format(source, 'API Rules: // heading\n- Первое правило. // first\n'
                  '  // continuation\n  Уточнение. // second\n- Следующее правило.\n')


def test_empty_comments_are_preserved():
    assert_format('//\nModel Id = String //\n//', '//\nModel Id = String //\n//\n')


def test_double_slashes_in_paths_urls_and_strings_are_values():
    from test_ergo_api import check_lexer

    source = '''Endpoint POST /users//active?next=https://example.org/a//b // endpoint
>
Headers:
Location: https://example.org/a//b // header
X-Label: "say \\" // literal" // label
Body:
"say \\" // literal" // body
<
204
none
Endpoint Rules:
- Сохранить " // literal" и https://example.org/a//b. // rule
'''
    document = parse_document(source)
    endpoint = document.declarations[0]
    assert format_target(endpoint.target) == '/users//active'
    assert endpoint.query[0].value.text == 'https://example.org/a//b'
    assert endpoint.request.headers[0].value.text == 'https://example.org/a//b'
    assert endpoint.request.headers[1].value.text == '"say \\" // literal"'
    assert endpoint.request.body.text == '"say \\" // literal"'
    assert endpoint.rules.items[0].text == 'Сохранить " // literal" и https://example.org/a//b. // rule'
    assert [comment.text for comment in document.comments] == ['// endpoint', '// header', '// label', '// body']
    formatted = format_document(document)
    assert parse_document(formatted) == document
    assert format_document(parse_document(formatted)) == formatted
    check_lexer(source, tokens=[('Comment.Single', comment.text) for comment in document.comments])


def test_many_comments_keep_their_order_across_the_whole_document():
    lines = []
    for number, line in enumerate(COMMENT_CONTRACT.splitlines()):
        if line:
            lines.extend((f'// before {number}', line + f' // after {number}'))
    lines.append('// end')
    document = parse_document('\n'.join(lines))
    formatted = format_document(document)
    reparsed = parse_document(formatted)
    assert reparsed == document
    assert format_document(reparsed) == formatted


@pytest.mark.parametrize('line', [i for i, line in enumerate(COMMENT_CONTRACT.splitlines())
                                  if line and 'https://' not in line and not line.startswith('- ')])
@pytest.mark.parametrize('separator', [' ', '\t'])
def test_trailing_comments_follow_horizontal_space(line, separator):
    from test_ergo_api import check_lexer, check_validator

    lines = COMMENT_CONTRACT.splitlines()
    lines[line] += separator + '// compact'
    source = '\n'.join(lines)
    document = parse_document(source)
    assert validate_document(source) == ()
    check_validator(source)
    assert [comment.text for comment in document.comments] == ['// compact']
    formatted = format_document(document)
    assert ' // compact' in formatted
    assert parse_document(formatted) == document
    assert format_document(parse_document(formatted)) == formatted
    check_lexer(source, tokens=[('Comment.Single', '// compact')])


@pytest.mark.parametrize('line', ['mode=brief', 'X-Label: brief', 'X-Label: {String}', 'Model Id = String', 'Model Mode = Enum<ON|OFF>'])
def test_comments_touching_values(line):
    from test_ergo_api import lexer_tokens
    from ergo_api.parsing.scanner import scan

    if line.startswith('Model'):
        source = line + '// compact'
    else:
        section = '>\nHeaders:\n' if line.startswith('X-') else ''
        source = 'Endpoint GET /users\n' + section + line + '// compact\n<\n204\nnone'

    assert not any(token.kind == 'comment' for token in scan(source))
    assert not any(kind == 'Comment.Single' for kind, _ in lexer_tokens(source))
    if line == 'X-Label: brief':
        assert parse_document(source).declarations[0].request.headers[0].value.text == 'brief// compact'
    else:
        assert validate_document(source)


def test_inline_url_does_not_hide_comment_after_next_query_parameter():
    from test_ergo_api import check_lexer

    source = 'Endpoint GET /users?next=https://example.org/a//b&notify={Boolean} // compact\n<\n204\nnone'
    document = parse_document(source)
    assert document.declarations[0].query[0].value.text == 'https://example.org/a//b'
    assert document.comments[0].text == '// compact'
    formatted = format_document(document)
    assert parse_document(formatted) == document
    assert format_document(parse_document(formatted)) == formatted
    check_lexer(source, tokens=[('Comment.Single', '// compact')])


@pytest.mark.parametrize(("expression", "definition"), [
    ("[ User ]", " [User]"),
    ("User ?", " User?"),
    ("[[ String? ]?] ?", " [[String?]?]?"),
    ('{"id": Number}?', '\n{ "id": Number }?'),
])
def test_model_accepts_collection_and_nullable_types(expression, definition):
    assert_format("Model M=" + expression + "\nModel Rules:\n- Правило.",
                  "Model M =" + definition + "\n\nModel Rules:\n- Правило.\n")


@pytest.mark.parametrize(("source", "chain", "position"), [
    ("Model A = A", "A → A", Position(1, 11)),
    ("Model A = B\nModel B = C\nModel C =\n  A", "A → B → C → A", Position(4, 3)),
])
def test_alias_cycle_reports_the_reference_that_closes_it(source, chain, position):
    diagnostic, = validate_document(source)
    assert diagnostic.position == position
    assert diagnostic.message == "цикл алиасов: " + chain


def test_alias_chains_can_end_at_recursive_objects_or_external_names():
    source = ('Model A = B\nModel B = Node\nModel Node = {"children": [A]}\n'
              'Model Other = B\nModel External = Imported')
    assert validate_document(source) == ()


def test_model_alias_references_one_model_and_preserves_its_name():
    source = "Model User = {}\nModel AccountOwner = User"
    alias = parse_document(source).declarations[1]
    assert isinstance(alias.type, Reference)
    assert alias.type.name == "User"
    assert_format(source, "Model User =\n{}\n\nModel AccountOwner = User\n")


@pytest.mark.parametrize("name", ["String", "Number", "Boolean", "Binary", "Object", "Enum", "true", "false", "null", "none"])
def test_model_name_cannot_shadow_a_builtin_type_or_literal(name):
    diagnostic, = validate_document(f"Model {name} = User")
    assert diagnostic.position == Position(1, 7)
    assert "зарезервировано" in diagnostic.message


@pytest.mark.parametrize("literal", ["true", "false", "null"])
def test_json_literals_do_not_become_model_references_in_responses(literal):
    assert validate_document(body_contract(literal, "response"))


@pytest.mark.parametrize(("last_line", "expected"), [
    ("  -10 до +40 градусов.", ["Допустимая температура от\n-10 до +40 градусов."]),
    ("- 10 до +40 градусов.", ["Допустимая температура от", "10 до +40 градусов."]),
    ("  - 10", ["Допустимая температура от\n- 10"]),
    ("-\t10", ["Допустимая температура от\n-\t10"]),
])
def test_hyphen_starts_a_rule_only_in_column_one_and_before_a_space(last_line, expected):
    document = parse_document("API Rules:\n- Допустимая температура от\n" + last_line)
    assert [rule.text for rule in document.declarations[0].items] == expected
    assert parse_document(format_document(document)) == document


def test_numbered_rules_keep_their_markers_and_align_continuations():
    source = """API Rules: // Порядок проверок
1.   Проверить подпись. // текст правила
// Продолжение.
1. Проверить права.
10) Проверить версию.
  2. Уточнение.
- Не менять данные при ошибке."""
    document = parse_document(source)
    rules, = document.declarations
    assert [(rule.marker, rule.text) for rule in rules.items] == [
        ("1.", "Проверить подпись. // текст правила\n// Продолжение."),
        ("1.", "Проверить права."),
        ("10)", "Проверить версию.\n2. Уточнение."),
        ("-", "Не менять данные при ошибке."),
    ]
    assert [comment.text for comment in document.comments] == ["// Порядок проверок"]
    assert_format(source, """API Rules: // Порядок проверок
1. Проверить подпись. // текст правила
   // Продолжение.
1. Проверить права.
10) Проверить версию.
    2. Уточнение.
- Не менять данные при ошибке.
""")


@pytest.mark.parametrize("marker", ["0.", "003)", "123456789."])
def test_numbered_rules_preserve_the_written_number(marker):
    source = f"API Rules:\n{marker} Проверить подпись.\n"
    assert_format(source, source)


@pytest.mark.parametrize("first_rule", [
    " - Text", "\t- Text", "-\tText", " 1. Text", "1.\tText", "2)Text", "-1. Text", "1234567890. Text",
])
def test_rules_reject_misplaced_first_marker(first_rule):
    assert validate_document("API Rules:\n" + first_rule)


@pytest.mark.parametrize("marker", ["-", "1.", "10)"])
def test_rules_reject_inline_first_marker_and_empty_second_item(marker):
    assert validate_document(f"API Rules: {marker} Text")
    diagnostic, = validate_document(f"API Rules:\n- Text\n{marker} ")
    assert diagnostic.position == Position(3, 1)
    assert "должны содержать текст" in diagnostic.message


@pytest.mark.parametrize("text", ["?", ",", "&", "|", "? , & |", "Разрешить ?", "Разрешить ,", "Разрешить &", "Разрешить |"])
def test_comments_preserve_punctuation_in_literal_headers(text):
    assert_format(f"Endpoint GET /\n>\nHeaders:\nX: {text} // c\n<\n204 none",
                  f"Endpoint GET /\n>\n  Headers:\n    X: {text} // c\n\n<\n  204\n    none\n")


@pytest.mark.parametrize("text", ["?", ",", "&", "|", "? , & |", "Разрешить ?", "Разрешить ,", "Разрешить &", "Разрешить |"])
def test_rule_text_preserves_punctuation_and_slashes(text):
    assert_format(f"API Rules:\n- {text} // c", f"API Rules:\n- {text} // c\n")


@pytest.mark.parametrize("origin", ["", "https://example.org:8443"])
@pytest.mark.parametrize("query", ["", "?notify={Boolean}", "\n  notify=true"])
@pytest.mark.parametrize(("path", "canonical"), [
    ("/{x=Enum<ON|OFF>}/{s=String : UUID}", "/{x=Enum<ON | OFF>}/{s=String:UUID}"),
    ("/users//{id = User }/", "/users//{id=User}/"),
    ("/{state=Enum < ON |OFF >}/{count = Number : int}", "/{state=Enum<ON | OFF>}/{count=Number:int}"),
])
def test_path_placeholder_types_are_formatted(origin, query, path, canonical):
    suffix = query + " // endpoint\n\n<\n  204\n    none\n"
    assert_format("Endpoint GET " + origin + path + suffix,
                  "Endpoint GET " + origin + canonical + suffix)


@pytest.mark.parametrize(("literal", "canonical", "value"), [
    ("обычное значение", "обычное значение", "обычное значение"),
    ("//literal", "`//literal`", "//literal"),
    (r"//a`b\c", r"`//a\`b\\c`", r"//a`b\c"),
    ("`{String}`", "`{String}`", "{String}"),
    ("`//literal`", "`//literal`", "//literal"),
])
@pytest.mark.parametrize("comment", ["", " // пояснение"])
def test_header_literal_value_survives_canonical_quoting(literal, canonical, value, comment):
    source = f"Endpoint GET /\n>\nHeaders:\nX:{literal}{comment}\nY: following // next\n<\n204 none"
    expected = (f"Endpoint GET /\n>\n  Headers:\n    X: {canonical}{comment}\n"
                "    Y: following // next\n\n<\n  204\n    none\n")
    assert_format(source, expected)
    original_header = parse_document(source).declarations[0].request.headers[0].value
    formatted_header = parse_document(expected).declarations[0].request.headers[0].value
    assert original_header.value == formatted_header.value == value
    assert original_header.text == literal
    assert formatted_header.text == canonical


@pytest.mark.parametrize('command', ['check', 'format'])
@pytest.mark.parametrize('newline', ['\n', '\r\n', '\r'])
def test_cli_file_and_standard_input_apply_the_same_line_endings(tmp_path, command, newline):
    source = newline.join(['Model A = String', 'Model B = Number'])
    data = source.encode('utf-8')
    contract = tmp_path / 'line-endings.ergo-api'
    contract.write_bytes(data)
    file_result = subprocess.run([sys.executable, CLI, command, contract], capture_output=True)
    stdin_result = subprocess.run([sys.executable, CLI, command, '-'], input=data, capture_output=True)
    assert (file_result.returncode, file_result.stdout, file_result.stderr) == (
        stdin_result.returncode, stdin_result.stdout, stdin_result.stderr)
    if newline == '\r':
        assert file_result.returncode == 1
        diagnostic, = validate_document(source)
        assert diagnostic.position == Position(1, 17)
        assert 'одиночный CR' in diagnostic.message
        assert str(diagnostic).encode('utf-8') in file_result.stderr
    else:
        assert file_result.returncode == 0, file_result.stderr
        assert parse_document(source) == parse_document(source.replace(newline, '\n'))
        expected = ('Валидация пройдена.\n' if command == 'check'
                    else format_document(parse_document(source.replace(newline, '\n'))))
        assert file_result.stdout == expected.encode('utf-8')


def test_lone_cr_position_follows_normalized_crlf_lines():
    diagnostic, = validate_document('Model A = String\r\nModel B = Number\rModel C = Boolean')
    assert diagnostic.position == Position(2, 17)
    assert 'одиночный CR' in diagnostic.message


@pytest.mark.parametrize('space', ['\f', '\v', '\u00a0'])
def test_non_grammar_whitespace_is_not_discarded(space):
    for source in [f'{space}Model A = String', f'Model A = String{space}',
                   f'Model A = [{space}String]', space]:
        assert validate_document(source)


def test_form_feed_in_header_value_reaches_field_value_validation():
    diagnostic, = validate_document('Endpoint GET /\n>\nHeaders:\nX: value\f\n<\n200 none')
    assert diagnostic.position == Position(4, 4)
    assert 'field-value' in diagnostic.message


def test_non_breaking_space_in_json_string_is_preserved():
    source = 'Endpoint POST /\n>\nBody:\n"first\u00a0second"\n<\n200 none'
    formatted = format_document(parse_document(source))
    assert '"first\u00a0second"' in formatted
    assert_format(source, formatted)
