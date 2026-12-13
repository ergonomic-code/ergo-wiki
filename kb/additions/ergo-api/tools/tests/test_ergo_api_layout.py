from itertools import product

import pytest

from test_ergo_api_formatting import assert_format, format_document, parse_document, validate_document
from test_ergo_api import check_lexer, check_validator, lexer_tokens
from ergo_api.formatting.endpoints import format_target
from ergo_api.model.source import Form, Position
from ergo_api.model.types import Object, Sum


LINE_ENDS = ["\n", " // boundary\n"]
SEPARATORS = [" ", *LINE_ENDS]


def round_trip(source):
    document = parse_document(source)
    formatted = format_document(document)
    assert parse_document(formatted) == document
    assert format_document(parse_document(formatted)) == formatted
    assert validate_document(formatted) == ()
    return document, formatted


@pytest.mark.parametrize("target", ['/items//search', 'https://example.org/items//search'])
def test_query_method_preserves_body_target_comments_and_rule_scope(target):
    source = ('API Rules:\n- Dates use UTC.\n'
              f'Endpoint QUERY {target}?limit={{Number}} // query\n'
              '>\nBody:\n{"filter": String}\n<\n200 [Item]\n'
              'Endpoint Rules:\n- Results match the filter.')
    document, formatted = round_trip(source)
    endpoint = document.declarations[1]
    assert endpoint.method == 'QUERY'
    assert format_target(endpoint.target) == target
    assert endpoint.request.body.fields[0].name == '"filter"'
    assert endpoint.rules.items[0].text == 'Results match the filter.'
    assert [comment.text for comment in document.comments] == ['// query']
    check_validator(source)
    check_lexer(source, tokens=[('Keyword', 'Endpoint'), ('Name.Function', 'QUERY'),
                                ('Comment.Single', '// query'), ('Keyword', 'Endpoint Rules:')])
    assert f'Endpoint QUERY {target}' in formatted


@pytest.mark.parametrize("separators", list(product(LINE_ENDS, LINE_ENDS, SEPARATORS)))
def test_request_markers_and_response_status_accept_layout(separators):
    request, body, response = separators
    source = f'Endpoint POST /\n>{request}Body:{body}"// value"\n<\n200{response}String'
    document, formatted = round_trip(source)
    assert document.declarations[0].request.body.text == '"// value"'
    assert len(document.comments) == separators.count(" // boundary\n")
    assert formatted.count('// boundary') == len(document.comments)


@pytest.mark.parametrize("separator", LINE_ENDS)
@pytest.mark.parametrize("literal", ['`// literal`', 'https://example.org/a//b', '"// literal"'])
def test_header_after_marker_preserves_literal_and_trailing_comment(separator, literal):
    source = f'Endpoint POST /\n>\nHeaders:{separator}X: {literal} // trailing\n<\n204 none'
    document, formatted = round_trip(source)
    assert document.declarations[0].request.headers[0].value.text == literal
    assert document.comments[-1].text == '// trailing'
    assert literal in formatted


@pytest.mark.parametrize("space", [" ", "\t"])
def test_header_colon_must_follow_name_immediately(space):
    source = f'Endpoint GET /\n>\nHeaders:\nHost{space}: example.org\n<\n200 none'
    assert validate_document(source)
    check_lexer(source, error=True, tokens=[('Error', space)])


@pytest.mark.parametrize("separator", [*LINE_ENDS, "\r\n"])
def test_multipart_first_part_starts_on_a_new_line(separator):
    source = f'Endpoint POST /\n>\nBody:\nmultipart/form-data{separator}Headers: "// value"\nBody: Binary\n<\n204 none'
    document, _ = round_trip(source)
    assert [part.name for part in document.declarations[0].request.body.parts] == ['Headers', 'Body']


@pytest.mark.parametrize("space", [" ", "\t"])
def test_multipart_rejects_first_part_on_media_type_line(space):
    line = f'multipart/form-data{space}file: Binary'
    source = f'Endpoint POST /\n>\nBody:\n{line}\n<\n204 none'
    assert validate_document(source)
    check_lexer(source, error=True, tokens=[('Error', line)])


@pytest.mark.parametrize("separator", SEPARATORS)
@pytest.mark.parametrize("value", ['String', 'A', 'Enum<A|B>', '{"x":String,"y":Number}', '<A|B>'])
def test_model_definition_accepts_layout_after_equals(separator, value):
    document, _ = round_trip(f'Model M={separator}{value}')
    if isinstance(document.declarations[0].type, Object):
        assert len(document.declarations[0].type.fields) == 2
        assert document.declarations[0].type.form == Form.SINGLE_LINE


@pytest.mark.parametrize("separator", [" ", "\t"])
def test_named_sum_accepts_horizontal_space_after_pipe(separator):
    document, _ = round_trip(f'Model M=<A|{separator}B>')
    assert isinstance(document.declarations[0].type, Sum)
    assert [member.name for member in document.declarations[0].type.members] == ['A', 'B']


@pytest.mark.parametrize("first", ['String', 'Enum'])
def test_named_sum_members_can_use_type_keywords(first):
    document, _ = round_trip(f'Model M=<{first}|Other>')
    assert isinstance(document.declarations[0].type, Sum)
    assert [member.name for member in document.declarations[0].type.members] == [first, 'Other']


@pytest.mark.parametrize("separator", [",", ",\n", "\n,", ", // first\n"])
def test_named_object_fields_allow_layout_around_comma(separator):
    document, _ = round_trip('Model M={"x": String' + separator + '"y": Number}')
    assert [field.name for field in document.declarations[0].type.fields] == ['"x"', '"y"']


@pytest.mark.parametrize("prefix", ['', 'Model M=String\n', 'Endpoint GET /\n<\n204 none\n'])
@pytest.mark.parametrize("separator", ["\n", " // boundary\n"])
def test_rule_can_follow_its_heading(prefix, separator):
    scope = 'Model' if prefix.startswith('Model') else 'Endpoint' if prefix else 'API'
    text = 'Preserve  spaces and https://example.org/a//b // trailing'
    document, _ = round_trip(prefix + scope + f' Rules:{separator}- {text}')
    declaration, = document.declarations
    rules = declaration.rules if prefix else declaration
    assert rules.items[0].text == text
    assert [comment.text for comment in document.comments] == (['// boundary'] if separator.strip() else [])


@pytest.mark.parametrize("source", [
    'Model M={"x": String "y": Number}',
    'Model M={"x": String\n"y": Number}',
    r'Model M={"bad\q": String}',
    'Endpoint GET /\n<200 String',
    'Endpoint GET /\n<\n200String',
    'Endpoint GET /\n<\n200, 201User',
    'Endpoint POST /\n>Body:\ntrue\n<\n204 none',
    'Endpoint POST /\n>Headers:\nX: true\n<\n204 none',
    'Endpoint POST /\n>\nBody:\nmultipart/form-datafile: Binary\n<\n204 none',
    'Model M=<A>',
    'Model M=A|B',
    'Model M=<\nA\n>',
    'Model M=A B',
    'Model M=A\nB',
    'Endpoint GET /\n<\n200 none 204 none',
    'Endpoint POST /\n>\nBody: true\n<\n204 none',
    'Endpoint POST /\n>\nHeaders: X: true\n<\n204 none',
    'Model A=String Model B=Number',
])
def test_record_boundaries_and_field_separators_remain_required(source):
    assert validate_document(source)


def test_body_error_keeps_physical_position():
    diagnostics = validate_document('Endpoint POST /\n  >\nBody:\n    @\n<\n204 none')
    assert diagnostics[0].position == Position(4, 5)


def test_horizontal_spacing_between_type_tokens_is_ignored():
    assert_format('Model M={"x" ? : [ String : UUID ? ] ?}', 'Model M =\n{ "x"?: [String:UUID?]? }\n')


@pytest.mark.parametrize("source", [
    'Endpoint POST /\n>\nBody:\ntrue\n<\n204 none',
    'Endpoint POST /\n>\nHeaders:\nX: `// value` // comment\nBody:\nString\n<\n200 User',
    'Endpoint POST /\n>\nBody:\nmultipart/form-data\nname:"// value"\n<\n204 none',
    'Model M={"x":String,"y":Number}',
    'Model M=Enum<A|\nB> // comment',
    'API Rules:\n- Body: is text; https://example.org/a//b // comment',
])
def test_compact_forms_are_highlighted_without_losing_comments(source):
    document, _ = round_trip(source)
    check_lexer(source, tokens=[('Comment.Single', comment.text) for comment in document.comments])


def test_query_spacing_and_slashes_preserve_values():
    source = 'Endpoint GET /{id = String : UUID}?a={ Boolean }&next=https://example.org/a//b // comment\n<\n204 none'
    document, _ = round_trip(source)
    assert document.declarations[0].query[1].value.text == 'https://example.org/a//b'
    assert document.comments[0].text == '// comment'


@pytest.mark.parametrize("separator", [" ", "\t"])
@pytest.mark.parametrize("query", [
    " ?a=1", "? a=1", "?a =1", "?a= 1", "?a={Boolean} &b=2", "?a=1& b=2",
])
def test_inline_query_delimiters_require_adjacent_elements(query, separator):
    assert validate_document("Endpoint GET /users" + query.replace(" ", separator) + "\n<\n204 none")


@pytest.mark.parametrize("space", [" ", "\t"])
@pytest.mark.parametrize("value", ["true", "{ Boolean }"])
def test_query_on_separate_line_requires_adjacent_equals(space, value):
    for parameter in (f"q{space}={value}", f"q={space}{value}"):
        assert validate_document(f"Endpoint GET /\n  {parameter}\n<\n204 none")
    round_trip(f"Endpoint GET /\n  q={value} // comment\n<\n204 none")


def test_object_is_not_a_path_segment_type():
    assert validate_document('Endpoint GET /{value={"brace}":String}} // comment\n<\n204 none')


def test_keywords_cannot_merge_with_names_or_url_scheme():
    assert validate_document('ModelM=String')
    assert validate_document('Endpoint GEThttps://example.org/\n<\n204 none')


@pytest.mark.parametrize("template", [
    'Endpoint POST /\n>\nHeaders:\nLocation: {url} // comment\n<\n204 none',
    'API Rules:\n- Visit {url} // comment',
    'API Rules:\n- Visit\n  Body: {url} // comment',
])
def test_ampersand_inside_text_url_does_not_expose_double_slashes(template):
    url = 'https://example.org/?a=1&path=a//b'
    source = template.format(url=url)
    document, formatted = round_trip(source)
    expected = [] if template.startswith('API Rules:') else ['// comment']
    assert [comment.text for comment in document.comments] == expected
    assert url in formatted
    assert [text for kind, text in lexer_tokens(source) if kind == 'Comment.Single'] == expected


def test_formatter_preserves_initial_double_slashes_in_values():
    source = 'Endpoint GET https://example.org//users?next=x//y\n>\nHeaders:\nX://literal // comment\n<\n204 none'
    document, formatted = round_trip(source)
    endpoint = document.declarations[0]
    assert format_target(endpoint.target) == 'https://example.org//users'
    assert endpoint.query[0].value.text == 'x//y'
    assert endpoint.request.headers[0].value.text == '//literal'
    assert [comment.text for comment in document.comments] == ['// comment']
    assert 'X: `//literal` // comment' in formatted
    assert parse_document(formatted).declarations[0].request.headers[0].value.value == '//literal'
    assert validate_document('Endpoint GET //users\n<\n204 none')


@pytest.mark.parametrize("signature", [
    "GET/users", "GET//users", "GET /users?", "GET /users?\nlimit=10", "GET /users limit=10",
    "GET /users?limit=10&", "GET /users\nlimit=10&\npage=1", "GET /users\nlimit=10&",
])
def test_method_and_query_separators_are_required_only_between_elements(signature):
    assert validate_document(f"Endpoint {signature}\n<\n204 none")


def test_json_escapes_in_field_names_survive_formatting():
    round_trip(r'Model M={"a\\q": String, "a\u0020b": Number,}')


@pytest.mark.parametrize("separator", [" ", "\t", "\n", " // boundary\n"])
def test_response_status_list_accepts_separators(separator):
    round_trip(f"Endpoint GET /\n<\n200, 201{separator}User")


@pytest.mark.parametrize("name", ["ETag", "etag", "Etag"])
def test_response_cannot_redeclare_common_header(name):
    source = ('Endpoint GET /\n<\nHeaders:\nETag: {String}\n200 User\n'
              f'304\nHeaders:\n  {name}: {{String}}\nBody:\nnone')
    diagnostic, = validate_document(source)
    assert diagnostic.position == Position(8, 3)
    assert name in diagnostic.message
    assert 'общих заголовках' in diagnostic.message


def test_same_header_can_have_different_values_in_distinct_responses():
    source = ('Endpoint GET /\n<\n200\nHeaders:\nContent-Type: application/json\nBody:\nUser\n'
              '400, 404\nHeaders:\nContent-Type: application/problem+json\nBody:\nErrorResponse')
    document, _ = round_trip(source)
    endpoint, = document.declarations
    assert endpoint.common_response_headers == ()
    assert [response.headers[0].value.text for response in endpoint.responses] == [
        'application/json', 'application/problem+json',
    ]


@pytest.mark.parametrize(('response', 'line', 'message'), [
    ('200\nBody:\nUser', 4, 'только после заголовков'),
    ('200\nHeaders:\nX: value\nUser', 4, 'ожидается секция Body:'),
    ('200\nHeaders:\nX: value\n204 none', 4, 'ожидается секция Body:'),
    ('200\nHeaders:\nX: value\nBody:\n204 none', 6, 'описание тела или none'),
])
def test_response_body_section_errors_point_to_the_section(response, line, message):
    diagnostic, = validate_document('Endpoint GET /\n<\n' + response)
    assert diagnostic.position == Position(line, 1)
    assert message in diagnostic.message


@pytest.mark.parametrize('responses', [
    'Headers:\nX: value',
    'Headers:\n200 User',
    'Headers:\nX: value\nBody:\nUser\n200 User',
    'Headers:\nX : value\n200 User',
    '200 Headers:\nX: value\nBody:\nUser',
    '200\nHeaders:\nBody:\nUser',
    '200\nHeaders:\nX: value\nBody: User',
    '200\nHeaders:\nX: value\nBody:\ntrue',
    '200\nHeaders:\nX: value\nBody:\nmultipart/form-data\nfile: Binary',
    '200 User\nHeaders:\nX: value\n404 none',
    '*\nHeaders:\nX: value\nBody:\nUser',
])
def test_invalid_response_sections(responses):
    assert validate_document('Endpoint GET /\n<\n' + responses)


@pytest.mark.parametrize("literal", ['размер 5"', '" // часть значения', '" // часть со слэшем\\', '" // часть"'])
def test_double_quotes_in_header_values(literal):
    source = f'Endpoint GET /\n>\nHeaders:\nX: {literal}\n<\n200 none'
    document, _ = round_trip(source)
    assert document.declarations[0].request.headers[0].value.text == literal
    assert document.comments == ()
    check_lexer(source, tokens=[('Literal.String', literal)])


def test_header_names_can_match_request_sections():
    source = ('Endpoint POST /\n>\nHeaders: // заголовки\n'
              'Body: String\nHeaders: `value // literal`\nBody://literal\n'
              'Body: // тело\nBoolean\n<\n204 none')
    document, _ = round_trip(source)
    request = document.declarations[0].request
    assert [(h.name, h.value.text) for h in request.headers] == [
        ('Body', 'String'), ('Headers', '`value // literal`'), ('Body', '//literal'),
    ]
    assert request.body.name == 'Boolean'
    assert [comment.text for comment in document.comments] == ['// заголовки', '// тело']
    check_lexer(source, tokens=[('Keyword', 'Headers:'), ('Name.Attribute', 'Body'),
                                ('Name.Attribute', 'Headers'), ('Name.Attribute', 'Body'), ('Keyword', 'Body:')])


@pytest.mark.parametrize('expression', [
    'Enum<\n  Active | Pending\n> ?',
    'Enum<\n  Active | Pending\n>',
    '<\n  Active | Pending\n> ?',
    '[Enum<\n  Active | Pending\n> ?] ?',
])
@pytest.mark.parametrize('context', ['model', 'request', 'response', 'query'])
def test_multiline_type_closing_bracket_is_consumed_before_section_markers(expression, context):
    sources = {
        'model': f'Model Status = {expression}',
        'request': f'Endpoint POST /\n>\nBody:\n{expression}\n<\n200 none',
        'response': f'Endpoint POST /\n<\n200 {expression}',
        'query': f'Endpoint POST /\nstatus={{{expression}}}\n>\nBody:\nString\n<\n200 none',
    }
    source = sources[context]
    round_trip(source)
    check_validator(source)
    check_lexer(source)


@pytest.mark.parametrize('source', [
    'Endpoint POST /\n> Body:\nString\n<\n200 none',
    'Endpoint POST /\n> Headers:\nX: value\n<\n200 none',
    'Endpoint GET /\n< 200 none',
])
def test_section_markers_reject_content_on_the_same_line(source):
    assert validate_document(source)


@pytest.mark.parametrize('newline', ['\n', '\r\n'])
def test_section_markers_accept_indentation_and_trailing_comments(newline):
    source = newline.join(['Endpoint POST /', '  > \t // request', 'Body:',
                           'String', '  < \t // response', '200 none'])
    document, formatted = round_trip(source)
    assert [comment.text for comment in document.comments] == ['// request', '// response']
    tokens = lexer_tokens(source)
    assert [text for kind, text in tokens if kind == 'Operator'] == ['>', '<']
    assert [text.rstrip('\r') for kind, text in tokens if kind == 'Comment.Single'] == ['// request', '// response']



@pytest.mark.parametrize('space', ['', ' ', '\t', ' \t '])
@pytest.mark.parametrize('type_text, canonical, type_token', [
    ('String', 'String', ('Keyword.Type', 'String')),
    ('String : UUID', 'String:UUID', ('Keyword.Type', 'String')),
    ('Enum<ON|OFF>', 'Enum<ON | OFF>', ('Keyword', 'Enum')),
    ('User', 'User', ('Name.Class', 'User')),
])
def test_path_placeholder_accepts_horizontal_space_after_opening_brace(space, type_text, canonical, type_token):
    source = f'Endpoint GET /users/{{{space}id = {type_text} }} // path\n<\n200 none'
    document, formatted = round_trip(source)
    assert format_target(document.declarations[0].target) == f'/users/{{id={canonical}}}'
    assert f'/users/{{id={canonical}}} // path' in formatted
    check_validator(source)
    check_lexer(source, tokens=[('Name.Attribute', 'id'), ('Operator', '='), type_token,
                                ('Comment.Single', '// path')])


@pytest.mark.parametrize('placeholder', [
    '{user id=String}', '{ id\n=String}', '{\nid=String}', '{id=String\n}',
])
def test_path_placeholder_rejects_spaces_in_name_and_line_breaks(placeholder):
    assert validate_document(f'Endpoint GET /{placeholder}\n<\n200 none')


@pytest.mark.parametrize('target', [
    '/file{quote}',
    'https://example.org/file{quote}',
    'https://example{quote}.org/files',
    'http://example{quote}.org',
])
@pytest.mark.parametrize('comment', ['', ' // пояснение'])
def test_endpoint_address_requires_encoded_double_quote(target, comment):
    raw = 'Endpoint GET ' + target.format(quote='"') + comment + '\n<\n200 none'
    assert validate_document(raw)
    check_validator(raw, error=(1, 'объявление'))
    check_lexer(raw, error=True, tokens=[('Error', '"')])

    encoded_target = target.format(quote='%22')
    encoded = 'Endpoint GET ' + encoded_target + comment + '\n<\n200 none'
    document, formatted = round_trip(encoded)
    assert format_target(document.declarations[0].target) == encoded_target
    assert encoded_target + comment in formatted
    assert [item.text for item in document.comments] == ([comment.lstrip()] if comment else [])
    check_validator(encoded)
    check_lexer(encoded, tokens=([('Comment.Single', comment.lstrip())] if comment else []))
